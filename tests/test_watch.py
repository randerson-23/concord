"""`concord corpus watch` (item 18a, D36): the network is stubbed, nothing is fetched."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from test_pdf import _make_pdf

from concord import corpus
from concord.cli import main
from concord.corpus import fetch_sources
from concord.watch import watch_sources

URL = "https://example.com/spec"
V1 = _make_pdf([[(72, 720, "Participation Rate Strategy"), (72, 700, "Max 20 percent.")]])
V1_RESTAMPED = V1 + b"\n% regenerated with a new timestamp\n"  # same text, different bytes
V2 = _make_pdf([[(72, 720, "Participation Rate Strategy"), (72, 700, "Max 25 percent.")]])
CHALLENGE = b"<html><head><title>Just a moment...</title></head></html>"
SRC = {"id": "spec", "url": URL, "kind": "pdf", "use": "ok"}


class Net:
    """A scripted server: the next response, and a record of the request headers."""

    def __init__(self) -> None:
        self.reply: tuple[int, str, bytes, dict] = (200, "application/pdf", V1, {"etag": '"v1"'})
        self.seen: list[dict | None] = []

    def __call__(self, url: str, timeout: float = 60.0, headers: dict | None = None):
        self.seen.append(headers)
        return self.reply


@pytest.fixture
def net(monkeypatch) -> Net:
    fake = Net()
    monkeypatch.setattr(corpus, "http_get", fake)
    return fake


@pytest.fixture
def cache(tmp_path: Path, net: Net) -> Path:
    c = tmp_path / "cache"
    fetch_sources([SRC], c)  # V1 with ETag "v1" is now cached
    net.seen.clear()
    return c


def _watch(cache: Path, tmp_path: Path, at: str = "2026-12-01T05:00:00Z"):
    return watch_sources([SRC], cache, out_root=tmp_path / "out", now=lambda: at)


def _state(cache: Path) -> dict:
    return json.loads((cache / "watch.json").read_text(encoding="utf-8"))


def test_fetch_stores_validators_and_text_hash(cache: Path) -> None:
    meta = json.loads((cache / "spec" / "meta.json").read_text(encoding="utf-8"))
    assert meta["etag"] == '"v1"' and meta["pages"] == 1 and len(meta["text_sha256"]) == 64


def test_conditional_headers_are_sent_and_a_304_is_unchanged(cache, net, tmp_path) -> None:
    net.reply = (304, "", b"", {})
    (r,) = _watch(cache, tmp_path)
    assert r.status == "unchanged" and net.seen == [{"If-None-Match": '"v1"'}]
    assert _state(cache)["events"] == []


def test_new_bytes_with_the_same_text_are_restamped_without_history(cache, net, tmp_path) -> None:
    net.reply = (200, "application/pdf", V1_RESTAMPED, {})
    (r,) = _watch(cache, tmp_path)
    assert r.status == "restamped"
    assert (cache / "spec" / "doc.pdf").read_bytes() == V1_RESTAMPED  # new bytes kept
    assert not (cache / "spec" / "history").exists()
    events = _state(cache)["events"]
    assert [e["status"] for e in events] == ["restamped"]
    assert "last_changed" not in _state(cache)["sources"]["spec"]


def test_changed_text_moves_the_old_copy_to_history_and_records_an_event(
    cache, net, tmp_path
) -> None:
    old = json.loads((cache / "spec" / "meta.json").read_text(encoding="utf-8"))["sha256"]
    net.reply = (200, "application/pdf", V2, {"etag": '"v2"'})
    (r,) = _watch(cache, tmp_path)
    assert r.status == "changed"
    assert (cache / "spec" / "doc.pdf").read_bytes() == V2
    assert (cache / "spec" / "history" / f"{old}.pdf").read_bytes() == V1
    assert (cache / "spec" / "history" / f"{old}.meta.json").is_file()
    (event,) = _state(cache)["events"]
    assert event["status"] == "changed" and event["old_sha256"] == old
    assert event["old_pages"] == event["new_pages"] == 1 and event["id"] == "spec"
    assert json.loads((cache / "spec" / "meta.json").read_text(encoding="utf-8"))["etag"] == '"v2"'
    html = (cache / "watch.html").read_text(encoding="utf-8")
    assert "<td>spec</td>" in html and "<td>changed</td>" in html and "<script" not in html


def test_blocked_and_gone_leave_the_cache_untouched(cache, net, tmp_path) -> None:
    before = (
        (cache / "spec" / "doc.pdf").read_bytes(),
        (cache / "spec" / "meta.json").read_text(encoding="utf-8"),
    )
    for reply, want in [
        ((403, "text/html", b"", {}), "blocked"),
        ((200, "application/pdf", CHALLENGE, {}), "blocked"),
        ((404, "text/html", b"", {}), "gone"),
    ]:
        net.reply = reply
        (r,) = _watch(cache, tmp_path)
        assert r.status == want
    after = (
        (cache / "spec" / "doc.pdf").read_bytes(),
        (cache / "spec" / "meta.json").read_text(encoding="utf-8"),
    )
    assert before == after and not (cache / "spec" / "history").exists()


def test_twice_with_the_same_stub_is_byte_identical(cache, net, tmp_path) -> None:
    net.reply = (200, "application/pdf", V2, {"etag": '"v2"'})
    assert _watch(cache, tmp_path)[0].status == "changed"
    (r,) = _watch(cache, tmp_path)  # the server still serves V2: nothing new
    assert r.status == "unchanged"
    first = {n: (cache / n).read_bytes() for n in ("watch.json", "watch.html")}
    (r,) = _watch(cache, tmp_path)  # and again, with the same injected time
    assert r.status == "unchanged"
    assert first == {n: (cache / n).read_bytes() for n in ("watch.json", "watch.html")}
    assert [e["status"] for e in _state(cache)["events"]] == ["changed"]  # no duplicate events


def test_a_converted_spec_is_marked_stale_until_it_is_rebuilt(cache, net, tmp_path) -> None:
    out = tmp_path / "out" / "spec"
    out.mkdir(parents=True)
    (out / "spec.json").write_text("{}", encoding="utf-8")
    meta = json.loads((cache / "spec" / "meta.json").read_text(encoding="utf-8"))
    (out / "source.json").write_text(
        json.dumps({"text_sha256": meta["text_sha256"]}), encoding="utf-8"
    )
    net.reply = (304, "", b"", {})
    assert _watch(cache, tmp_path)[0].stale is False  # built from the current text
    net.reply = (200, "application/pdf", V2, {})
    (r,) = _watch(cache, tmp_path)
    assert r.status == "changed" and r.stale and "[spec.json is stale]" in r.to_text()
    assert _state(cache)["sources"]["spec"]["stale"] is True


def test_skips_and_the_cli(tmp_path: Path, net: Net, capsys) -> None:
    sources = tmp_path / "sources.yaml"
    sources.write_text(
        yaml.safe_dump(
            {
                "sources": [
                    SRC,
                    {"id": "nofetch", "url": URL, "kind": "pdf", "use": "ok"},
                    {"id": "closed", "url": URL, "kind": "pdf", "use": "restricted"},
                ]
            }
        ),
        encoding="utf-8",
    )
    cache = tmp_path / "cache"
    fetch_sources([SRC], cache)
    net.seen.clear()
    net.reply = (304, "", b"", {})
    args = ["corpus", "watch", "--sources", str(sources), "--cache-dir", str(cache)]
    assert main([*args, "--out-dir", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert "unchanged  spec" in out and "skipped    nofetch" in out and "skipped    closed" in out
    assert len(net.seen) == 1  # one request, for the one eligible cached source
