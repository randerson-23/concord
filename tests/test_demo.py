"""`concord demo saxo` (item 40, D53): a synthetic Saxo-shaped pair with recorded responses."""

from __future__ import annotations

import json
import re
import socket
from pathlib import Path

import pytest
from test_lint import LATEST
from test_pdf import _make_pdf
from test_tables_spec import PAGE

from concord import demo
from concord.cli import main
from concord.demo import DemoInputs, DemoMissing, build_demo
from concord.review import card_ids
from concord.roe_kit import NetworkBlockedError

GUIDE_LINE = "Start sets when VWAP begins trading"
LOC = "Strategy[@name='VWAP']/Parameter[@name='StartTime']"
CARD = card_ids([{"location": LOC, "reason": "merge_suggested", "page": None}])[0]


def _responses(directory: Path, body: dict, usage: dict) -> Path:
    directory.mkdir(parents=True)
    (directory / "page-1.json").write_text(json.dumps(body), encoding="utf-8")
    (directory / "page-1.usage.json").write_text(json.dumps(usage), encoding="utf-8")
    return directory


@pytest.fixture
def inputs(tmp_path: Path) -> DemoInputs:
    tags = tmp_path / "tags.html"
    tags.write_text(PAGE, encoding="utf-8")
    guide = tmp_path / "guide.pdf"
    guide.write_bytes(_make_pdf([[(72, 700, GUIDE_LINE)]]))
    cite = {"source_id": "guide", "page": 1, "quote": GUIDE_LINE}
    guide_rec = _responses(
        tmp_path / "rec-guide",
        {
            "strategies": [
                {
                    "name": "VWAP",
                    "citations": [cite],
                    "parameters": [
                        {"name": "Start", "type": "String", "citations": [cite], "description": "d"}
                    ],
                }
            ]
        },
        {"input_tokens": 1000, "output_tokens": 100},
    )
    pair = {"extra": "Start", "tag": 5001, "reason": "both are the start", "confidence": "high"}
    suggest_rec = _responses(
        tmp_path / "rec-suggest", {"pairs": [pair]}, {"input_tokens": 500, "output_tokens": 50}
    )
    decisions = tmp_path / "decisions.json"
    decisions.write_text(
        json.dumps({CARD: {"decision": "accept", "reviewer": "r", "at": "2026-12-17"}}),
        encoding="utf-8",
    )
    dicts = tmp_path / "dicts"
    dicts.mkdir()
    (dicts / "OrchestraFIXLatest.xml").write_text(LATEST, encoding="utf-8")
    return DemoInputs(
        provider="Acme",
        tags_id="tags",
        tags_doc=tags,
        guide_id="guide",
        guide_doc=guide,
        guide_responses=guide_rec,
        suggest_responses=suggest_rec,
        decisions=decisions,
        dict_dir=dicts,
    )


def test_demo_links_resolve_and_numbers_match_the_outputs(inputs: DemoInputs, tmp_path) -> None:
    out = tmp_path / "demo"
    facts = build_demo(out, inputs)
    page = (out / "index.html").read_text(encoding="utf-8")
    for href in re.findall(r'href="([^"]+)"', page):
        assert (out / href).is_file(), href
    assert facts["suggested"] == 1 and facts["accepted"] == 1 and facts["suggestions_dropped"] == 0
    assert facts["tokens_in"] == 1500 and facts["tokens_out"] == 150
    assert facts["cost_usd"] == round(1500 * 4 / 1e6 + 150 * 20 / 1e6, 2)
    spec = json.loads((out / "merge" / "spec.json").read_text(encoding="utf-8"))
    vwap = next(s for s in spec["strategies"] if s["name"] == "VWAP")
    start = next(p for p in vwap["parameters"] if p["name"] == "StartTime")
    assert start["review"]["decision"] == "accepted" and start["description"] == "d"
    assert {c["source_id"] for c in start["citations"]} == {"tags", "guide"}
    assert f"{facts['table_strategies']} strategies" in page and "1 suggestions accepted" in page
    assert json.loads((out / "demo.json").read_text(encoding="utf-8")) == facts
    assert (out / "merge" / "strategies.xml").is_file() and (out / "lint.txt").is_file()


def test_demo_runs_inside_the_no_network_guard(inputs: DemoInputs, tmp_path, monkeypatch) -> None:
    real = demo.merge_specs
    seen: list[str] = []

    def probing(base, extra):
        with pytest.raises(NetworkBlockedError):
            socket.create_connection(("127.0.0.1", 9))
        seen.append("blocked")
        return real(base, extra)

    monkeypatch.setattr(demo, "merge_specs", probing)
    build_demo(tmp_path / "demo", inputs)
    assert seen == ["blocked"]
    socket.getaddrinfo("localhost", 80)  # and the guard is lifted afterwards


def test_output_is_byte_identical_over_two_runs(inputs: DemoInputs, tmp_path) -> None:
    for n in (1, 2):
        build_demo(tmp_path / f"d{n}", inputs)
    a = {
        p.relative_to(tmp_path / "d1"): p.read_bytes()
        for p in (tmp_path / "d1").rglob("*")
        if p.is_file()
    }
    b = {
        p.relative_to(tmp_path / "d2"): p.read_bytes()
        for p in (tmp_path / "d2").rglob("*")
        if p.is_file()
    }
    assert a == b and a


def test_missing_recordings_exit_2_with_the_commands(tmp_path: Path, capsys) -> None:
    cache = tmp_path / "cache"
    rc = main(
        ["demo", "saxo", "--out", str(tmp_path / "o"), "--cache-dir", str(cache),
         "--decisions", str(tmp_path / "none.json")]
    )  # fmt: skip
    err = capsys.readouterr().err
    assert rc == 2 and "missing:" in err
    assert "concord corpus fetch saxo-algo-order-fix-tags saxotraderpro-algoguide" in err
    assert "--record" in err and "CONCORD_ANTHROPIC_API_KEY" in err
    assert not (tmp_path / "o" / "index.html").exists()
    with pytest.raises(DemoMissing):
        demo.check_inputs(demo.default_inputs(cache, tmp_path / "none.json"))
