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
    assert urgency.description is None  # the sub-list is labelled values now, not prose
    assert [(x.label, x.description) for x in urgency.enum_labels or []] == [
        ("Low", "Passive and patient."),
        ("High", "Crosses the spread often."),
    ]
    assert [(x.citations[0].page, x.citations[0].quote) for x in urgency.enum_labels or []] == [
        (3, "Low:"),
        (3, "o High:"),
    ]
    assert urgency.enum_values == []  # no wire value is invented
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


# ---- item 54: deterministic parameter rules, and a tag table plus a prose guide


def _p(name: str, tag: int, description: str | None = None, required: bool = False) -> Parameter:
    return Parameter(
        name=name, type=ParamType.STRING, fix_tag=tag, description=description, required=required
    )


def _outline_param(name: str, required: bool = False) -> Parameter:
    return Parameter(name=name, type=ParamType.STRING, required=required)


def rules_pair() -> tuple[AlgoSpec, AlgoSpec]:
    base = AlgoSpec(
        strategies=[
            Strategy(
                name="VWAP",
                wire_value="V",
                parameters=[
                    _p("AlgoStartTime", 12103),
                    _p("AlgoEndTime", 12104),
                    _p("ParticipationRate", 12105),
                    _p("AlgoInOpen", 12106),
                    _p("AlgoInClose", 12107),
                    _p("TargetStrategyParameters", 848, "Expresses urgency with which to execute"),
                    _p("MaxFloor", 111, "Maximum quantity to be shown"),
                ],
            )
        ],
        sources=[SourceDocument(id="t", title="t", kind="html")],
    )
    names = [
        ("Start / End Time", True),
        ("Max Participation Rate", False),
        ("In Open / In Close Auction", False),
        ("Urgency", True),
        ("Display Quantity", False),
        ("Limit Price", True),
    ]
    extra = AlgoSpec(
        strategies=[
            Strategy(name="VWAP", parameters=[_outline_param(n, r) for n, r in names]),
        ],
        sources=[SourceDocument(id="g", title="g", kind="pdf")],
    )
    return base, extra


def test_the_parameter_rules_are_off_unless_asked() -> None:
    base, extra = rules_pair()
    off = merge_specs(base, extra)
    assert [
        e for e in off.report.entries if e.kind == "matched" and "Parameter" in e.location
    ] == []


def test_the_parameter_rules_match_only_what_is_unique() -> None:
    base, extra = rules_pair()
    result = merge_specs(base, extra, rules=True)
    matched = {
        e.location.split("'")[3]: e.message
        for e in result.report.entries
        if e.kind == "matched" and "Parameter" in e.location
    }
    assert set(matched) == {
        "AlgoStartTime",
        "AlgoEndTime",
        "ParticipationRate",
        "AlgoInOpen",
        "AlgoInClose",
        "TargetStrategyParameters",
    }
    assert "by composite name" in matched["AlgoStartTime"]
    assert "by composite name" in matched["AlgoEndTime"]
    assert "name words" in matched["ParticipationRate"]
    assert "description names it" in matched["TargetStrategyParameters"]
    vwap = result.spec.strategy("VWAP")
    assert vwap.parameter("AlgoStartTime").required and vwap.parameter("AlgoEndTime").required
    assert vwap.parameter("TargetStrategyParameters").required
    assert not vwap.parameter("ParticipationRate").required
    # a quantity "to be shown" is for the model; "Limit Price" has no table parameter
    left = {r.location.split("'")[3] for r in result.review if r.reason == "merge_unmatched"}
    assert {"Display Quantity", "Limit Price"} <= left
    assert vwap.parameter("MaxFloor").fix_tag == 111  # tags stay the table's


def test_two_table_parameters_that_fit_match_neither() -> None:
    base, extra = rules_pair()
    vwap = base.strategies[0]
    vwap.parameters.append(_p("Rate", 12199))  # both fit "Max Participation Rate"
    result = merge_specs(base, extra, rules=True)
    names = {
        e.location.split("'")[3]
        for e in result.report.entries
        if e.kind == "matched" and "Parameter" in e.location
    }
    assert "ParticipationRate" not in names and "Rate" not in names


TABLE_PAGE = """<html><body><h1>Algo order FIX tags</h1><h2>General</h2>
<table><tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>847</td><td>TargetStrategy</td><td>'1' = Dark '1001' = Liquidity Seeking</td></tr></table>
<h2>Dark</h2>
<table><tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>5001</td><td>AlgoStartTime</td><td>Time</td></tr>
<tr><td>5002</td><td>AlgoEndTime</td><td>Time</td></tr></table>
<h2>Liquidity Seeking</h2>
<table><tr><th>Tag No.</th><th>Tag Name</th><th>Supported values</th></tr>
<tr><td>5003</td><td>MaxRate</td><td>Percent</td></tr></table></body></html>"""


