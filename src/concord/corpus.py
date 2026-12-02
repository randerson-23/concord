"""Corpus pipeline, part 1: fetch the public sources and plan the extraction (item 25a, D22).

``fetch`` reads ``corpus/sources.yaml`` and downloads only entries marked ``use: ok`` whose
kind is ``pdf`` or ``html`` into the git-ignored ``corpus/cache/<id>/`` (hard rule 2: nothing
is written into the repo outside the cache). One request per source per run, no retry, no
header tricks: a refusal or a bot-challenge page is reported as ``blocked`` and skipped.
``plan`` sizes what was fetched and estimates the extraction cost.

The network sits behind one function, :func:`http_get`, so tests replace it. Change detection
(``concord corpus watch``) is in :mod:`concord.watch`.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import yaml

DEFAULT_SOURCES = Path("corpus/sources.yaml")
DEFAULT_CACHE = Path("corpus/cache")
USER_AGENT = "concord-corpus-fetch/0.1"
FETCHABLE_KINDS = ("pdf", "html")
TOKEN_CHARS = 4  # the rough chars-per-token used for estimates; stated as an estimate
_CHALLENGE = re.compile(
    r"<title>[^<]*(attention required|just a moment|access denied|pardon our interruption|"
    r"request unsuccessful|are you a robot)[^<]*</title>",
    re.I,
)


class CorpusError(ValueError):
    """A bad corpus request, such as an unknown source id."""


def _validators(headers: Any) -> dict[str, str]:
    """The cache validators of a response, with lower-case names."""
    got = {k.lower(): v for k, v in headers.items()} if headers else {}
    return {k: got[k] for k in ("etag", "last-modified") if k in got}


def http_get(
    url: str, timeout: float = 60.0, headers: dict[str, str] | None = None
) -> tuple[int, str, bytes, dict[str, str]]:
    """One GET: (status, content type, body, validators). The only place the network is touched.

    ``headers`` adds request headers (``If-None-Match``, ``If-Modified-Since``); the validators
    returned are the response's ``etag`` and ``last-modified`` when it sent them.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, ctype, resp.read(), _validators(resp.headers)
    except urllib.error.HTTPError as exc:
        ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
        return exc.code, ctype, b"", _validators(exc.headers)
    except (urllib.error.URLError, OSError) as exc:
        # A refused tunnel, a DNS failure or a timeout: status 0, the reason in the type slot,
        # so the caller reports the source as blocked and carries on (D22).
        return 0, str(getattr(exc, "reason", exc)), b"", {}


@dataclass(frozen=True)
class FetchResult:
    id: str
    status: str  # fetched | cached | blocked | skipped
    detail: str = ""

    def to_text(self) -> str:
        return f"{self.status:8} {self.id}" + (f"  {self.detail}" if self.detail else "")


