"""The local kit: ``concord roe PDF --out DIR`` for a customer's own documents (item 35, D43).

One command runs everything that needs no model and no network on a specification PDF: the field
facts (``fields.json``), the audit (``audit.html``), the Orchestra repository (``roe.xml``), the
browsable pages (``site/``), with ``--old`` the change report (``changes.html``), and a plain-text
``summary.txt``. The run happens inside a guard that makes any network connection raise, so "nothing
leaves the machine" is enforced, not just promised. Nothing in the output is time-stamped.
"""

from __future__ import annotations

import contextlib
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from concord.diagnose import Diagnosis, diagnose
from concord.fixdict import FixDictionary, dictionary_path, load_dictionary
from concord.html import read_html
from concord.pdf import Page, read_pdf
from concord.roe import build_roe, write_roe_orchestra
from concord.roe_diff import changes_html, diff_roe, roe_from_pages
from concord.roe_site import render_roe_site
from concord.site import slugify
from concord.tables import audit_fields, audit_html, extract_fields, fields_json


class NetworkBlockedError(RuntimeError):
    """Something tried to open a network connection while the kit was running."""


def _blocked(*_args: object, **_kwargs: object) -> None:
    raise NetworkBlockedError(
        "a network connection was attempted; `concord roe` runs entirely on this machine "
        "and makes none"
    )


# The guard patches process-wide functions, so it is shared: the first entry saves the real ones and
# installs the block, the last exit puts them back, and entries that overlap in time (threads) or
# nest (one thread) only change the count (D62).
_GUARD = threading.Lock()
_depth = 0
_real_methods: dict[str, Any] = {}
_real_functions: dict[str, Any] = {}


def _install() -> None:
    for n in ("connect", "connect_ex"):
        _real_methods[n] = getattr(socket.socket, n)
        setattr(socket.socket, n, _blocked)
    for n in ("create_connection", "getaddrinfo"):
        _real_functions[n] = getattr(socket, n)
        setattr(socket, n, _blocked)


def _restore() -> None:
    for n, fn in _real_methods.items():
        setattr(socket.socket, n, fn)
    for n, fn in _real_functions.items():
        setattr(socket, n, fn)
    _real_methods.clear()
    _real_functions.clear()


@contextlib.contextmanager
def no_network() -> Iterator[None]:
    """Make every connect, connection and name lookup raise for the duration of the block.

    Safe to nest and to use from several threads at once: the block stays on until the last
    user leaves it, and the real functions are restored exactly once.
    """
    global _depth
    with _GUARD:
        if _depth == 0:
            _install()
        _depth += 1
    try:
        yield
    finally:
        with _GUARD:
            _depth -= 1
            if _depth == 0:
                _restore()


def _pages(path: Path) -> list[Page]:
    return read_html(path) if path.suffix.lower() in (".html", ".htm") else read_pdf(path)


def _dictionary(version: str, dict_dir: str | None) -> tuple[FixDictionary | None, str]:
    """The dictionary by the usual lookup (D58); never fetched here, only read."""
    try:
        return load_dictionary(dictionary_path(version, dict_dir)), "FIX dictionary: loaded"
    except ValueError as exc:
        return None, f"dictionary audit skipped: {str(exc).splitlines()[0]}"


@dataclass
class KitResult:
    out_dir: Path
    summary: str
    files: list[Path]
    breaking: int | None
    diagnosis: Diagnosis


def run_kit(
    pdf: str | Path,
    out_dir: str | Path,
    *,
    source_id: str | None = None,
    fix_version: str = "latest",
    dict_dir: str | None = None,
    old: str | Path | None = None,
) -> KitResult:
    """Convert one document and write every output. Raises if anything tries to use the network."""
    source = Path(pdf)
    sid = source_id or slugify(source.stem)
    out = Path(out_dir)
    with no_network():
        pages = _pages(source)
        report = extract_fields(pages, sid)
        dictionary, dict_note = _dictionary(fix_version, dict_dir)
        findings = audit_fields(report.facts, dictionary)
        roe = build_roe(report.facts, sid, dictionary)
        outputs: dict[str, str | bytes] = {
            "fields.json": fields_json(report, findings),
            "audit.html": audit_html(report, findings, f"Field audit: {sid}"),
            "roe.xml": write_roe_orchestra(roe),
        }
        for rel, text in render_roe_site(roe).items():
            outputs[f"site/{rel}"] = text
        breaking: int | None = None
        lines = []
        if old is not None:
            change = diff_roe(roe_from_pages(_pages(Path(old)), sid), roe)
            outputs["changes.html"] = changes_html(change, f"{sid}: what changed")
            breaking = len(change.by_severity("breaking"))
            lines.append(f"changes against {Path(old).name}: {len(change.changes)} total, "
                         f"{breaking} breaking")  # fmt: skip
        s = report.to_dict()
        kinds: dict[str, int] = {}
        for f in findings:
            kinds[f.kind] = kinds.get(f.kind, 0) + 1
        summary = "\n".join(
            [
                f"source: {source.name} (id {sid})",
                f"tables: {s['tables']}, rows: {s['rows_seen']}, fields: {s['facts']}",
                f"skipped, tag is not a number: {s['skipped_non_integer']}",
                f"unverifiable rows, left out: {s['unquoted']}",
                f"messages: {len(roe.messages)}, field definitions: {len(roe.fields)}, "
                f"rows without a message type: {roe.unplaced}",
                f"audit findings: {len(findings)}"
                + (
                    f" ({', '.join(f'{n} {k}' for k, n in sorted(kinds.items()))})" if kinds else ""
                ),
                dict_note,
                *lines,
                "No network access was made.",
            ]
        )
        outputs["summary.txt"] = summary + "\n"
        diagnosis = diagnose(pages, report, mode="roe")
        outputs["diagnosis.json"] = diagnosis.to_json()
    written = []
    for rel, data in sorted(outputs.items()):
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        written.append(target)
    return KitResult(out, summary, written, breaking, diagnosis)
