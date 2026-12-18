"""Windows-safe text I/O (item 42, D54): the same bytes whatever the default text encoding is.

A Windows console and ``open()`` default to cp1252. A subprocess with ``PYTHONUTF8=0`` and the C
locale gives plain ASCII defaults on Linux, which is stricter, so any text read, write or print
that does not name UTF-8 fails here.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from concord.ir import (
    AlgoSpec,
    Citation,
    EnumValue,
    Parameter,
    ParamType,
    SourceDocument,
    Strategy,
)

DESC = "Req\u2019d price, caf\u00e9 \u2013 \u201cquoted\u201d"


def _spec() -> AlgoSpec:
    cite = [Citation(source_id="doc", page=1, quote=DESC)]
    return AlgoSpec(
        provider="Soci\u00e9t\u00e9 G\u00e9n\u00e9rale",
        sources=[SourceDocument(id="doc", title="Doc caf\u00e9", kind="pdf")],
        strategy_identifier_tag=847,
        strategies=[
            Strategy(
                name="VWAP",
                wire_value="1",
                label="VWAP \u2013 caf\u00e9",
                description=DESC,
                citations=cite,
                parameters=[
                    Parameter(
                        name="Style",
                        type=ParamType.STRING,
                        fix_tag=5002,
                        description=DESC,
                        citations=cite,
                        enum_values=[
                            EnumValue(wire_value="P", label="Passif \u00e9", citations=cite)
                        ],
                    )
                ],
            )
        ],
    )


def _run(args: list[str], *, ascii_defaults: bool) -> subprocess.CompletedProcess[bytes]:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    if ascii_defaults:
        env |= {"PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "LANG": "C"}
    code = "import sys; from concord.cli import main; sys.exit(main(sys.argv[1:]))"
    return subprocess.run([sys.executable, "-c", code, *args], env=env, capture_output=True)


def test_every_output_has_the_same_bytes_under_ascii_defaults(tmp_path: Path) -> None:
    spec = tmp_path / "spec.json"
    spec.write_bytes((_spec().model_dump_json(indent=2, exclude_none=True) + "\n").encode("utf-8"))
    for command in (
        ["convert", str(spec), "--to", "fixatdl"],
        ["convert", str(spec), "--to", "orchestra"],
        ["convert", str(spec), "--to", "json"],
        ["inspect", str(spec)],
        ["diff", str(spec), str(spec)],
    ):
        strict = _run(command, ascii_defaults=True)
        plain = _run(command, ascii_defaults=False)
        assert strict.returncode == plain.returncode == 0, (command, strict.stderr[-400:])
        assert strict.stdout == plain.stdout, command
    # a written site is identical too
    outs = []
    for n, strict in enumerate((True, False)):
        out = tmp_path / f"site{n}"
        done = _run(["site", str(spec), str(out)], ascii_defaults=strict)
        assert done.returncode == 0, done.stderr[-400:]
        outs.append({p.name: p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()})
    assert outs[0] == outs[1] and "caf\u00e9".encode() in outs[0]["index.html"]
    assert "Soci\u00e9t\u00e9 G\u00e9n\u00e9rale".encode() in outs[0]["index.html"]


def test_outputs_use_unix_newlines(tmp_path: Path) -> None:
    spec = tmp_path / "spec.json"
    spec.write_bytes((_spec().model_dump_json(indent=2, exclude_none=True) + "\n").encode("utf-8"))
    out = tmp_path / "site"
    assert _run(["site", str(spec), str(out)], ascii_defaults=False).returncode == 0
    assert all(b"\r\n" not in p.read_bytes() for p in out.rglob("*") if p.is_file())
