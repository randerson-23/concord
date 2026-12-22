"""`concord dict fetch` (item 45, D58): a fake fetcher, no network, nothing outside tmp."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from concord import corpus, dictfetch
from concord.app_server import handle
from concord.cli import main
from concord.dictfetch import DictFetchError, fetch_dictionaries
from concord.fixdict import DEFAULT_DIR, DICTIONARY_FILES, dictionary_path, user_dict_dir

TOKEN, PORT = "tok", 5555
DATA = {v: f"<repository>{v}</repository>".encode() for v in DICTIONARY_FILES}


@pytest.fixture
def expected(monkeypatch):
    table = {v: (len(b), hashlib.sha256(b).hexdigest()) for v, b in DATA.items()}
    monkeypatch.setattr(dictfetch, "EXPECTED", table)
    return table


def fake(url: str) -> bytes:
    name = url.rsplit("/", 1)[1]
    version = next(v for v, n in DICTIONARY_FILES.items() if n == name)
    return DATA[version]


def test_a_matching_download_is_written_atomically_and_a_second_run_is_current(
    tmp_path: Path, expected
) -> None:
    first = fetch_dictionaries(tmp_path / "d", fetcher=fake)
    assert [f.status for f in first] == ["fetched"] * 3
    assert (tmp_path / "d" / "OrchestraFIXLatest.xml").read_bytes() == DATA["latest"]
    assert not list((tmp_path / "d").glob("*.part"))
    again = fetch_dictionaries(tmp_path / "d", fetcher=lambda url: pytest.fail("fetched twice"))
    assert [f.status for f in again] == ["current"] * 3


def test_a_hash_mismatch_fails_and_leaves_no_file(tmp_path: Path, expected) -> None:
    with pytest.raises(DictFetchError, match=r"OrchestraFIX44\.xml.*Nothing was written"):
        fetch_dictionaries(tmp_path / "d", ["4.4"], fetcher=lambda url: b"<changed/>")
    assert not (tmp_path / "d").exists() or not list((tmp_path / "d").iterdir())
    with pytest.raises(DictFetchError, match="expected one of"):
        fetch_dictionaries(tmp_path / "d", ["9.9"], fetcher=fake)


def test_one_version_fetches_one_file(tmp_path: Path, expected) -> None:
    got = fetch_dictionaries(tmp_path / "d", ["4.2"], fetcher=fake)
    assert [f.version for f in got] == ["4.2"]
    assert sorted(p.name for p in (tmp_path / "d").iterdir()) == ["OrchestraFIX42.xml"]


def test_the_recorded_hashes_and_url_are_the_pinned_ones() -> None:
    assert dictfetch.COMMIT == "cd24169a2abd8daba7c360987c7a46ca11873a12"
    assert dictfetch.BASE_URL.endswith(f"{dictfetch.COMMIT}/FIX%20Standard")
    assert dictfetch.EXPECTED["latest"][0] == 8_622_579
    assert all(len(sha) == 64 for _, sha in dictfetch.EXPECTED.values())


def test_the_lookup_order(tmp_path: Path, no_dictionary: Path, monkeypatch) -> None:
    name = DICTIONARY_FILES["latest"]
    # nothing anywhere: the repo path comes back, and the error will say how to fetch
    assert dictionary_path("latest") == DEFAULT_DIR / name
    user = user_dict_dir()
    assert user.is_relative_to(no_dictionary) and user.name == "fix-dict"
    user.mkdir(parents=True)
    (user / name).write_text("user", encoding="utf-8")
    assert dictionary_path("latest") == user / name  # 4th: the per-user folder
    (tmp_path / DEFAULT_DIR).mkdir(parents=True)
    (tmp_path / DEFAULT_DIR / name).write_text("repo", encoding="utf-8")
    assert dictionary_path("latest") == DEFAULT_DIR / name  # 3rd: the repository cache wins
    env_dir = tmp_path / "env"
    monkeypatch.setenv("CONCORD_FIX_DICT_DIR", str(env_dir))
    assert dictionary_path("latest") == env_dir / name  # 2nd: the environment, even if empty
    assert dictionary_path("latest", tmp_path / "arg") == tmp_path / "arg" / name  # 1st: --dict-dir


def test_user_folder_follows_the_platform(no_dictionary: Path) -> None:
    path = user_dict_dir()
    tail = ("concord", "fix-dict")
    assert path.parts[-2:] == tail
    if os.name == "nt":
        assert path.is_relative_to(no_dictionary)  # %LOCALAPPDATA%
    else:
        assert path == no_dictionary / ".cache" / "concord" / "fix-dict" or path.is_relative_to(
            no_dictionary
        )


def test_the_app_index_says_found_or_not_found(tmp_path: Path, no_dictionary: Path) -> None:
    host = {"host": f"127.0.0.1:{PORT}"}

    def index() -> str:
        got = handle(
            "GET", f"/?t={TOKEN}", host, b"", root=tmp_path / "app", token=TOKEN, port=PORT
        )
        return got[2].decode()

    assert "FIX dictionary: not found" in index() and "concord dict fetch" in index()
    user = user_dict_dir()
    user.mkdir(parents=True)
    (user / DICTIONARY_FILES["latest"]).write_text("x", encoding="utf-8")
    assert "FIX dictionary: found." in index()


def test_the_command_prints_each_file_and_reports_a_bad_download(
    tmp_path: Path, expected, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(corpus, "http_get", lambda url, **kw: (200, "text/xml", fake(url), {}))
    assert main(["dict", "fetch", "--dir", str(tmp_path / "d"), "--version", "4.4"]) == 0
    assert "fetched" in capsys.readouterr().out
    monkeypatch.setattr(corpus, "http_get", lambda url, **kw: (0, "tunnel refused", b"", {}))
    assert main(["dict", "fetch", "--dir", str(tmp_path / "e"), "--version", "4.2"]) != 0
    assert "network error (tunnel refused)" in capsys.readouterr().err
