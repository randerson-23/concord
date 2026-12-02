"""Key-free table extraction: FIX field tables become cited facts (item 29, D38).

Many RoE documents carry their fields as tables with a ``Tag`` column. Those rows become
:class:`FieldFact` values with a verbatim quote and no model call, so they pass the same citation
check as model output (D10): a quote is kept only if it appears on its cited page. Rows whose quote
cannot be verified are counted and left out. An optional audit compares the facts with the FIX
dictionary (item 24). Generic: no per-broker code.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from concord.fixdict import FixDictionary
from concord.ir import Citation
from concord.lint import types_conflict, value_allowed
from concord.pdf import Page
from concord.verify import fold

_NONALNUM = re.compile(r"[^a-z0-9]")
_TAG = {"tag", "tagnumber", "tagno", "fixtag", "tagnum"}
_NAME = {"fieldname", "name", "field", "parametername", "parameter"}
_TYPE = {"datatype", "type", "format"}
_REQ = {"reqd", "req", "required", "mandatory", "reqrd"}
_VALUES = {"values", "validvalues", "value", "allowedvalues", "possiblevalues"}
_DESC = {"description", "comments", "comment", "notes", "meaning", "usage"}
_ENUM = re.compile(
    r"(?<![\w.])(?P<value>[A-Za-z0-9_.+-]{1,12})\s*(?P<sep>=|:)\s*(?P<text>[^;=:\n]+?)"
    r"(?=\s+[A-Za-z0-9_.+-]{1,12}\s*[=:]|[;,]|$)"
)
_TAGCELL = re.compile(r"^(?P<lead>(?:FIX-?\s*|[^\w\s]+\s*)*)(?P<tag>\d+)$", re.I)
_YES = {"y", "yes", "required", "mandatory", "true", "r"}
_NO = {"n", "no", "optional", "false", "o"}
USER_DEFINED = (range(5000, 10000), range(20000, 40000))


def parse_tag(cell: str) -> tuple[int, bool] | None:
    """(tag, nested) from a tag cell such as ``448``, ``FIX- 49`` or ``⇒ 448``; None otherwise.

    A leading symbol that is not ``FIX-`` (an arrow or bullet) marks a repeating-group member.
    """
    m = _TAGCELL.match(cell.strip())
    if m is None:
        return None
    lead = re.sub(r"FIX-?\s*", "", m["lead"], flags=re.I).strip()
    return int(m["tag"]), bool(lead)


def _trim_meaning(text: str, value: str) -> str:
    """Drop trailing per-column marks (``d d d`` or ``Yes Yes``) that table layout leaves behind."""
    words = text.split()
    while words and (words[-1] == value or words[-1] in ("Yes", "No")):
        words.pop()
    return " ".join(words)


def _norm(cell: str) -> str:
    return _NONALNUM.sub("", cell.lower())  # punctuation goes: both Req'd spellings give reqd


@dataclass(frozen=True)
class EnumFact:
    value: str
    meaning: str
    citation: Citation


@dataclass(frozen=True)
class FieldFact:
    tag: int
    name: str | None
    type: str | None
    required: bool | None
    values: list[EnumFact]
    description: str | None
    group_tag: int | None  # the tag of the repeating group this row sits in
    citation: Citation


@dataclass
class TableReport:
    facts: list[FieldFact] = field(default_factory=list)
    tables: int = 0  # tables with a recognised header
    rows_seen: int = 0  # data rows in those tables
    skipped_non_integer: int = 0
    unquoted: int = 0  # rows whose quote did not verify against the page text

    def to_dict(self) -> dict[str, Any]:
        return {
            "tables": self.tables,
            "rows_seen": self.rows_seen,
            "facts": len(self.facts),
            "skipped_non_integer": self.skipped_non_integer,
            "unquoted": self.unquoted,
        }


def _columns(header: list[str]) -> dict[str, int] | None:
    cols: dict[str, int] = {}
    for i, cell in enumerate(header):
        n = _norm(cell)
        for key, names in (
            ("tag", _TAG), ("name", _NAME), ("type", _TYPE),
            ("required", _REQ), ("values", _VALUES), ("description", _DESC),
        ):  # fmt: skip
            if n in names and key not in cols:
                cols[key] = i
                break
    return cols if "tag" in cols and len(cols) >= 2 else None


def _cell_getter(row: list[str], cols: dict[str, int]):
    def get(key: str) -> str | None:
        return row[cols[key]] if key in cols and cols[key] < len(row) else None

    return get


def _clean_name(name: str | None) -> str | None:
    """A field name without a trailing note such as ``(repeating group)``."""
    return re.sub(r"\s*\([^)]*\)$", "", name).strip() or name if name else name


def _required(cell: str | None) -> bool | None:
    if cell is None:
        return None
    n = _norm(cell)
    return True if n in _YES else False if n in _NO else None


def _quote(row: list[str], page_text: str) -> str | None:
    """The longest run of leading cells (joined by spaces) that appears on the page."""
    haystack = fold(page_text)
    # The table reader appends a note printed under a row ("(repeating group)") to its first cell;
    # the page text has it elsewhere, so also try the cell without it.
    stripped = re.sub(r"\s*\([^)]*\)$", "", row[0]) if row else ""
    for end in range(len(row), 1, -1):
        for first in dict.fromkeys((row[0], stripped)):
            candidate = " ".join(c for c in [first, *row[1:end]] if c).strip()
            # A tag split by a line break ("FIX-" then "109") is one cell in the layout text but
            # two lines in the page text, where folding joins them; quote it as the page prints it.
            for text in (candidate, re.sub(r"^(FIX-)\s+", "\\1\n", candidate, flags=re.I)):
                if text and fold(text) in haystack:
                    return text
    return None


def _enums(cells: list[str], page: Page, source_id: str, locator: str) -> list[EnumFact]:
    out: list[EnumFact] = []
    haystack = fold(page.text)
    for cell in cells:
        for m in _ENUM.finditer(cell):
            meaning = _trim_meaning(m["text"].strip(), m["value"])
            if not meaning:
                continue
            # The quote is the cell's own text from the value to the end of the cleaned meaning.
            start = m.start("text") - m.start()
            raw = m.group(0)
            trimmed = raw[:start] + meaning if raw[start:].startswith(meaning) else raw.strip()
            use = trimmed if fold(trimmed) in haystack else None
            if use is None and fold(raw.strip()) in haystack:
                use = raw.strip()
            if use is None:
                continue
            out.append(
                EnumFact(
                    m["value"],
                    meaning,
                    Citation(source_id=source_id, page=page.number, quote=use, locator=locator),
                )
            )
    return out


def extract_fields(pages: Sequence[Page], source_id: str) -> TableReport:
    """Turn every recognised field table of ``pages`` into cited facts."""
    report = TableReport()
    for page in pages:
        for t_index, table in enumerate(page.tables, start=1):
            header_at = next(
                (i for i, row in enumerate(table.rows[:3]) if _columns(row) is not None), None
            )
            if header_at is None:
                continue
            cols = _columns(table.rows[header_at]) or {}
            report.tables += 1
            parent: int | None = None
            for r_index, row in enumerate(table.rows[header_at + 1 :], start=1):
                report.rows_seen += 1
                depth = table.depths[header_at + r_index] if table.depths else 0
                cell = _cell_getter(row, cols)
                parsed = parse_tag(cell("tag") or "")
                if parsed is None:
                    report.skipped_non_integer += 1
                    continue
                tag, nested = parsed
                is_member = depth >= 1 or nested
                if not is_member:
                    parent = tag  # a dropped row can still be the parent of the rows below it
                quote = _quote(row, page.text)
                if quote is None:
                    report.unquoted += 1
                    continue
                locator = f"table {t_index} row {r_index}"
                values = _enums(
                    [c for c in (cell("values"), cell("description")) if c],
                    page,
                    source_id,
                    locator,
                )
                report.facts.append(
                    FieldFact(
                        tag=tag,
                        name=_clean_name(cell("name")),
                        type=cell("type"),
                        required=_required(cell("required")),
                        values=values,
                        description=cell("description"),
                        group_tag=parent if is_member else None,
                        citation=Citation(
                            source_id=source_id, page=page.number, quote=quote, locator=locator
                        ),
                    )
                )
    return report


# --------------------------------------------------------------------------- audit


@dataclass(frozen=True)
class AuditFinding:
    kind: str  # name_differs | type_mismatch | extension_value | user_defined | inconsistent
    tag: int
    message: str
    citation: Citation

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "tag": self.tag, "message": self.message,
                "citation": self.citation.model_dump(exclude_none=True)}  # fmt: skip


def audit_fields(
    facts: Sequence[FieldFact], dictionary: FixDictionary | None
) -> list[AuditFinding]:
    """Compare the facts with the FIX dictionary (when given) and with each other."""
    findings: list[AuditFinding] = []
    seen: dict[int, FieldFact] = {}
    for f in facts:
        if any(f.tag in r for r in USER_DEFINED):
            findings.append(
                AuditFinding(
                    "user_defined", f.tag, f"tag {f.tag} is in a user-defined range", f.citation
                )
            )
        elif dictionary is not None and f.tag in dictionary.fields:
            entry = dictionary.fields[f.tag]
            ours, theirs_name = _norm(f.name or ""), _norm(entry.name)
            # A name clipped by its cell ("SubscriptionReque") is a prefix, not a disagreement.
            clipped = len(ours) >= 8 and theirs_name.startswith(ours)
            if f.name and ours != theirs_name and not clipped:
                msg = f"name {f.name!r} differs from the dictionary name {entry.name!r}"
                findings.append(AuditFinding("name_differs", f.tag, msg, f.citation))
            theirs = dictionary.base_type(f.tag) or ""
            if f.type and types_conflict(f.type.strip(), theirs) is not None:
                msg = f"type {f.type!r} conflicts with {theirs!r} ({entry.name})"
                findings.append(AuditFinding("type_mismatch", f.tag, msg, f.citation))
            codes = dictionary.codes(f.tag)
            for e in f.values if codes else []:
                if e.value not in codes.values and not value_allowed(e.value, entry.union):
                    msg = f"value {e.value!r} is not in code set {codes.name}: an extension"
                    findings.append(AuditFinding("extension_value", f.tag, msg, e.citation))
        first = seen.setdefault(f.tag, f)
        if first is not f and f.group_tag is None and first.group_tag is None:
            differs = [
                label
                for label, a, b in (
                    ("name", first.name, f.name),
                    ("type", first.type, f.type),
                )
                if a and b and _norm(a) != _norm(b)
            ]
            if differs:
                msg = f"tag {f.tag} is documented differently ({', '.join(differs)}) elsewhere"
                findings.append(AuditFinding("inconsistent", f.tag, msg, f.citation))
    findings.sort(key=lambda a: (a.tag, a.kind, a.citation.page or 0, a.message))
    return findings


# --------------------------------------------------------------------------- output


def fields_json(report: TableReport, findings: Sequence[AuditFinding]) -> str:
    data = {
        "summary": report.to_dict(),
        "facts": [
            {**asdict(f), "citation": f.citation.model_dump(exclude_none=True),
             "values": [{"value": e.value, "meaning": e.meaning,
                         "citation": e.citation.model_dump(exclude_none=True)} for e in f.values]}
            for f in report.facts
        ],
        "audit": [a.to_dict() for a in findings],
    }  # fmt: skip
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def audit_html(report: TableReport, findings: Sequence[AuditFinding], title: str) -> str:
    rows = "\n".join(
        "<tr>"
        + "".join(
            f"<td>{html.escape(str(c))}</td>"
            for c in (
                a.tag, a.kind, a.message,
                f"{a.citation.source_id} p.{a.citation.page} {a.citation.locator or ''}",
                a.citation.quote or "",
            )
        )
        + "</tr>"
        for a in findings
    )  # fmt: skip
    s = report.to_dict()
    summary = (
        f"{s['facts']} fields from {s['tables']} tables ({s['rows_seen']} rows; "
        f"{s['skipped_non_integer']} non-integer tags, {s['unquoted']} without a verifiable quote)"
    )
    head = "".join(f"<th>{h}</th>" for h in ("Tag", "Finding", "Detail", "Where", "Quote"))
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        "body{font:15px system-ui,sans-serif;margin:2rem auto;max-width:75rem;padding:0 1rem}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #888;padding:.3rem .5rem;"
        "text-align:left;vertical-align:top}</style></head>\n"
        f"<body><h1>{html.escape(title)}</h1><p>{html.escape(summary)}. "
        f"{len(findings)} audit findings.</p><table><tr>{head}</tr>\n{rows}\n"
        "</table></body></html>\n"
    )
