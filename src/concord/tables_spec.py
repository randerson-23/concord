"""Tables to an algo spec: an ``AlgoSpec`` from a tabular algo document (item 32, D44).

Some brokers publish their algo menu as tables: one table lists the strategy identifier (tag 847 or
a user-defined ``*Strategy*`` tag) with its cited codes, then one section per strategy lists its
tags. The cited codes are the only source of strategies and wire values: a section whose heading
matches no code becomes a review item, never a strategy with an invented wire value. Every strategy
and parameter carries the citation of the table row it came from. A strategy gets only the tags its
own section lists; General tables define them (D46). No model call.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace

from concord.diagnose import ROE_MIN_FIELDS
from concord.extract import ReviewItem
from concord.fixdict import FixDictionary
from concord.ir import (
    AlgoSpec,
    Citation,
    EnumValue,
    Parameter,
    ParamType,
    SourceDocument,
    Strategy,
)
from concord.lint import STANDARD_TAGS
from concord.orchestra import datatype_name, sanitize_name
from concord.tables import EnumFact, FieldFact

_NONALNUM = re.compile(r"[^a-z0-9]")
_NUMBERING = re.compile(r"^\d+(?:\.\d+)*\.?\s+")
_PAREN = re.compile(r"\(([^)]*)\)")
_HINTS = (
    (re.compile(r"\b(integer|int|whole number)\b", re.I), ParamType.INT),
    (re.compile(r"\b(decimal|float|double)\b", re.I), ParamType.FLOAT),
    (re.compile(r"\b(boolean)\b", re.I), ParamType.BOOLEAN),
)
_BY_KEY = {t.value.lower(): t for t in ParamType} | {"utc": ParamType.UTC_TIMESTAMP}
GENERAL = "(general)"


def _norm(text: str) -> str:
    return _NONALNUM.sub("", text.lower())


def _forms(label: str) -> set[str]:
    """Comparable forms of a label: whole, without parentheses, and the parenthesised part."""
    out = {_norm(label), _norm(_PAREN.sub("", label))}
    out |= {_norm(inner) for inner in _PAREN.findall(label)}
    return {f for f in out if f}


def _stated_type(fact: FieldFact) -> ParamType | None:
    """The type the table states: a Type column, else an ``(Integer)``-style hint in its text."""
    key = re.sub(r"\[.*?\]|\W", "", fact.type or "").lower()
    if key in _BY_KEY:
        return _BY_KEY[key]
    text = " ".join(filter(None, [fact.type, fact.description, fact.citation.quote]))
    for pattern, ptype in _HINTS:
        if pattern.search(text):
            return ptype
    return None


def _from_datatype(name: str) -> ParamType | None:
    """A FIX dictionary datatype name (``int``, ``Qty``, ``UTCTimestamp``) as a ``ParamType``."""
    wanted = name.lower()
    for ptype in ParamType:
        if wanted in (datatype_name(ptype).lower(), ptype.value.lower()):
            return ptype
    return None


def _type(
    fact: FieldFact, dictionary: FixDictionary | None = None, taken: list[str] | None = None
) -> ParamType:
    """Stated type first; else, for a standard tag, the FIX dictionary's; else String (D55)."""
    stated = _stated_type(fact)
    if stated is not None:
        return stated
    if dictionary is not None and fact.tag in STANDARD_TAGS:
        theirs = dictionary.base_type(fact.tag)
        ptype = _from_datatype(theirs) if theirs else None
        if ptype is not None:
            note = f"{fact.tag} {dictionary.fields[fact.tag].name}: {theirs}"
            if taken is not None and note not in taken:
                taken.append(note)
            return ptype
    return ParamType.STRING


def _identifier(facts: Sequence[FieldFact]) -> FieldFact | None:
    """The strategy identifier: tag 847, else a user-defined ``*Strategy*`` tag with codes."""
    for f in facts:
        if f.tag == 847 and len(f.values) >= 1:
            return f
    for f in facts:
        if f.name and "strategy" in f.name.lower() and 5000 <= f.tag < 40000 and f.values:
            return f
    return None


_LITERAL = re.compile(r"\"([^\"]+)\"|'([^']+)'|\u201c([^\u201d]+)\u201d|\u2018([^\u2019]+)\u2019")
_IDENTIFIER_WORDS = (("strategy", "deployment key"), ("algo",))  # strongest wording first


def _literals(text: str | None) -> list[str]:
    return [next(g for g in m.groups() if g) for m in _LITERAL.finditer(text or "")]


