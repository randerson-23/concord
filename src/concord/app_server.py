"""``concord app``: a local page where you pick a PDF and get the converted spec (item 43, D56).

Like the review server (D33), all behaviour is in :func:`handle`, a pure function of the request, so
tests need no sockets; the ``http.server`` class is a thin wrapper. It binds 127.0.0.1 only, checks
the Host header (DNS rebinding), requires a random token, and serves nothing outside its root
folder. Uploads are capped at 50 MiB. The conversion runs inside the no-network guard (D43) with
the same functions the command line calls, so nothing leaves the machine. No JavaScript, stdlib
only.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import re
import secrets
import shutil
import threading
from collections.abc import Mapping
from email.parser import BytesParser
from email.policy import default as email_policy
from email.utils import collapse_rfc2231_value
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from concord.check import run_check
from concord.diagnose import Diagnosis, message
from concord.diagnose import write as write_diagnosis
from concord.diff import diff_specs
from concord.diff_html import render_diff
from concord.doctor import doctor_bytes
from concord.doctor import to_html as doctor_html
from concord.doctor import to_json as doctor_json
from concord.fixatdl import FixatdlError, read_fixatdl
from concord.fixdict import dictionary_path
from concord.roe_kit import no_network, run_kit
from concord.site import STYLE_CSS, slugify
from concord.spec_folder import combine_documents, write_merged, write_spec_folder

MAX_UPLOAD = 50 * 1024 * 1024
KINDS = {
    "algo": "Broker algo spec",
    "roe": "Rules of engagement",
    "check": "Check a FIXatdl against this PDF",
}
LABELS = {**KINDS, "doctor": "FIXatdl health check", "diff": "FIXatdl comparison"}
CONVERT_KINDS = ("algo", "roe")  # the kinds a saved PDF can be converted to again
VERDICTS = {
    "ok": "",
    "looks_like_roe": "Looks like rules of engagement",
    "looks_like_prose": "Looks like a prose guide",
    "outline": "Strategy outline read (needs the tag table)",
    "nothing_found": "Nothing recognisable found",
}
COOKIE = "concord_token"
_DIR = re.compile(r"^[a-z0-9][a-z0-9-]*-[0-9]+$")
Response = tuple[int, dict[str, str], bytes]
_WORK = threading.Lock()


def _text(status: int, message: str) -> Response:
    return status, {"Content-Type": "text/plain; charset=utf-8"}, (message + "\n").encode()


def _html(status: int, body: str, extra: dict[str, str] | None = None) -> Response:
    head = {"Content-Type": "text/html; charset=utf-8", **(extra or {})}
    return status, head, body.encode("utf-8")


def _shell(title: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title><link rel="stylesheet" href="/style.css"></head>'
        f"<body><main><h1>{escape(title)}</h1>{body}</main></body></html>\n"
    )


def _conversions(root: Path) -> list[tuple[str, dict[str, Any]]]:
    out = []
    if root.is_dir():
        for d in sorted(p for p in root.iterdir() if p.is_dir() and _DIR.match(p.name)):
            try:
                meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(meta, dict):
                out.append((d.name, meta))
    return out


def _dictionary_note() -> str:
    """Whether the FIX dictionary (standard tag names and types) can be found (D58)."""
    if dictionary_path("latest").is_file():
        return "FIX dictionary: found."
    return "FIX dictionary: not found (run <code>uv run concord dict fetch</code> once)."


def _verdict_note(meta: dict[str, Any]) -> str:
    text = VERDICTS.get(str(meta.get("verdict")), "")
    return f" {escape(text)}." if text else ""


def _index(root: Path, token: str) -> Response:
    t = quote(token)
    rows = []
    for name, meta in _conversions(root):
        shown = escape(str(meta.get("name")))
        page = escape(str(meta.get("page") or "site/index.html"))
        link = f'<a href="/out/{escape(name)}/{page}?t={t}">{shown}</a>'
        kind = LABELS.get(str(meta.get("kind")), "")
        rows.append(
            f"<li>{link} <small>{escape(kind)}. {escape(str(meta.get('summary', '')))}."
            f"{_verdict_note(meta)}</small></li>"
        )
    choices = "".join(
        f'<label><input type="radio" name="kind" value="{k}"{" checked" if k == "algo" else ""}> '
        f"{escape(v)}</label><br>"
        for k, v in KINDS.items()
    )
    body = (
        f'<form method="post" action="/convert?t={t}" enctype="multipart/form-data">'
        '<p><input type="file" name="file" accept=".pdf,application/pdf,.html,.htm,text/html" '
        "multiple required></p>"
        "<p><label>Prose guide (PDF), to merge onto the tag table above: "
        '<input type="file" name="guide" accept=".pdf,application/pdf"></label></p>'
        '<p><label>Broker or spec name (optional): <input type="text" name="name"></label></p>'
        "<p><label>FIXatdl file, only to check it against the PDF: "
        '<input type="file" name="atdl" accept=".xml,application/xml,text/xml"></label></p>'
        f'<p>{choices}</p><p><button type="submit">Convert</button></p></form>'
        "<h2>FIXatdl files (no PDF)</h2>"
        f'<form method="post" action="/fixatdl?t={t}" enctype="multipart/form-data">'
        '<p><label><input type="radio" name="mode" value="doctor" checked> '
        "Health-check a FIXatdl</label><br>"
        '<input type="file" name="file" accept=".xml,application/xml,text/xml"></p>'
        '<p><label><input type="radio" name="mode" value="diff"> '
        "Compare two versions</label><br>"
        '<label>Old <input type="file" name="old" accept=".xml,application/xml,text/xml"></label> '
        '<label>New <input type="file" name="new" accept=".xml,application/xml,text/xml"></label>'
        '</p><p><button type="submit">Run</button></p></form>'
        "<p>Everything runs on this computer. Nothing is sent anywhere.</p>"
        f"<p>{_dictionary_note()}</p>"
        "<h2>Earlier conversions</h2>"
        + (f"<ul>{''.join(rows)}</ul>" if rows else "<p>None yet.</p>")
    )
    return _html(200, _shell("Concord: convert a specification", body))


def _parts(headers: Mapping[str, str], body: bytes) -> list[tuple[str, str | None, bytes]]:
    """Every part of a multipart/form-data body, in order, as ``(name, filename, bytes)``."""
    ctype = headers.get("content-type", "")
    if not ctype.lower().startswith("multipart/form-data") or "boundary=" not in ctype:
        raise ValueError("Content-Type: expected multipart/form-data with a boundary")
    msg = BytesParser(policy=email_policy).parsebytes(
        b"Content-Type: "
        + ctype.encode("latin-1", "replace")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )
    parts: list[tuple[str, str | None, bytes]] = []
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if isinstance(name, str):
            data = part.get_payload(decode=True) or b""
            raw = part.get_param("filename", header="content-disposition")
            # the raw name, folders and all: get_filename() would hide a path from the check
            parts.append((name, collapse_rfc2231_value(raw) if raw is not None else None, data))
    return parts


def _multipart(headers: Mapping[str, str], body: bytes) -> dict[str, tuple[str | None, bytes]]:
    """Fields of a multipart/form-data body as ``{name: (filename, bytes)}`` (the last wins)."""
    return {name: (filename, data) for name, filename, data in _parts(headers, body)}


def _safe_name(filename: str | None) -> str:
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError("file: expected a plain file name without folders or '..'")
    return filename


def _new_folder(root: Path, slug: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        folder = root / f"{slug}-{n}"
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1


def _process(
    root: Path,
    token: str,
    name: str,
    data: bytes,
    kind: str,
    broker: str = "",
    found: str = "pdf",
) -> Response:
    """Convert saved PDF or HTML bytes into a new folder and redirect to its result page."""
    slug = (slugify(broker) if broker else slugify(Path(name).stem)) or "document"
    folder = _new_folder(root, slug)
    pdf = folder / ("source.html" if found == "html" else "source.pdf")
    pdf.write_bytes(data)
    try:
        with no_network():
            if kind == "algo":
                made = write_spec_folder(pdf, slug, folder)
                summary = f"{made.strategies} strategies, {made.parameters} parameters"
                diagnosis = made.diagnosis
            else:
                kit = run_kit(pdf, folder, source_id=slug)
                summary = kit.summary.splitlines()[0] if kit.summary else "converted"
                diagnosis = kit.diagnosis
    except Exception as exc:  # shown to the person, without a traceback; the server keeps serving
        shutil.rmtree(folder, ignore_errors=True)
        page = _shell(
            "The conversion failed",
            f"<p>{escape(name)}: <code>{escape(type(exc).__name__)}: {escape(str(exc))}</code></p>"
            f'<p><a href="/?t={quote(token)}">Back</a></p>',
        )
        return _html(500, page)
    meta = {"name": name, "kind": kind, "summary": summary, "verdict": diagnosis.verdict}
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return 303, {"Location": f"/result/{folder.name}?t={quote(token)}", "Content-Length": "0"}, b""


def _combine(root: Path, token: str, files: list[tuple[str, bytes]], broker: str = "") -> Response:
    """Several PDF or HTML files: convert each, combine them, show one result (item 51, D64)."""
    names = [n for n, _ in files]
    label = broker or Path(names[0]).stem
    slug = slugify(label) or "combined"
    folder = _new_folder(root, slug)
    try:
        sources = []
        for i, (name, data) in enumerate(files, 1):
            ext = ".html" if _upload_kind(name, data) == "html" else ".pdf"
            saved = folder / f"source-{i}{ext}"
            saved.write_bytes(data)
            sources.append(saved)
        with no_network():
            made = combine_documents(sources, slug, folder, name=label)
    except Exception as exc:  # shown to the person, without a traceback; the server keeps serving
        shutil.rmtree(folder, ignore_errors=True)
        page = _shell(
            "The conversion failed",
            f"<p>{escape(', '.join(names))}: "
            f"<code>{escape(type(exc).__name__)}: {escape(str(exc))}</code></p>"
            f'<p><a href="/?t={quote(token)}">Back</a></p>',
        )
        return _html(500, page)
    rows = []
    by_label = {f"{slug}-source-{i}": n for i, n in enumerate(names, 1)}
    for f in made.files:
        rows.append({**f, "file": by_label.get(str(f["label"]), str(f["file"]))})
    (folder / "combine.json").write_text(
        json.dumps({"files": rows}, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    summary = f"{made.strategies} strategies, {made.parameters} parameters from {len(files)} files"
    verdict = "ok" if made.strategies else "nothing_found"
    write_diagnosis(
        folder / "diagnosis.json",
        Diagnosis("algo", 0, 0, 0, True, made.strategies, made.parameters, 0, verdict),
    )
    meta = {"name": f"{len(files)} files", "kind": "algo", "summary": summary, "verdict": verdict}
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return 303, {"Location": f"/result/{folder.name}?t={quote(token)}", "Content-Length": "0"}, b""


_HTML_START = re.compile(rb"\s*(<!doctype\s+html|<html)", re.IGNORECASE)


def _merge_guide(
    root: Path, token: str, table: tuple[str, bytes], guide: tuple[str, bytes], broker: str
) -> Response:
    """A tag table plus a prose guide (PDF): merge them, offline (item 54, D67)."""
    kinds = (_upload_kind(*table), _upload_kind(*guide))
    if kinds[1] != "pdf":
        return _text(400, f"guide: {guide[0]!r} is not a PDF")
    label = broker or Path(table[0]).stem
    slug = slugify(label) or "document"
    folder = _new_folder(root, slug)
    try:
        saved = folder / f"source-1.{kinds[0]}"
        saved.write_bytes(table[1])
        (folder / "guide.pdf").write_bytes(guide[1])
        with no_network():
            made = write_merged(saved, folder / "guide.pdf", slug, f"{slug}-guide", folder)
    except Exception as exc:  # shown to the person, without a traceback; the server keeps serving
        shutil.rmtree(folder, ignore_errors=True)
        page = _shell(
            "The conversion failed",
            f"<p>{escape(table[0])} and {escape(guide[0])}: "
            f"<code>{escape(type(exc).__name__)}: {escape(str(exc))}</code></p>"
            f'<p><a href="/?t={quote(token)}">Back</a></p>',
        )
        return _html(500, page)
    write_diagnosis(
        folder / "diagnosis.json",
        Diagnosis("algo", 0, 0, 0, True, made.strategies, made.parameters, 0, "ok"),
    )
    summary = f"{made.strategies} strategies, {made.parameters} parameters; merge: {made.summary}"
    meta = {
        "name": f"{table[0]} + {guide[0]}",
        "kind": "algo",
        "summary": summary,
        "verdict": "ok",
        "report": "merge-report.html",
    }
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return 303, {"Location": f"/result/{folder.name}?t={quote(token)}", "Content-Length": "0"}, b""


def _upload_kind(name: str, data: bytes) -> str:
    """'pdf' or 'html', by what the file starts with (never its name), else a refusal."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if _HTML_START.match(data.removeprefix(b"\xef\xbb\xbf")):
        return "html"
    raise ValueError(
        f"file: {name!r} is not a PDF (it does not start with %PDF-) or an HTML page "
        "(it does not start with <!doctype html or <html)"
    )


