"""`concord check` (item 46, D59): a broker's FIXatdl against its own PDF."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_app_server import HOST, PORT, TOKEN, algo_pdf, multipart
from test_diagnose import prose_pdf

from concord.app_server import handle
from concord.check import check_specs
from concord.cli import main
from concord.fixatdl import read_fixatdl, write_fixatdl
from concord.ir import (
    AlgoSpec,
    Citation,
    EnumValue,
    Parameter,
    ParamType,
    SourceDocument,
    Strategy,
)
from concord.spec_folder import spec_from_document


def cite(page: int, quote: str) -> list[Citation]:
    return [Citation(source_id="doc", page=page, quote=quote)]


def doc_spec() -> AlgoSpec:
    """What the PDF says: two strategies, each with a cited parameter or two."""
    return AlgoSpec(
        provider="Acme",
        strategy_identifier_tag=847,
        sources=[SourceDocument(id="doc", title="Acme guide", kind="pdf")],
        strategies=[
            Strategy(
                name="VWAP",
                wire_value="1",
                citations=cite(3, "'1' = VWAP"),
                parameters=[
                    Parameter(name="StartTime", type=ParamType.UTC_TIMESTAMP, fix_tag=5001,
                              citations=cite(4, "5001 StartTime")),
                    Parameter(name="MaxPct", type=ParamType.PERCENTAGE, fix_tag=5002,
                              citations=cite(4, "5002 MaxPct"), required=True),
                    Parameter(name="Style", type=ParamType.CHAR, fix_tag=5003,
                              citations=cite(5, "5003 Style"),
                              enum_values=[
                                  EnumValue(wire_value="P", citations=cite(5, "P = Passive")),
                                  EnumValue(wire_value="A", citations=cite(5, "A = Active")),
                              ]),
                ],
            ),
            Strategy(name="TWAP", wire_value="2", citations=cite(3, "'2' = TWAP")),
        ],
    )  # fmt: skip


def atdl_from(doc: AlgoSpec) -> AlgoSpec:
    """The FIXatdl a broker would ship if it matched: the writer's output, read back."""
    return read_fixatdl(write_fixatdl(doc)).spec


def one(report, kind: str, location: str):
    assert [(f.kind, f.location) for f in report.findings] == [(kind, location)]
    return report.findings[0]


def test_the_round_trip_has_no_findings() -> None:
    doc = doc_spec()
    report = check_specs(atdl_from(doc), doc)
    assert report.findings == [] and report.unverified == []
    assert "no differences" in report.to_text()


