"""`concord app` (item 43, D56): the handler is tested directly; one real-socket upload."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest
from test_pdf import _make_pdf
from test_roe_diff import V1 as ROE_V1
from test_roe_diff import _pdf as roe_pdf

from concord import app_server
from concord.app_server import MAX_UPLOAD, handle, make_server
from concord.cli import main
from concord.roe_kit import run_kit
from concord.spec_folder import write_spec_folder

TOKEN = "tok"
PORT = 5555
BOUNDARY = "XBOUNDARYX"
HOST = {"host": f"127.0.0.1:{PORT}"}


def algo_pdf() -> bytes:
    cols = (72, 150, 300)
    rows = [
        ("General", None),
        ("Tag", ("Tag", "Tag Name", "Supported values")),
        ("847", ("847", "TargetStrategy", "'1' = VWAP '1001' = TWAP")),
        ("VWAP", None),
        ("Tag2", ("Tag", "Tag Name", "Supported values")),
        ("5001", ("5001", "StartTime", "Optional")),
        ("TWAP", None),
        ("Tag3", ("Tag", "Tag Name", "Supported values")),
        ("5003", ("5003", "Slices", "Optional")),
    ]
    items: list[tuple[int, int, str]] = []
    y = 740
    for label, cells in rows:
        if cells is None:
            items.append((72, y, label))
        else:
            items.extend((x, y, c) for x, c in zip(cols, cells, strict=True))
        y -= 18
    return _make_pdf([items])


def multipart(
    filename: str, data: bytes, kind: str | None = "algo", *, field="file"
) -> tuple[dict, bytes]:
    parts = [
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ]
    body = parts[0].encode() + data + b"\r\n"
    if kind is not None:
        body += (
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="kind"\r\n\r\n{kind}\r\n'
        ).encode()
    body += f"--{BOUNDARY}--\r\n".encode()
    return {**HOST, "content-type": f"multipart/form-data; boundary={BOUNDARY}"}, body


def post(root: Path, filename: str, data: bytes, kind: str | None = "algo", token: str = TOKEN):
    headers, body = multipart(filename, data, kind)
    return handle("POST", f"/convert?t={token}", headers, body, root=root, token=TOKEN, port=PORT)


def get(root: Path, target: str, headers: dict | None = None):
    return handle("GET", target, headers or HOST, b"", root=root, token=TOKEN, port=PORT)


def test_refusals(tmp_path: Path) -> None:
    pdf = algo_pdf()
    assert post(tmp_path, "a.pdf", pdf, token="wrong")[0] == 403
    assert get(tmp_path, "/")[0] == 403  # no token at all
    bad_host = {"host": "evil.example:5555"}
    assert get(tmp_path, f"/?t={TOKEN}", bad_host)[0] == 400
    headers, _ = multipart("a.pdf", pdf)
    big = handle("POST", f"/convert?t={TOKEN}", headers, b"x" * (MAX_UPLOAD + 1),
                 root=tmp_path, token=TOKEN, port=PORT)  # fmt: skip
    assert big[0] == 413
    status, _, text = post(tmp_path, "a.pdf", b"not a pdf at all")
    assert status == 400 and b"not a PDF" in text
    # a header quoted-string escapes a backslash with a backslash
    for name in ("../evil.pdf", "dir/evil.pdf", "dir\\\\evil.pdf"):
        assert post(tmp_path, name, pdf)[0] == 400
    assert post(tmp_path, "a.pdf", pdf, kind="bogus")[0] == 400
    h, b = multipart("a.pdf", pdf, field="other")
    assert (
        handle("POST", f"/convert?t={TOKEN}", h, b, root=tmp_path, token=TOKEN, port=PORT)[0] == 400
    )
    # a POST needs the token in its URL; a cookie alone is not enough
    h, b = multipart("a.pdf", pdf)
    cookie = {**h, "cookie": f"{app_server.COOKIE}={TOKEN}"}
    assert handle("POST", "/convert", cookie, b, root=tmp_path, token=TOKEN, port=PORT)[0] == 403
    assert not any(tmp_path.iterdir())  # nothing was written for any refused request


def test_an_algo_upload_matches_the_command_line_byte_for_byte(tmp_path: Path) -> None:
    root = tmp_path / "app"
    status, hdrs, _ = post(root, "Acme Spec.pdf", algo_pdf())
    assert status == 303
    assert hdrs["Location"] == f"/result/acme-spec-1?t={TOKEN}"
    assert (root / "acme-spec-1" / "site" / "index.html").is_file()
    cli = tmp_path / "cli"
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(algo_pdf())
    write_spec_folder(pdf, "acme-spec", cli)
    assert (root / "acme-spec-1" / "spec.json").read_bytes() == (cli / "spec.json").read_bytes()
    spec = json.loads((cli / "spec.json").read_text(encoding="utf-8"))
    assert [s["name"] for s in spec["strategies"]] == ["VWAP", "TWAP"]  # the fixture is a real one
    assert main(["tables", str(pdf), "--source-id", "acme-spec", "--to", "spec",
                 "--out", str(tmp_path / "cli2")]) in (0, 2)  # fmt: skip
    assert (tmp_path / "cli2" / "spec.json").read_bytes() == (cli / "spec.json").read_bytes()


def test_a_roe_upload_matches_the_roe_kit(tmp_path: Path) -> None:
    root = tmp_path / "app"
    data = roe_pdf(tmp_path / "v1.pdf", ROE_V1).read_bytes()
    status, hdrs, _ = post(root, "Gateway.pdf", data, kind="roe")
    assert status == 303 and "/result/gateway-1" in hdrs["Location"]
    run_kit(tmp_path / "v1.pdf", tmp_path / "kit", source_id="gateway")
    for name in ("fields.json", "roe.xml"):
        assert (root / "gateway-1" / name).read_bytes() == (tmp_path / "kit" / name).read_bytes()


def test_two_uploads_of_one_name_get_numbers_and_the_index_lists_both(tmp_path: Path) -> None:
    root = tmp_path / "app"
    for _ in range(2):
        assert post(root, "Acme.pdf", algo_pdf())[0] == 303
    assert sorted(p.name for p in root.iterdir()) == ["acme-1", "acme-2"]
    status, _, page = get(root, f"/?t={TOKEN}")
    html = page.decode()
    assert status == 200 and html.count("/out/acme-") == 2 and "Acme.pdf" in html


def test_a_name_with_markup_is_escaped_in_the_index(tmp_path: Path) -> None:
    root = tmp_path / "app"
    assert post(root, "<script>x.pdf", algo_pdf())[0] == 303
    html = get(root, f"/?t={TOKEN}")[2].decode()
    assert "<script>x" not in html and "&lt;script&gt;x" in html


def test_out_serves_only_conversions_and_a_cookie_carries_the_token(tmp_path: Path) -> None:
    root = tmp_path / "app"
    post(root, "Acme.pdf", algo_pdf())
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    status, hdrs, _ = get(root, f"/out/acme-1/site/index.html?t={TOKEN}")
    assert (
        status == 200
        and "HttpOnly" in hdrs["Set-Cookie"]
        and "SameSite=Strict" in hdrs["Set-Cookie"]
    )
    cookie = {**HOST, "cookie": f"{app_server.COOKIE}={TOKEN}"}
    assert get(root, "/out/acme-1/site/style.css", cookie)[0] == 200  # a page's own links work
    for rel in ("../secret.txt", "acme-1/../../secret.txt", "other", "acme-1/nothing.html"):
        assert get(root, f"/out/{rel}?t={TOKEN}")[0] == 404
    assert get(root, f"/nowhere?t={TOKEN}")[0] == 404


def test_a_conversion_that_uses_the_network_is_a_500_page_and_the_server_keeps_serving(
    tmp_path: Path, monkeypatch
) -> None:
    import socket

    def probing(*args, **kwargs):
        socket.create_connection(("127.0.0.1", 9))

    monkeypatch.setattr(app_server, "write_spec_folder", probing)
    root = tmp_path / "app"
    status, _, page = post(root, "Acme.pdf", algo_pdf())
    assert status == 500 and b"NetworkBlockedError" in page and b"Traceback" not in page
    assert not list(root.iterdir())  # the half-made folder is removed
    assert get(root, f"/?t={TOKEN}")[0] == 200


def test_the_real_server_accepts_one_upload(tmp_path: Path) -> None:
    server, token = make_server(tmp_path / "app")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        headers, body = multipart("Real.pdf", algo_pdf())
        headers.pop("host")  # the real client sends its own
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/convert?t={token}", data=body, headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=60) as resp:  # follows the 303 to the site page
            page = resp.read().decode()
            assert resp.status == 200 and "/result/real-1" in resp.url
        assert "Found 2 strategies" in page and "/out/real-1/site/index.html" in page
    finally:
        server.shutdown()
        server.server_close()


def test_app_command_is_registered() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["app", "--help"])
    assert exc.value.code == 0


# --------------------------------------------------------------------------- diagnosis (D57)


def _body(page: bytes) -> str:
    return page.decode("utf-8")


def test_an_empty_algo_result_is_explained_and_can_be_converted_again_as_roe(
    tmp_path: Path,
) -> None:
    from test_diagnose import many_fields_pdf, prose_pdf

    root = tmp_path / "app"
    status, hdrs, _ = post(root, "Gateway.pdf", many_fields_pdf())
    assert status == 303 and hdrs["Location"] == f"/result/gateway-1?t={TOKEN}"
    status, _, page = get(root, hdrs["Location"])
    html = _body(page)
    assert status == 200 and "looks like a rules of engagement document" in html
    assert 'name="folder" value="gateway-1"' in html and 'value="roe"' in html
    assert "Convert again as rules of engagement" in html

    # the new folder is the same as `concord roe` on the same file, byte for byte
    form = b"folder=gateway-1&kind=roe"
    again = handle("POST", f"/reconvert?t={TOKEN}", HOST, form, root=root, token=TOKEN, port=PORT)
    assert again[0] == 303 and again[1]["Location"] == f"/result/gateway-2?t={TOKEN}"
    pdf = tmp_path / "same.pdf"
    pdf.write_bytes(many_fields_pdf())
    run_kit(pdf, tmp_path / "kit", source_id="gateway")
    for name in ("fields.json", "roe.xml"):
        assert (root / "gateway-2" / name).read_bytes() == (tmp_path / "kit" / name).read_bytes()
    assert "Found 22 FIX fields" in _body(get(root, f"/result/gateway-2?t={TOKEN}")[2])
    assert "Convert again" not in _body(get(root, f"/result/gateway-2?t={TOKEN}")[2])  # it was ok

    status, _, page = post(root, "Guide.pdf", prose_pdf())
    prose = _body(get(root, f"/result/guide-1?t={TOKEN}")[2])
    assert status == 303 and "prose guide" in prose and "your own API key" in prose
    index = _body(get(root, f"/?t={TOKEN}")[2])
    assert "Looks like rules of engagement" in index and "Looks like a prose guide" in index


def test_reconvert_refuses_a_bad_folder_or_kind(tmp_path: Path) -> None:
    root = tmp_path / "app"
    post(root, "Acme.pdf", algo_pdf())
    (tmp_path / "outside-1").mkdir()
    (tmp_path / "outside-1" / "source.pdf").write_bytes(algo_pdf())
    for form in (
        b"folder=../outside-1&kind=roe",
        b"folder=acme-1/../../outside-1&kind=roe",
        b"folder=nothere-1&kind=roe",
        b"folder=&kind=roe",
        b"folder=acme-1&kind=bogus",
    ):
        got = handle("POST", f"/reconvert?t={TOKEN}", HOST, form, root=root, token=TOKEN, port=PORT)
        assert got[0] == 400, form
    assert sorted(p.name for p in root.iterdir()) == ["acme-1"]
    wrong = handle("POST", "/reconvert?t=bad", HOST, b"folder=acme-1&kind=roe",
                   root=root, token=TOKEN, port=PORT)  # fmt: skip
    assert wrong[0] == 403
    assert get(root, f"/result/../acme-1?t={TOKEN}")[0] == 404
