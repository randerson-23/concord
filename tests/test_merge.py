"""Merge a prose guide into a table spec (item 26d, D50): synthetic specs only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from concord.cli import main
from concord.ir import AlgoSpec, Citation, EnumValue, Parameter, ParamType, SourceDocument, Strategy
from concord.merge import MergeError, merge_specs, render_report


def cite(src: str, quote: str, page: int = 1) -> list[Citation]:
    return [Citation(source_id=src, page=page, quote=quote)]


def param(name: str, src: str, **kw) -> Parameter:
    return Parameter(name=name, type=ParamType.STRING, citations=cite(src, name), **kw)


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
    (tmp_path / "b.json").write_text(base_spec().model_dump_json(exclude_none=True))
    (tmp_path / "e.json").write_text(extra.model_dump_json(exclude_none=True))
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
