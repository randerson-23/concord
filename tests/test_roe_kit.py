"""The local kit `concord roe` (item 35, D43): all outputs, the no-network guard, determinism."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest
from test_lint import LATEST
from test_roe_diff import V1, V2, _pdf
from test_tables import _two_message_pdf

from concord import roe_kit
from concord.cli import main
from concord.roe_kit import NetworkBlockedError, no_network, run_kit

EXPECTED = {"fields.json", "audit.html", "roe.xml", "summary.txt", "site/index.html",
            "site/fields.html", "site/codesets.html", "site/style.css",
            "site/messages/newordersingle.html"}  # fmt: skip


def _files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_all_outputs_and_the_summary_counts(tmp_path: Path, no_dictionary: Path) -> None:
    pdf = _pdf(tmp_path / "Acme Spec v1.pdf", V1)
    result = run_kit(pdf, tmp_path / "out")
    got = _files(tmp_path / "out")
    assert set(got) >= EXPECTED and "changes.html" not in got
    data = json.loads(got["fields.json"])
    summary = got["summary.txt"].decode()
    assert f"fields: {data['summary']['facts']}" in summary and data["summary"]["facts"] == 5
    assert "source: Acme Spec v1.pdf (id acme-spec-v1)" in summary  # default id: the slugified stem
    assert "messages: 1, field definitions: 5" in summary
    assert summary.rstrip().endswith("No network access was made.")
    assert "dictionary audit skipped" in summary and "concord dict fetch" in summary
    assert result.summary == summary.rstrip("\n") and result.breaking is None


def test_old_adds_the_changes_page(tmp_path: Path, no_dictionary: Path) -> None:
    old = _pdf(tmp_path / "v1.pdf", V1)
    new = _pdf(tmp_path / "v2.pdf", V2)
    result = run_kit(new, tmp_path / "out", source_id="doc", old=old)
    page = (tmp_path / "out" / "changes.html").read_text(encoding="utf-8")
    assert "Breaking (2)" in page and "removed from the message" in page
    assert result.breaking == 2 and "changes against v1.pdf: 4 total, 2 breaking" in result.summary


def test_a_dictionary_from_dict_dir_is_used_and_noted(tmp_path: Path) -> None:
    d = tmp_path / "dicts"
    d.mkdir()
    (d / "OrchestraFIXLatest.xml").write_text(LATEST, encoding="utf-8")
    result = run_kit(_pdf(tmp_path / "a.pdf", V1), tmp_path / "out", dict_dir=str(d))
    assert "FIX dictionary: loaded" in result.summary
    result = run_kit(_pdf(tmp_path / "b.pdf", V1), tmp_path / "o2", dict_dir=str(tmp_path / "none"))
    assert "dictionary audit skipped" in result.summary and "not found" in result.summary


def test_the_guard_blocks_every_way_to_connect_and_is_restored() -> None:
    original = (socket.create_connection, socket.socket.connect, socket.getaddrinfo)
    with no_network():
        for call in (
            lambda: socket.create_connection(("127.0.0.1", 9)),
            lambda: socket.socket().connect(("127.0.0.1", 9)),
            lambda: socket.getaddrinfo("example.com", 80),
        ):
            with pytest.raises(NetworkBlockedError, match="runs entirely on this machine"):
                call()
    assert (socket.create_connection, socket.socket.connect, socket.getaddrinfo) == original


def test_a_connection_attempt_inside_the_command_fails_clearly(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    def leaky(*args, **kwargs):
        socket.create_connection(("127.0.0.1", 9))  # something phones home

    monkeypatch.setattr(roe_kit, "build_roe", leaky)
    pdf = _pdf(tmp_path / "a.pdf", V1)
    with pytest.raises(NetworkBlockedError):
        run_kit(pdf, tmp_path / "out")
    assert main(["roe", str(pdf), "--out", str(tmp_path / "out2")]) == 1
    assert "network connection was attempted" in capsys.readouterr().err
    assert not (tmp_path / "out2" / "summary.txt").exists()  # nothing half-written
    assert socket.create_connection is not roe_kit._blocked  # the guard was lifted again


def test_a_normal_run_attempts_no_connection(tmp_path: Path, monkeypatch) -> None:
    attempts: list[str] = []
    real = roe_kit._blocked

    def spy(*args, **kwargs):
        attempts.append("attempt")
        return real(*args, **kwargs)

    monkeypatch.setattr(roe_kit, "_blocked", spy)
    run_kit(_two_message_pdf(tmp_path), tmp_path / "out")
    assert attempts == []


def test_output_is_byte_identical_over_two_runs(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "a.pdf", V1)
    old = _pdf(tmp_path / "old.pdf", V2)
    run_kit(pdf, tmp_path / "one", old=old)
    run_kit(pdf, tmp_path / "two", old=old)
    assert _files(tmp_path / "one") == _files(tmp_path / "two")


def test_cli_prints_the_summary(tmp_path: Path, capsys) -> None:
    pdf = _pdf(tmp_path / "a.pdf", V1)
    assert main(["roe", str(pdf), "--out", str(tmp_path / "o"), "--source-id", "mine"]) == 0
    out = capsys.readouterr().out
    assert "(id mine)" in out and "No network access was made." in out and "wrote 10 files" in out
