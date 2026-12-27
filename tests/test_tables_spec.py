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
    p.write_text(PAGE, encoding="utf-8")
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
    shared = ["MinQty", "MaxFloor"]  # General tags: only a code with no section gets them (D46)
    assert [p.name for p in spec.strategy("VWAP").parameters] == ["StartTime", "Style"]
    assert [p.name for p in spec.strategy("TWAP").parameters] == ["Slices"]
    assert [p.name for p in spec.strategy("Market_On_Close").parameters] == ["CutOff"]
    assert [
        p.name for p in spec.strategy("Orphan_Code").parameters
    ] == shared  # no section of its own
    kinds = {(r.reason, r.location) for r in review}
    assert kinds == {
        ("code_without_section", "Strategy[@name='Orphan_Code']"),
        ("section_without_code", "Section[@heading='Dark Pool']"),
    }
    assert "Dark_Pool" not in wires  # an orphan section never becomes a strategy
    types = {p.name: p.type.value for p in spec.strategy("Orphan_Code").parameters}
    assert types == {"MinQty": "Int", "MaxFloor": "Float"}
    assert next(r for r in review if r.reason == "code_without_section").detail.endswith(
        "General parameters assumed; confirm against the source"
    )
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
    assert len(json.loads((out / "review.json").read_text(encoding="utf-8"))) == 2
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


PAGE2 = """<html><body>
<h1>Algo order FIX tags</h1>
<h2>General</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>847</td><td>TargetStrategy</td><td>'1' = VWAP '1001' = TWAP</td></tr>
<tr><td>59</td><td>TimeInForce</td><td>'0' for Day '1' for GTC '6' for GTD</td></tr>
<tr><td>5020</td><td>Urgency</td><td>'LOW', 'MEDIUM', 'HIGH'</td></tr>
</table>
<h2>VWAP</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Required</th><th>Description</th></tr>
<tr><td>40</td><td>OrdType</td><td>Y</td><td>'1' for Market '2' for Limit</td></tr>
<tr><td>5010</td><td>ParticipationRate</td><td>N</td>
<td>Maximum percentage. Valid values between 1 and 100. (Integer)</td></tr>
</table>
<h2>TWAP</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Required</th><th>Description</th></tr>
<tr><td>40</td><td>OrdType</td><td>Y</td><td>'2' for Limit</td></tr>
<tr><td>5010</td><td>ParticipationRate</td><td>N</td>
<td>Maximum percentage. Valid values between 2 and 70. (Integer)</td></tr>
<tr><td>5011</td><td>StartTime</td><td>N</td><td>Format 09:25:00 or 16:00:00</td></tr>
</table>
</body></html>"""


@pytest.fixture
def page2(tmp_path: Path) -> Path:
    p = tmp_path / "venue2.html"
    p.write_text(PAGE2, encoding="utf-8")
    return p


def test_for_lists_bare_quoted_lists_and_ranges_are_read_with_citations(page2: Path) -> None:
    pages = read_html(page2)
    spec, review = build_algo_spec(extract_fields(pages, ID).facts, ID, kind="html")
    assert review == []
    vwap, twap = spec.strategy("VWAP"), spec.strategy("TWAP")
    assert not any(p.name in ("TimeInForce", "Urgency") for p in vwap.parameters)  # D46
    assert [e.wire_value for e in vwap.parameter("OrdType").enum_values] == ["1", "2"]
    assert [e.wire_value for e in twap.parameter("OrdType").enum_values] == ["2"]
    rate = vwap.parameter("ParticipationRate")
    assert (rate.min_value, rate.max_value) == ("1", "100")
    rate = twap.parameter("ParticipationRate")
    assert (rate.min_value, rate.max_value) == ("2", "70")
    assert twap.parameter("StartTime").enum_values == []  # times are never codes
    assert all(e.citations for p in vwap.parameters for e in p.enum_values)
    assert any("Valid values between 1 and 100" in c.quote for c in rate_cites(vwap))
    report = verify_spec(spec, {ID: pages})
    assert report.ok, report.to_text()