def test_one_case_per_kind() -> None:
    doc = doc_spec()
    vwap = "Strategy[@name='VWAP']"
    start = f"{vwap}/Parameter[@name='StartTime']"

    atdl = atdl_from(doc)  # the FIXatdl lacks a PDF parameter
    atdl.strategy("VWAP").parameters.pop(0)
    f = one(check_specs(atdl, doc), "missing_in_atdl", start)
    assert (f.atdl, f.doc) == (None, "tag 5001")
    assert (f.citation.page, f.citation.quote) == (4, "5001 StartTime")

    atdl = atdl_from(doc)  # ...and a missing strategy
    atdl.strategies.pop(1)
    f = one(check_specs(atdl, doc), "missing_in_atdl", "Strategy[@name='TWAP']")
    assert f.citation.page == 3

    atdl = atdl_from(doc)  # the FIXatdl has a parameter the PDF does not
    atdl.strategy("VWAP").parameters.append(Parameter(name="Extra", type=ParamType.INT, fix_tag=9))
    f = one(check_specs(atdl, doc), "extra_in_atdl", f"{vwap}/Parameter[@name='Extra']")
    assert (f.atdl, f.doc, f.citation) == ("tag 9", None, None)

    atdl = atdl_from(doc)  # a wire value that differs (matched by name)
    atdl.strategy("TWAP").wire_value = "20"
    f = one(check_specs(atdl, doc), "wire_value_differs", "Strategy[@name='TWAP']")
    assert (f.atdl, f.doc, f.citation.page) == ("20", "2", 3)

    atdl = atdl_from(doc)  # a tag that differs (matched by name)
    atdl.strategy("VWAP").parameter("StartTime").fix_tag = 6001
    f = one(check_specs(atdl, doc), "tag_differs", start)
    assert (f.atdl, f.doc, f.citation.page) == ("6001", "5001", 4)

    atdl = atdl_from(doc)  # a type that cannot be right
    atdl.strategy("VWAP").parameter("StartTime").type = ParamType.INT
    f = one(check_specs(atdl, doc), "type_differs", start)
    assert (f.atdl, f.doc) == ("Int", "UTCTimestamp")

    atdl = atdl_from(doc)  # the PDF calls it required, the FIXatdl does not
    atdl.strategy("VWAP").parameter("MaxPct").required = False
    f = one(check_specs(atdl, doc), "required_differs", f"{vwap}/Parameter[@name='MaxPct']")
    assert (f.atdl, f.doc) == ("optional", "required")

    atdl = atdl_from(doc)  # an enum value the PDF lists and the FIXatdl lacks
    atdl.strategy("VWAP").parameter("Style").enum_values.pop(1)
    style = f"{vwap}/Parameter[@name='Style']"
    f = one(check_specs(atdl, doc), "enum_missing_in_atdl", f"{style}/EnumValue[@wireValue='A']")
    assert (f.doc, f.citation.quote) == ("A", "A = Active")

    atdl = atdl_from(doc)  # and one the FIXatdl has that the PDF does not
    atdl.strategy("VWAP").parameter("Style").enum_values.append(EnumValue(wire_value="Z"))
    f = one(check_specs(atdl, doc), "enum_extra_in_atdl", f"{style}/EnumValue[@wireValue='Z']")
    assert (f.atdl, f.doc, f.citation) == ("Z", None, None)


def test_an_uncited_document_fact_is_unverified_not_a_finding() -> None:
    doc = doc_spec()
    doc.strategy("VWAP").parameter("StartTime").citations = []
    atdl = atdl_from(doc_spec())
    atdl.strategy("VWAP").parameter("StartTime").fix_tag = 6001
    atdl.strategy("VWAP").parameters.pop(1)  # MaxPct is cited, so that one is a real finding
    report = check_specs(atdl, doc)
    assert [f.kind for f in report.findings] == ["missing_in_atdl"]
    assert [(f.kind, f.location) for f in report.unverified] == [
        ("tag_differs", "Strategy[@name='VWAP']/Parameter[@name='StartTime']")
    ]
    assert "does not cite" in report.to_text()


def test_a_string_document_type_claims_nothing_and_unstated_required_is_not_judged() -> None:
    doc = doc_spec()
    doc.strategy("VWAP").parameter("StartTime").type = ParamType.STRING
    atdl = atdl_from(doc_spec())
    atdl.strategy("VWAP").parameter("MaxPct").required = True  # the PDF says required too
    atdl.strategy("VWAP").parameter("StartTime").required = True  # the PDF says nothing
    assert check_specs(atdl, doc).findings == []


def _files(tmp: Path) -> tuple[Path, Path]:
    pdf = tmp / "acme.pdf"
    pdf.write_bytes(algo_pdf())
    spec = spec_from_document(pdf, "acme", dict_dir=tmp / "none").spec
    atdl = tmp / "acme.xml"
    atdl.write_bytes(write_fixatdl(spec))
    return pdf, atdl


