"""`concord tables` (item 29, D38): FIX field tables become cited facts, then audited."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_lint import FIX42, LATEST
from test_pdf import _make_pdf

from concord.cli import main
from concord.fixdict import dictionary_path, load_dictionary
from concord.pdf import read_pdf
from concord.tables import audit_fields, extract_fields, parse_tag
from concord.verify import verify_citation

ID = "doc"


def _page1() -> list[tuple[int, int, str]]:
    cols = (72, 125, 250, 330, 365)  # Tag | Field Name | Data Type | Req'd | Values
    items: list[tuple[int, int, str]] = [(72, 760, "Alpha Broker FIX Guide")]
    y = 700

    def put(cells: list[str], extra: list[str] | None = None) -> None:
        nonlocal y
        items.extend((x, y, c) for x, c in zip(cols, cells, strict=False))
        for i, line in enumerate(extra or [], start=1):
            items.append((cols[4], y - 12 * i, line))
        y -= 12 * (1 + len(extra or [])) + 10

    put(["Tag", "Field Name", "Data Type", "Req'd", "Values"])
    put(["38", "OrderQty", "Qty", "Y", "Order size"])
    put(["40", "OrdType", "char", "Y", "1 = Market 2 = Limit"], ["9 = Odd lot"])
    put(["126", "ExpiryDate", "UTCTimestamp", "N", "When it ends"])
    put(["9001", "MaxPct", "Percentage", "N", "P: Passive A: Active"])
    put(["7001", "AlgoStyle", "String", "N", "Pacing"])
    put(["TBD", "Spare", "char", "N", "reserved"])
    return items


def _page2() -> list[tuple[int, int, str]]:
    cols = (72, 200, 255, 320)  # Name | Tag | Required | Description
    items: list[tuple[int, int, str]] = [(72, 760, "Alpha Broker FIX Guide - fields")]
    y = 700

    def row(depth: int, name: str, tag: str, req: str, lines: list[str]) -> None:
        nonlocal y
        items.extend(
            [(cols[0] + 14 * depth, y, name), (cols[1], y, tag), (cols[2], y, req)]
            + [(cols[3], y - 12 * i, text) for i, text in enumerate(lines)]
        )
        y -= 12 * len(lines) + 12

    items += [(72, y + 20, "Name"), (200, y + 20, "Tag"), (255, y + 20, "Required")]
    items += [(320, y + 20, "Description")]
    row(0, "AlgoMode", "7001", "Y", ["Chooses the pacing style.", "Wraps onto a second line."])
    row(0, "NoLegs", "7010", "N", ["Number of legs."])
    items.append((72, y + 12, "(repeating group)"))
    row(1, "LegRatio", "7011", "N", ["Ratio of this leg."])
    row(0, "EndTime", "7002", "N", ["When to stop."])
    return items


@pytest.fixture
def pages(tmp_path: Path):
    path = tmp_path / "doc.pdf"
    path.write_bytes(_make_pdf([_page1(), _page2()]))
    return read_pdf(path), path


@pytest.fixture
def dictionary(tmp_path: Path):
    d = tmp_path / "dicts"
    d.mkdir()
    (d / "OrchestraFIXLatest.xml").write_text(LATEST, encoding="utf-8")
    (d / "OrchestraFIX42.xml").write_text(FIX42, encoding="utf-8")
    return load_dictionary(dictionary_path("latest", d)), d


def test_both_header_orders_and_the_skipped_row(pages) -> None:
    report = extract_fields(pages[0], ID)
    assert report.tables == 2
    by = {(f.citation.page, f.tag): f for f in report.facts}
    qty = by[(1, 38)]
    assert (qty.name, qty.type, qty.required) == ("OrderQty", "Qty", True)
    assert by[(1, 126)].required is False
    assert by[(2, 7002)].name == "EndTime" and by[(2, 7002)].type is None
    assert report.skipped_non_integer == 1  # the "TBD" row
    assert "Wraps onto a second line." in (by[(2, 7001)].description or "")


def test_enum_values_in_both_patterns_each_with_a_quote(pages) -> None:
    report = extract_fields(pages[0], ID)
    by = {f.tag: f for f in report.facts if f.citation.page == 1}
    assert {e.value: e.meaning for e in by[40].values}.items() >= {
        "1": "Market",
        "2": "Limit",
    }.items()
    assert {e.value for e in by[9001].values} == {"P", "A"}  # the "X: Meaning" pattern
    for fact in report.facts:
        for e in fact.values:
            assert verify_citation(e.citation, pages[0])[0].value == "verified"


def test_repeating_group_members_keep_the_parent_tag(pages) -> None:
    by = {f.tag: f for f in extract_fields(pages[0], ID).facts}
    assert by[7011].group_tag == 7010
    assert by[7010].group_tag is None and by[7002].group_tag is None


def test_every_fact_quote_verifies_and_carries_a_locator(pages) -> None:
    report = extract_fields(pages[0], ID)
    assert report.facts and report.unquoted == 0
    for fact in report.facts:
        assert verify_citation(fact.citation, pages[0])[0].value == "verified"
        assert fact.citation.locator and fact.citation.locator.startswith("table ")


def test_audit_finds_the_name_mismatch_extension_custom_tag_and_inconsistency(
    pages, dictionary
) -> None:
    findings = audit_fields(extract_fields(pages[0], ID).facts, dictionary[0])
    kinds = {(f.kind, f.tag) for f in findings}
    assert ("name_differs", 126) in kinds  # ExpiryDate vs ExpireTime
    assert ("extension_value", 40) in kinds  # 9 = Odd lot is not in the code set
    assert ("user_defined", 9001) in kinds
    assert ("inconsistent", 7001) in kinds  # AlgoStyle vs AlgoMode
    assert not any(f.tag == 38 for f in findings)  # OrderQty/Qty agrees
    assert not any(k == "extension_value" and t == 40 and "'1'" in f.message
                   for (k, t), f in ((((f.kind, f.tag), f)) for f in findings))  # fmt: skip
    assert audit_fields(extract_fields(pages[0], ID).facts, None)  # custom tags need no dictionary


def test_tag_cell_forms() -> None:
    assert parse_tag("448") == (448, False)
    assert parse_tag("FIX- 49") == (49, False) and parse_tag("FIX-373") == (373, False)
    assert parse_tag("⇒ 448") == (448, True)
    assert parse_tag("Component") is None and parse_tag("FIX-") is None and parse_tag("") is None


def test_cli_writes_json_and_html_byte_identically(
    pages, dictionary, tmp_path: Path, capsys
) -> None:
    out = tmp_path / "out" / "fields.json"
    out.parent.mkdir()
    args = ["tables", str(pages[1]), "--source-id", ID, "--dict-dir", str(dictionary[1])]
    assert main([*args, "--out", str(out)]) == 0
    first = (out.read_bytes(), (out.parent / "audit.html").read_bytes())
    text = capsys.readouterr().out
    assert "fields from 2 tables" in text and "audit:" in text
    assert main([*args, "--out", str(out)]) == 0
    assert first == (out.read_bytes(), (out.parent / "audit.html").read_bytes())
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["facts"] == len(data["facts"]) and data["audit"]
    html = (out.parent / "audit.html").read_text(encoding="utf-8")
    assert "<script" not in html and "ExpiryDate" in html


def test_cli_without_a_dictionary_still_runs(pages, tmp_path: Path, capsys) -> None:
    args = ["tables", str(pages[1]), "--source-id", ID, "--dict-dir", str(tmp_path / "none")]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert "dictionary audit skipped" in captured.err and "user_defined" in captured.out


# ------------------------------------------------------------------ part 2: recall and context


def _two_message_pdf(tmp_path: Path) -> Path:
    """Two messages sharing tag 109; the first table has a header on page 1 and carries to page 2.

    A row of the first table is split into a blank-line-separated block, a name wraps mid-word, and
    a tag wraps after "FIX-". The second message re-documents tag 109 with another name.
    """
    cols = (72, 125, 250, 330, 365)  # Tag | Field Name | Data Type | Req'd | Values

    def table(items, y, rows, header=True):
        if header:
            items.extend(
                (x, y, c)
                for x, c in zip(
                    cols, ["Tag", "Field Name", "Data Type", "Req'd", "Values"], strict=True
                )
            )
            y -= 22
        for cells in rows:
            items.extend((x, y, c) for x, c in zip(cols, cells, strict=False))
            y -= 22
        return y

    p1: list[tuple[int, int, str]] = [(72, 760, "7.1 New Order - Single")]
    p1.append((72, 745, "Sent as MsgType = D by the client."))
    y = table(
        p1,
        715,
        [
            ["11", "ClOrdID", "String[20]", "Y", "Unique id"],
            ["38", "OrderQty", "Qty[9]", "Y", "Quantity"],
            ["109", "ClientID", "String[4]", "C", "Client"],
        ],
    )
    p1.append((72, y, "Long wrapped name below:"))  # prose ends the block, not the table
    y -= 22
    y = table(
        p1,
        y,
        [["7001", "AllocTradingVenueTr", "String", "N", "Venue id"]],
        header=False,
    )
    p1.append((125, y + 10, "ansactionId"))  # the wrapped tail of the name above
    p2: list[tuple[int, int, str]] = []
    table(p2, 740, [["54", "Side", "Char[1]", "Y", "1 = Buy 2 = Sell"]], header=False)  # carried
    p2.append((72, 690, "7.2 Order Cancel Request"))
    p2.append((72, 675, "(35=F)"))
    table(p2, 650, [["109", "ClientIdentifier", "String[8]", "N", "Other"]])
    path = tmp_path / "two.pdf"
    path.write_bytes(_make_pdf([p1, p2]))
    return path


def test_header_carries_over_blocks_and_page_breaks_and_context_is_attached(tmp_path: Path) -> None:
    pages = read_pdf(_two_message_pdf(tmp_path))
    report = extract_fields(pages, ID)
    by = [(f.citation.page, f.tag, f.section, f.msg_type) for f in report.facts]
    assert (1, 11, "7.1 New Order - Single", "D") in by
    assert (1, 7001, "7.1 New Order - Single", "D") in by  # after the prose, still the same table
    assert (2, 54, "7.1 New Order - Single", "D") in by  # carried over the page break, no header
    assert (2, 109, "7.2 Order Cancel Request", "F") in by
    assert report.unquoted == 0
    for f in report.facts:
        assert verify_citation(f.citation, pages)[0].value == "verified"


def test_a_tag_shared_by_two_messages_is_not_a_conflict(tmp_path: Path) -> None:
    facts = extract_fields(read_pdf(_two_message_pdf(tmp_path)), ID).facts
    shared = [f for f in facts if f.tag == 109]
    assert {f.name for f in shared} == {"ClientID", "ClientIdentifier"}
    assert {f.msg_type for f in shared} == {"D", "F"}
    assert not [a for a in audit_fields(facts, None) if a.kind == "inconsistent"]


def test_enum_values_need_a_short_code() -> None:
    from concord.tables import _enums

    page = read_pdf_page("Algo = routes to the algo provider. Pillar: the venue. 1 = Buy S = Sell")
    values = {e.value for e in _enums(["Algo = routes to the algo provider. Pillar: the venue."
                                       " 1 = Buy S = Sell"], page, ID, "x")}  # fmt: skip
    assert "1" in values and "S" in values and "Pillar" not in values


def read_pdf_page(text: str):
    from concord.pdf import Page

    return Page(1, text, text)


def test_out_creates_parent_directories(tmp_path: Path) -> None:
    path = _two_message_pdf(tmp_path)
    out = tmp_path / "deep" / "er" / "fields.json"
    assert main(["tables", str(path), "--source-id", ID, "--dict-dir", str(tmp_path), "--out",
                 str(out)]) == 0  # fmt: skip
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {s["section"] for s in data["sections"]} >= {"7.1 New Order - Single"}
    assert all("section" in f and "msg_type" in f for f in data["facts"])
    assert "<script" not in (out.parent / "audit.html").read_text(encoding="utf-8")


def test_a_wrapped_name_joins_only_when_the_page_text_confirms_it() -> None:
    from concord.tables import _join_name

    text = "x AllocTradingVenueTransactionId y"
    both = "AllocTradingVenueTransactionId"
    assert _join_name(["AllocTradingVenueTr", "ansactionId"], text) == (both, both)
    assert _join_name(["Alloc", "Quantity"], "Alloc Quantity") == ("Alloc Quantity",) * 2
    assert _join_name(["Alloc", "junk"], "Alloc and something else") == ("Alloc", "Alloc")


def test_a_space_the_page_prints_at_the_cut_is_dropped_from_the_name_not_the_quote() -> None:
    from concord.tables import _join_name

    name, quoted = _join_name(["MinParticpationRat", "e"], "7 MinParticpationRat e Y")
    assert (name, quoted) == ("MinParticpationRate", "MinParticpationRat e")


def test_date_formats_and_repeated_codes_do_not_become_enum_values() -> None:
    from concord.tables import _dedupe_values, _enums

    page = read_pdf_page("YYYYMMDD-HH:MM:SS 3 = Cancel 9 = Replace 3 = Other")
    assert _enums(["YYYYMMDD-HH:MM:SS"], page, ID, "x") == []  # MM:SS is not a code
    values = _enums(["3 = Cancel 9 = Replace 3 = Other"], page, ID, "x")
    warnings: list[str] = []
    kept = _dedupe_values(values, warnings, "tag 1")
    assert [(e.value, e.meaning) for e in kept] == [("3", "Cancel"), ("9", "Replace")]
    assert len(warnings) == 1 and "'3' is 'Cancel' and 'Other'" in warnings[0]


def test_a_sentence_is_not_a_section_heading() -> None:
    from concord.tables import is_heading

    assert is_heading("7.1 New Order - Single") and is_heading("5.2 Trailer")
    assert not is_heading("112 Test Request. Must be the same value as in the Test")
    assert not is_heading("15 (million):- V") and not is_heading("Section without number")