PAGE3 = """<html><body>
<h2>General</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Type</th><th>Description</th></tr>
<tr><td>847</td><td>TargetStrategy</td><td>Int</td>
<td>'1' = VWAP '1001' = TWAP '1002' = Dark</td></tr>
<tr><td>848</td><td>MinQty</td><td>Integer</td><td>Smallest child order</td></tr>
<tr><td>111</td><td>MaxFloor</td><td>Decimal</td><td>Display size</td></tr>
</table>
<h2>VWAP</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Type</th></tr>
<tr><td>848</td><td>MinQty</td><td>Integer</td></tr>
<tr><td>5001</td><td>StartTime</td><td>String</td></tr>
</table>
<h2>TWAP</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Description</th></tr>
<tr><td>848</td><td>MinQty</td><td>Own words</td></tr>
<tr><td>5003</td><td>Slices</td><td>Number of slices</td></tr>
</table>
</body></html>"""


def test_a_strategy_gets_only_its_own_tags_and_general_fills_gaps(tmp_path: Path) -> None:
    p = tmp_path / "v3.html"
    p.write_text(PAGE3, encoding="utf-8")
    pages = read_html(p)
    spec, review = build_algo_spec(extract_fields(pages, ID).facts, ID, kind="html")
    vwap, twap, dark = spec.strategy("VWAP"), spec.strategy("TWAP"), spec.strategy("Dark")
    assert [x.name for x in vwap.parameters] == ["MinQty", "StartTime"]
    assert [x.name for x in twap.parameters] == ["MinQty", "Slices"]  # 111 is not in its section
    assert all(x.name != "MaxFloor" for x in vwap.parameters + twap.parameters)
    assert twap.parameter("MinQty").type.value == "Int"  # the General type fills the gap
    assert vwap.parameter("MinQty").description == "Smallest child order"  # and its description
    assert twap.parameter("MinQty").description == "Own words"  # the own row's text is kept
    assert [x.name for x in dark.parameters] == ["MinQty", "MaxFloor"]  # no section: assumed
    assert [r.reason for r in review] == ["code_without_section"]
    assert "General parameters assumed" in review[0].detail
    assert verify_spec(spec, {ID: pages}).ok


def rate_cites(strategy):
    return strategy.parameter("ParticipationRate").citations


def test_orchestra_is_written_with_scenario_code_sets_when_strategies_differ(
    page2: Path, tmp_path: Path
) -> None:
    from concord.orchestra_read import read_orchestra

    out = tmp_path / "out"
    args = ["tables", str(page2), "--source-id", ID, "--to", "spec", "--out", str(out)]
    assert main(args) == 0
    xml = (out / "orchestra.xml").read_bytes()
    text = xml.decode()
    assert "orchestra_conflict" not in (out / "review.json").read_text(encoding="utf-8")
    # one union code set for OrdType (tag 40) and one scenario set per strategy that differs
    assert text.count('name="OrdTypeCodeSet"') == 1
    assert 'name="OrdTypeCodeSet_TWAP"' in text and 'scenario="TWAP"' in text
    read = read_orchestra(xml).spec
    by_name = {s.name: s for s in read.strategies}
    assert [e.wire_value for e in by_name["VWAP"].parameter("OrdType").enum_values] == ["1", "2"]
    assert [e.wire_value for e in by_name["TWAP"].parameter("OrdType").enum_values] == ["2"]
    rate = by_name["TWAP"].parameter("ParticipationRate")
    assert (rate.min_value, rate.max_value) == ("2", "70")
    # FIXatdl keeps each strategy's own enumeration
    atdl = read_fixatdl_file(out / "strategies.xml").spec
    assert [e.wire_value for e in atdl.strategy("TWAP").parameter("OrdType").enum_values] == ["2"]
    snap = xml
    main(args)
    assert (out / "orchestra.xml").read_bytes() == snap