def load_sources(path: str | Path = DEFAULT_SOURCES) -> list[dict[str, Any]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    sources = (data or {}).get("sources")
    if not isinstance(sources, list):
        raise CorpusError(f"{path}: expected a top-level 'sources' list")
    return sources


def _select(sources: list[dict[str, Any]], ids: list[str] | None) -> list[dict[str, Any]]:
    if not ids:
        return sources
    known = {s["id"] for s in sources}
    missing = [i for i in ids if i not in known]
    if missing:
        raise CorpusError(f"unknown source id(s) {missing}; expected ids from the sources file")
    return [s for s in sources if s["id"] in ids]


def doc_path(cache: Path, entry: dict[str, Any]) -> Path:
    return cache / entry["id"] / f"doc.{'pdf' if entry['kind'] == 'pdf' else 'html'}"


def _check(kind: str, status: int, body: bytes, note: str = "") -> str | None:
    """Why a response is unusable, or None when it is the document we asked for."""
    if status == 0:
        return f"network error ({note})" if note else "network error"
    if status != 200:
        return f"HTTP {status}"
    if not body:
        return "empty response"
    if kind == "pdf":
        return None if body.startswith(b"%PDF") else "response is not a PDF (bot challenge?)"
    text = body[:200_000].decode("utf-8", errors="replace")
    if _CHALLENGE.search(text):
        return "bot-challenge page"
    return None


def text_signature(kind: str, body: bytes) -> tuple[str | None, int | None]:
    """(sha256 of the normalised text, page count) of a document; (None, None) if unreadable.

    Text, not bytes: a PDF regenerated with new timestamps has the same signature. PDFs use pypdf's
    plain text per page; HTML uses the same parser as ``plan``. Whitespace is collapsed.
    """
    try:
        if kind == "pdf":
            import io

            from pypdf import PdfReader

            from concord.pdf import normalize

            reader = PdfReader(io.BytesIO(body))
            pages = [normalize(p.extract_text() or "") for p in reader.pages]
            text = "\n".join(pages)
            count: int | None = len(pages)
        else:
            parser = _Text()
            parser.feed(body.decode("utf-8", errors="replace"))
            text, count = " ".join(parser.parts), None
    except Exception:  # an unreadable document has no signature; callers treat that as unknown
        return None, None
    collapsed = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha256(collapsed.encode("utf-8")).hexdigest(), count


def _write_meta(
    directory: Path,
    entry: dict[str, Any],
    body: bytes,
    fetched_at: str,
    validators: dict[str, str] | None = None,
) -> None:
    text_sha, pages = text_signature(entry["kind"], body)
    meta: dict[str, Any] = {
        "id": entry["id"],
        "url": entry["url"],
        "kind": entry["kind"],
        "fetched_at": fetched_at,
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body),
        "text_sha256": text_sha,
        "pages": pages,
    }
    for key, name in (("etag", "etag"), ("last-modified", "last_modified")):
        if validators and key in validators:
            meta[name] = validators[key]
    (directory / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def fetch_sources(
    sources: list[dict[str, Any]],
    cache: str | Path = DEFAULT_CACHE,
    ids: list[str] | None = None,
) -> list[FetchResult]:
    """Fetch every eligible source once; reuse the cache when the document is already there."""
    cache = Path(cache)
    results: list[FetchResult] = []
    for entry in _select(sources, ids):
        sid = entry["id"]
        if entry.get("use") != "ok" or entry.get("kind") not in FETCHABLE_KINDS:
            reason = f"use: {entry.get('use', 'unset')}, kind: {entry.get('kind')}"
            results.append(FetchResult(sid, "skipped", reason))
            continue
        target = doc_path(cache, entry)
        if target.is_file():
            if not (target.parent / "meta.json").is_file():  # fetched before meta existed
                stamp = datetime.fromtimestamp(target.stat().st_mtime, UTC).isoformat()
                _write_meta(target.parent, entry, target.read_bytes(), stamp)
            results.append(FetchResult(sid, "cached"))
            continue
        status, content_type, body, validators = http_get(entry["url"])
        problem = _check(entry["kind"], status, body, content_type)
        if problem:
            results.append(FetchResult(sid, "blocked", problem))
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        _write_meta(target.parent, entry, body, stamp, validators)
        results.append(FetchResult(sid, "fetched", f"{len(body)} bytes"))
    return results


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


@dataclass(frozen=True)
class PlanRow:
    id: str
    kind: str
    units: str  # "12 pages" or "- (html)"
    chars: int
    tokens: int


def plan_sources(
    sources: list[dict[str, Any]],
    cache: str | Path = DEFAULT_CACHE,
    ids: list[str] | None = None,
) -> list[PlanRow]:
    """Size every cached source: pages (PDF) or text length (HTML), and estimated tokens."""
    from concord.pdf import read_pdf

    cache = Path(cache)
    rows: list[PlanRow] = []
    for entry in _select(sources, ids):
        if entry.get("kind") not in FETCHABLE_KINDS:
            continue
        path = doc_path(cache, entry)
        if not path.is_file():
            continue
        if entry["kind"] == "pdf":
            pages = read_pdf(path)
            chars = sum(len(p.text) for p in pages)
            units = f"{len(pages)} pages"
        else:
            parser = _Text()
            parser.feed(path.read_text(encoding="utf-8", errors="replace"))
            chars = len(re.sub(r"\s+", " ", " ".join(parser.parts)).strip())
            units = "html"
        rows.append(PlanRow(entry["id"], entry["kind"], units, chars, chars // TOKEN_CHARS))
    return rows


def plan_text(rows: list[PlanRow], price_per_mtok: float | None = None) -> str:
    if not rows:
        return "no fetched sources; run `concord corpus fetch` first"
    width = max(len(r.id) for r in rows)
    lines = [f"{'source':{width}}  {'kind':4}  {'size':>10}  {'chars':>9}  {'~tokens':>8}"]
    for r in rows:
        lines.append(f"{r.id:{width}}  {r.kind:4}  {r.units:>10}  {r.chars:>9}  {r.tokens:>8}")
    tokens = sum(r.tokens for r in rows)
    lines.append(
        f"{'total':{width}}  {'':4}  {'':>10}  {sum(r.chars for r in rows):>9}  {tokens:>8}"
    )
    lines.append(f"(~tokens is an estimate: characters / {TOKEN_CHARS})")
    if price_per_mtok is not None:
        lines.append(
            f"estimated input cost at {price_per_mtok} per million tokens: "
            f"{tokens / 1_000_000 * price_per_mtok:.2f}"
        )
    return "\n".join(lines)
