"""Diagnosis of an empty result (item 44, D57): one case per verdict, then the app and the CLI."""

from __future__ import annotations

import json
from pathlib import Path

from test_pdf import _make_pdf

from concord.cli import main
from concord.diagnose import diagnose, message, verdict_line
from concord.pdf import Page, read_pdf
from concord.roe_kit import run_kit
from concord.spec_folder import write_spec_folder
from concord.tables import TableReport, extract_fields


def many_fields_pdf(rows: int = 22) -> bytes:
    """A rules-of-engagement page: a field table with ``rows`` rows and no strategy table."""
    cols = (72, 125, 250, 330)
    items: list[tuple[int, int, str]] = [(72, 760, "Alpha Gateway FIX Guide")]
    y = 740
    for cells in [("Tag", "Field Name", "Data Type", "Req'd")] + [
        (str(1000 + n), f"Field{n}", "String", "N") for n in range(rows)
    ]:
        items.extend((x, y, c) for x, c in zip(cols, cells, strict=True))
        y -= 14
    return _make_pdf([items])


def prose_pdf(pages: int = 2) -> bytes:
    line = "The strategy slices the order over the trading day and adapts to volume."
    return _make_pdf(
        [[(72, 760 - 14 * n, f"{line} Line {n} of the guide.") for n in range(30)]] * pages
    )


def _d(path: Path, data: bytes, mode: str = "algo", **kw):
    path.write_bytes(data)
    pages = read_pdf(path)
    return diagnose(pages, extract_fields(pages, "doc"), mode=mode, **kw)


def test_one_case_per_verdict(tmp_path: Path) -> None:
    assert _d(tmp_path / "a.pdf", many_fields_pdf(), strategies=2, parameters=5).verdict == "ok"
    roe = _d(tmp_path / "b.pdf", many_fields_pdf())
    assert roe.verdict == "looks_like_roe" and roe.fields == 22
    assert "it looks like a rules of engagement document" in message(roe)
    prose = _d(tmp_path / "c.pdf", prose_pdf())
    assert prose.verdict == "looks_like_prose" and "live extraction" in message(prose)
    short = _d(tmp_path / "d.pdf", _make_pdf([[(72, 700, "Hello")]]))
    assert short.verdict == "nothing_found" and "Nothing recognisable" in message(short)
    blank = diagnose([Page(1, "", "")], TableReport(), mode="algo")
    assert blank.verdict == "nothing_found" and "no text layer" in message(blank)
    assert "OCR" in message(blank)


def test_roe_mode_is_ok_when_fields_are_found(tmp_path: Path) -> None:
    d = _d(tmp_path / "e.pdf", many_fields_pdf(), mode="roe")
    assert d.verdict == "ok" and message(d) == "Found 22 FIX fields in 1 tables."
    assert _d(tmp_path / "f.pdf", prose_pdf(), mode="roe").verdict == "looks_like_prose"


def test_the_thresholds_are_the_documented_first_guesses(tmp_path: Path) -> None:
    assert _d(tmp_path / "g.pdf", many_fields_pdf(19)).verdict != "looks_like_roe"  # 19 < 20
    assert _d(tmp_path / "h.pdf", many_fields_pdf(20)).verdict == "looks_like_roe"
    assert _d(tmp_path / "i.pdf", prose_pdf(1)).verdict == "nothing_found"  # one page is not enough


def test_diagnosis_json_is_written_by_both_paths_and_the_cli_prints_the_verdict(
    tmp_path: Path, capsys
) -> None:
    pdf = tmp_path / "roe.pdf"
    pdf.write_bytes(many_fields_pdf())
    folder = write_spec_folder(pdf, "roe", tmp_path / "algo")
    assert folder.diagnosis.verdict == "looks_like_roe"
    data = json.loads((tmp_path / "algo" / "diagnosis.json").read_text(encoding="utf-8"))
    assert data["verdict"] == "looks_like_roe" and data["strategy_table"] is False
    kit = run_kit(pdf, tmp_path / "kit", source_id="roe")
    assert kit.diagnosis.verdict == "ok" and (tmp_path / "kit" / "diagnosis.json").is_file()
    assert verdict_line(kit.diagnosis) is None
    main(["tables", str(pdf), "--source-id", "roe", "--to", "spec", "--out", str(tmp_path / "c")])
    assert "looks like a rules of engagement document" in capsys.readouterr().err
    main(["roe", str(pdf), "--out", str(tmp_path / "k2")])
    assert "note:" not in capsys.readouterr().err