def test_a_name_clash_on_one_tag_still_stops_orchestra(tmp_path: Path) -> None:
    from concord.ir import AlgoSpec, Parameter, ParamType, Strategy
    from concord.orchestra import OrchestraError, write_orchestra

    def strat(name: str, pname: str) -> Strategy:
        return Strategy(
            name=name,
            wire_value=name,
            parameters=[Parameter(name=pname, type=ParamType.INT, fix_tag=5001)],
        )

    spec = AlgoSpec(strategy_identifier_tag=847, strategies=[strat("A", "X"), strat("B", "Y")])
    with pytest.raises(OrchestraError, match="5001"):
        write_orchestra(spec)


# --------------------------------------------------------------------------- types (D55)

PAGE_TYPES = """<html><body>
<h2>General</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>847</td><td>TargetStrategy</td><td>'1' = VWAP</td></tr>
</table>
<h2>VWAP</h2>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>40</td><td>OrdType</td><td>'1' = Market '2' = Limit</td></tr>
<tr><td>126</td><td>ExpireTime</td><td>Optional</td></tr>
<tr><td>12345</td><td>Custom</td><td>Optional</td></tr>
</table>
<table>
<tr><th>Tag No.</th><th>Tag Name</th><th>Type</th></tr>
<tr><td>38</td><td>OrderQty</td><td>Integer</td></tr>
</table>
</body></html>"""


def test_a_standard_tag_with_no_stated_type_takes_the_dictionary_type(tmp_path: Path) -> None:
    from test_lint import LATEST

    from concord.fixdict import load_dictionary
    from concord.ir import ParamType
    from concord.lint import lint_spec

    p = tmp_path / "types.html"
    p.write_text(PAGE_TYPES, encoding="utf-8")
    d = tmp_path / "OrchestraFIXLatest.xml"
    d.write_text(LATEST, encoding="utf-8")
    dictionary = load_dictionary(d)
    facts = extract_fields(read_html(p), ID).facts

    typed: list[str] = []
    spec, _ = build_algo_spec(facts, ID, kind="html", dictionary=dictionary, typed=typed)
    by = {x.name: x.type for x in spec.strategy("VWAP").parameters}
    assert by["OrdType"] is ParamType.CHAR and by["ExpireTime"] is ParamType.UTC_TIMESTAMP
    assert by["OrderQty"] is ParamType.INT  # the table states Integer; the dictionary says Qty
    assert by["Custom"] is ParamType.STRING  # not a standard tag: stays String
    assert typed == ["40 OrdType: char", "126 ExpireTime: UTCTimestamp"]
    assert [f for f in lint_spec(spec, dictionary) if "conflicts" in f.message] == []
    again, _ = build_algo_spec(facts, ID, kind="html", dictionary=dictionary)
    assert again.model_dump_json() == spec.model_dump_json()

    plain, _ = build_algo_spec(facts, ID, kind="html")  # no dictionary: today's behaviour
    assert {x.name: x.type for x in plain.strategy("VWAP").parameters}[
        "OrdType"
    ] is ParamType.STRING


# --- one-strategy documents (D63)

HEAD = (
    "<tr><th>Tag</th><th>Name</th><th>Type</th><th>Req'd</th><th>Modifiable</th>"
    "<th>Comment</th></tr>"
)


def one_strategy_page(identifier: str) -> str:
    return f"""<html><head><title>VWAP Algorithm</title></head><body>
<h1>VWAP Algorithm</h1>
<h2>Standard order parameters</h2>
<table>{HEAD}
<tr><td>76</td><td>BrokerID</td><td>String</td><td>Y</td><td>N</td><td>{identifier}</td></tr>
<tr><td>38</td><td>OrderQty</td><td>Qty</td><td>Y</td><td>Y</td><td>Order quantity</td></tr>
</table>
<h2>Algorithm parameters</h2>
<table>{HEAD}
<tr><td>6002</td><td>StartTime</td><td>UTCTimestamp</td><td>N</td><td>Y</td><td>Start</td></tr>
<tr><td>6003</td><td>MaxPct</td><td>Percentage</td><td>Y</td><td>N</td><td>Maximum</td></tr>
</table></body></html>"""


