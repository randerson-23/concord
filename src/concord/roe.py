"""Rules of engagement to Orchestra: a cited FIX Orchestra repository (item 31, D40).

``build_roe`` turns the facts of :mod:`concord.tables` into an :class:`RoeSpec`: messages (keyed
by message type) with ordered field references, fields by tag, and code sets, each carrying the
citation of the table row it came from. ``write_roe_orchestra`` writes it as Orchestra 1.0, with
each element's citation in a ``SYNOPSIS`` annotation (``source p.N: "quote"``). No model call; the
output is deterministic.

``RoeSpec`` is a second model next to ``AlgoSpec`` (D40): an algo spec describes strategies and
their parameters, a rules-of-engagement document describes messages and the fields they carry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree

from concord.fixdict import FixDictionary
from concord.ir import Citation, ParamType
from concord.orchestra import (
    NS_DCTERMS,
    NS_REPOSITORY,
    REPOSITORY_VERSION,
    datatype_name,
    sanitize_name,
)
from concord.tables import FieldFact

STANDARD_TAGS = range(1, 5000)
_CODES_PER_SET = 1000  # code ids are tag * 1000 + position, as in D17
HEADER_ID, TRAILER_ID = 1001, 1002
_EXTRA_TYPES = {"utc": ParamType.UTC_TIMESTAMP, "numingroup": ParamType.NUM_IN_GROUP}
_TYPE_BY_KEY = {t.value.lower(): t for t in ParamType} | _EXTRA_TYPES
_NAMESPACES = {"fixr": NS_REPOSITORY, "dcterms": NS_DCTERMS}


@dataclass
class RoeCode:
    value: str
    meaning: str
    citation: Citation


@dataclass
class RoeField:
    tag: int
    name: str
    datatype: str
    citation: Citation
    codes: list[RoeCode] = field(default_factory=list)
    doc_name: str | None = None  # the document's own name when the dictionary's name replaced it


@dataclass
class RoeRef:
    tag: int
    presence: str  # "required" or "optional"
    conditional: bool  # the document says "conditionally required"
    group_tag: int | None
    citation: Citation


@dataclass
class RoeMessage:
    msg_type: str
    name: str
    section: str
    citation: Citation
    refs: list[RoeRef] = field(default_factory=list)


@dataclass
class RoeSpec:
    source_id: str
    messages: list[RoeMessage] = field(default_factory=list)
    header: list[RoeRef] = field(default_factory=list)
    trailer: list[RoeRef] = field(default_factory=list)
    fields: dict[int, RoeField] = field(default_factory=dict)
    unplaced: int = 0  # facts in sections with no message type
    warnings: list[str] = field(default_factory=list)


def _title(section: str | None) -> str:
    parts = (section or "").split(None, 1)
    return parts[1] if len(parts) > 1 else ""


def _kind(section: str | None) -> str:
    title = _title(section).lower()
    if re.search(r"\bheader\b", title):
        return "header"
    if re.search(r"\btrailer\b", title):
        return "trailer"
    return "message"


def _datatype(raw: str | None, warnings: list[str], where: str) -> str:
    key = re.sub(r"\[.*?\]|\W", "", raw or "").lower()
    found = _TYPE_BY_KEY.get(key)
    if found is None:
        if key:
            warnings.append(f"{where}: unknown type {raw!r}; written as String")
        return "String"
    return datatype_name(found)


def _message_name(section: str, msg_type: str, taken: set[str]) -> str:
    base = sanitize_name(re.sub(r"[^A-Za-z0-9]+", "", _title(section)) or f"Message{msg_type}", "M")
    name = base if base not in taken else f"{base}_{msg_type}"
    taken.add(name)
    return name


def build_roe(
    facts: list[FieldFact], source_id: str, dictionary: FixDictionary | None = None
) -> RoeSpec:
    """Messages, fields and code sets from field-table facts. Every element keeps its citation."""
    spec = RoeSpec(source_id)
    by_type: dict[str, RoeMessage] = {}
    names: set[str] = set()
    for f in facts:
        where = f"tag {f.tag} {f.citation.locator} p.{f.citation.page}"
        kind = _kind(f.section)
        if kind == "message" and f.msg_type is None:
            spec.unplaced += 1
            continue
        ref = RoeRef(f.tag, "required" if f.required else "optional", f.required is None,
                     f.group_tag, f.citation)  # fmt: skip
        if kind == "header":
            _add_ref(spec.header, ref)
        elif kind == "trailer":
            _add_ref(spec.trailer, ref)
        else:
            assert f.msg_type is not None
            message = by_type.get(f.msg_type)
            if message is None:
                name = _message_name(f.section or "", f.msg_type, names)
                message = by_type[f.msg_type] = RoeMessage(
                    f.msg_type, name, f.section or "", f.citation
                )
                spec.messages.append(message)
            _add_ref(message.refs, ref)
        _add_field(spec, f, where, dictionary)
    return spec


def _add_ref(refs: list[RoeRef], ref: RoeRef) -> None:
    if all(r.tag != ref.tag for r in refs):  # a tag appears once per message; the first row wins
        refs.append(ref)


def _add_field(spec: RoeSpec, f: FieldFact, where: str, dictionary: FixDictionary | None) -> None:
    standard = dictionary.fields.get(f.tag) if dictionary and f.tag in STANDARD_TAGS else None
    if standard is not None:
        name, datatype = standard.name, dictionary.base_type(f.tag) or "String"  # type: ignore[union-attr]
    else:
        name = sanitize_name(f.name or f"Tag{f.tag}", "F")
        datatype = _datatype(f.type, spec.warnings, where)
    have = spec.fields.get(f.tag)
    if have is None:
        have = spec.fields[f.tag] = RoeField(f.tag, name, datatype, f.citation)
        theirs = re.sub(r"[^a-z0-9]", "", name.lower())
        if standard is not None and f.name and re.sub(r"[^a-z0-9]", "", f.name.lower()) != theirs:
            have.doc_name = f.name
    elif f.name and standard is None and sanitize_name(f.name, "F") != have.name:
        spec.warnings.append(f"{where}: name {f.name!r} differs from {have.name!r}; kept the first")
    known = {c.value for c in have.codes}
    for e in f.values:
        if e.value not in known:
            have.codes.append(RoeCode(e.value, e.meaning, e.citation))
            known.add(e.value)


# --------------------------------------------------------------------------- writer


def _q(name: str) -> str:
    return f"{{{NS_REPOSITORY}}}{name}"


def synopsis(c: Citation) -> str:
    """``source p.N: "quote"`` (the table row's own text, verbatim)."""
    where = f"{c.source_id}" + (f" p.{c.page}" if c.page else "")
    return f'{where}: "{c.quote}"' if c.quote else where


def _annotate(parent: etree._Element, citation: Citation, *notes: str) -> None:
    ann = etree.SubElement(parent, _q("annotation"))
    etree.SubElement(ann, _q("documentation"), purpose="SYNOPSIS").text = synopsis(citation)
    for note in notes:
        etree.SubElement(ann, _q("documentation"), purpose="ELABORATION").text = note


def _ref(parent: etree._Element, ref: RoeRef) -> None:
    el = etree.SubElement(parent, _q("fieldRef"), id=str(ref.tag), presence=ref.presence)
    notes = []
    if ref.conditional:
        notes.append("Conditionally required in the source document.")
    if ref.group_tag is not None:
        notes.append(f"Member of the repeating group introduced by tag {ref.group_tag}.")
    _annotate(el, ref.citation, *notes)


def write_roe_orchestra(spec: RoeSpec) -> bytes:
    """Serialise the spec as an Orchestra 1.0 repository (D17 namespace)."""
    root = etree.Element(_q("repository"), nsmap=_NAMESPACES, name=spec.source_id,
                         version=REPOSITORY_VERSION)  # fmt: skip
    meta = etree.SubElement(root, _q("metadata"))
    etree.SubElement(meta, f"{{{NS_DCTERMS}}}title").text = f"{spec.source_id} rules of engagement"
    by_tag = sorted(spec.fields.values(), key=lambda f: f.tag)

    datatypes = etree.SubElement(root, _q("datatypes"))
    for dt in sorted({f.datatype for f in by_tag} or {"String"}):
        etree.SubElement(datatypes, _q("datatype"), name=dt)

    code_names = {f.tag: f"{f.name}CodeSet" for f in by_tag if f.codes}
    sets = etree.SubElement(root, _q("codeSets"))
    for f in by_tag:
        if not f.codes:
            continue
        cs = etree.SubElement(sets, _q("codeSet"), id=str(f.tag), name=code_names[f.tag],
                              type=f.datatype)  # fmt: skip
        used: set[str] = set()
        for i, code in enumerate(f.codes[: _CODES_PER_SET - 1], start=1):
            base = sanitize_name(
                re.sub(r"[^A-Za-z0-9_]+", "", code.meaning) or f"Code_{code.value}", "C"
            )
            name, n = base, 2
            while name in used:
                name, n = f"{base}_{n}", n + 1
            used.add(name)
            el = etree.SubElement(cs, _q("code"), id=str(f.tag * _CODES_PER_SET + i), name=name,
                                  value=code.value)  # fmt: skip
            _annotate(el, code.citation)

    fields = etree.SubElement(root, _q("fields"))
    for f in by_tag:
        el = etree.SubElement(fields, _q("field"), id=str(f.tag), name=f.name,
                              type=code_names.get(f.tag, f.datatype))  # fmt: skip
        _annotate(el, f.citation)

    components = etree.SubElement(root, _q("components"))
    for cid, name, refs in ((HEADER_ID, "StandardHeader", spec.header),
                            (TRAILER_ID, "StandardTrailer", spec.trailer)):  # fmt: skip
        if refs:
            comp = etree.SubElement(components, _q("component"), id=str(cid), name=name)
            for ref in refs:
                _ref(comp, ref)
    if len(components) == 0:
        root.remove(components)

    messages = etree.SubElement(root, _q("messages"))
    for i, m in enumerate(spec.messages, start=1):
        msg = etree.SubElement(messages, _q("message"), id=str(i), name=m.name, msgType=m.msg_type)
        structure = etree.SubElement(msg, _q("structure"))
        if spec.header:
            etree.SubElement(structure, _q("componentRef"), id=str(HEADER_ID), presence="required")
        for ref in m.refs:
            _ref(structure, ref)
        if spec.trailer:
            etree.SubElement(structure, _q("componentRef"), id=str(TRAILER_ID), presence="required")
        _annotate(msg, m.citation, f"Section: {m.section}")
    if len(messages) == 0:  # the schema needs at least one message
        base = etree.SubElement(messages, _q("message"), id="1", name="Unplaced", msgType="0")
        etree.SubElement(base, _q("structure"))
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
