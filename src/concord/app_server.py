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
from collections.abc import Mapping
from email.parser import BytesParser
from email.policy import default as email_policy
from email.utils import collapse_rfc2231_value
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from concord.roe_kit import no_network, run_kit
from concord.site import STYLE_CSS, slugify
from concord.spec_folder import write_spec_folder

MAX_UPLOAD = 50 * 1024 * 1024
KINDS = {"algo": "Broker algo spec", "roe": "Rules of engagement"}
COOKIE = "concord_token"
_DIR = re.compile(r"^[a-z0-9][a-z0-9-]*-[0-9]+$")
Response = tuple[int, dict[str, str], bytes]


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


def _index(root: Path, token: str) -> Response:
    t = quote(token)
    rows = []
    for name, meta in _conversions(root):
        shown = escape(str(meta.get("name")))
        link = f'<a href="/out/{escape(name)}/site/index.html?t={t}">{shown}</a>'
        kind = KINDS.get(str(meta.get("kind")), "")
        rows.append(
            f"<li>{link} <small>{escape(kind)}. {escape(str(meta.get('summary', '')))}</small></li>"
        )
    choices = "".join(
        f'<label><input type="radio" name="kind" value="{k}"{" checked" if k == "algo" else ""}> '
        f"{escape(v)}</label><br>"
        for k, v in KINDS.items()
    )
    body = (
        f'<form method="post" action="/convert?t={t}" enctype="multipart/form-data">'
        '<p><input type="file" name="file" accept=".pdf,application/pdf" required></p>'
        f'<p>{choices}</p><p><button type="submit">Convert</button></p></form>'
        "<p>Everything runs on this computer. Nothing is sent anywhere.</p>"
        "<h2>Earlier conversions</h2>"
        + (f"<ul>{''.join(rows)}</ul>" if rows else "<p>None yet.</p>")
    )
    return _html(200, _shell("Concord: convert a specification", body))


def _multipart(headers: Mapping[str, str], body: bytes) -> dict[str, tuple[str | None, bytes]]:
    """Fields of a multipart/form-data body as ``{name: (filename, bytes)}``."""
    ctype = headers.get("content-type", "")
    if not ctype.lower().startswith("multipart/form-data") or "boundary=" not in ctype:
        raise ValueError("Content-Type: expected multipart/form-data with a boundary")
    msg = BytesParser(policy=email_policy).parsebytes(
        b"Content-Type: "
        + ctype.encode("latin-1", "replace")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )
    fields: dict[str, tuple[str | None, bytes]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if isinstance(name, str):
            data = part.get_payload(decode=True) or b""
            raw = part.get_param("filename", header="content-disposition")
            # the raw name, folders and all: get_filename() would hide a path from the check
            fields[name] = (collapse_rfc2231_value(raw) if raw is not None else None, data)
    return fields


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


def _convert(root: Path, token: str, headers: Mapping[str, str], body: bytes) -> Response:
    try:
        fields = _multipart(headers, body)
        if "file" not in fields:
            raise ValueError("file: required")
        filename, data = fields["file"]
        name = _safe_name(filename)
        kind = fields.get("kind", (None, b"algo"))[1].decode("utf-8", "replace")
        if kind not in KINDS:
            raise ValueError(f"kind: expected one of {sorted(KINDS)}, got {kind!r}")
        if not data.startswith(b"%PDF-"):
            raise ValueError(f"file: {name!r} is not a PDF (it does not start with %PDF-)")
    except ValueError as exc:
        return _text(400, str(exc))
    slug = slugify(Path(name).stem) or "document"
    folder = _new_folder(root, slug)
    pdf = folder / "source.pdf"
    pdf.write_bytes(data)
    try:
        with no_network():
            if kind == "algo":
                made = write_spec_folder(pdf, slug, folder)
                summary = f"{made.strategies} strategies, {made.parameters} parameters"
            else:
                kit = run_kit(pdf, folder, source_id=slug)
                summary = kit.summary.splitlines()[0] if kit.summary else "converted"
    except Exception as exc:  # shown to the person, without a traceback; the server keeps serving
        shutil.rmtree(folder, ignore_errors=True)
        page = _shell(
            "The conversion failed",
            f"<p>{escape(name)}: <code>{escape(type(exc).__name__)}: {escape(str(exc))}</code></p>"
            f'<p><a href="/?t={quote(token)}">Back</a></p>',
        )
        return _html(500, page)
    meta = {"name": name, "kind": kind, "summary": summary}
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    target = f"/out/{folder.name}/site/index.html?t={quote(token)}"
    return 303, {"Location": target, "Content-Length": "0"}, b""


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
    return 200, {"Content-Type": ctype}, target.read_bytes()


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
        if method == "POST" and path == "/convert":
            return _convert(folder, token, headers, body)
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