def _build(tmp_path: Path, html: str, title: str | None = None):
    p = tmp_path / "one.html"
    p.write_text(html, encoding="utf-8")
    pages = read_html(p)
    facts = extract_fields(pages, ID).facts
    return build_algo_spec(facts, ID, kind="html", title=title), pages


def test_a_one_strategy_document_pins_its_identifier_to_a_quoted_literal(tmp_path: Path) -> None:
    (spec, review), pages = _build(
        tmp_path, one_strategy_page('"VWAP" (Deployment key of algo strategy)')
    )
    assert spec.strategy_identifier_tag == 76
    (s,) = spec.strategies
    assert (s.name, s.wire_value) == ("VWAP", "VWAP")
    assert [(p.name, p.fix_tag, p.type.value, p.required) for p in s.parameters] == [
        ("StartTime", 6002, "UTCTimestamp", False),
        ("MaxPct", 6003, "Percentage", True),
    ]
    assert s.citations[0].quote.startswith("76 BrokerID")  # the identifier row's own quote
    assert [(r.reason, r.location) for r in review] == [
        ("standard_rows_not_parameters", "AlgoSpec")
    ]
    assert "38 OrderQty" in review[0].detail and "76" not in review[0].detail.split(": ", 1)[1]
    assert verify_spec(spec, {ID: pages}).ok


def test_without_a_literal_the_wire_value_is_absent_and_said_so(tmp_path: Path) -> None:
    (spec, review), _ = _build(
        tmp_path, one_strategy_page("Deployment key of algo strategy"), title="VWAP Algorithm"
    )
    (s,) = spec.strategies
    assert s.wire_value is None and s.name == "VWAP_Algorithm" and len(s.parameters) == 2
    reasons = sorted(r.reason for r in review)
    assert reasons == ["missing_wire_value", "standard_rows_not_parameters"]


def test_two_literals_in_a_row_do_not_set_the_identifier(tmp_path: Path) -> None:
    (spec, _), _ = _build(
        tmp_path, one_strategy_page("\"VWAP\" or \"TWAP\" (Deployment key of algo strategy)"),
        title="VWAP Algorithm",
    )  # fmt: skip
    (s,) = spec.strategies
    assert s.wire_value is None and spec.strategy_identifier_tag == 847  # the default: not set


def test_a_long_field_list_with_no_literal_stays_a_rules_of_engagement_file(tmp_path: Path) -> None:
    rows = "".join(
        f"<tr><td>{20000 + n}</td><td>F{n}</td><td>String</td><td>N</td><td>N</td><td>x</td></tr>"
        for n in range(25)
    )
    html = f"<html><body><h1>Gateway</h1><table>{HEAD}{rows}</table></body></html>"
    (spec, review), _ = _build(tmp_path, html, title="Gateway")
    assert spec.strategies == [] and [r.reason for r in review] == ["no_identifier"]


def test_a_row_that_only_mentions_an_algo_does_not_outvote_the_strategy_row(tmp_path: Path) -> None:
    html = one_strategy_page('"VWAP" (Deployment key of algo strategy)').replace(
        "</table>\n<h2>Algorithm",
        "<tr><td>40</td><td>OrdType</td><td>Char</td><td>Y</td><td>N</td>"
        '<td>"X" (Denotes custom algo order)</td></tr></table>\n<h2>Algorithm',
        1,
    )
    (spec, _), _ = _build(tmp_path, html)
    assert [(s.name, s.wire_value) for s in spec.strategies] == [("VWAP", "VWAP")]
    # with no strategy-worded row, one "algo" row is the identifier; two would be a guess
    only_algo = html.replace("Deployment key of algo strategy", "Denotes the algo")
    (spec, _), _ = _build(tmp_path, only_algo)
    assert spec.strategies[0].wire_value is None  # "VWAP" and "X" both name the algo: no guess