def _convert(root: Path, token: str, headers: Mapping[str, str], body: bytes) -> Response:
    try:
        parts = _parts(headers, body)
        uploads = [(_safe_name(f), d) for n, f, d in parts if n == "file"]
        if len(uploads) > 1:
            kind = next((d for n, _, d in parts if n == "kind"), b"algo")
            if kind.decode("utf-8", "replace") != "algo":
                raise ValueError("file: several files can only be converted as a broker algo spec")
            for name, data in uploads:
                _upload_kind(name, data)
    except ValueError as exc:
        return _text(400, str(exc))
    broker = next((d.decode("utf-8", "replace").strip() for n, _, d in parts if n == "name"), "")
    guides = [(_safe_name(f), d) for n, f, d in parts if n == "guide" and d]
    if guides:
        if len(uploads) != 1 or len(guides) != 1:
            return _text(400, "guide: give one tag table (file) and one prose guide (guide)")
        try:
            return _merge_guide(root, token, uploads[0], guides[0], broker)
        except ValueError as exc:
            return _text(400, str(exc))
    if len(uploads) > 1:
        return _combine(root, token, uploads, broker)
    try:
        fields = _multipart(headers, body)
        if "file" not in fields:
            raise ValueError("file: required")
        filename, data = fields["file"]
        name = _safe_name(filename)
        kind = fields.get("kind", (None, b"algo"))[1].decode("utf-8", "replace")
        if kind not in KINDS:
            raise ValueError(f"kind: expected one of {sorted(KINDS)}, got {kind!r}")
        found = _upload_kind(name, data)
        if found == "html" and kind != "algo":
            raise ValueError(f"file: {name!r} is an HTML page, which only the algo mode reads")
    except ValueError as exc:
        return _text(400, str(exc))
    if kind == "check":
        return _check(root, token, fields, name, data)
    return _process(root, token, name, data, kind, broker, found)


