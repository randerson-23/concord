"""Rules of engagement to Orchestra (item 31, D40): cited repository from field tables."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree
from test_lint import LATEST
from test_pdf import _make_pdf
from test_tables import _two_message_pdf

from concord.cli import _load, main
from concord.fixdict import dictionary_path, load_dictionary
from concord.orchestra_read import read_orchestra
from concord.pdf import read_pdf
from concord.roe import build_roe, synopsis, write_roe_orchestra
from concord.tables import extract_fields
from concord.verify import fold

ID = "doc"
NS = {"f": "http://fixprotocol.io/2020/orchestra/repository"}


@pytest.fixture
def built(tmp_path: Path):
    pages = read_pdf(_two_message_pdf(tmp_path))
    spec = build_roe(extract_fields(pages, ID).facts, ID)
    return spec, write_roe_orchestra(spec), pages


def test_messages_fields_presence_and_unplaced(built) -> None:
    spec, _, _ = built
    named = [(m.msg_type, m.name) for m in spec.messages]
    assert named == [("D", "NewOrderSingle"), ("F", "OrderCancelRequest")]
    new_order = spec.messages[0]
    assert [r.tag for r in new_order.refs] == [11, 38, 109, 7001, 54]  # document order, page break
    assert {r.tag: r.presence for r in new_order.refs}[11] == "required"
    assert {r.tag: r.conditional for r in new_order.refs}[109] is True  # "C": kept as a note
    assert {f.tag: f.datatype for f in spec.fields.values()}[11] == "String"
    assert spec.fields[38].datatype == "Qty" and spec.fields[54].datatype == "char"
    assert spec.unplaced == 0


def test_the_item_28_reader_loads_it_and_the_document_is_valid_xml(built, tmp_path: Path) -> None:
    _, xml, _ = built
    result = read_orchestra(xml)  # no errors; messages without a scenario are warnings
    assert result.spec.strategies == []
    out = tmp_path / "roe.xml"
    out.write_bytes(xml)
    assert _load(str(out)).strategies == []


def test_every_element_has_a_citation_whose_quote_verifies(built) -> None:
    spec, xml, pages = built
    root = etree.fromstring(xml)
    elements = [
        e
        for tag in ("field", "code", "message", "fieldRef")
        for e in root.iter(f"{{{NS['f']}}}{tag}")
    ]
    assert elements
    text = {p.number: fold(p.text) for p in pages}
    for el in elements:
        docs = el.xpath("f:annotation/f:documentation[@purpose='SYNOPSIS']", namespaces=NS)
        assert len(docs) == 1, el.tag
        m = re.fullmatch(r'doc p\.(\d+): "(.*)"', docs[0].text, re.S)
        assert m, docs[0].text
        assert fold(m[2]) in text[int(m[1])], docs[0].text  # the same check as `verify`
    assert synopsis(spec.fields[38].citation).startswith("doc p.1: ")


def test_no_code_sets_or_components_without_them(tmp_path: Path) -> None:
    pages = read_pdf(_two_message_pdf(tmp_path))
    spec = build_roe(extract_fields(pages, ID).facts, ID)
    spec.fields[54].codes.clear()
    root = etree.fromstring(write_roe_orchestra(spec))
    assert root.xpath("//f:codeSet", namespaces=NS) == []  # none of these rows had enum values
    assert root.xpath("//f:component", namespaces=NS) == []  # no header or trailer section here


def _header_trailer_pdf(tmp_path: Path) -> Path:
    cols = (72, 125, 250, 330, 365)
    items: list[tuple[int, int, str]] = []
    y = 760

    def line(text: str) -> None:
        nonlocal y
        items.append((72, y, text))
        y -= 20

    def row(cells: list[str]) -> None:
        nonlocal y
        items.extend((x, y, c) for x, c in zip(cols, cells, strict=False))
        y -= 20

    head = ["Tag", "Field Name", "Data Type", "Req'd", "Values"]
    line("5.1 Header")
    row(head)
    row(["8", "BeginString", "String[8]", "Y", "FIX.4.2"])
    line("7.1 New Order - Single")
    line("Sent as MsgType = D.")
    row(head)
    row(["40", "OrdType", "Char[1]", "Y", "1 = Market 2 = Limit"])
    row(["58", "Text", "String[80]", "N", "Free text"])
    line("5.2 Trailer")
    row(head)
    row(["10", "CheckSum", "String[3]", "Y", "Always last"])
    path = tmp_path / "ht.pdf"
    path.write_bytes(_make_pdf([items]))
    return path


def test_header_trailer_components_and_code_sets(tmp_path: Path) -> None:
    pages = read_pdf(_header_trailer_pdf(tmp_path))
    spec = build_roe(extract_fields(pages, ID).facts, ID)
    assert [r.tag for r in spec.header] == [8] and [r.tag for r in spec.trailer] == [10]
    (msg,) = spec.messages
    assert msg.msg_type == "D" and [r.tag for r in msg.refs] == [40, 58]
    assert [(c.value, c.meaning) for c in spec.fields[40].codes] == [
        ("1", "Market"),
        ("2", "Limit"),
    ]
    root = etree.fromstring(write_roe_orchestra(spec))
    comps = root.xpath("//f:component/@name", namespaces=NS)
    assert comps == ["StandardHeader", "StandardTrailer"]
    refs = root.xpath("//f:message/f:structure/f:componentRef/@id", namespaces=NS)
    assert refs == ["1001", "1002"]
    (cs,) = root.xpath("//f:codeSet", namespaces=NS)
    assert cs.get("id") == "40" and cs.get("name") == "OrdTypeCodeSet"
    assert [c.get("value") for c in cs] == ["1", "2"]


def test_a_section_without_a_message_type_is_unplaced(tmp_path: Path) -> None:
    from test_tables import _page1

    path = tmp_path / "p.pdf"
    path.write_bytes(_make_pdf([_page1()]))
    spec = build_roe(extract_fields(read_pdf(path), ID).facts, ID)
    assert spec.unplaced == 5 and not spec.messages  # no section heading or message type here
    root = etree.fromstring(write_roe_orchestra(spec))
    assert root.xpath("count(//f:message)", namespaces=NS) == 1  # the schema needs one message


def test_the_dictionary_supplies_the_standard_name_and_type(built, tmp_path: Path) -> None:
    pages = read_pdf(_two_message_pdf(tmp_path))
    d = tmp_path / "dicts"
    d.mkdir()
    (d / "OrchestraFIXLatest.xml").write_text(LATEST, encoding="utf-8")
    dictionary = load_dictionary(dictionary_path("latest", d))
    spec = build_roe(extract_fields(pages, ID).facts, ID, dictionary)
    assert spec.fields[38].name == "OrderQty" and spec.fields[38].datatype == "Qty"
    assert spec.fields[11].name == "ClOrdID"  # not in the synthetic dictionary: the document's name


def test_output_is_byte_identical(built, tmp_path: Path) -> None:
    pages = read_pdf(_two_message_pdf(tmp_path))
    a = write_roe_orchestra(build_roe(extract_fields(pages, ID).facts, ID))
    b = write_roe_orchestra(build_roe(extract_fields(pages, ID).facts, ID))
    assert a == b == built[1]


def test_cli_writes_roe_xml(tmp_path: Path, capsys) -> None:
    pdf = _two_message_pdf(tmp_path)
    out = tmp_path / "x" / "roe.xml"
    args = ["tables", str(pdf), "--source-id", ID, "--dict-dir", str(tmp_path / "none"),
            "--to", "orchestra"]  # fmt: skip
    assert main(args) == 1  # --roe-out is required
    assert "--roe-out" in capsys.readouterr().err
    assert main([*args, "--roe-out", str(out)]) == 0
    assert "2 messages" in capsys.readouterr().out
    assert main(["inspect", str(out)]) == 0


def test_schema_validation_when_available(built, orchestra_schema) -> None:
    doc = etree.fromstring(built[1])
    assert orchestra_schema.validate(doc), orchestra_schema.error_log