def test_a_table_plus_a_guide_merge_offline(tmp_path: Path) -> None:
    from concord.spec_folder import write_merged

    table = tmp_path / "tags.html"
    table.write_text(TABLE_PAGE, encoding="utf-8")
    pdf = guide(tmp_path)
    made = write_merged(table, pdf, "acme-tags", "acme-guide", tmp_path / "out")
    spec = json.loads((tmp_path / "out" / "spec.json").read_text(encoding="utf-8"))
    assert made.strategies == 2 and (tmp_path / "out" / "strategies.xml").is_file()
    assert (tmp_path / "out" / "merge-report.html").is_file()
    assert {s["id"] for s in spec["sources"]} == {"acme-tags", "acme-guide"}
    assert "matched" in made.summary


def test_the_app_merges_a_table_and_a_guide(tmp_path: Path) -> None:
    from test_app_server import BOUNDARY, HOST, PORT, TOKEN, get

    from concord.app_server import handle

    disp = "Content-Disposition: form-data"

    def body(parts: list[tuple[str, str | None, bytes]]) -> tuple[dict, bytes]:
        out = b""
        for name, filename, data in parts:
            extra = f'; filename="{filename}"' if filename else ""
            out += f'--{BOUNDARY}\r\n{disp}; name="{name}"{extra}\r\n\r\n'.encode() + data + b"\r\n"
        out += f"--{BOUNDARY}--\r\n".encode()
        return {**HOST, "content-type": f"multipart/form-data; boundary={BOUNDARY}"}, out

    root = tmp_path / "app"
    pdf = guide(tmp_path).read_bytes()
    parts = [
        ("file", "tags.html", TABLE_PAGE.encode()),
        ("guide", "guide.pdf", pdf),
        ("name", None, b"Acme Algos"),
    ]
    headers, data = body(parts)
    status, hdrs, _ = handle(
        "POST", f"/convert?t={TOKEN}", headers, data, root=root, token=TOKEN, port=PORT
    )
    assert status == 303 and hdrs["Location"] == f"/result/acme-algos-1?t={TOKEN}"
    folder = root / "acme-algos-1"
    assert (folder / "merge-report.html").is_file() and (folder / "strategies.xml").is_file()
    page = get(root, f"/result/acme-algos-1?t={TOKEN}")[2].decode("utf-8")
    assert "Open the merge report" in page
    status, _, report = get(root, f"/out/acme-algos-1/merge-report.html?t={TOKEN}")
    assert status == 200 and b"Merge report" in report
    # a guide that is not a PDF, or two tables with one guide, is refused and writes nothing
    for bad in (
        [("file", "tags.html", TABLE_PAGE.encode()), ("guide", "g.txt", b"hello")],
        [
            ("file", "a.html", TABLE_PAGE.encode()),
            ("file", "b.html", TABLE_PAGE.encode()),
            ("guide", "g.pdf", pdf),
        ],
    ):
        h, b = body(bad)
        got = handle(
            "POST", f"/convert?t={TOKEN}", h, b, root=tmp_path / "x", token=TOKEN, port=PORT
        )
        assert got[0] == 400
    assert not (tmp_path / "x").exists()


def test_enum_labels_land_on_the_tables_values_and_never_replace_a_real_label() -> None:
    from concord.ir import Citation, EnumLabel, EnumValue

    def labelled(label: str, text: str | None) -> EnumLabel:
        cite = Citation(source_id="g", page=3, quote=f"{label}:")
        return EnumLabel(label=label, description=text, citations=[cite])

    table = AlgoSpec(
        strategies=[
            Strategy(
                name="LS",
                wire_value="L",
                parameters=[
                    Parameter(
                        name="Urgency",
                        type=ParamType.STRING,
                        fix_tag=848,
                        enum_values=[
                            EnumValue(wire_value="LOW", label="LOW"),
                            EnumValue(wire_value="HIGH", label="Aggressive"),
                            EnumValue(wire_value="MEDIUM", label="MEDIUM"),
                        ],
                    )
                ],
            )
        ],
        sources=[SourceDocument(id="t", title="t", kind="html")],
    )
    guide_param = Parameter(
        name="Urgency",
        type=ParamType.STRING,
        enum_labels=[labelled("Low", "Passive."), labelled("High", "Fast."), labelled("Odd", None)],
    )
    extra = AlgoSpec(
        strategies=[Strategy(name="LS", parameters=[guide_param])],
        sources=[SourceDocument(id="g", title="g", kind="pdf")],
    )
    result = merge_specs(table, extra)
    values = {e.wire_value: e for e in result.spec.strategy("LS").parameter("Urgency").enum_values}
    assert values["LOW"].label == "Low" and values["LOW"].description == "Passive."
    assert values["HIGH"].label == "Aggressive"  # a real label is kept, not replaced
    assert values["HIGH"].description == "Fast."
    assert values["MEDIUM"].label == "MEDIUM"  # the guide names no Medium here
    assert {c.source_id for c in values["LOW"].citations} == {"g"}
    unmatched = [r.location for r in result.review if r.reason == "merge_unmatched"]
    assert unmatched == ["Strategy[@name='LS']/Parameter[@name='Urgency']/EnumValue[@label='Odd']"]
