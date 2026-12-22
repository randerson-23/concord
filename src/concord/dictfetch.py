"""``concord dict fetch``: download the FIX Orchestra dictionaries once (item 45, D58).

The only command here, besides ``corpus fetch`` and ``corpus watch``, that uses the network, and it
fetches exactly three files from a pinned commit of the FIX Trading Community repository. Each file
is checked against a size and a SHA-256 written in this module, and written atomically only if it
matches, so a changed or truncated download leaves nothing behind. The files stay outside the
repository (D7, D21).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from concord import corpus
from concord.fixdict import DICTIONARY_FILES, user_dict_dir

COMMIT = "cd24169a2abd8daba7c360987c7a46ca11873a12"
BASE_URL = (
    "https://raw.githubusercontent.com/FIXTradingCommunity/orchestrations/"
    f"{COMMIT}/{quote('FIX Standard')}"
)
# version -> (bytes, sha256); recorded from the pinned commit on 2026-12-22.
EXPECTED = {
    "latest": (8_622_579, "1bf82a22423d6504fbb77c4c8c522a4efefb32aec19b630c138860ccddf8228d"),
    "4.4": (1_517_010, "a36262895e90bbcad2948e0c98072173a571a253ba63107a89617441c67a9f86"),
    "4.2": (672_357, "a64db207c0510eb98b7e4950a055abeb9acb372ce0e847695428bfee2e499091"),
}
Fetcher = Callable[[str], bytes]


class DictFetchError(RuntimeError):
    """A dictionary could not be downloaded or did not match its recorded hash."""


@dataclass(frozen=True)
class FetchedFile:
    version: str
    path: Path
    status: str  # fetched | current

    def to_text(self) -> str:
        return f"{self.status:8} {self.path}"


def _download(url: str) -> bytes:
    status, ctype, body, _ = corpus.http_get(url, timeout=120.0)
    if status != 200:
        reason = f"HTTP {status}" if status else f"network error ({ctype})"
        raise DictFetchError(f"{url}: {reason}; expected HTTP 200")
    return body


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def fetch_dictionaries(
    directory: str | Path | None = None,
    versions: Sequence[str] = ("latest", "4.4", "4.2"),
    fetcher: Fetcher = _download,
) -> list[FetchedFile]:
    """Fetch the named versions into ``directory`` (default: the per-user folder)."""
    root = Path(directory) if directory else user_dict_dir()
    done: list[FetchedFile] = []
    for version in versions:
        if version not in EXPECTED:
            raise DictFetchError(f"version {version!r}: expected one of {sorted(EXPECTED)}")
        name = DICTIONARY_FILES[version]
        size, sha = EXPECTED[version]
        target = root / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
            done.append(FetchedFile(version, target, "current"))
            continue
        data = fetcher(f"{BASE_URL}/{name}")
        got = hashlib.sha256(data).hexdigest()
        if len(data) != size or got != sha:
            raise DictFetchError(
                f"{name}: downloaded {len(data)} bytes with SHA-256 {got}; expected {size} bytes "
                f"and {sha}. Nothing was written."
            )
        _atomic_write(target, data)
        done.append(FetchedFile(version, target, "fetched"))
    return done
