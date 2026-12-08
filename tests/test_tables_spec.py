"""Tables to an algo spec (item 32, D44): a synthetic page shaped like a tabular algo menu."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from concord.cli import main
from concord.fixatdl import read_fixatdl_file
from concord.html import read_html
from concord.tables import extract_fields
from concord.tables_spec import build_algo_spec
from concord.verify import verify_spec

ID = "venue"
PAGE = """<html><body>
<h1>Algo order FIX tags</h1>
<h2>General</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>847</td><td>TargetStrategy</td>
<td>'1' = VWAP '1001' = TWAP '1002' = Market On Close '1004' = Orphan Code</td></tr>
<tr><td>848</td><td>MinQty</td><td>Integer</td></tr>
<tr><td>111</td><td>MaxFloor</td><td>(Decimal)</td></tr>
</table>
<h2>VWAP</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>5001</td><td>StartTime</td><td>Format 09:25:00 or 16:00:00</td></tr>
<tr><td>5002</td><td>Style</td><td>'Y'= Participation "N" = Passive</td></tr>
</table>
<h2>TWAP (Time Weighted Average Price)</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>5003</td><td>Slices</td><td>Integer</td></tr>
</table>
<h2>Market On Close (MOC)</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>5004</td><td>CutOff</td><td>Time</td></tr>
</table>
<h2>Dark Pool</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>5005</td><td>MinFill</td><td>Integer</td></tr>
</table>
</body></html>"""


@pytest.fixture
def page(tmp_path: Path) -> Path:
    p = tmp_path / "venue.html"
    p.write_text(PAGE)
    return p


def test_the_header_name_column_and_section_are_found(page: Path) -> None:
    facts = extract_fields(read_html(page), ID).facts
    by_tag = {f.tag: f for f in facts}
    assert by_tag[847].name == "TargetStrategy" and by_tag[5002].name == "Style"
    assert by_tag[5001].section == "VWAP" and by_tag[847].section == "General"
    assert {e.value: e.meaning for e in by_tag[5002].values} == {
        "Y": "Participation",
        "N": "Passive",
    }
    assert by_tag[5001].values == []  # 09:25:00 is a time, not codes 25 and 00
    assert {e.value for e in by_tag[847].values} == {"1", "1001", "1002", "1004"}


def test_matched_strategies_parameters_and_review_items(page: Path) -> None:
    spec, review = build_algo_spec(extract_fields(read_html(page), ID).facts, ID, kind="html")
    assert spec.strategy_identifier_tag == 847
    wires = {s.name: s.wire_value for s in spec.strategies}
    assert wires == {"VWAP": "1", "TWAP": "1001", "Market_On_Close": "1002", "Orphan_Code": "1004"}
    shared = ["MinQty", "MaxFloor"]
    assert [p.name for p in spec.strategy("VWAP").parameters] == [*shared, "StartTime", "Style"]
    assert [p.name for p in spec.strategy("TWAP").parameters] == [*shared, "Slices"]
    assert [p.name for p in spec.strategy("Market_On_Close").parameters] == [*shared, "CutOff"]
    assert [
        p.name for p in spec.strategy("Orphan_Code").parameters
    ] == shared  # no section of its own
    kinds = {(r.reason, r.location) for r in review}
    assert kinds == {
        ("code_without_section", "Strategy[@name='Orphan_Code']"),
        ("section_without_code", "Section[@heading='Dark Pool']"),
    }
    assert "Dark_Pool" not in wires  # an orphan section never becomes a strategy
    types = {p.name: p.type.value for p in spec.strategy("VWAP").parameters}
    assert types["MinQty"] == "Int" and types["MaxFloor"] == "Float" and types["Style"] == "String"
    style = spec.strategy("VWAP").parameter("Style")
    assert [(e.wire_value, e.label) for e in style.enum_values] == [("Y", "Participation"),
                                                                   ("N", "Passive")]  # fmt: skip


def test_every_fact_is_cited_and_verifies(page: Path) -> None:
    pages = read_html(page)
    spec, _ = build_algo_spec(extract_fields(pages, ID).facts, ID, kind="html")
    for s in spec.strategies:
        assert s.citations
        assert all(p.citations for p in s.parameters)
    report = verify_spec(spec, {ID: pages})
    assert report.ok, report.to_text()
    assert len(report.results) > 10


def test_no_identifier_gives_a_review_item_and_no_strategies() -> None:
    spec, review = build_algo_spec([], ID)
    assert spec.strategies == [] and [r.reason for r in review] == ["no_identifier"]


def test_cli_writes_the_pipeline_outputs_and_is_byte_identical(
    page: Path, tmp_path: Path, capsys
) -> None:
    out = tmp_path / "out"
    args = ["tables", str(page), "--source-id", ID, "--to", "spec", "--out", str(out)]
    assert main(args) == 2  # review items remain
    text = capsys.readouterr().out
    assert "4 strategies" in text and "2 review items" in text
    names = {p.name for p in out.iterdir()}
    assert {
        "spec.json",
        "strategies.xml",
        "orchestra.xml",
        "site",
        "review.json",
        "source.json",
    } <= names
    assert read_fixatdl_file(out / "strategies.xml").spec.strategies  # valid FIXatdl
    snap = {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}
    main(args)
    assert snap == {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}
    assert len(json.loads((out / "review.json").read_text())) == 2
    # the review screen works on it
    assert main(["review", str(out)]) == 0
    assert (out / "review" / "index.html").is_file()
    assert main(["tables", str(page), "--source-id", ID, "--to", "spec"]) == 1
    assert "--to spec needs --out" in capsys.readouterr().err


def test_a_trailing_message_type_in_a_heading_is_read() -> None:
    from concord.tables import _heading_msg_type

    assert _heading_msg_type("New Order Single (D)") == "D"
    assert _heading_msg_type("Execution Report (8)") == "8"
    assert _heading_msg_type("7.1 New Order [35=D]") == "D"
    assert _heading_msg_type("Market On Close (MOC)") is None and _heading_msg_type("RFQ") is None