def _check(
    root: Path, token: str, fields: dict[str, tuple[str | None, bytes]], name: str, pdf: bytes
) -> Response:
    """Compare an uploaded FIXatdl with the uploaded PDF and show the differences."""
    try:
        if "atdl" not in fields or not fields["atdl"][1]:
            raise ValueError("atdl: a FIXatdl file is required for a check")
        aname = _safe_name(fields["atdl"][0])
        adata = fields["atdl"][1]
        read_fixatdl(adata)  # the hardened reader: no entities, no network; a bad file is a 400
    except (ValueError, FixatdlError) as exc:
        return _text(400, str(exc))
    folder = _new_folder(root, slugify(Path(name).stem) or "document")
    (folder / "source.pdf").write_bytes(pdf)
    (folder / "atdl.xml").write_bytes(adata)
    try:
        run = run_check(
            folder / "atdl.xml", folder / "source.pdf", source_id=folder.name, out=folder
        )
    except Exception as exc:  # shown without a traceback; the server keeps serving
        shutil.rmtree(folder, ignore_errors=True)
        page = _shell(
            "The check failed",
            f"<p>{escape(name)}: <code>{escape(type(exc).__name__)}: {escape(str(exc))}</code></p>"
            f'<p><a href="/?t={quote(token)}">Back</a></p>',
        )
        return _html(500, page)
    if run.blocked is not None:
        shutil.rmtree(folder, ignore_errors=True)
        return _text(400, f"{name}: {run.blocked}")
    summary = f"{len(run.report.findings)} differences from {aname}"
    meta = {
        "name": name,
        "kind": "check",
        "summary": summary,
        "verdict": "ok",
        "page": "check.html",
    }
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    target = f"/out/{folder.name}/check.html?t={quote(token)}"
    return 303, {"Location": target, "Content-Length": "0"}, b""


