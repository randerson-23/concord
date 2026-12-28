"""Combine the specs of one broker's many documents into one spec (D64).

Many brokers publish one page or PDF per algo (item 50). The desk wants one spec, one FIXatdl,
for the broker. ``combine_specs`` is pure and deterministic: the same specs in any order give the
same bytes. Every fact keeps its own citations, so each still points at its own page. Where two
documents give one wire value, identical strategies are merged (both citations kept) and different
ones are never picked silently: the first by source id is kept and a review item names both.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from concord.extract import ReviewItem
from concord.ir import AlgoSpec, Citation, Parameter, SourceDocument, Strategy


class CombineError(ValueError):
    """The specs cannot be combined (mixed identifier tags, or one source id defined twice)."""


@dataclass
class CombineResult:
    spec: AlgoSpec
    review: list[ReviewItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # for stderr: what was skipped


def _label(spec: AlgoSpec, given: str | None) -> str:
    if given:
        return given
    return spec.sources[0].id if spec.sources else "(no source)"


def _bare(model: Any) -> Any:
    """A model as plain data without citations or review marks: what makes two facts 'the same'."""
    data = model.model_dump(mode="json", exclude_none=True)

    def strip(x: Any) -> Any:
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in ("citations", "review")}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x

    return strip(data)


def _cites(into: list[Citation], more: list[Citation]) -> list[Citation]:
    out = list(into)
    for c in more:
        if c not in out:
            out.append(c)
    return out


def _differences(a: Strategy, b: Strategy) -> list[str]:
    """Which fields differ between two strategies, by name, for the review item."""
    da, db = _bare(a), _bare(b)
    out: list[str] = []
    for key in sorted((da.keys() | db.keys()) - {"parameters"}):
        if da.get(key) != db.get(key):
            out.append(key)
    pa = {p["name"]: p for p in da.get("parameters", [])}
    pb = {p["name"]: p for p in db.get("parameters", [])}
    for name in sorted(pa.keys() | pb.keys()):
        if name not in pb:
            out.append(f"parameter {name} (only in the first)")
        elif name not in pa:
            out.append(f"parameter {name} (only in the second)")
        elif pa[name] != pb[name]:
            out.append(f"parameter {name}")
    return out


def _merge_identical(a: Strategy, b: Strategy) -> Strategy:
    """The same strategy read from two documents: one copy, both documents' citations."""
    params: list[Parameter] = []
    other = {p.name: p for p in b.parameters}
    for p in a.parameters:
        q = other[p.name]
        params.append(p.model_copy(update={"citations": _cites(p.citations, q.citations)}))
    return a.model_copy(
        update={"citations": _cites(a.citations, b.citations), "parameters": params}
    )


def _where(s: Strategy) -> str:
    return f"Strategy[@name='{s.name}']"


def _cited(s: Strategy) -> str:
    ids = sorted({c.source_id for c in s.citations})
    return ", ".join(ids) if ids else "no citation"


def combine_specs(
    specs: list[AlgoSpec], *, name: str, labels: list[str] | None = None
) -> CombineResult:
    """One spec from many; ``labels`` name each input in messages (default: its first source id)."""
    if labels is not None and len(labels) != len(specs):
        raise ValueError(f"labels: expected {len(specs)} names, got {len(labels)}")
    named = [(_label(s, labels[i] if labels else None), s) for i, s in enumerate(specs)]
    # Input order must not change the bytes: work in the order of (label, first source id).
    named.sort(key=lambda t: (t[0], t[1].sources[0].id if t[1].sources else ""))
    result = CombineResult(AlgoSpec(provider=name))
    notes = result.notes

    used: list[tuple[str, AlgoSpec]] = []
    for label, spec in named:
        if not spec.strategies:
            notes.append(f"note: {label}: no strategies, skipped")
        else:
            used.append((label, spec))
    tags = {spec.strategy_identifier_tag for _, spec in used}
    if len(tags) > 1:
        detail = "; ".join(f"{label}: tag {spec.strategy_identifier_tag}" for label, spec in used)
        raise CombineError(
            f"strategy identifier tags differ, so these are not one broker's suite: {detail}"
        )

    sources: dict[str, SourceDocument] = {}
    for label, spec in used:
        for src in spec.sources:
            if src.id in sources and sources[src.id] != src:
                raise CombineError(
                    f"{label}: source id {src.id!r} is defined differently in another input"
                )
            sources[src.id] = src

    kept: list[Strategy] = []
    by_wire: dict[str, int] = {}
    by_name: dict[str, int] = {}
    for label, spec in used:
        for s in spec.strategies:
            at = by_wire.get(s.wire_value) if s.wire_value is not None else None
            if at is None:
                at = by_name.get(s.name)
            if at is None:
                kept.append(s)
                if s.wire_value is not None:
                    by_wire[s.wire_value] = len(kept) - 1
                by_name[s.name] = len(kept) - 1
                continue
            first = kept[at]
            diff = _differences(first, s)
            if not diff:
                kept[at] = _merge_identical(first, s)
                continue
            result.review.append(
                ReviewItem(
                    None,
                    _where(first),
                    "conflict",
                    f"{label} gives {s.name!r} (wire value {s.wire_value!r}) differently from "
                    f"{_cited(first)}: differs in {', '.join(diff)}. Kept {_cited(first)}; "
                    f"nothing from {label} was used.",
                )
            )

    kept.sort(key=lambda s: (s.wire_value or "", s.name))
    # Sources stay listed even when their strategy lost a conflict: the review item names them.
    listed = sorted(sources.values(), key=lambda s: s.id)
    first = used[0][1] if used else None
    tag = next(iter(tags)) if tags else 847
    spec_out = AlgoSpec(
        provider=name,
        strategy_identifier_tag=tag,
        version_identifier_tag=first.version_identifier_tag if first else None,
        tag957_support=first.tag957_support if first else None,
        change_strategy_on_cxl_rpl=first.change_strategy_on_cxl_rpl if first else None,
        draft_flag_identifier_tag=first.draft_flag_identifier_tag if first else None,
        strategies=kept,
        sources=listed,
    )
    result.spec = spec_out
    result.review.sort(key=lambda r: (r.location, r.detail))
    return result
