"""Change-watch, part 1: ``concord corpus watch`` finds which public specs changed (item 18a, D36).

One conditional GET per cached source per run (no retry; D22's blocked checks apply). "Changed"
means the *text* changed: a PDF regenerated with new timestamps is ``restamped`` and does not
alert. A real change moves the old copy to ``history/<old sha256>.<ext>`` and is recorded in
``watch.json``; a ``watch.html`` summarises every source. The network is ``corpus.http_get``,
which tests replace.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

from concord import corpus
from concord.corpus import (
    FETCHABLE_KINDS,
    _check,
    _select,
    doc_path,
    plan_sources,
    text_signature,
)
from concord.diff import diff_specs
from concord.extract import Backend, ReplayBackend
from concord.ir import AlgoSpec
from concord.pdf import PdfError
from concord.pipeline import convert_source
from concord.roe_diff import changes_html, diff_pdfs

DEFAULT_OUT = Path("corpus/out")
GONE = (404, 410)


@dataclass(frozen=True)
class Reconvert:
    """Opt-in settings for re-extracting a changed source (item 18b); spends tokens.

    ``backend_factory(source_id)`` returns the live backend for the new text. The noise guard
    replays the old run's recorded responses with ``replay_factory``.
    """

    backend_factory: Callable[[str], Backend]
    sources: str | Path
    max_input_tokens: int = 150_000
    fix_version: str = "latest"
    dict_dir: str | Path | None = None
    replay_factory: Callable[[Path], Backend] = ReplayBackend


@dataclass(frozen=True)
class WatchResult:
    id: str
    status: str  # changed | restamped | unchanged | blocked | gone | skipped
    detail: str = ""
    stale: bool = False

    def to_text(self) -> str:
        flag = "  [spec.json is stale]" if self.stale else ""
        return f"{self.status:10} {self.id}" + (f"  {self.detail}" if self.detail else "") + flag


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: could not read ({exc}); expected JSON") from exc


def _stale(out_root: Path, sid: str, text_sha: str | None, changed_now: bool) -> bool:
    """True when ``corpus/out/<id>/spec.json`` was made from text that is no longer current."""
    if not (out_root / sid / "spec.json").is_file():
        return False
    info = _json(out_root / sid / "source.json", {})
    used = info.get("text_sha256") if isinstance(info, dict) else None
    if used is None:  # an older output: cannot tell, so trust this run's verdict
        return changed_now
    return used != text_sha


def _changes_page(
    sid: str, target: Path, old_copy: Path, shas: tuple[str, str], info: dict[str, Any], event: dict
) -> None:
    """Diff the rules of engagement of the old and new PDF and write the changes page."""
    try:
        report = diff_pdfs(old_copy, target, sid)
    except (PdfError, ValueError, OSError, KeyError):
        return  # not a tabular spec, or unreadable: the text change alone is reported
    name = f"changes-{shas[0][:8]}-{shas[1][:8]}.html"
    title = f"{sid}: what changed in the rules of engagement"
    (target.parent / name).write_text(changes_html(report, title), encoding="utf-8")
    breaking = len(report.by_severity("breaking"))
    info["changes_page"], info["breaking"] = f"{sid}/{name}", breaking
    event["breaking"] = breaking


def _reconvert(
    entry: dict[str, Any],
    cfg: Reconvert,
    cache: Path,
    out_root: Path,
    old_copy: Path,
    shas: tuple[str, str],
    info: dict[str, Any],
    event: dict[str, Any],
) -> str:
    """Move the old output to history, convert the new text, diff, write the changes page."""
    sid = entry["id"]
    out = out_root / sid
    old8, new8 = shas[0][:8], shas[1][:8]
    hist = out / "history" / old8
    if hist.exists():
        return "reconvert skipped: history already holds this version"
    hist.mkdir(parents=True)
    for child in sorted(out.iterdir()):
        if child.name != "history":
            shutil.move(str(child), str(hist / child.name))
    common: dict[str, Any] = {
        "sources": cfg.sources,
        "cache_dir": cache,
        "out_root": out_root,
        "fix_version": cfg.fix_version,
        "dict_dir": cfg.dict_dir,
    }
    old_spec = AlgoSpec.model_validate_json((hist / "spec.json").read_text(encoding="utf-8"))
    note = "old output (no recorded responses to replay)"
    if (hist / "responses").is_dir() and old_copy.is_file():
        # Noise guard: re-read the old text with the new code from the recorded responses, so the
        # diff shows what the document changed, not what a second live run varied.
        replay = convert_source(
            sid,
            cfg.replay_factory(hist / "responses"),
            document=old_copy,
            out_dir=hist / "replayed",
            **common,
        )
        old_spec = AlgoSpec.model_validate_json(
            (replay.out_dir / "spec.json").read_text(encoding="utf-8")
        )
        note = "old responses replayed through the current code"
    done = convert_source(
        sid, cfg.backend_factory(sid), max_input_tokens=cfg.max_input_tokens, **common
    )
    new_spec = AlgoSpec.model_validate_json((done.out_dir / "spec.json").read_text("utf-8"))
    report = diff_specs(old_spec, new_spec, provenance=True)
    stem = f"changes-{old8}-{new8}"
    title = f"{sid}: what changed ({note})"
    (out / f"{stem}.html").write_text(changes_html(report, title), encoding="utf-8")
    (out / f"{stem}.json").write_text(report.to_json() + "\n", encoding="utf-8")
    total = (
        json.loads((out / "usage.json").read_text(encoding="utf-8")).get("total", {})
        if (out / "usage.json").is_file()
        else {}
    )
    counts = {s: len(report.by_severity(s)) for s in ("breaking", "additive", "cosmetic")}
    info["changes_page"] = os.path.relpath(out / f"{stem}.html", cache).replace(os.sep, "/")
    info.update(counts)
    info["reconvert"] = {
        "input_tokens": total.get("total_input", 0),
        "output_tokens": total.get("output_tokens", 0),
        "review_items": len(done.review),
        "baseline": note,
    }
    event.update(counts)
    event["reconverted"] = True
    return f"reconverted: {counts['breaking']} breaking, {counts['additive']} additive"


def _restore(out: Path, old8: str) -> None:
    """Put the previous output back after a failed conversion, so spec.json is never lost."""
    hist = out / "history" / old8
    if not hist.is_dir():
        return
    for child in list(out.iterdir()):
        if child.name != "history":
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    for child in list(hist.iterdir()):
        shutil.move(str(child), str(out / child.name))
    hist.rmdir()
    if not any((out / "history").iterdir()):
        (out / "history").rmdir()


def _maybe_reconvert(
    entry: dict[str, Any],
    cfg: Reconvert,
    cache: Path,
    out_root: Path,
    target: Path,
    shas: tuple[str, str],
    info: dict[str, Any],
    event: dict[str, Any],
) -> str:
    """Cost guard first, then the conversion; any failure is reported once and never retried."""
    rows = plan_sources([entry], cache)
    estimate = rows[0].tokens if rows else 0
    if estimate > cfg.max_input_tokens:
        event["reconverted"] = False
        return (
            f"reconvert skipped: about {estimate} input tokens, "
            f"over the cap of {cfg.max_input_tokens}"
        )
    old_copy = target.parent / "history" / f"{shas[0]}{target.suffix}"
    try:
        return _reconvert(entry, cfg, cache, out_root, old_copy, shas, info, event)
    except Exception as exc:  # a failed live run must not stop the other sources
        _restore(out_root / entry["id"], shas[0][:8])
        event["reconverted"] = False
        return f"reconvert failed: {type(exc).__name__}: {exc}"


def _state_entry(state: dict[str, Any], sid: str) -> dict[str, Any]:
    return state["sources"].setdefault(sid, {})


def watch_sources(
    sources: list[dict[str, Any]],
    cache: str | Path = corpus.DEFAULT_CACHE,
    ids: list[str] | None = None,
    *,
    out_root: str | Path = DEFAULT_OUT,
    now: Callable[[], str] = _now,
    reconvert: Reconvert | None = None,
) -> list[WatchResult]:
    """Check every eligible cached source once and update ``watch.json`` and ``watch.html``."""
    cache, out_root = Path(cache), Path(out_root)
    state = _json(cache / "watch.json", {"sources": {}, "events": []})
    state.setdefault("sources", {})
    state.setdefault("events", [])
    results: list[WatchResult] = []
    for entry in _select(sources, ids):
        sid = entry["id"]
        target = doc_path(cache, entry)
        meta_path = target.parent / "meta.json"
        if entry.get("use") != "ok" or entry.get("kind") not in FETCHABLE_KINDS:
            results.append(WatchResult(sid, "skipped", f"use: {entry.get('use', 'unset')}"))
            continue
        if not target.is_file():
            results.append(WatchResult(sid, "skipped", "not fetched; run `corpus fetch` first"))
            continue
        meta = _json(meta_path, {})
        old_bytes = target.read_bytes()
        old_sha = hashlib.sha256(old_bytes).hexdigest()
        old_text, old_pages = meta.get("text_sha256"), meta.get("pages")
        if old_text is None:  # fetched before watch existed
            old_text, old_pages = text_signature(entry["kind"], old_bytes)
        cond: dict[str, str] = {}
        if meta.get("etag"):
            cond["If-None-Match"] = meta["etag"]
        if meta.get("last_modified"):
            cond["If-Modified-Since"] = meta["last_modified"]

        at = now()
        status, ctype, body, validators = corpus.http_get(entry["url"], headers=cond or None)
        info = _state_entry(state, sid)
        info["last_checked"] = at
        event: dict[str, Any] | None = None
        detail = ""
        if status == 304:
            outcome = "unchanged"
        elif status in GONE:
            outcome, detail = "gone", f"HTTP {status}"
            event = {"status": "gone", "detail": detail}
        elif (problem := _check(entry["kind"], status, body, ctype)) is not None:
            outcome, detail = "blocked", problem
            event = {"status": "blocked", "detail": problem}
        else:
            new_sha = hashlib.sha256(body).hexdigest()
            new_text, new_pages = text_signature(entry["kind"], body)
            if new_sha == old_sha:
                outcome = "unchanged"
            elif new_text is not None and new_text == old_text:
                outcome = "restamped"
                event = {"status": "restamped", "old_sha256": old_sha, "new_sha256": new_sha}
            else:
                outcome = "changed"
                history = target.parent / "history"
                history.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, history / f"{old_sha}{target.suffix}")
                if meta_path.is_file():
                    shutil.copy2(meta_path, history / f"{old_sha}.meta.json")
                event = {
                    "status": "changed",
                    "old_sha256": old_sha,
                    "new_sha256": new_sha,
                    "old_pages": old_pages,
                    "new_pages": new_pages,
                }
                info["last_changed"] = at
            if outcome in ("changed", "restamped"):
                target.write_bytes(body)
                corpus._write_meta(target.parent, entry, body, at, validators)
                meta = _json(meta_path, {})
                if outcome == "changed" and entry["kind"] == "pdf" and event is not None:
                    old_copy = target.parent / "history" / f"{old_sha}{target.suffix}"
                    _changes_page(sid, target, old_copy, (old_sha, new_sha), info, event)
                if (
                    outcome == "changed"
                    and reconvert is not None
                    and event is not None
                    and (out_root / sid / "spec.json").is_file()
                ):
                    detail = _maybe_reconvert(
                        entry, reconvert, cache, out_root, target, (old_sha, new_sha), info, event
                    )
            elif validators:  # same bytes: keep the freshest validators
                corpus._write_meta(
                    target.parent, entry, body, meta.get("fetched_at", at), validators
                )
        current_text = meta.get("text_sha256") if outcome != "changed" else new_text
        stale = _stale(out_root, sid, current_text or old_text, outcome == "changed")
        info["status"], info["stale"] = outcome, stale
        if event is not None:
            state["events"].append({"id": sid, "at": at, **event})
        results.append(WatchResult(sid, outcome, detail, stale))

    state["sources"] = dict(sorted(state["sources"].items()))
    state["events"].sort(key=lambda e: (e["at"], e["id"], e["status"]))
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "watch.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    (cache / "watch.html").write_text(render_watch(state), encoding="utf-8")
    return results


def render_watch(state: dict[str, Any]) -> str:
    """One row per source: last check, last change, status. No JavaScript; everything escaped."""
    rows = []
    for sid, info in sorted(state.get("sources", {}).items()):
        stale = "stale" if info.get("stale") else ""
        cells = [
            sid,
            info.get("last_checked", "-"),
            info.get("last_changed", "-"),
            info.get("status", "-"),
            stale,
        ]
        page = info.get("changes_page")
        extra = (
            f'<td><a href="{escape(page)}">{info.get("breaking", 0)} breaking</a></td>'
            if page
            else "<td></td>"
        )
        rows.append("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in cells) + extra + "</tr>")
    head = "".join(
        f"<th>{h}</th>"
        for h in ("Source", "Last checked", "Last changed", "Status", "Spec", "Changes")
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Spec watch</title>'
        "<style>body{font:15px system-ui,sans-serif;margin:2rem auto;max-width:70rem}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #888;padding:.3rem .5rem;"
        "text-align:left}</style></head>\n"
        f"<body><h1>Spec watch</h1><table><tr>{head}</tr>\n"
        + "\n".join(rows)
        + "\n</table></body></html>\n"
    )