def _xml_upload(fields: dict[str, tuple[str | None, bytes]], field: str) -> tuple[str, bytes]:
    """A FIXatdl upload: a plain name, XML content, and no DOCTYPE (refused, never resolved)."""
    if field not in fields or not fields[field][1]:
        raise ValueError(f"{field}: a FIXatdl file is required")
    name = _safe_name(fields[field][0])
    data = fields[field][1]
    head = data.lstrip(b"\xef\xbb\xbf \t\r\n")[:1]
    if head != b"<":
        raise ValueError(f"{field}: {name!r} is not XML (it does not start with '<')")
    if b"<!DOCTYPE" in data[:65536].upper():
        raise ValueError(f"{field}: {name!r} has a DOCTYPE; FIXatdl files do not, so it is refused")
    return name, data


def _fixatdl(root: Path, token: str, headers: Mapping[str, str], body: bytes) -> Response:
    """Health-check one FIXatdl, or compare two, with no PDF (D61)."""
    try:
        fields = _multipart(headers, body)
        mode = fields.get("mode", (None, b"doctor"))[1].decode("utf-8", "replace")
        if mode == "doctor":
            uploads = {"file": _xml_upload(fields, "file")}
        elif mode == "diff":
            uploads = {"old": _xml_upload(fields, "old"), "new": _xml_upload(fields, "new")}
        else:
            raise ValueError(f"mode: expected 'doctor' or 'diff', got {mode!r}")
    except ValueError as exc:
        return _text(400, str(exc))
    first = next(iter(uploads.values()))[0] if mode == "doctor" else uploads["new"][0]
    folder = _new_folder(root, slugify(Path(first).stem) or "document")
    try:
        with no_network():
            summary = _run_fixatdl(folder, mode, uploads)
    except Exception as exc:  # shown without a traceback; the server keeps serving
        shutil.rmtree(folder, ignore_errors=True)
        page = _shell(
            "The FIXatdl run failed",
            f"<p><code>{escape(type(exc).__name__)}: {escape(str(exc))}</code></p>"
            f'<p><a href="/?t={quote(token)}">Back</a></p>',
        )
        return _html(500, page)
    page_name = "doctor.html" if mode == "doctor" else "diff.html"
    shown = first if mode == "doctor" else f"{uploads['old'][0]} to {uploads['new'][0]}"
    meta = {"name": shown, "kind": mode, "summary": summary, "verdict": "ok", "page": page_name}
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return (
        303,
        {"Location": f"/out/{folder.name}/{page_name}?t={quote(token)}", "Content-Length": "0"},
        b"",
    )


