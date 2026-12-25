"""`concord app` with FIXatdl files and no PDF (item 48, D61): doctor and diff pages."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_doctor import clean_spec

from concord.app_server import handle
from concord.cli import main
from concord.fixatdl import write_fixatdl
from concord.ir import Parameter, ParamType

TOKEN, PORT = "tok", 5555
BOUNDARY = "XBX"
HOST = {"host": f"127.0.0.1:{PORT}"}


@pytest.fixture(autouse=True)
def isolated(no_dictionary, monkeypatch):
    monkeypatch.delenv("CONCORD_FIXATDL_XSD_DIR", raising=False)


def form(parts: list[tuple[str, str | None, bytes]]) -> tuple[dict[str, str], bytes]:
    body = b""
    for name, filename, data in parts:
        disp = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        body += f"--{BOUNDARY}\r\nContent-Disposition: {disp}\r\n\r\n".encode() + data + b"\r\n"
    body += f"--{BOUNDARY}--\r\n".encode()
    return {**HOST, "content-type": f"multipart/form-data; boundary={BOUNDARY}"}, body


def post(root: Path, parts):
    headers, body = form(parts)
    return handle("POST", f"/fixatdl?t={TOKEN}", headers, body, root=root, token=TOKEN, port=PORT)


def get(root: Path, target: str):
    return handle("GET", target, HOST, b"", root=root, token=TOKEN, port=PORT)


def faulty_xml() -> bytes:
    return write_fixatdl(clean_spec()).replace(b'minValue="1"', b'minValue="500"')


def test_doctor_page_lists_the_planted_finding(tmp_path: Path) -> None:
    root = tmp_path / "app"
    status, hdrs, _ = post(root, [("mode", None, b"doctor"), ("file", "Broker.xml", faulty_xml())])
    assert status == 303 and hdrs["Location"] == f"/out/broker-1/doctor.html?t={TOKEN}"
    got = get(root, hdrs["Location"])
    html = got[2].decode()
    assert got[0] == 200 and "min_gt_max" in html and "MaxPct" in html and "<script" not in html
    assert get(root, f"/out/broker-1/style.css?t={TOKEN}")[0] == 200
    index = get(root, f"/?t={TOKEN}")[2].decode()
    assert "FIXatdl health check" in index and "1 errors, 0 warnings" in index
    assert f"/out/broker-1/doctor.html?t={TOKEN}" in index  # the entry links to its own page
    assert "FIXatdl files (no PDF)" in index and 'name="old"' in index


def test_diff_page_shows_one_breaking_and_one_other_change(tmp_path: Path) -> None:
    old = clean_spec()
    new = clean_spec()
    new.strategy("VWAP").parameter("Style").enum_values.pop()  # an enum value removed: breaking
    new.strategy("VWAP").parameters.append(
        Parameter(name="Extra", type=ParamType.INT, fix_tag=5003)
    )
    root = tmp_path / "app"
    status, hdrs, _ = post(
        root,
        [
            ("mode", None, b"diff"),
            ("old", "v1.xml", write_fixatdl(old)),
            ("new", "v2.xml", write_fixatdl(new)),
        ],
    )
    assert status == 303 and hdrs["Location"] == f"/out/v2-1/diff.html?t={TOKEN}"
    html = get(root, hdrs["Location"])[2].decode()
    assert "1 breaking, 1 additive, 0 cosmetic" in html
    assert "Breaking (1)" in html and "Additive (1)" in html and "v1.xml to v2.xml" in html
    assert "enum_removed" in html and "Parameter[@name=&#x27;Style&#x27;]" in html
    index = get(root, f"/?t={TOKEN}")[2].decode()
    assert "FIXatdl comparison" in index and "1 breaking, 1 other" in index
    data = json.loads((root / "v2-1" / "diff.json").read_text(encoding="utf-8"))
    assert data["summary"] == {"breaking": 1, "additive": 1, "cosmetic": 0}


def test_refusals_and_failures(tmp_path: Path) -> None:
    root = tmp_path / "app"
    xml = faulty_xml()
    assert post(root, [("mode", None, b"doctor"), ("file", "x.xml", b"this is not xml")])[0] == 400
    assert post(root, [("mode", None, b"doctor")])[0] == 400  # no file
    assert post(root, [("mode", None, b"bogus"), ("file", "x.xml", xml)])[0] == 400
    assert post(root, [("mode", None, b"doctor"), ("file", "../x.xml", xml)])[0] == 400
    assert post(root, [("mode", None, b"diff"), ("old", "a.xml", xml)])[0] == 400  # no new file
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET", encoding="utf-8")
    xxe = (
        f'<?xml version="1.0"?><!DOCTYPE s [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
        '<Strategies strategyIdentifierTag="847"><Description>&x;</Description></Strategies>'
    ).encode()
    for mode_parts in (
        [("mode", None, b"doctor"), ("file", "x.xml", xxe)],
        [("mode", None, b"diff"), ("old", "a.xml", xml), ("new", "b.xml", xxe)],
    ):
        got = post(root, mode_parts)
        assert got[0] == 400 and b"DOCTYPE" in got[2] and b"TOP-SECRET" not in got[2]
    assert not root.exists() or not list(root.iterdir())  # refusals leave nothing behind

    # a file that parses badly is a doctor finding, but a 500 page naming the file for a diff
    broken = b"<Strategies><Strategy></Strategies>"
    status, hdrs, _ = post(root, [("mode", None, b"doctor"), ("file", "broken.xml", broken)])
    assert status == 303
    assert "parse_failure" in get(root, hdrs["Location"])[2].decode()
    status, _, page = post(
        root, [("mode", None, b"diff"), ("old", "ok.xml", xml), ("new", "broken.xml", broken)]
    )
    assert status == 500 and b"broken.xml" in page and b"Traceback" not in page
    assert sorted(p.name for p in root.iterdir()) == ["broken-1"]  # the failed run left no folder
    assert get(root, f"/?t={TOKEN}")[0] == 200  # and the server keeps serving


def test_cli_diff_out_writes_both_files_identically_twice(tmp_path: Path, capsys) -> None:
    old, new = clean_spec(), clean_spec()
    new.strategy("VWAP").parameters.pop(0)
    (tmp_path / "v1.xml").write_bytes(write_fixatdl(old))
    (tmp_path / "v2.xml").write_bytes(write_fixatdl(new))
    runs = []
    for n in (1, 2):
        out = tmp_path / f"o{n}"
        assert (
            main(["diff", str(tmp_path / "v1.xml"), str(tmp_path / "v2.xml"), "--out", str(out)])
            == 0
        )
        runs.append({p.name: p.read_bytes() for p in out.iterdir()})
    assert runs[0] == runs[1] and set(runs[0]) == {"diff.json", "diff.html", "style.css"}
    assert b"parameter_removed" in runs[0]["diff.html"]
    text = capsys.readouterr().out
    assert "1 breaking" in text or "breaking" in text  # the text output is unchanged