def _single_identifier(facts: Sequence[FieldFact]) -> tuple[FieldFact, str] | None:
    """The row that pins this document's one strategy to a quoted literal (D63).

    Candidates are tag 847 or a standard tag whose description names the strategy or deployment
    key; only when none does, one that merely says "algo". A row with zero or several literals is
    not a candidate, and two candidates in a tier is a guess, so none is returned.
    """
    for tier, words in enumerate(_IDENTIFIER_WORDS):
        found = []
        for f in facts:
            desc = (f.description or "").lower()
            named = (tier == 0 and f.tag == 847) or (f.tag < 5000 and any(w in desc for w in words))
            lits = _literals(f.description) if named else []
            if len(lits) == 1:
                found.append((f, lits[0]))
        if len(found) == 1:
            return found[0]
        if found:
            return None
    return None


def _single_strategy(
    facts: Sequence[FieldFact],
    spec: AlgoSpec,
    source_id: str,
    title: str | None,
    review: list[ReviewItem],
    dictionary: FixDictionary | None,
    typed: list[str] | None,
) -> bool:
    """One document, one strategy: fill ``spec``. False when the layout is not this one."""
    pinned = _single_identifier(facts)
    custom = [f for f in facts if f.tag >= 5000 and (pinned is None or f.tag != pinned[0].tag)]
    if pinned is None and (not custom or len(facts) >= ROE_MIN_FIELDS):
        return (
            False  # nothing to build, or a long list of fields that is a rules-of-engagement file
        )
    taken: set[str] = set()
    seen: set[int] = set()
    params = []
    for f in custom:
        if f.tag not in seen:
            seen.add(f.tag)
            params.append(_parameter(f, taken, dictionary, typed))
    standard = [
        f"{f.tag} {f.name}" for f in facts if f.tag < 5000 and f is not (pinned or (None,))[0]
    ]
    if pinned is not None:
        ident, wire = pinned
        spec.strategy_identifier_tag = ident.tag
        spec.strategies.append(
            Strategy(
                name=sanitize_name(wire, "S"),
                wire_value=wire,
                label=wire,
                citations=[ident.citation],
                parameters=params,
            )
        )
    else:
        label = title or source_id
        spec.strategies.append(
            Strategy(
                name=sanitize_name(label, "S"),
                wire_value=None,
                label=label,
                citations=[Citation(source_id=source_id, page=1, quote=title)] if title else [],
                parameters=params,
            )
        )
        detail = (
            "no wire value stated: the document names no quoted strategy value; none was invented"
        )
        review.append(
            ReviewItem(
                None, f"Strategy[@name='{spec.strategies[0].name}']", "missing_wire_value", detail
            )
        )
    if standard:
        detail = "standard tags are listed here, not as strategy parameters: " + "; ".join(standard)
        review.append(ReviewItem(None, "AlgoSpec", "standard_rows_not_parameters", detail))
    return True


def _parameter(
    f: FieldFact,
    taken: set[str],
    dictionary: FixDictionary | None = None,
    typed: list[str] | None = None,
) -> Parameter:
    base = sanitize_name(f.name or f"Tag{f.tag}", "P")
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    taken.add(name)
    seen: set[str] = set()
    enums = []
    for e in f.values:
        if e.value not in seen:
            seen.add(e.value)
            enums.append(EnumValue(wire_value=e.value, label=e.meaning, citations=[e.citation]))
    return Parameter(
        name=name,
        type=_type(f, dictionary, typed),
        fix_tag=f.tag,
        required=bool(f.required),
        description=f.description,
        enum_values=enums,
        min_value=f.min_value,
        max_value=f.max_value,
        citations=[f.citation] + ([f.range_citation] if f.range_citation else []),
    )


def _with_definition(own: FieldFact, base: FieldFact | None) -> FieldFact:
    """A strategy's own row, completed from the General definition of the same tag (D46).

    The General row fills only a missing name, type or description. A bare restatement of a tag
    the General table gives values or a range for keeps those (D45).
    """
    if base is None:
        return own
    changes: dict[str, object] = {}
    for attr in ("name", "type", "description"):
        if not getattr(own, attr) and getattr(base, attr):
            changes[attr] = getattr(base, attr)
    if not own.values and own.min_value is None and (base.values or base.min_value is not None):
        changes.update(
            values=base.values,
            min_value=base.min_value,
            max_value=base.max_value,
            range_citation=base.range_citation,
        )
    return replace(own, **changes) if changes else own


