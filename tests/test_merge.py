"""Merge a prose guide into a table spec (item 26d, D50): synthetic specs only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from concord.cli import main
from concord.ir import AlgoSpec, Citation, EnumValue, Parameter, ParamType, SourceDocument, Strategy
from concord.merge import MergeError, merge_specs, render_report

T = ParamType


def cite(src: str, quote: str, page: int = 1) -> list[Citation]:
    return [Citation(source_id=src, page=page, quote=quote)]


def param(name: str, src: str, **kw) -> Parameter:
    return Parameter(name=name, type=T.STRING, citations=cite(src, name), **kw)


def base_spec() -> AlgoSpec:
    return AlgoSpec(
        provider="Acme",
        strategy_identifier_tag=847,
        sources=[SourceDocument(id="tags", title="Tag page", kind="html")],
        strategies=[
            Strategy(
                name="VWAP", wire_value="1", citations=cite("tags", "'1' = VWAP"),
                parameters=[
                    param("MaxPct", "tags", fix_tag=9001, min_value="1", max_value="100"),
                    param("Style", "tags", fix_tag=9002, enum_values=[
                        EnumValue(wire_value="P", citations=cite("tags", "P")),
                    ]),
                ],
            ),
            Strategy(
                name="Market_on_Close_MOC", wire_value="1002", label="Market on Close (MOC)",
                citations=cite("tags", "'1002' = MOC"),
            ),
            Strategy(name="Peg", wire_value="1003", citations=cite("tags", "'1003' = Peg")),
            Strategy(name="Peg_Fut", wire_value="1004", citations=cite("tags", "'1004' = Peg")),
        ],
    )  # fmt: skip


def extra_spec() -> AlgoSpec:
    return AlgoSpec(
        provider="Acme",
        sources=[SourceDocument(id="guide", title="User guide", kind="pdf")],
        strategies=[
            Strategy(
                name="VWAP", wire_value="VWAP", label="Volume Weighted", description="Tracks VWAP.",
                citations=cite("guide", "Tracks VWAP."),
                parameters=[
                    param("MaxPct", "guide", description="Max share of volume.",
                          min_value="1", max_value="50"),
                    param("Style", "guide", enum_values=[
                        EnumValue(wire_value="P", label="Passive", citations=cite("guide", "Pa")),
                        EnumValue(wire_value="A", label="Active", citations=cite("guide", "Ac")),
                    ]),
                    param("Colour", "guide"),
                ],
            ),
            Strategy(name="MOC", description="Trades the close.", citations=cite("guide", "c")),
            Strategy(name="Price Peg", description="Follows quote.", citations=cite("guide", "q")),
            Strategy(name="Mystery", citations=cite("guide", "Mystery algo")),
        ],
    )  # fmt: skip


def test_merge_matches_fills_and_flags() -> None:
    res = merge_specs(base_spec(), extra_spec())
    spec = res.spec
    assert [s.name for s in spec.strategies] == ["VWAP", "Market_on_Close_MOC", "Peg", "Peg_Fut"]
    vwap = spec.strategy("VWAP")
    assert vwap.wire_value == "1"  # BASE wins
    assert vwap.label == "Volume Weighted" and vwap.description == "Tracks VWAP."  # filled
    assert {c.source_id for c in vwap.citations} == {"tags", "guide"}  # both sources cited
    max_pct = vwap.parameter("MaxPct")
    assert max_pct.description == "Max share of volume."
    assert {c.source_id for c in max_pct.citations} == {"tags", "guide"}
    assert max_pct.max_value == "100"  # BASE kept on disagreement
    style = vwap.parameter("Style")
    assert [(e.wire_value, e.label) for e in style.enum_values] == [("P", "Passive")]
    assert spec.strategy("Market_on_Close_MOC").description == "Trades the close."  # abbreviation
    assert spec.strategy("Peg").description == "Follows quote."  # fuzzy
    assert spec.strategy("Peg_Fut").description is None
    assert [s.id for s in spec.sources] == ["tags", "guide"]
    by_reason: dict[str, list[str]] = {}
    for r in res.review:
        by_reason.setdefault(r.reason, []).append(r.location)
    assert by_reason["merge_fuzzy"] == ["Strategy[@name='Peg']"]
    assert by_reason["merge_unmatched"] == [
        "Strategy[@name='VWAP']/Parameter[@name='Style']/EnumValue[@wireValue='A']",
        "Strategy[@name='VWAP']/Parameter[@name='Colour']",
        "Strategy[@name='Mystery']",
    ]
    dis = sorted(r.location for r in res.review if r.reason == "merge_disagreement")
    assert dis == [
        "Strategy[@name='VWAP']",  # wire value '1' against 'VWAP'
        "Strategy[@name='VWAP']/Parameter[@name='MaxPct']",
    ]
    bounds = next(r for r in res.review if r.location.endswith("Parameter[@name='MaxPct']"))
    assert "BASE says '100', EXTRA says '50'" in bounds.detail
    assert {q for _, q in bounds.quotes} == {"MaxPct"}  # both citations travel with the item
    assert res.report.count("disagreement") == 2 and res.report.count("unmatched") == 3


def test_inputs_are_not_changed_and_a_source_clash_is_refused() -> None:
    base, extra = base_spec(), extra_spec()
    before = base.model_dump_json()
    merge_specs(base, extra)
    assert base.model_dump_json() == before
    clash = extra.model_copy(update={"sources": [SourceDocument(id="tags", title="x", kind="pdf")]})
    with pytest.raises(MergeError, match="tags"):
        merge_specs(base, clash)


def test_report_escapes_and_cli_is_byte_identical(tmp_path: Path) -> None:
    extra = extra_spec()
    extra.strategies[3].name = "<script>x</script>"
    (tmp_path / "b.json").write_text(
        base_spec().model_dump_json(exclude_none=True), encoding="utf-8"
    )
    (tmp_path / "e.json").write_text(extra.model_dump_json(exclude_none=True), encoding="utf-8")
    outs = []
    for n in (1, 2):
        out = tmp_path / f"out{n}"
        rc = main(["merge", str(tmp_path / "b.json"), str(tmp_path / "e.json"), "--out", str(out)])
        assert rc == 2  # review items exist
        outs.append({p.name: p.read_bytes() for p in out.iterdir()})
    assert outs[0] == outs[1]
    assert set(outs[0]) == {"spec.json", "review.json", "merge-report.html"}
    page = outs[0]["merge-report.html"].decode()
    assert "<script>x" not in page and "&lt;script&gt;" in page
    assert AlgoSpec.model_validate_json(outs[0]["spec.json"]).strategy("VWAP").label
    assert json.loads(outs[0]["review.json"])[0]["reason"].startswith("merge_")
    assert render_report(merge_specs(base_spec(), extra_spec())).startswith("<!doctype html>")


# --------------------------------------------------------------------------- suggestions (D52)


def _screens() -> tuple[AlgoSpec, AlgoSpec]:
    """BASE with FIX fields, EXTRA with screen labels; none match by name."""
    base = AlgoSpec(
        provider="Acme",
        strategy_identifier_tag=847,
        sources=[SourceDocument(id="tags", title="Tags", kind="html")],
        strategies=[
            Strategy(
                name="VWAP", wire_value="1", citations=cite("tags", "'1' = VWAP"),
                parameters=[
                    Parameter(name="AlgoStartTime", type=T.UTC_TIMESTAMP, fix_tag=12103,
                              citations=cite("tags", "12103 AlgoStartTime")),
                    Parameter(name="IWouldPrice", type=T.PRICE, fix_tag=12100,
                              citations=cite("tags", "12100 IWouldPrice")),
                    Parameter(name="MaxLevel", type=T.INT, fix_tag=12105,
                              citations=cite("tags", "12105 MaxLevel")),
                    Parameter(name="Spare", type=T.INT, fix_tag=12106,
                              citations=cite("tags", "12106 Spare")),
                ],
            )
        ],
    )  # fmt: skip
    extra = AlgoSpec(
        provider="Acme",
        sources=[SourceDocument(id="guide", title="Guide", kind="pdf")],
        strategies=[
            Strategy(
                name="VWAP", citations=cite("guide", "VWAP trades"),
                parameters=[
                    Parameter(name="Start Time", type=T.STRING, description="When to start.",
                              citations=cite("guide", "Start Time: when to start")),
                    Parameter(name="Would Price", type=T.PRICE, description="Complete price.",
                              citations=cite("guide", "Would Price: complete")),
                    Parameter(name="Depth", type=T.PRICE, description="Book depth.",
                              citations=cite("guide", "Depth: book")),
                    Parameter(name="Ghost", type=T.STRING, citations=cite("guide", "Ghost")),
                    Parameter(name="Twin A", type=T.STRING, citations=cite("guide", "Twin A")),
                    Parameter(name="Twin B", type=T.STRING, citations=cite("guide", "Twin B")),
                ],
            )
        ],
    )  # fmt: skip
    return base, extra


def _answers(tmp: Path) -> Path:
    rec = tmp / "rec"
    rec.mkdir()
    pairs = [
        {"extra": "Start Time", "tag": 12103, "reason": "both are the start", "confidence": "high"},
        {"extra": "Would Price", "tag": 12100, "reason": "same price", "confidence": "medium"},
        {"extra": "Depth", "tag": 12105, "reason": "a depth", "confidence": "low"},  # Price on Int
        {"extra": "Ghost", "tag": 99999, "reason": "no such tag"},  # tag not in BASE
        {"extra": "Nothing", "tag": 12106, "reason": "not offered"},  # EXTRA row not offered
        {"extra": "Twin A", "tag": 12106, "reason": "x"},  # two EXTRA rows for one tag
        {"extra": "Twin B", "tag": 12106, "reason": "y"},
    ]
    (rec / "page-1.json").write_text(json.dumps({"pairs": pairs}), encoding="utf-8")
    (rec / "page-1.usage.json").write_text(
        json.dumps({"input_tokens": 300, "output_tokens": 80}), encoding="utf-8"
    )
    return rec


def test_suggestions_become_cards_and_the_guards_drop_the_rest(tmp_path: Path) -> None:
    from concord.extract import ReplayBackend
    from concord.merge_suggest import suggest_pairs

    base, extra = _screens()
    res = merge_specs(base, extra)
    stats = suggest_pairs(res, ReplayBackend(_answers(tmp_path)))
    assert (stats.calls, stats.kept, stats.dropped) == (1, 2, 5)
    assert stats.usage.input_tokens == 300
    cards = [r for r in res.review if r.reason == "merge_suggested"]
    assert [r.location for r in cards] == [
        "Strategy[@name='VWAP']/Parameter[@name='AlgoStartTime']",
        "Strategy[@name='VWAP']/Parameter[@name='IWouldPrice']",
    ]
    assert "confidence high" in cards[0].detail and cards[0].fact["name"] == "Start Time"
    assert {q for _, q in cards[0].quotes} == {"12103 AlgoStartTime", "Start Time: when to start"}
    # a suggested row no longer also shows as unmatched; the others still do
    left = sorted(r.location for r in res.review if r.reason == "merge_unmatched")
    assert "Strategy[@name='VWAP']/Parameter[@name='Start Time']" not in left
    assert "Strategy[@name='VWAP']/Parameter[@name='Ghost']" in left
    why = sorted(e.message for e in res.report.entries if e.kind == "dropped")
    assert any("does not fit" in m for m in why) and any("not in BASE" in m for m in why)
    assert any("not an unmatched" in m for m in why)
    assert sum("several EXTRA rows" in m for m in why) == 2
    page = render_report(res)
    assert "Suggestions dropped" in page and "Suggested pairs" in page


def test_accepting_fills_with_both_citations_and_rejecting_changes_nothing(tmp_path: Path) -> None:
    import datetime

    from concord.decisions import apply_decisions
    from concord.extract import ReplayBackend
    from concord.merge_suggest import suggest_pairs
    from concord.review import card_ids

    base, extra = _screens()
    res = merge_specs(base, extra)
    suggest_pairs(res, ReplayBackend(_answers(tmp_path)))
    items = [r.to_dict() for r in res.review]
    ids = card_ids(items)
    by_loc = {
        i["location"]: cid
        for i, cid in zip(items, ids, strict=True)
        if i["reason"] == "merge_suggested"
    }
    start, price = (
        by_loc["Strategy[@name='VWAP']/Parameter[@name='AlgoStartTime']"],
        by_loc["Strategy[@name='VWAP']/Parameter[@name='IWouldPrice']"],
    )
    when = datetime.date(2026, 12, 16).isoformat()
    decisions = {
        start: {"decision": "accept", "reviewer": "ra", "at": when},
        price: {"decision": "reject", "reviewer": "ra", "at": when},
    }
    out = apply_decisions(res.spec, items, decisions)
    vwap = out.spec.strategy("VWAP")
    a = vwap.parameter("AlgoStartTime")
    assert a.description == "When to start." and a.review.decision == "accepted"
    assert {c.source_id for c in a.citations} == {"tags", "guide"}
    p = vwap.parameter("IWouldPrice")
    assert p.description is None and p.review is None and p.fix_tag == 12100  # rejected: unchanged
    assert [x["decision"] for x in out.applied] == ["accept", "reject"] or len(out.applied) == 2
    assert start not in out.open_cards and price not in out.open_cards
    # applying twice gives the same spec
    again = apply_decisions(res.spec, items, decisions)
    assert again.spec.model_dump_json() == out.spec.model_dump_json()
    corrected = apply_decisions(
        res.spec,
        items,
        {start: {**decisions[start], "decision": "correct", "corrections": {"a": 1}}},
    )
    assert "accepted or rejected" in corrected.unapplied[0]["reason"]


def test_suggest_cli_is_byte_identical_and_respects_the_cap(tmp_path: Path) -> None:
    base, extra = _screens()
    (tmp_path / "b.json").write_text(base.model_dump_json(exclude_none=True), encoding="utf-8")
    (tmp_path / "e.json").write_text(extra.model_dump_json(exclude_none=True), encoding="utf-8")
    rec = _answers(tmp_path)
    outs = []
    for n in (1, 2):
        out = tmp_path / f"o{n}"
        args = ["merge", str(tmp_path / "b.json"), str(tmp_path / "e.json"), "--out", str(out)]
        assert main([*args, "--suggest", "--replay", str(rec)]) == 2
        outs.append({p.name: p.read_bytes() for p in out.iterdir()})
    assert outs[0] == outs[1]
    assert b"merge_suggested" in outs[0]["review.json"]
    capped = tmp_path / "capped"
    args = ["merge", str(tmp_path / "b.json"), str(tmp_path / "e.json"), "--out", str(capped)]
    main([*args, "--suggest", "--replay", str(rec), "--max-input-tokens", "1"])
    assert b"merge_suggested" not in (capped / "review.json").read_bytes()  # nothing was asked
    plain = tmp_path / "plain"
    main(["merge", str(tmp_path / "b.json"), str(tmp_path / "e.json"), "--out", str(plain)])
    assert b"merge_suggested" not in (plain / "review.json").read_bytes()  # unchanged without it
