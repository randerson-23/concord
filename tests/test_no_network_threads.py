"""The no-network guard is shared and thread-safe (item 49, D62)."""

from __future__ import annotations

import http.client
import socket
import threading
from pathlib import Path

import pytest
from test_app_server import HOST, PORT, TOKEN, algo_pdf, multipart, post

from concord.app_server import handle, make_server
from concord.roe_kit import NetworkBlockedError, no_network


def originals() -> tuple:
    return (
        socket.socket.connect,
        socket.socket.connect_ex,
        socket.create_connection,
        socket.getaddrinfo,
    )


def test_overlapping_threads_keep_the_block_until_the_last_one_leaves() -> None:
    before = originals()
    a_in, b_in, a_out = threading.Event(), threading.Event(), threading.Event()
    problems: list[str] = []

    def a() -> None:
        with no_network():
            a_in.set()
            b_in.wait(10)
        a_out.set()  # A leaves while B is still inside

    def b() -> None:
        a_in.wait(10)
        with no_network():
            b_in.set()
            a_out.wait(10)
            try:
                socket.create_connection(("127.0.0.1", 9))
                problems.append("connected after A left")
            except NetworkBlockedError:
                pass
            try:
                socket.getaddrinfo("localhost", 80)
                problems.append("looked up a name after A left")
            except NetworkBlockedError:
                pass

    threads = [threading.Thread(target=a), threading.Thread(target=b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert problems == []
    assert originals() == before  # every patched function is the original again


def test_nested_use_restores_once_at_the_outer_exit() -> None:
    before = originals()
    with no_network():
        with no_network():
            pass
        with pytest.raises(NetworkBlockedError):
            socket.create_connection(("127.0.0.1", 9))  # the inner exit did not lift the block
    assert originals() == before
    socket.getaddrinfo("localhost", 80)  # and it is lifted now


def test_two_overlapping_posts_both_succeed_into_numbered_folders(tmp_path: Path) -> None:
    before = originals()
    server, token = make_server(tmp_path / "app")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    headers, body = multipart("Same.pdf", algo_pdf())
    headers.pop("host")
    # The guard is process-wide, so the test's own clients connect first, then post together.
    conns = [http.client.HTTPConnection("127.0.0.1", port, timeout=120) for _ in range(2)]
    for c in conns:
        c.connect()
    start = threading.Barrier(2)
    statuses: list[int] = []

    def send(c: http.client.HTTPConnection) -> None:
        start.wait(10)
        c.request("POST", f"/convert?t={token}", body, headers)
        statuses.append(c.getresponse().status)

    try:
        threads = [threading.Thread(target=send, args=(c,)) for c in conns]
        for t in threads:
            t.start()
        for t in threads:
            t.join(180)
        assert statuses == [303, 303]
        assert sorted(p.name for p in (tmp_path / "app").iterdir()) == ["same-1", "same-2"]
        assert originals() == before
    finally:
        for c in conns:
            c.close()
        server.shutdown()
        server.server_close()


def test_pages_served_by_the_app_get_a_link_home_but_the_files_do_not(tmp_path: Path) -> None:
    root = tmp_path / "app"
    assert post(root, "Acme.pdf", algo_pdf())[0] == 303
    page = handle(
        "GET",
        f"/out/acme-1/site/index.html?t={TOKEN}",
        HOST,
        b"",
        root=root,
        token=TOKEN,
        port=PORT,
    )[2]
    assert b"Back to all conversions" in page
    assert b"Back to all conversions" not in (root / "acme-1" / "site" / "index.html").read_bytes()
    css = handle(
        "GET", f"/out/acme-1/site/style.css?t={TOKEN}", HOST, b"", root=root, token=TOKEN, port=PORT
    )
    assert b"Back to all" not in css[2]