def _run_fixatdl(folder: Path, mode: str, uploads: dict[str, tuple[str, bytes]]) -> str:
    (folder / "style.css").write_text(STYLE_CSS, encoding="utf-8", newline="\n")
    if mode == "doctor":
        name, data = uploads["file"]
        (folder / "file.xml").write_bytes(data)
        report = doctor_bytes(data, name)
        (folder / "doctor.json").write_text(doctor_json([report]), encoding="utf-8", newline="\n")
        (folder / "doctor.html").write_text(doctor_html([report]), encoding="utf-8", newline="\n")
        return f"{report.errors} errors, {report.warnings} warnings"
    specs = {}
    for key in ("old", "new"):
        name, data = uploads[key]
        (folder / f"{key}.xml").write_bytes(data)
        try:
            specs[key] = read_fixatdl(data).spec
        except FixatdlError as exc:
            raise FixatdlError(f"{name}: {exc}") from exc
    report = diff_specs(specs["old"], specs["new"])
    (folder / "diff.json").write_text(report.to_json() + "\n", encoding="utf-8", newline="\n")
    (folder / "diff.html").write_text(
        render_diff(report, uploads["old"][0], uploads["new"][0]), encoding="utf-8", newline="\n"
    )
    breaking = len(report.by_severity("breaking"))
    return f"{breaking} breaking, {len(report.changes) - breaking} other"


