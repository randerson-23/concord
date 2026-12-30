"""Offline prose outlines (item 53, D66): a guide of one page per strategy, read without a model."""

from __future__ import annotations

import json
from pathlib import Path

from test_pdf import _make_pdf

from concord.cli import main
from concord.diagnose import message
from concord.ir import AlgoSpec, Parameter, ParamType, SourceDocument, Strategy
from concord.merge import merge_specs
from concord.outline import read_outline
from concord.pdf import read_pdf
from concord.spec_folder import spec_from_document

HEADER = "Acme Algo Guide"
FILLER = "The strategy slices the order over the trading day and adapts to the volume curve."


def strategy_page(name: str, lines: list[str]) -> list[tuple[int, int, str]]:
    body = [HEADER, name, *(f"{FILLER} Note {n}." for n in range(18)), "Parameters:", *lines]
    return [(72, 770 - 14 * i, text) for i, text in enumerate(body)]


def guide(tmp_path: Path, pages: int = 3) -> Path:
    specs = [
        (
            "Dark",
            [
                "- Limit Price (mandatory)",
                "- Duration (DO, GTD or GTC)",
                "- Display Size (optional)",
            ],
        ),
        (
            "Liquidity Seeking",
            [
                "- Urgency (mandatory)",
                "Low:",
                "Passive and patient.",
                "o High:",
                "Crosses the spread often.",
                "- Max Rate (recommended)",
            ],
        ),
        ("TWAP (time weighted average price)", ["- Limit Price (optional)"]),
    ][:pages]
    cover = [(72, 770, HEADER), (72, 756, "Supported markets"), (72, 742, "- Australia")]
    out = tmp_path / "guide.pdf"
    out.write_bytes(_make_pdf([cover, *(strategy_page(n, ls) for n, ls in specs)]))
    return out


def outline(tmp_path: Path, pages: int = 3):
    return read_outline(read_pdf(guide(tmp_path, pages)), "acme-guide")


def test_strategies_parameters_and_flags_with_citations(tmp_path: Path) -> None:
    spec, _ = outline(tmp_path)
    assert [s.name for s in spec.strategies] == [
        "Dark",
        "Liquidity Seeking",
        "TWAP (time weighted average price)",
    ]
    dark = spec.strategy("Dark")
    assert [(p.name, p.required) for p in dark.parameters] == [
        ("Limit Price", True),
        ("Duration", False),
        ("Display Size", False),
    ]
    assert dark.citations[0].page == 2 and dark.citations[0].quote == "Dark"
    assert dark.parameter("Limit Price").citations[0].quote == "- Limit Price (mandatory)"
    assert dark.parameter("Duration").description == "(DO, GTD or GTC)"
    urgency = spec.strategy("Liquidity Seeking").parameter("Urgency")
    assert urgency.citations[0].page == 3 and urgency.required
    assert urgency.description == "Low: Passive and patient. High: Crosses the spread often."
    assert spec.strategy("Liquidity Seeking").parameter("Max Rate").required is False  # recommended
    # nothing the guide does not state: no wire values, no tags, no enum values
    assert all(s.wire_value is None for s in spec.strategies)
    assert all(
        p.fix_tag is None and not p.enum_values for s in spec.strategies for p in s.parameters
    )
    assert {c.source_id for c in spec.iter_citations()} == {"acme-guide"}


def test_review_items_name_the_gaps(tmp_path: Path) -> None:
    _, review = outline(tmp_path)
    no_marker = [r.location for r in review if r.reason == "outline_no_marker"]
    assert no_marker == ["Strategy[@name='Dark']/Parameter[@name='Duration']"]
    needs = [r for r in review if r.reason == "outline_needs_table"]
    assert len(needs) == 6  # one per parameter: 3 + 2 + 1
    assert all("tag and type come from a table spec" in r.detail for r in needs)


def test_a_cover_page_and_a_page_without_parameters_are_not_strategies(tmp_path: Path) -> None:
    spec, _ = outline(tmp_path)
    assert "Supported markets" not in [s.name for s in spec.strategies]


def test_the_diagnosis_says_outline_with_two_or_more_strategies(tmp_path: Path) -> None:
    doc = spec_from_document(guide(tmp_path), "acme-guide")
    d = doc.diagnosis
    assert d.verdict == "outline" and (d.strategies, d.parameters, d.outline) == (3, 6, 3)
    assert "Found 3 strategies and their parameters in prose" in message(d)
    assert "concord merge" in message(d)
    one = spec_from_document(guide(tmp_path, 1), "g1")
    assert one.diagnosis.verdict != "outline"  # one outline page is not a guide


def test_the_cli_writes_the_outline_without_fixatdl(tmp_path: Path) -> None:
    out = tmp_path / "o"
    assert main(["tables", str(guide(tmp_path)), "--source-id", "acme-guide", "--to", "spec",
                 "--out", str(out)]) == 2  # fmt: skip
    assert (out / "spec.json").is_file() and (out / "site" / "index.html").is_file()
    assert not (out / "strategies.xml").exists()
    assert json.loads((out / "diagnosis.json").read_text(encoding="utf-8"))["verdict"] == "outline"


def table_spec() -> AlgoSpec:
    def p(name: str, tag: int, ptype: ParamType) -> Parameter:
        return Parameter(name=name, type=ptype, fix_tag=tag)

    return AlgoSpec(
        strategies=[
            Strategy(
                name="Dark",
                wire_value="D1",
                parameters=[
                    p("Limit Price", 44, ParamType.PRICE),
                    p("Duration", 59, ParamType.CHAR),
                ],
            ),
            Strategy(
                name="TWAP", wire_value="T1", parameters=[p("LimitPrice", 44, ParamType.PRICE)]
            ),
        ],
        sources=[SourceDocument(id="acme-tags", title="tags", kind="html")],
    )


def test_merged_onto_a_table_spec_required_lands_and_the_table_keeps_tags(tmp_path: Path) -> None:
    extra, _ = outline(tmp_path)
    result = merge_specs(table_spec(), extra)
    dark = result.spec.strategy("Dark")
    assert dark.parameter("Limit Price").required is True  # from "(mandatory)"
    assert dark.parameter("Limit Price").fix_tag == 44  # tags and types stay the table's
    assert dark.parameter("Limit Price").type is ParamType.PRICE
    assert dark.parameter("Duration").required is False
    assert result.spec.strategy("TWAP").parameters[0].required is False
    assert {s.name for s in result.spec.strategies} == {"Dark", "TWAP"}  # EXTRA adds none
    unmatched = {r.location for r in result.review if r.reason == "merge_unmatched"}
    assert "Strategy[@name='Liquidity Seeking']" in unmatched
    assert "Strategy[@name='Dark']/Parameter[@name='Display Size']" in unmatched
    assert any("required" in e.message for e in result.report.entries if e.kind == "filled")
