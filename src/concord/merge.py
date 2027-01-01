"""Merge two specs of one provider: a BASE (wire values, tags, types) and an EXTRA (labels, prose).

Brokers spread a spec over several documents (D50). A tag page carries wire values and tags; a
user guide carries what traders see. ``merge_specs`` keeps BASE as the authority on wire values,
tags and types, lets EXTRA fill what BASE lacks (each filled fact also carries EXTRA's citations,
so every fact stays cited to its own source), and turns every disagreement or unmatched item into
a review item. Nothing is overwritten silently and EXTRA never adds a strategy: no guesses.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from concord.extract import ReviewItem
from concord.ir import AlgoSpec, Citation, EnumValue, Parameter, Strategy
from concord.tables_spec import _forms, _norm


class MergeError(ValueError):
    """The two specs cannot be merged (for example both define the same source id differently)."""


@dataclass
class Entry:
    kind: str  # matched | filled | disagreement | unmatched
    location: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "location": self.location, "message": self.message}


@dataclass
class MergeReport:
    entries: list[Entry] = field(default_factory=list)

    def count(self, kind: str) -> int:
        return sum(1 for e in self.entries if e.kind == kind)

    def summary(self) -> str:
        return (
            f"{self.count('matched')} matched, {self.count('filled')} filled, "
            f"{self.count('disagreement')} disagreements, {self.count('unmatched')} unmatched"
            + (f", {self.count('suggested')} suggested" if self.count("suggested") else "")
            + (f", {self.count('dropped')} suggestions dropped" if self.count("dropped") else "")
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "matched": self.count("matched"),
            "filled": self.count("filled"),
            "disagreements": self.count("disagreement"),
            "unmatched": self.count("unmatched"),
            "suggested": self.count("suggested"),
            "dropped": self.count("dropped"),
            "entries": [e.to_dict() for e in self.entries],
        }


@dataclass
class MergeResult:
    spec: AlgoSpec
    review: list[ReviewItem]
    report: MergeReport
    # EXTRA parameters with no match, by BASE strategy name: what ``--suggest`` offers to a model.
    leftovers: dict[str, list[Parameter]] = field(default_factory=dict)


def _forms_of(s: Strategy) -> set[str]:
    out = _forms(s.name)
    if s.label:
        out |= _forms(s.label)
    return out


def _quotes(*cites: list[Citation]) -> tuple[tuple[int | None, str], ...]:
    return tuple((c.page, c.quote) for group in cites for c in group if c.quote)


def _add(into: list[Citation], more: list[Citation]) -> list[Citation]:
    out = list(into)
    for c in more:
        if c not in out:
            out.append(c)
    return out


def _match_strategies(
    base: list[Strategy], extra: list[Strategy]
) -> tuple[list[tuple[Strategy, Strategy, str]], list[Strategy]]:
    """Pairs (base, extra, kind) with kind exact | abbreviation | fuzzy, and unmatched extras."""
    pairs: list[tuple[Strategy, Strategy, str]] = []
    used: set[str] = set()
    left = list(extra)
    for kind in ("exact", "abbreviation", "fuzzy"):
        still: list[Strategy] = []
        for e in left:
            free = [b for b in base if b.name not in used]
            if kind == "exact":
                cands = [b for b in free if _norm(b.name) == _norm(e.name)]
            elif kind == "abbreviation":
                cands = [b for b in free if _forms_of(b) & _forms_of(e)]
            else:
                ne = _norm(e.name)
                cands = [
                    b
                    for b in free
                    if min(len(ne), len(_norm(b.name))) >= 3
                    and (ne in _norm(b.name) or _norm(b.name) in ne)
                ]
            if len(cands) == 1:
                used.add(cands[0].name)
                pairs.append((cands[0], e, kind))
            else:
                still.append(e)
        left = still
    return pairs, left


def _match_parameter(base: Strategy, p: Parameter) -> Parameter | None:
    if p.fix_tag is not None:
        by_tag = [b for b in base.parameters if b.fix_tag == p.fix_tag]
        if len(by_tag) == 1:
            return by_tag[0]
    names = [b for b in base.parameters if _norm(b.name) == _norm(p.name)]
    return names[0] if len(names) == 1 else None


_CAMEL = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_COMPOSITE = re.compile(r"\s*(?:/|\band/or\b|\bor\b)\s*", re.IGNORECASE)


def _words(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z0-9]+", text)]


def _table_tokens(name: str) -> set[str]:
    """A table name as lower-case words: camel case split, a leading ``Algo`` dropped."""
    tokens = [t.lower() for t in _CAMEL.findall(name)]
    return set(tokens[1:] if tokens[:1] == ["algo"] and len(tokens) > 1 else tokens)


def _by_tokens(free: list[Parameter], words: set[str]) -> Parameter | None:
    """The one table parameter whose name words all appear in ``words`` (none if two do)."""
    hit = [b for b in free if (t := _table_tokens(b.name)) and t <= words]
    return hit[0] if len(hit) == 1 else None


def match_by_rules(base: Strategy, p: Parameter, taken: set[str]) -> list[tuple[Parameter, str]]:
    """Deterministic matches of an outline parameter to BASE parameters of one strategy (D67).

    After the exact tiers: a composite name (``Start / End Time``) matched part by part; the
    table name's words inside the outline name; the outline name as whole words in the table's
    description. Only a unique match counts, and a BASE parameter is used once.
    """
    free = [b for b in base.parameters if b.name not in taken]
    parts = [x for x in _COMPOSITE.split(p.name) if x]
    if len(parts) > 1:
        tail = _words(parts[-1])[-1:]
        found: list[tuple[Parameter, str]] = []
        for part in parts:
            words = _words(part)
            if tail and words[-1:] != tail:
                words += tail
            hit = _by_tokens(free, set(words))
            if hit is None or any(hit is f for f, _ in found):
                return []
            found.append((hit, "composite name"))
        return found
    hit = _by_tokens(free, set(_words(p.name)))
    if hit is not None:
        return [(hit, "name words")]
    named = re.compile(r"\b" + r"\s+".join(map(re.escape, _words(p.name))) + r"\b", re.IGNORECASE)
    hits = [b for b in free if b.description and _words(p.name) and named.search(b.description)]
    return [(hits[0], "description names it")] if len(hits) == 1 else []


def merge_specs(base: AlgoSpec, extra: AlgoSpec, *, rules: bool = False) -> MergeResult:
    """Merge ``extra`` into a copy of ``base``; see the module docstring for the rules.

    ``rules`` adds the deterministic parameter matching of ``match_by_rules`` (for an outline
    EXTRA, item 54); off, the matcher is exactly D50's.
    """
    for src in extra.sources:
        have = next((s for s in base.sources if s.id == src.id), None)
        if have is not None and have != src:
            raise MergeError(f"source id {src.id!r} names a different document in each spec")
    merged = base.model_copy(deep=True)
    merged.sources = [*merged.sources, *[s for s in extra.sources if s not in merged.sources]]
    review: list[ReviewItem] = []
    report = MergeReport()
    leftovers: dict[str, list[Parameter]] = {}

    def disagree(loc: str, what: str, old: object, new: object, b: list, e: list) -> None:
        detail = f"{what}: BASE says {old!r}, EXTRA says {new!r}; BASE kept"
        review.append(ReviewItem(None, loc, "merge_disagreement", detail, _quotes(b, e)))
        report.entries.append(Entry("disagreement", loc, detail))

    def filled(loc: str, what: str, value: object) -> None:
        report.entries.append(Entry("filled", loc, f"{what} taken from EXTRA: {value!r}"))

    pairs, unmatched = _match_strategies(merged.strategies, extra.strategies)
    for b, e, kind in sorted(pairs, key=lambda t: merged.strategies.index(t[0])):
        loc = f"Strategy[@name='{b.name}']"
        how = {"exact": "by name", "abbreviation": "by abbreviation", "fuzzy": "by partial name"}
        report.entries.append(Entry("matched", loc, f"EXTRA {e.name!r} matched {how[kind]}"))
        if kind == "fuzzy":
            detail = f"EXTRA strategy {e.name!r} matched only by partial name; confirm"
            review.append(ReviewItem(None, loc, "merge_fuzzy", detail, _quotes(e.citations)))
        touched = False
        for attr in ("wire_value", "label", "description"):
            bv, ev = getattr(b, attr), getattr(e, attr)
            if ev is None or ev == bv:
                continue
            if bv is None:
                setattr(b, attr, ev)
                filled(loc, attr, ev)
                touched = True
            elif attr == "wire_value":
                disagree(loc, attr, bv, ev, b.citations, e.citations)
        if touched:
            b.citations = _add(b.citations, e.citations)
        _merge_parameters(b, e, loc, review, report, disagree, filled, leftovers, rules)
    for e in unmatched:
        loc = f"Strategy[@name='{e.name}']"
        detail = "EXTRA strategy has no match in BASE; not added"
        review.append(ReviewItem(None, loc, "merge_unmatched", detail, _quotes(e.citations)))
        report.entries.append(Entry("unmatched", loc, detail))
    return MergeResult(merged, review, report, leftovers)


def _merge_parameters(b, e, sloc, review, report, disagree, filled, leftovers, rules=False) -> None:
    taken: set[str] = set()
    for ep in e.parameters:
        loc = f"{sloc}/Parameter[@name='{ep.name}']"
        bp = _match_parameter(b, ep)
        if bp is None and rules:
            found = match_by_rules(b, ep, taken)
            for fp, how in found:
                ploc = f"{sloc}/Parameter[@name='{fp.name}']"
                taken.add(fp.name)
                report.entries.append(Entry("matched", ploc, f"EXTRA {ep.name!r} matched by {how}"))
                fill_parameter(fp, ep, ploc, disagree, filled)
            if found:
                continue
        if bp is not None:
            taken.add(bp.name)
        if bp is None:
            detail = "EXTRA parameter has no match in the BASE strategy; not added"
            review.append(ReviewItem(None, loc, "merge_unmatched", detail, _quotes(ep.citations)))
            report.entries.append(Entry("unmatched", loc, detail))
            leftovers.setdefault(b.name, []).append(ep)
            continue
        ploc = f"{sloc}/Parameter[@name='{bp.name}']"
        report.entries.append(Entry("matched", ploc, f"EXTRA {ep.name!r} matched"))

        def unmatched_enum(eloc: str, enum: EnumValue) -> None:
            detail = "EXTRA enum value is not in the BASE parameter; not added"
            review.append(
                ReviewItem(None, eloc, "merge_unmatched", detail, _quotes(enum.citations))
            )
            report.entries.append(Entry("unmatched", eloc, detail))

        fill_parameter(bp, ep, ploc, disagree, filled, unmatched_enum)


def fill_parameter(bp, ep, ploc, disagree, filled, unmatched_enum=lambda loc, enum: None) -> None:
    """Fill what BASE parameter ``bp`` lacks from EXTRA's ``ep``; both citations are kept.

    Shared by the merge and by an accepted suggestion (D52). A value both sides state and that
    differs goes to ``disagree``; BASE is kept.
    """
    touched = False
    if ep.required and not bp.required:  # a guide's "mandatory" only raises, never lowers
        bp.required = True
        filled(ploc, "required", True)
        touched = True
    for attr in ("description", "min_value", "max_value", "fix_tag"):
        bv, ev = getattr(bp, attr), getattr(ep, attr)
        if ev is None or ev == bv:
            continue
        if bv is None:
            setattr(bp, attr, ev)
            filled(ploc, attr, ev)
            touched = True
        else:
            disagree(ploc, attr, bv, ev, bp.citations, ep.citations)
    for ev_enum in ep.enum_values:
        be = bp.enum_by_wire(ev_enum.wire_value)
        eloc = f"{ploc}/EnumValue[@wireValue='{ev_enum.wire_value}']"
        if be is None:
            unmatched_enum(eloc, ev_enum)
        elif ev_enum.label and be.label is None:
            be.label = ev_enum.label
            be.citations = _add(be.citations, ev_enum.citations)
            filled(eloc, "label", ev_enum.label)
        elif ev_enum.label and be.label != ev_enum.label:
            disagree(eloc, "label", be.label, ev_enum.label, be.citations, ev_enum.citations)
    for lab in ep.enum_labels or []:
        eloc = f"{ploc}/EnumValue[@label='{lab.label}']"
        hit = [
            e
            for e in bp.enum_values
            if _norm(lab.label) in (_norm(e.wire_value), _norm(e.label or ""))
        ]
        if len(hit) != 1:
            unmatched_enum(
                eloc, EnumValue(wire_value=lab.label, label=lab.label, citations=lab.citations)
            )
            continue
        be = hit[0]
        if be.label is None or _norm(be.label) == _norm(be.wire_value):  # only the literal so far
            be.label = lab.label
            filled(eloc, "label", lab.label)
        if lab.description and be.description is None:
            be.description = lab.description
            filled(eloc, "description", lab.description)
        be.citations = _add(be.citations, lab.citations)
    if touched:
        bp.citations = _add(bp.citations, ep.citations)


_CSS = (
    "body{font:15px/1.5 system-ui,sans-serif;margin:0 auto;max-width:60rem;padding:0 16px;"
    "color:#1b1b1b;background:#fff}@media(prefers-color-scheme:dark){body{color:#e6e6e6;"
    "background:#161616}}td,th{padding:2px 8px;vertical-align:top;text-align:left}"
    "code{font-size:13px}"
)


def render_report(result: MergeResult) -> str:
    """A static HTML page: counts, then each kind of entry. No JavaScript."""
    r = result.report
    h = ["<h1>Merge report</h1>", f"<p>{html.escape(r.summary())}.</p>"]
    for kind, title in (
        ("suggested", "Suggested pairs (a person confirms each)"),
        ("dropped", "Suggestions dropped by the guards"),
        ("disagreement", "Disagreements (BASE kept)"),
        ("unmatched", "Unmatched EXTRA items (not added)"),
        ("filled", "Filled from EXTRA"),
        ("matched", "Matched"),
    ):
        rows = [e for e in r.entries if e.kind == kind]
        h.append(f"<h2>{title} ({len(rows)})</h2>")
        if rows:
            h.append("<table>")
            h += [
                f"<tr><td><code>{html.escape(e.location)}</code></td>"
                f"<td>{html.escape(e.message)}</td></tr>"
                for e in rows
            ]
            h.append("</table>")
    body = "\n".join(h)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Merge report</title><style>{_CSS}</style></head><body>{body}</body></html>\n"
    )