def _reconvert(root: Path, token: str, body: bytes) -> Response:
    """Convert a saved ``source.pdf`` again in the other mode, without a re-upload."""
    try:
        form = {k: v[-1] for k, v in parse_qs(body.decode("utf-8")).items()}
    except UnicodeDecodeError:
        return _text(400, "body: expected UTF-8 form data")
    folder, kind = form.get("folder", ""), form.get("kind", "")
    if not _DIR.match(folder):
        return _text(400, f"folder: expected a conversion folder name, got {folder!r}")
    if kind not in CONVERT_KINDS:
        return _text(400, f"kind: expected one of {sorted(CONVERT_KINDS)}, got {kind!r}")
    base = root / folder
    try:
        data = (base / "source.pdf").read_bytes()
        meta = json.loads((base / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _text(400, f"folder: no saved conversion named {folder!r}")
    return _process(root, token, str(meta.get("name") or "document.pdf"), data, kind)


def _combine_rows(base: Path) -> str:
    """The per-file table of a combined conversion, so a file that gave nothing is visible."""
    try:
        files = json.loads((base / "combine.json").read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError):
        return ""
    rows = []
    for f in files:
        verdict = str(f.get("verdict"))
        said = "read" if verdict == "ok" else VERDICTS.get(verdict, verdict)
        rows.append(
            f"<tr><td>{escape(str(f.get('file')))}</td><td>{escape(str(f.get('strategies')))}</td>"
            f"<td>{escape(str(f.get('parameters')))}</td><td>{escape(said)}</td></tr>"
        )
    return (
        "<table><tr><th>File</th><th>Strategies</th><th>Parameters</th><th>Result</th></tr>"
        + "".join(rows)
        + "</table>"
    )


def _result(root: Path, token: str, folder: str) -> Response:
    """The page after a conversion: what was found, in plain words, and the next step."""
    if not _DIR.match(folder):
        return _text(404, "not found")
    base = root / folder
    try:
        meta = json.loads((base / "meta.json").read_text(encoding="utf-8"))
        d = json.loads((base / "diagnosis.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _text(404, "not found")
    t = quote(token)
    diagnosis = Diagnosis(**d)
    kind = str(meta.get("kind"))
    other = "roe" if kind == "algo" else "algo"
    shown = escape(str(meta.get("name")))
    mode = escape(KINDS.get(kind, kind))
    body = [f"<p>{shown} as <strong>{mode}</strong>: {escape(message(diagnosis))}</p>"]
    pages_link = f"/out/{escape(folder)}/site/index.html?t={t}"
    body.append(f'<p><a href="{pages_link}">Open the converted pages</a></p>')
    if meta.get("report"):
        report = f"/out/{escape(folder)}/{escape(str(meta['report']))}?t={t}"
        body.append(f'<p><a href="{report}">Open the merge report</a></p>')
    files = _combine_rows(base)
    if files:
        body.append(files)
    elif diagnosis.verdict != "ok" and (base / "source.pdf").is_file():
        label = f"Convert again as {KINDS[other].lower()}"
        body.append(
            f'<form method="post" action="/reconvert?t={t}">'
            f'<input type="hidden" name="folder" value="{escape(folder)}">'
            f'<input type="hidden" name="kind" value="{other}">'
            f'<button type="submit">{escape(label)}</button></form>'
        )
    body.append(f'<p><a href="/?t={t}">Back to the list</a></p>')
    return _html(200, _shell("Result", "".join(body)))


_BODY = re.compile(rb"<body[^>]*>", re.IGNORECASE)
_BACK = b'<p><a href="/">Back to all conversions</a></p>'


def _serve_file(root: Path, rel: str) -> Response:
    parts = rel.split("/", 1)
    if not _DIR.match(parts[0]):
        return _text(404, "not found")
    base = (root / parts[0]).resolve()
    target = (base / (parts[1] if len(parts) > 1 else "")).resolve()
    if target.is_dir():
        target = target / "index.html"
    if base not in target.parents or not target.is_file():
        return _text(404, "not found")
    ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype.endswith(("javascript", "json", "xml")):
        ctype += "; charset=utf-8"
    data = target.read_bytes()
    if ctype.startswith("text/html"):
        # a link home, added as the page is served; the file on disk is the same one the CLI writes
        data = _BODY.sub(lambda m: m.group(0) + _BACK, data, count=1)
    return 200, {"Content-Type": ctype}, data


def _cookie_token(headers: Mapping[str, str]) -> str:
    for part in headers.get("cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v
    return ""


def handle(
    method: str,
    target: str,
    headers: Mapping[str, str],
    body: bytes,
    *,
    root: str | Path,
    token: str,
    port: int,
) -> Response:
    """Answer one request. ``target`` is the raw request path with its query string."""
    folder = Path(root)
    host = headers.get("host", headers.get("Host", ""))
    if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
        return _text(400, f"Host: expected 127.0.0.1:{port} or localhost:{port}")
    url = urlsplit(target)
    given = parse_qs(url.query).get("t", [""])[0]
    via_cookie = _cookie_token(headers)
    # A page's own links carry no token, so a GET may use the cookie the first visit set; a POST
    # must carry the token in its URL (a cross-site form cannot read it).
    ok_query = hmac.compare_digest(given.encode(), token.encode())
    ok_cookie = method == "GET" and hmac.compare_digest(via_cookie.encode(), token.encode())
    if not (ok_query or ok_cookie):
        return _text(403, "forbidden: a valid token (?t=...) is required")
    if len(body) > MAX_UPLOAD:
        return _text(413, f"upload larger than {MAX_UPLOAD} bytes")
    path = url.path
    try:
        if method == "GET":
            if path == "/":
                status, hdrs, out = _index(folder, token)
            elif path == "/style.css":
                return 200, {"Content-Type": "text/css; charset=utf-8"}, STYLE_CSS.encode()
            elif path.startswith("/result/"):
                status, hdrs, out = _result(folder, token, path[len("/result/") :])
            elif path.startswith("/out/"):
                status, hdrs, out = _serve_file(folder, path[len("/out/") :])
            else:
                return _text(404, "not found")
            if ok_query and status == 200:
                hdrs = {
                    **hdrs,
                    "Set-Cookie": f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/",
                }
            return status, hdrs, out
        if method == "POST" and path in ("/convert", "/fixatdl", "/reconvert"):
            with _WORK:  # one conversion at a time; a second request waits for the first (D62)
                if path == "/convert":
                    return _convert(folder, token, headers, body)
                if path == "/fixatdl":
                    return _fixatdl(folder, token, headers, body)
                return _reconvert(folder, token, body)
    except (ValueError, OSError) as exc:
        return _text(500, f"error: {exc}")
    return _text(404, "not found")


def make_server(root: str | Path, port: int = 0, token: str | None = None) -> tuple[Any, str]:
    """A server bound to 127.0.0.1 (not yet serving) and its token."""
    secret = token or secrets.token_urlsafe(16)
    folder = Path(root)

    class Handler(BaseHTTPRequestHandler):
        def _go(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            # an oversize body is not read: handle() answers 413 from its length alone
            body = b"x" * (MAX_UPLOAD + 1) if length > MAX_UPLOAD else self.rfile.read(length)
            status, hdrs, out = handle(
                self.command,
                self.path,
                {k.lower(): v for k, v in self.headers.items()},
                body,
                root=folder,
                token=secret,
                port=self.server.server_address[1],
            )
            self.send_response(status)
            for k, v in hdrs.items():
                self.send_header(k, v)
            if "Content-Length" not in hdrs:
                self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        do_GET = do_POST = _go

        def log_message(self, format: str, *args: Any) -> None:
            return  # the URL carries the token; keep it out of logs

    return ThreadingHTTPServer(("127.0.0.1", port), Handler), secret


def serve(root: str | Path, port: int = 0, *, open_browser: bool = True) -> None:
    server, token = make_server(root, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    print(f"serving {root} at {url}  (Ctrl-C stops)")
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    finally:
        server.server_close()