def test_cli_exit_codes_and_report_files(tmp_path: Path, capsys) -> None:
    pdf, atdl = _files(tmp_path)
    assert main(["check", str(atdl), str(pdf), "--source-id", "acme"]) == 0
    assert "no differences" in capsys.readouterr().out
    # plant one change: drop a parameter from the FIXatdl
    spec = read_fixatdl(atdl.read_bytes()).spec
    spec.strategy("VWAP").parameters.pop(0)
    atdl.write_bytes(write_fixatdl(spec))
    out = tmp_path / "report"
    assert main(["check", str(atdl), str(pdf), "--source-id", "acme", "--out", str(out)]) == 1
    text = capsys.readouterr().out
    assert "missing_in_atdl" in text and "StartTime" in text and "p.1" in text
    data = json.loads((out / "check.json").read_text(encoding="utf-8"))
    assert data["summary"] == {"missing_in_atdl": 1}
    page = (out / "check.html").read_text(encoding="utf-8")
    assert "<script" not in page and "StartTime" in page and (out / "style.css").is_file()
    assert main(["check", str(atdl), str(pdf), "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["findings"][0]["kind"] == "missing_in_atdl"
    first = (out / "check.json").read_bytes()
    main(["check", str(atdl), str(pdf), "--source-id", "acme", "--out", str(out)])
    assert (out / "check.json").read_bytes() == first  # byte-identical


def test_a_pdf_with_no_strategy_table_stops_with_exit_2(tmp_path: Path, capsys) -> None:
    _, atdl = _files(tmp_path)
    prose = tmp_path / "prose.pdf"
    prose.write_bytes(prose_pdf())
    assert main(["check", str(atdl), str(prose)]) == 2
    err = capsys.readouterr().err
    assert "no strategy table" in err and "prose guide" in err


def _post(root: Path, pdf: bytes, atdl: bytes | None, aname: str = "acme.xml"):
    headers, body = multipart("Acme.pdf", pdf, kind="check")
    if atdl is not None:
        tail = f"--{'XBOUNDARYX'}--\r\n".encode()
        part = (
            f'--XBOUNDARYX\r\nContent-Disposition: form-data; name="atdl"; filename="{aname}"\r\n'
            "Content-Type: application/xml\r\n\r\n"
        ).encode()
        body = body[: -len(tail)] + part + atdl + b"\r\n" + tail
    return handle("POST", f"/convert?t={TOKEN}", headers, body, root=root, token=TOKEN, port=PORT)


def test_the_app_checks_two_uploads_and_refuses_a_bad_second_file(tmp_path: Path) -> None:
    pdf, atdl = _files(tmp_path)
    spec = read_fixatdl(atdl.read_bytes()).spec
    spec.strategy("VWAP").parameters.pop(0)
    root = tmp_path / "app"
    status, hdrs, _ = _post(root, pdf.read_bytes(), write_fixatdl(spec))
    assert status == 303 and hdrs["Location"] == f"/out/acme-1/check.html?t={TOKEN}"
    got = handle("GET", hdrs["Location"], HOST, b"", root=root, token=TOKEN, port=PORT)
    html = got[2].decode()
    assert got[0] == 200 and "missing_in_atdl" in html and "StartTime" in html
    index = handle("GET", f"/?t={TOKEN}", HOST, b"", root=root, token=TOKEN, port=PORT)[2].decode()
    assert "Check a FIXatdl against this PDF" in index and 'name="atdl"' in index
    assert "1 differences from acme.xml" in index

    for data in (b"this is not xml", b"<a><b></a>", None, b""):
        assert _post(root, pdf.read_bytes(), data)[0] == 400
    assert _post(root, pdf.read_bytes(), write_fixatdl(spec), aname="../x.xml")[0] == 400
    assert _post(root, prose_pdf(), write_fixatdl(spec))[0] == 400  # no strategy table to check
    assert sorted(p.name for p in root.iterdir()) == ["acme-1"]  # refusals leave nothing behind
    again = handle("POST", f"/reconvert?t={TOKEN}", HOST, b"folder=acme-1&kind=check",
                   root=root, token=TOKEN, port=PORT)  # fmt: skip
    assert again[0] == 400  # a check is not a conversion


@pytest.mark.parametrize("kind", ["missing_in_atdl", "enum_extra_in_atdl"])
def test_every_kind_is_listed(kind: str) -> None:
    from concord.check import KINDS

    assert kind in KINDS and len(KINDS) == 8
