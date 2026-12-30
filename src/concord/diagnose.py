"""Why is the result empty? A plain-words verdict on what a PDF is (item 44, D57).

Nothing here reads the document again: it takes counts the table extractor already has. The rules
are first guesses (constants below), tuned on two public documents; a wrong verdict only changes
the advice shown, never the converted output.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from concord.pdf import Page
from concord.tables import TableReport

# First guesses, from two public documents (D57). Change them with evidence, not by feel.
ROE_MIN_FIELDS = (
    20  # at least this many field rows and no strategies: it is a rules-of-engagement file
)
PROSE_MAX_TABLES = 3  # a prose guide has fewer tables than this...
PROSE_MIN_PAGES = 2  # ...and at least this many pages...
OUTLINE_MIN_STRATEGIES = 2  # a prose guide with this many outline pages reads as an outline
PROSE_MIN_CHARS = 1500  # ...with more than this many characters of text each

Verdict = Literal["ok", "looks_like_roe", "looks_like_prose", "outline", "nothing_found"]


@dataclass(frozen=True)
class Diagnosis:
    mode: str  # "algo" or "roe": what the person asked for
    pages: int
    tables: int
    fields: int
    strategy_table: bool
    strategies: int
    parameters: int
    text_chars: int
    verdict: Verdict
    outline: int = 0  # strategies read from a prose guide's per-strategy pages (item 53)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2) + "\n"


def diagnose(
    pages: list[Page],
    report: TableReport,
    *,
    mode: str = "algo",
    strategy_table: bool = False,
    strategies: int = 0,
    parameters: int = 0,
    outline: int = 0,
) -> Diagnosis:
    text_rich = sum(1 for p in pages if len(p.text) > PROSE_MIN_CHARS)
    fields = len(report.facts)
    found = strategies >= 1 if mode == "algo" else fields >= 1
    if found:
        verdict: Verdict = "ok"
    elif mode == "algo" and fields >= ROE_MIN_FIELDS:
        verdict = "looks_like_roe"
    elif report.tables < PROSE_MAX_TABLES and text_rich >= PROSE_MIN_PAGES:
        verdict = (
            "outline"
            if mode == "algo" and outline >= OUTLINE_MIN_STRATEGIES
            else "looks_like_prose"
        )
    else:
        verdict = "nothing_found"
    return Diagnosis(
        mode,
        len(pages),
        report.tables,
        fields,
        strategy_table,
        strategies,
        parameters,
        sum(len(p.text) for p in pages),
        verdict,
        outline if verdict == "outline" else 0,
    )


def message(d: Diagnosis) -> str:
    """The verdict in plain words, for the page and for the command line."""
    if d.verdict == "ok":
        if d.mode == "algo":
            return f"Found {d.strategies} strategies and {d.parameters} parameters."
        return f"Found {d.fields} FIX fields in {d.tables} tables."
    if d.verdict == "outline":
        return (
            f"Found {d.strategies} strategies and their parameters in prose. Tags and wire values "
            "need the broker's tag table: merge with it (`concord merge`) or add it to the same "
            "upload."
        )
    if d.verdict == "looks_like_roe":
        return (
            f"No strategy table found. This PDF has {d.fields} FIX fields in {d.tables} tables, so "
            "it looks like a rules of engagement document."
        )
    if d.verdict == "looks_like_prose":
        return (
            "This looks like a prose guide: it has long text and few tables. The offline converter "
            "reads field tables. Prose needs live extraction, which sends the text to Anthropic "
            "under your own API key. Check your firm's policy before you use it on any document "
            "you received under NDA."
        )
    if d.text_chars == 0:
        return (
            "This PDF has no text layer (it is probably scanned images). Concord does not do OCR, "
            "so there is nothing to read."
        )
    return (
        f"Nothing recognisable was found: {d.pages} pages, {d.tables} tables, {d.fields} FIX "
        "fields. If this is a specification, its tables may be drawn as images or in an unusual "
        "layout."
    )


def verdict_line(d: Diagnosis) -> str | None:
    """One line for stderr, or None when the result is fine."""
    return None if d.verdict == "ok" else f"note: {message(d)}"


def write(path: str | Path, d: Diagnosis) -> None:
    Path(path).write_text(d.to_json(), encoding="utf-8", newline="\n")
