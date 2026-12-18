"""Rules-of-engagement diff (item 33, D41): synthetic PDFs, no network, no model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_pdf import _make_pdf

from concord import corpus
from concord.cli import main
from concord.corpus import fetch_sources
from concord.pdf import read_pdf
from concord.roe import write_roe_orchestra
from concord.roe_diff import changes_html, diff_pdfs, diff_roe, roe_from_pages
from concord.roe_read import RoeReadError, looks_like_roe, read_roe_orchestra
from concord.watch import watch_sources

ID = "doc"
COLS = (72, 125, 250, 330, 365)
HEAD = ["Tag", "Field Name", "Data Type", "Req'd", "Values"]


def _pdf(path: Path, rows: list[list[str]], section: str = "7.1 New Order - Single") -> Path:
    items: list[tuple[int, int, str]] = [(72, 760, section), (72, 740, "Sent as MsgType = D.")]
    y = 715
    for cells in [HEAD, *rows]:
        items.extend((x, y, c) for x, c in zip(COLS, cells, strict=False))
        y -= 20
    path.write_bytes(_make_pdf([items]))
    return path


V1 = [
    ["11", "ClOrdID", "String[20]", "Y", "Unique id"],
    ["38", "OrderQty", "Qty[9]", "Y", "Quantity"],
    ["40", "OrdType", "Char[1]", "Y", "1 = Market 2 = Limit"],
    ["58", "Text", "String[80]", "N", "Free text"],
    ["59", "TimeInForce", "Char[1]", "N", "0 = Day"],
]
# Four changes: field 59 removed, 58 optional to required, code 3 added, 11 renamed.
V2 = [
    ["11", "ClientOrderID", "String[20]", "Y", "Unique id"],
    ["38", "OrderQty", "Qty[9]", "Y", "Quantity"],
    ["40", "OrdType", "Char[1]", "Y", "1 = Market 2 = Limit 3 = Stop"],
    ["58", "Text", "String[80]", "Y", "Free text"],
]


@pytest.fixture
def pdfs(tmp_path: Path) -> tuple[Path, Path]:
    return _pdf(tmp_path / "v1.pdf", V1), _pdf(tmp_path / "v2.pdf", V2)


def test_exactly_the_four_changes_with_citations_on_both_sides(pdfs) -> None:
    report = diff_pdfs(pdfs[0], pdfs[1], ID)
    got = {(c.severity, c.kind, c.path) for c in report.changes}
    assert got == {
        ("breaking", "field_removed", "Message[@msgType='D']/FieldRef[@tag='59']"),
        ("breaking", "presence_changed", "Message[@msgType='D']/FieldRef[@tag='58']"),
        ("additive", "code_added", "Field[@tag='40']/Code[@value='3']"),
        ("cosmetic", "name_changed", "Field[@tag='11']"),
    }
    by = {c.kind: c for c in report.changes}
    assert by["field_removed"].old_citation and by["field_removed"].new_citation is None
    assert by["code_added"].old_citation is None and "Stop" in by["code_added"].new_citation
    assert by["presence_changed"].old_citation and by["presence_changed"].new_citation
    assert "ClOrdID" in by["name_changed"].old_citation
    assert "ClientOrderID" in by["name_changed"].new_citation
    assert report.has_breaking


def test_the_same_pdf_twice_has_no_changes(pdfs) -> None:
    assert diff_pdfs(pdfs[0], pdfs[0], ID).changes == []
    assert diff_pdfs(pdfs[0], pdfs[0], ID, provenance=True).changes == []


def test_message_and_type_changes_and_added_required_field(tmp_path: Path) -> None:
    old = roe_from_pages(read_pdf(_pdf(tmp_path / "a.pdf", V1)), ID)
    other = [r[:] for r in V1]
    other[1][2] = "Price[9]"  # OrderQty becomes a Price: a type change
    other.append(["60", "TransactTime", "UTC", "Y", "When"])  # a new required field
    new = roe_from_pages(read_pdf(_pdf(tmp_path / "b.pdf", other)), ID)
    kinds = {(c.severity, c.kind) for c in diff_roe(old, new).changes}
    assert ("breaking", "type_changed") in kinds and ("breaking", "field_added") in kinds
    gone = roe_from_pages(read_pdf(_pdf(tmp_path / "c.pdf", V1, "7.2 Order Cancel")), ID)
    gone.messages[0].msg_type = "F"
    moved = {(c.severity, c.kind) for c in diff_roe(old, gone).changes}
    assert ("breaking", "message_removed") in moved and ("additive", "message_added") in moved


def test_provenance_flag_reports_moved_citations(tmp_path: Path) -> None:
    old = roe_from_pages(read_pdf(_pdf(tmp_path / "a.pdf", V1)), ID)
    new = roe_from_pages(read_pdf(_pdf(tmp_path / "b.pdf", V1)), ID)
    new.messages[0].refs[0].citation = (
        new.messages[0].refs[0].citation.model_copy(update={"page": 9})
    )
    assert diff_roe(old, new).changes == []
    (moved,) = diff_roe(old, new, provenance=True).changes
    assert moved.kind == "provenance_changed" and moved.severity == "cosmetic"


def test_orchestra_file_round_trip_and_hardened_reader(pdfs, tmp_path: Path) -> None:
    spec = roe_from_pages(read_pdf(pdfs[0]), ID)
    xml = write_roe_orchestra(spec)
    assert looks_like_roe(xml) and not looks_like_roe(b"<a/>")
    back = read_roe_orchestra(xml)
    assert write_roe_orchestra(back) == xml  # nothing is lost that the writer writes
    assert [(m.msg_type, [r.tag for r in m.refs]) for m in back.messages] == [
        ("D", [11, 38, 40, 58, 59])
    ]
    with pytest.raises(RoeReadError, match="not well-formed"):
        read_roe_orchestra(b"<fixr:repository")
    with pytest.raises(RoeReadError, match="nesting"):
        read_roe_orchestra(b"<a>" * 150 + b"</a>" * 150)
    assert diff_roe(back, spec).changes == []


def test_cli_diff_dispatches_on_roe_files_and_tables_diff(pdfs, tmp_path: Path, capsys) -> None:
    a, b = tmp_path / "a.xml", tmp_path / "b.xml"
    for pdf, out in ((pdfs[0], a), (pdfs[1], b)):
        assert main(["tables", str(pdf), "--source-id", ID, "--dict-dir", str(tmp_path / "x"),
                     "--to", "orchestra", "--roe-out", str(out)]) == 0  # fmt: skip
    capsys.readouterr()
    assert main(["diff", str(a), str(b), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"] == {"breaking": 2, "additive": 1, "cosmetic": 1}
    assert all(c["path"].startswith(("Message", "Field")) for c in data["changes"])
    html = tmp_path / "out" / "changes.html"
    assert main(["tables-diff", str(pdfs[0]), str(pdfs[1]), "--source-id", ID, "--html", str(html),
                 "--fail-on-breaking"]) == 2  # fmt: skip
    text = capsys.readouterr().out
    assert "was:" in text and "now:" in text and "4 change(s)" in text
    page = html.read_text(encoding="utf-8")
    assert "Breaking (2)" in page and "<script" not in page
    assert main(["tables-diff", str(pdfs[0]), str(pdfs[0]), "--source-id", ID]) == 0
    assert "No differences." in capsys.readouterr().out
    # a file of one kind against the other kind is refused, not guessed at
    fixture = Path(__file__).parent / "fixtures" / "fixatdl" / "example_broker.xml"
    assert main(["diff", str(a), str(fixture)]) == 1
    assert "cannot compare" in capsys.readouterr().err


def test_byte_identical_output(pdfs) -> None:
    one = changes_html(diff_pdfs(pdfs[0], pdfs[1], ID), "t")
    two = changes_html(diff_pdfs(pdfs[0], pdfs[1], ID), "t")
    assert one == two
    assert diff_pdfs(pdfs[0], pdfs[1], ID).to_json() == diff_pdfs(pdfs[0], pdfs[1], ID).to_json()


def test_watch_writes_the_changes_page_and_the_breaking_count(
    pdfs, tmp_path: Path, monkeypatch
) -> None:
    served = {"body": pdfs[0].read_bytes()}

    def net(url, timeout=60.0, headers=None):
        return 200, "application/pdf", served["body"], {}

    monkeypatch.setattr(corpus, "http_get", net)
    src = {"id": "spec", "url": "https://example.com/spec", "kind": "pdf", "use": "ok"}
    cache = tmp_path / "cache"
    fetch_sources([src], cache)
    served["body"] = pdfs[1].read_bytes()
    (result,) = watch_sources(
        [src], cache, out_root=tmp_path / "out", now=lambda: "2026-12-05T05:00:00Z"
    )
    assert result.status == "changed"
    state = json.loads((cache / "watch.json").read_text(encoding="utf-8"))
    info = state["sources"]["spec"]
    assert info["breaking"] == 2 and info["changes_page"].startswith("spec/changes-")
    page = cache / info["changes_page"]
    assert page.is_file() and "removed from the message" in page.read_text(encoding="utf-8")
    assert state["events"][0]["breaking"] == 2
    assert f'href="{info["changes_page"]}"' in (cache / "watch.html").read_text(encoding="utf-8")
