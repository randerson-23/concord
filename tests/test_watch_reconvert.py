"""Change-watch part 2 (item 18b, D51): re-extract a changed prose spec and report what breaks.

The network is stubbed and the model is replaced by recorded responses: no key, no network.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from test_lint import FIX42, LATEST
from test_pdf import _make_pdf

from concord import corpus
from concord.corpus import fetch_sources
from concord.extract import RecordingBackend, ReplayBackend
from concord.pipeline import convert_source
from concord.watch import Reconvert, watch_sources

SRC = {
    "id": "spec",
    "url": "https://example.test/spec",
    "kind": "pdf",
    "use": "ok",
    "title": "Synthetic spec",
    "publisher": "Acme",
}
_VWAP_LINE, _DARK_LINE = "VWAP wire value is 7", "Dark wire value is 8"
_MAX_LINE, _URG_LINE = "MaxPct is tag 9001", "Urgency is tag 9002"
V1 = _make_pdf([[(72, 720, _VWAP_LINE), (72, 700, _DARK_LINE), (72, 680, _MAX_LINE)]])
V2 = _make_pdf([[(72, 720, _VWAP_LINE), (72, 700, _MAX_LINE), (72, 680, _URG_LINE)]])


def _cite(quote: str) -> dict:
    return {"source_id": "spec", "page": 1, "quote": quote}


def _param(name: str, tag: int, quote: str, required: bool = False) -> dict:
    return {
        "name": name,
        "type": "Int",
        "fix_tag": tag,
        "required": required,
        "citations": [_cite(quote)],
    }


def _record(path: Path, strategies: list[dict]) -> Path:
    path.mkdir(parents=True)
    (path / "page-1.json").write_text(json.dumps({"strategies": strategies}), encoding="utf-8")
    (path / "page-1.usage.json").write_text(
        json.dumps({"input_tokens": 50, "output_tokens": 11}), encoding="utf-8"
    )
    return path


def _vwap(*params: dict) -> dict:
    return {
        "name": "VWAP",
        "wire_value": "7",
        "citations": [_cite("VWAP wire value is 7")],
        "parameters": list(params),
    }


DARK = {"name": "Dark", "wire_value": "8", "citations": [_cite("Dark wire value is 8")]}


class Net:
    def __init__(self) -> None:
        self.reply: tuple[int, str, bytes, dict] = (200, "application/pdf", V1, {})

    def __call__(self, url: str, timeout: float = 60.0, headers: dict | None = None):
        return self.reply


def _world(tmp: Path, monkeypatch):
    net = Net()
    monkeypatch.setattr(corpus, "http_get", net)
    cache, out = tmp / "cache", tmp / "out"
    fetch_sources([SRC], cache)
    sources = tmp / "sources.yaml"
    sources.write_text(yaml.safe_dump({"sources": [SRC]}), encoding="utf-8")
    dicts = tmp / "dicts"
    dicts.mkdir()
    (dicts / "OrchestraFIXLatest.xml").write_text(LATEST, encoding="utf-8")
    (dicts / "OrchestraFIX42.xml").write_text(FIX42, encoding="utf-8")
    rec1 = _record(tmp / "rec1", [_vwap(_param("MaxPct", 9001, "MaxPct is tag 9001")), DARK])
    rec2 = _record(
        tmp / "rec2",
        [
            _vwap(
                _param("MaxPct", 9001, "MaxPct is tag 9001"),
                _param("Urgency", 9002, "Urgency is tag 9002", required=True),
            )
        ],
    )
    # the first conversion is recorded where change-watch will look for it
    convert_source(
        "spec",
        RecordingBackend(ReplayBackend(rec1), out / "spec" / "responses"),
        sources=sources,
        cache_dir=cache,
        out_root=out,
        dict_dir=dicts,
    )
    net.reply = (200, "application/pdf", V2, {})
    return net, cache, out, sources, dicts, rec2


def _go(tmp, monkeypatch, *, factory=None, cap=150_000, reconvert=True):
    _, cache, out, sources, dicts, rec2 = _world(tmp, monkeypatch)
    cfg = None
    if reconvert:
        cfg = Reconvert(
            factory or (lambda sid: ReplayBackend(rec2)),
            sources,
            cap,
            dict_dir=dicts,
        )
    found = watch_sources(
        [SRC], cache, out_root=out, now=lambda: "2026-12-15T05:00:00Z", reconvert=cfg
    )
    return found, cache, out


def test_a_changed_prose_spec_is_reconverted_and_the_breaking_changes_reported(
    tmp_path: Path, monkeypatch
) -> None:
    (r,) = (found := _go(tmp_path, monkeypatch))[0]
    _, cache, out = found
    assert r.status == "changed" and r.detail == "reconverted: 2 breaking, 0 additive"
    pages = sorted(p.name for p in (out / "spec").glob("changes-*.json"))
    assert len(pages) == 1
    report = json.loads((out / "spec" / pages[0]).read_text(encoding="utf-8"))
    kinds = sorted(c["kind"] for c in report["changes"] if c["severity"] == "breaking")
    assert kinds == ["parameter_added_required", "strategy_removed"]
    new = json.loads((out / "spec" / "spec.json").read_text(encoding="utf-8"))
    assert [p["name"] for p in new["strategies"][0]["parameters"]] == ["MaxPct", "Urgency"]
    (old8,) = [p.name for p in (out / "spec" / "history").iterdir()]
    old = json.loads((out / "spec" / "history" / old8 / "spec.json").read_text(encoding="utf-8"))
    assert [s["name"] for s in old["strategies"]] == ["VWAP", "Dark"]
    info = json.loads((cache / "watch.json").read_text(encoding="utf-8"))["sources"]["spec"]
    assert info["breaking"] == 2 and info["additive"] == 0
    assert info["reconvert"]["input_tokens"] == 50 and info["reconvert"]["output_tokens"] == 11
    assert "replayed" in info["reconvert"]["baseline"]
    html = (cache / "watch.html").read_text(encoding="utf-8")
    assert f'href="{info["changes_page"]}"' in html and not info["stale"]


def test_without_reconvert_nothing_is_converted(tmp_path: Path, monkeypatch) -> None:
    (r,), _, out = _go(tmp_path, monkeypatch, reconvert=False)
    assert r.status == "changed" and r.stale  # today's behaviour: stale only
    assert not (out / "spec" / "history").exists()
    assert not list((out / "spec").glob("changes-*"))


def test_a_source_over_the_cap_is_skipped_and_reported(tmp_path: Path, monkeypatch) -> None:
    (r,), _, out = _go(tmp_path, monkeypatch, cap=1)
    assert r.status == "changed" and "reconvert skipped" in r.detail and "cap of 1" in r.detail
    assert not (out / "spec" / "history").exists()  # the old output stays where it was
    assert (
        len(json.loads((out / "spec" / "spec.json").read_text(encoding="utf-8"))["strategies"]) == 2
    )


def test_a_failed_live_run_restores_the_old_output_and_is_not_retried(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []

    def boom(sid: str):
        calls.append(sid)
        raise RuntimeError("no API key found")

    (r,), _, out = _go(tmp_path, monkeypatch, factory=boom)
    assert "reconvert failed: RuntimeError" in r.detail and calls == ["spec"]
    spec = json.loads((out / "spec" / "spec.json").read_text(encoding="utf-8"))
    assert [s["name"] for s in spec["strategies"]] == ["VWAP", "Dark"]  # nothing was lost
    assert not (out / "spec" / "history").exists()


def test_output_is_byte_identical_over_two_runs(tmp_path: Path, monkeypatch) -> None:
    snaps = []
    for n in (1, 2):
        base = tmp_path / f"run{n}"
        base.mkdir()
        _go(base, monkeypatch)
        snaps.append(
            {
                str(p.relative_to(base)).replace(f"run{n}", ""): p.read_bytes()
                for p in sorted(base.rglob("*"))
                if p.name in ("watch.json", "watch.html") or p.name.startswith("changes-")
            }
        )
    names = [sorted(s) for s in snaps]
    assert names[0] == names[1] and names[0]
    assert snaps[0] == snaps[1]
