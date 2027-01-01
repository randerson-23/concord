"""Read a prose guide's strategy outlines, offline: what the tag tables lack (item 53, D66).

Some guides give one page per strategy: a heading, then ``Parameters:`` and ``- Name (mandatory)``
bullets. That is regular enough to read without a model, and it carries what the broker's tag
table does not: which parameters are mandatory, and the prose about each. The result has no tags
and no wire values (nothing here states them), so it is meant to be merged onto a table spec with
``concord merge``. Every fact carries the page and the verbatim line it came from.
"""

from __future__ import annotations

import re
from collections import Counter

from concord.extract import ReviewItem
from concord.ir import AlgoSpec, Citation, EnumLabel, Parameter, ParamType, SourceDocument, Strategy
from concord.pdf import Page

_PARAMETERS = re.compile(r"^\s*Parameters\s*:\s*$", re.IGNORECASE)
_BULLET = re.compile(r"^\s*[-\u2022\u2013]\s+(\S.*)$")
_SUB = re.compile(r"^\s*(?:[o\u25e6]\s+)(\S.*)$")
_LABEL = re.compile(r"^\s*(?:[o\u25e6]\s+)?([A-Z][\w/ ]{0,30}?)\s*:\s*(.*)$")
_MARKER = re.compile(r"\(\s*(mandatory|required|optional|recommended)\b[^)]*\)\s*$", re.IGNORECASE)
_TAIL_PAREN = re.compile(r"\s*\(([^()]*)\)\s*$")
_REQUIRED = {"mandatory", "required"}
MAX_DESCRIPTION = 600  # characters kept of one parameter's prose


def _running_header(pages: list[Page]) -> str | None:
    firsts = Counter(next((x.strip() for x in p.text.splitlines() if x.strip()), "") for p in pages)
    line, n = firsts.most_common(1)[0] if firsts else ("", 0)
    return line if line and n >= 2 and n * 2 >= len(pages) else None


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parameter(page: int, source_id: str, line: str, prose: list[str]) -> tuple[Parameter, bool]:
    """A parameter from its bullet line and the prose lines after it; second item: has a marker."""
    body = _BULLET.match(line)
    assert body is not None
    text = body.group(1).strip()
    marker = _MARKER.search(text)
    note: str | None = None
    if marker:
        required = marker.group(1).lower() in _REQUIRED
        name = _clean(text[: marker.start()])
    else:
        required = False
        paren = _TAIL_PAREN.search(text)
        name = _clean(text[: paren.start()]) if paren else _clean(text)
        note = f"({paren.group(1)})" if paren else None
    labels: list[EnumLabel] = []
    lead: list[str] = []  # prose before the first label belongs to the parameter itself
    texts: list[list[str]] = []
    for raw in prose:
        found = _LABEL.match(raw)
        if found is not None and (found.group(2) == "" or _SUB.match(raw)):
            labels.append(
                EnumLabel(
                    label=found.group(1).strip(),
                    citations=[Citation(source_id=source_id, page=page, quote=_clean(raw))],
                )
            )
            texts.append([found.group(2)] if found.group(2) else [])
        elif texts:
            texts[-1].append(_SUB.sub(r"\1", raw))
        else:
            lead.append(_SUB.sub(r"\1", raw))
    for label, words in zip(labels, texts, strict=True):
        label.description = _clean(" ".join(words))[:MAX_DESCRIPTION] or None
    parts = [p for p in (note, _clean(" ".join(lead))) if p]
    description = " ".join(parts)[:MAX_DESCRIPTION] or None
    cite = Citation(source_id=source_id, page=page, quote=_clean(line))
    param = Parameter(
        name=name,
        type=ParamType.STRING,
        required=required,
        description=description,
        enum_labels=labels or None,
        citations=[cite],
    )
    return param, marker is not None


def read_outline(
    pages: list[Page], source_id: str, *, title: str | None = None
) -> tuple[AlgoSpec, list[ReviewItem]]:
    """Strategies and parameters from per-strategy outline pages, and the review items.

    A strategy is a page whose first line (after a running header) is followed on the same page by
    ``Parameters:``. A parameter is a ``-`` bullet under it. Prose under a parameter is kept as its
    description only when it follows an ``o`` sub-bullet (sidebars and notes are left out).
    """
    header = _running_header(pages)
    strategies: list[Strategy] = []
    review: list[ReviewItem] = []
    for page in pages:
        lines = [x for x in page.text.splitlines() if x.strip()]
        if header and lines and lines[0].strip() == header:
            lines = lines[1:]
        start = next((i for i, x in enumerate(lines) if _PARAMETERS.match(x)), None)
        if start is None or start == 0 or len(lines) < 2:
            continue
        name = _clean(lines[0])
        if _BULLET.match(lines[0]) or name.endswith(":"):
            continue  # not a heading
        loc = f"Strategy[@name='{name}']"
        strategy = Strategy(
            name=name,
            label=name,
            citations=[Citation(source_id=source_id, page=page.number, quote=name)],
        )
        current: tuple[str, list[str], bool] | None = None
        for raw in [*lines[start + 1 :], "- end"]:  # the sentinel flushes the last parameter
            bullet = _BULLET.match(raw)
            if bullet is not None:
                if current is not None:
                    line, prose, _ = current
                    param, marked = _parameter(page.number, source_id, line, prose)
                    if param.name and all(p.name != param.name for p in strategy.parameters):
                        strategy.parameters.append(param)
                        ploc = f"{loc}/Parameter[@name='{param.name}']"
                        if not marked:
                            review.append(
                                ReviewItem(
                                    page.number,
                                    ploc,
                                    "outline_no_marker",
                                    "no (mandatory) or (optional) marker; read as not required",
                                    ((page.number, _clean(line)),),
                                )
                            )
                        review.append(
                            ReviewItem(
                                page.number,
                                ploc,
                                "outline_needs_table",
                                "tag and type come from a table spec: merge this outline with it",
                            )
                        )
                current = (raw, [], False)
            elif current is not None:
                line, prose, sub = current
                label = _LABEL.match(raw)
                if sub or _SUB.match(raw) or (label is not None and not label.group(2)):
                    current = (line, [*prose, raw], True)
        if strategy.parameters:
            strategies.append(strategy)
    seen: set[str] = set()
    unique = []
    for s in strategies:
        if s.name in seen:
            review.append(
                ReviewItem(
                    s.citations[0].page,
                    f"Strategy[@name='{s.name}']",
                    "outline_duplicate",
                    "another page has the same heading; the first was kept",
                )
            )
        else:
            seen.add(s.name)
            unique.append(s)
    spec = AlgoSpec(
        strategies=unique,
        sources=[SourceDocument(id=source_id, title=title or source_id, kind="pdf")],
    )
    return spec, review