def build_algo_spec(
    facts: Sequence[FieldFact],
    source_id: str,
    *,
    kind: str = "pdf",
    provider: str | None = None,
    dictionary: FixDictionary | None = None,
    typed: list[str] | None = None,
    title: str | None = None,
) -> tuple[AlgoSpec, list[ReviewItem]]:
    """An ``AlgoSpec`` and review items from the facts of a tabular algo document.

    With a FIX ``dictionary``, a standard tag whose table states no type takes the dictionary's
    (D55); each such choice is appended to ``typed`` as ``"775 BookingType: int"``. ``title`` names
    the one strategy of a one-strategy document when it states no wire value (D63).
    """
    review: list[ReviewItem] = []
    ident = _identifier(facts)
    spec = AlgoSpec(
        provider=provider,
        sources=[SourceDocument(id=source_id, title=source_id, kind=kind)],  # type: ignore[arg-type]
    )
    if ident is None:
        if _single_strategy(facts, spec, source_id, title, review, dictionary, typed):
            return spec, review
        detail = "no strategy identifier table (tag 847 or a *Strategy* tag with codes)"
        review.append(ReviewItem(None, "AlgoSpec", "no_identifier", detail))
        return spec, review
    spec.strategy_identifier_tag = ident.tag

    sections: dict[str, list[FieldFact]] = {}
    own_code: dict[str, set[str]] = {}  # codes a section's own identifier row names
    for f in facts:
        if f.tag == ident.tag:  # the identifier is not a parameter; a section may restate its code
            if f is not ident and f.section:
                own_code.setdefault(f.section, set()).update(e.value for e in f.values)
            continue
        sections.setdefault(f.section or GENERAL, []).append(f)
    for heading in own_code:
        sections.setdefault(heading, [])

    matched: dict[str, EnumFact] = {}  # section heading -> its code
    for heading in sections:
        stated = own_code.get(heading, set())
        by_value = [c for c in ident.values if c.value in stated]
        free = bool(by_value) and by_value[0].value not in {c.value for c in matched.values()}
        if heading != GENERAL and len(stated) == 1 and free:
            matched[heading] = by_value[0]  # the section names its own code: the strongest match
            continue
        title = _NUMBERING.sub("", heading)
        for code in ident.values:
            taken_codes = {c.value for c in matched.values()}
            same = _forms(title) & _forms(code.meaning)
            if heading != GENERAL and code.value not in taken_codes and same:
                matched[heading] = code
                break

    headings = list(sections)
    first = next((i for i, h in enumerate(headings) if h in matched), None)
    general = list(sections.get(GENERAL, []))
    for i, heading in enumerate(headings):
        if heading == GENERAL or heading in matched:
            continue
        if first is not None and i < first:
            general += sections[heading]  # a table before the first strategy: shared tags
        else:
            rows = sections[heading]
            detail = "no code in the identifier table matches this heading; no strategy created"
            review.append(
                ReviewItem(
                    rows[0].citation.page,
                    f"Section[@heading='{heading}']",
                    "section_without_code",
                    detail,
                )
            )

    by_code = {c.value: h for h, c in matched.items()}
    names: set[str] = set()
    for code in ident.values:
        label = sanitize_name(code.meaning, "S")
        name, n = label, 2
        while name in names:
            name, n = f"{label}_{n}", n + 1
        names.add(name)
        heading = by_code.get(code.value)
        own = sections[heading] if heading else []
        taken: set[str] = set()
        defs: dict[int, FieldFact] = {}
        for f in general:
            defs.setdefault(f.tag, f)  # a tag appears once per source: first row wins
        facts_by_tag: dict[int, FieldFact] = {}
        if heading is None:
            facts_by_tag = dict(defs)  # no section of its own: the General tags are assumed (D46)
        for f in own:
            if f.tag in facts_by_tag and heading is not None:
                continue  # first row of a tag in the section wins
            facts_by_tag[f.tag] = _with_definition(f, defs.get(f.tag))
        params = [_parameter(f, taken, dictionary, typed) for f in facts_by_tag.values()]
        spec.strategies.append(
            Strategy(
                name=name,
                wire_value=code.value,
                label=code.meaning,
                citations=[code.citation],
                parameters=params,
            )
        )
        if heading is None:
            detail = (
                f"code {code.value!r} ({code.meaning}) has no section; "
                "General parameters assumed; confirm against the source"
            )
            review.append(
                ReviewItem(
                    code.citation.page, f"Strategy[@name='{name}']", "code_without_section", detail
                )
            )
    return spec, review
