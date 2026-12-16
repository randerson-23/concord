"""Model-suggested label-to-tag pairs for a merge, always confirmed by a person (item 39, D52).

A guide names parameters by screen label ("Duration", "Limit Price"); a tag table names them by
FIX field. After a merge (D50) those EXTRA parameters are unmatched. ``suggest_pairs`` asks a
model, once per matched strategy, which unmatched EXTRA parameter is which BASE parameter. Nothing
is applied: every surviving suggestion becomes a ``merge_suggested`` review card that carries
EXTRA's parameter, and *Accept* fills BASE through the same rule as a merge (D31 decisions,
``--apply-decisions``).
Deterministic guards drop a suggestion naming a tag not in BASE's strategy, an EXTRA row that was
not offered, two EXTRA rows for one tag, or incompatible types; each drop is reported.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError

from concord.extract import Backend, ReviewItem, Usage, estimate_tokens
from concord.ir import Parameter, ParamType
from concord.merge import Entry, MergeResult, _quotes

SYSTEM_PROMPT = """\
You pair parameters from two documents about one algorithmic trading strategy. BASE parameters
are FIX fields (tag, name, description). EXTRA parameters are what a trader sees on screen
(label, description, quote). For each EXTRA parameter decide whether it is the same setting as
exactly one BASE parameter. Rules:
- Pair only when the descriptions clearly describe the same setting. If unsure, leave it out.
- Use the BASE tag number exactly as given, and the EXTRA label exactly as given.
- Give a one-line reason and a confidence: high, medium or low.
- Never invent a parameter. An empty list is a good answer.
"""


class Pair(BaseModel):
    extra: str
    tag: int
    reason: str = ""
    confidence: str = "low"


class Answer(BaseModel):
    pairs: list[Pair] = Field(default_factory=list)


@dataclass
class SuggestStats:
    calls: int = 0
    usage: Usage = field(default_factory=Usage)
    stopped: str | None = None
    kept: int = 0
    dropped: int = 0


_INT = {
    ParamType.INT,
    ParamType.LENGTH,
    ParamType.NUM_IN_GROUP,
    ParamType.SEQ_NUM,
    ParamType.TAG_NUM,
}
_DEC = {
    ParamType.FLOAT,
    ParamType.QTY,
    ParamType.PRICE,
    ParamType.PRICE_OFFSET,
    ParamType.AMT,
    ParamType.PERCENTAGE,
}


def _kind(t: ParamType) -> str | None:
    if t in _INT:
        return "int"
    if t in _DEC:
        return "decimal"
    if t.is_temporal:
        return "time"
    if t is ParamType.BOOLEAN:
        return "boolean"
    return None  # String and the rest: no claim


def compatible(extra: ParamType, base: ParamType) -> bool:
    """False when both types make a claim and the claims differ (a Price label on an Int field).

    EXTRA's type is often a default String, which claims nothing and so never blocks a pair.
    """
    a, b = _kind(extra), _kind(base)
    return a is None or b is None or a == b


_SCHEMA = Answer.model_json_schema()


def _prompt(n: int, strategy: str, extras: list[Parameter], bases: list[Parameter]) -> str:
    def quote(p: Parameter) -> str:
        return next((c.quote for c in p.citations if c.quote), "")

    lines = [f"PAGE {n}", f"Strategy: {strategy}", "", "BASE parameters:"]
    lines += [
        f"- tag {b.fix_tag}, name {b.name}, description: {b.description or quote(b)}" for b in bases
    ]
    lines += ["", "EXTRA parameters:"]
    lines += [
        f"- label {e.name}, description: {e.description or ''}; quote: {quote(e)}" for e in extras
    ]
    return "\n".join(lines) + "\n"


def suggest_pairs(
    result: MergeResult,
    backend: Backend,
    *,
    max_input_tokens: int | None = None,
) -> SuggestStats:
    """Ask for pairs and update ``result``: a surviving suggestion replaces its ``merge_unmatched``
    item with a ``merge_suggested`` card; a dropped one is reported in the merge report."""
    stats = SuggestStats()
    used = 0
    base_strategies = {s.name: s.parameters for s in result.spec.strategies}
    for n, (sname, extras) in enumerate(result.leftovers.items(), start=1):
        bases = [p for p in base_strategies.get(sname, []) if p.fix_tag is not None]
        if not extras or not bases:
            continue
        prompt = _prompt(n, sname, extras, bases)
        estimate = estimate_tokens(SYSTEM_PROMPT + prompt)
        if max_input_tokens is not None and used + estimate > max_input_tokens:
            stats.stopped = f"stopped before strategy {sname!r}: input-token cap {max_input_tokens}"
            break
        raw = backend.complete(SYSTEM_PROMPT, prompt, _SCHEMA)
        stats.calls += 1
        reported = getattr(backend, "last_usage", None)
        used += reported.total_input if reported else estimate
        if reported:
            stats.usage = stats.usage + reported
        try:
            answer = Answer.model_validate_json(raw)
        except ValidationError as exc:
            _drop(
                result, stats, sname, "response", f"unreadable response: {exc.errors()[0]['msg']}"
            )
            continue
        _judge(result, stats, sname, answer.pairs, extras, bases)
    return stats


def _drop(result: MergeResult, stats: SuggestStats, sname: str, what: str, why: str) -> None:
    stats.dropped += 1
    loc = f"Strategy[@name='{sname}']/{what}"
    result.report.entries.append(Entry("dropped", loc, f"suggestion dropped: {why}"))


def _judge(
    result: MergeResult,
    stats: SuggestStats,
    sname: str,
    pairs: list[Pair],
    extras: list[Parameter],
    bases: list[Parameter],
) -> None:
    by_extra = {e.name: e for e in extras}
    by_tag = {b.fix_tag: b for b in bases}
    claims: dict[int, list[Pair]] = {}
    for p in pairs:
        claims.setdefault(p.tag, []).append(p)
    for p in pairs:
        what = f"Parameter[@name='{p.extra}']"
        if p.extra not in by_extra:
            _drop(result, stats, sname, what, f"{p.extra!r} is not an unmatched EXTRA parameter")
        elif p.tag not in by_tag:
            _drop(result, stats, sname, what, f"tag {p.tag} is not in BASE's {sname!r}")
        elif len(claims[p.tag]) > 1:
            _drop(result, stats, sname, what, f"several EXTRA rows were paired to tag {p.tag}")
        elif not compatible(by_extra[p.extra].type, by_tag[p.tag].type):
            e, b = by_extra[p.extra], by_tag[p.tag]
            _drop(result, stats, sname, what, f"type {e.type.value} does not fit {b.type.value}")
        else:
            _accept(result, stats, sname, by_extra[p.extra], by_tag[p.tag], p)


def _accept(
    result: MergeResult,
    stats: SuggestStats,
    sname: str,
    extra: Parameter,
    base: Parameter,
    pair: Pair,
) -> None:
    sloc = f"Strategy[@name='{sname}']"
    old = f"{sloc}/Parameter[@name='{extra.name}']"
    result.review[:] = [
        r for r in result.review if not (r.location == old and r.reason == "merge_unmatched")
    ]
    result.report.entries[:] = [
        e for e in result.report.entries if not (e.location == old and e.kind == "unmatched")
    ]
    loc = f"{sloc}/Parameter[@name='{base.name}']"
    detail = (
        f"EXTRA {extra.name!r} may be BASE {base.name!r} (tag {base.fix_tag}), "
        f"confidence {pair.confidence}: {pair.reason}"
    )
    fact = json.loads(extra.model_dump_json(exclude_none=True))
    result.review.append(
        ReviewItem(
            None, loc, "merge_suggested", detail, _quotes(base.citations, extra.citations), fact
        )
    )
    result.report.entries.append(Entry("suggested", loc, detail))
    stats.kept += 1
