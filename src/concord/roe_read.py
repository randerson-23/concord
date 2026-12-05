"""Read back the Orchestra files :func:`concord.roe.write_roe_orchestra` writes (item 33, D41).

Only the shape the writer emits is read: fields, code sets, the header and trailer components and
messages with field references, each with its ``SYNOPSIS`` citation. It exists so two versions of a
rules-of-engagement file can be compared without the PDFs. Hardened like every reader: no entity
resolution, no network, no DTD, a size cap and a depth bound.
"""

from __future__ import annotations

import re

from lxml import etree

from concord.ir import Citation
from concord.roe import HEADER_ID, TRAILER_ID, RoeCode, RoeField, RoeMessage, RoeRef, RoeSpec

NS = "http://fixprotocol.io/2020/orchestra/repository"
MAX_BYTES = 50_000_000
MAX_DEPTH = 100
_TITLE_SUFFIX = " rules of engagement"
_CITE = re.compile(r'^(?P<source>\S+)(?: p\.(?P<page>\d+))?(?:: "(?P<quote>.*)")?$', re.S)
_GROUP = re.compile(r"introduced by tag (\d+)")


class RoeReadError(ValueError):
    """The file is not a rules-of-engagement repository written by Concord."""


def _q(name: str) -> str:
    return f"{{{NS}}}{name}"


def _parse(data: bytes) -> etree._Element:
    if len(data) > MAX_BYTES:
        raise RoeReadError(f"{len(data)} bytes; expected at most {MAX_BYTES}")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise RoeReadError(f"not well-formed XML: {exc}") from exc
    depth, stack = 0, [(root, 1)]
    while stack:
        node, d = stack.pop()
        depth = max(depth, d)
        stack.extend((c, d + 1) for c in node if isinstance(c.tag, str))
    if depth > MAX_DEPTH:
        raise RoeReadError(f"element nesting deeper than {MAX_DEPTH}")
    return root


def looks_like_roe(data: bytes) -> bool:
    """True for a repository whose title says it is a rules-of-engagement file of Concord's."""
    try:
        root = _parse(data)
    except RoeReadError:
        return False
    if root.tag != _q("repository"):
        return False
    title = root.find(f"{_q('metadata')}/{{http://purl.org/dc/terms/}}title")
    return title is not None and (title.text or "").endswith(_TITLE_SUFFIX)


def _citation(el: etree._Element) -> Citation:
    for doc in el.iterfind(f"{_q('annotation')}/{_q('documentation')}"):
        if doc.get("purpose") == "SYNOPSIS":
            m = _CITE.match(doc.text or "")
            if m:
                return Citation(
                    source_id=m["source"],
                    page=int(m["page"]) if m["page"] else None,
                    quote=m["quote"],
                )
    raise RoeReadError(f"{el.tag}[@id='{el.get('id')}']: no SYNOPSIS citation; expected one")


def _notes(el: etree._Element) -> list[str]:
    return [
        d.text or ""
        for d in el.iterfind(f"{_q('annotation')}/{_q('documentation')}")
        if d.get("purpose") == "ELABORATION"
    ]


def _ref(el: etree._Element) -> RoeRef:
    notes = _notes(el)
    group = next((int(m[1]) for n in notes if (m := _GROUP.search(n))), None)
    return RoeRef(
        tag=int(el.get("id", "0")),
        presence=el.get("presence", "optional"),
        conditional=any("Conditionally required" in n for n in notes),
        group_tag=group,
        citation=_citation(el),
    )


def read_roe_orchestra(data: bytes) -> RoeSpec:
    """Parse a file written by ``write_roe_orchestra`` into a :class:`RoeSpec`."""
    root = _parse(data)
    if root.tag != _q("repository"):
        raise RoeReadError(f"root element {root.tag!r}: expected an Orchestra <repository>")
    spec = RoeSpec(source_id=root.get("name", ""))
    code_sets: dict[str, etree._Element] = {c.get("name", ""): c for c in root.iter(_q("codeSet"))}
    for f in root.iter(_q("field")):
        tag = int(f.get("id", "0"))
        type_name = f.get("type", "String")
        cs = code_sets.get(type_name)
        field = RoeField(tag, f.get("name", ""), cs.get("type", "String") if cs is not None
                         else type_name, _citation(f))  # fmt: skip
        if cs is not None:
            for code in cs.iterfind(_q("code")):
                field.codes.append(
                    RoeCode(code.get("value", ""), code.get("name", ""), _citation(code))
                )
        spec.fields[tag] = field
    for comp in root.iter(_q("component")):
        target = spec.header if comp.get("id") == str(HEADER_ID) else spec.trailer
        if comp.get("id") not in (str(HEADER_ID), str(TRAILER_ID)):
            continue
        target.extend(_ref(r) for r in comp.iterfind(_q("fieldRef")))
    for msg in root.iter(_q("message")):
        if msg.get("name") == "Unplaced" and msg.get("msgType") == "0":
            continue  # the placeholder the writer adds when there are no messages
        section = next((n.removeprefix("Section: ") for n in _notes(msg)), "")
        message = RoeMessage(msg.get("msgType", ""), msg.get("name", ""), section, _citation(msg))
        structure = msg.find(_q("structure"))
        if structure is not None:
            message.refs.extend(_ref(r) for r in structure.iterfind(_q("fieldRef")))
        spec.messages.append(message)
    return spec
