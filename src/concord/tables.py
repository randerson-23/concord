"""Key-free table extraction: FIX field tables become cited facts (item 29, D38).

Many RoE documents carry their fields as tables with a ``Tag`` column. Those rows become
:class:`FieldFact` values with a verbatim quote and no model call, so they pass the same citation
check as model output (D10): a quote is kept only if it appears on its cited page. Rows whose quote
cannot be verified are counted and left out. An optional audit compares the facts with the FIX
dictionary (item 24). Generic: no per-broker code.
"""

from __future__ import annotations

import html
import itertools
import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from concord.fixdict import FixDictionary
from concord.ir import Citation
from concord.lint import types_conflict, value_allowed
from concord.pdf import Page, Table, _cells, repair_split_glyphs
from concord.verify import fold

_NONALNUM = re.compile(r"[^a-z0-9]")
_TAG = {"tag", "tagnumber", "tagno", "fixtag", "tagnum"}
_NAME = {"fieldname", "name", "field", "parametername", "parameter", "tagname"}
_TYPE = {"datatype", "type", "format"}
_REQ = {"reqd", "req", "required", "mandatory", "reqrd"}
_VALUES = {"values", "validvalues", "value", "allowedvalues", "possiblevalues",
           "supportedvalues", "supportedvalue"}  # fmt: skip
_DESC = {"description", "comments", "comment", "notes", "meaning", "usage"}
_Q = "['\"\u2018\u2019\u201c\u201d]?"  # a code may be quoted: '1' = VWAP, "Y" = Yes
_ENUM = re.compile(
    rf"(?<![\w.]){_Q}(?P<value>\d+|[A-Za-z0-9_.+-]{{1,4}}){_Q}\s*(?P<sep>=|:)\s*"
    r"(?P<text>[^;=:\n]+?)"
    r"(?=\s+['\"\u2018\u2019\u201c\u201d]?(?:\d+|[A-Za-z0-9_.+-]{1,4})['\"\u2018\u2019\u201c\u201d]?"
    r"\s*[=:]|[;,]|$)"
)
_FOR = re.compile(
    rf"(?<![\w.]){_Q}(?P<value>\d+|[A-Za-z0-9_.+-]{{1,4}}){_Q}\s+for\s+"
    r"(?P<text>[A-Za-z][^;=:'\"\u2018\u2019\u201c\u201d\n]*?)"
    r"(?=\s+['\"\u2018\u2019\u201c\u201d](?:\d+|[A-Za-z0-9_.+-]{1,4})['\"\u2018\u2019\u201c\u201d]"
    r"\s+for\s|[;,]|$)"
)
_QUOTED = "['\"\u2018\u201c]"
_QUOTED_END = "['\"\u2019\u201d]"
_BARE = re.compile(rf"{_QUOTED}(?P<value>[A-Za-z0-9_.+-]{{1,20}}){_QUOTED_END}")
_RANGE = re.compile(
    r"(?:valid\s+values\s+)?(?:between|from)\s+(?P<lo>-?\d+(?:\.\d+)?)\s+(?:and|to)\s+"
    r"(?P<hi>-?\d+(?:\.\d+)?)|(?:valid\s+values\s*[:=]?\s*)(?P<lo2>-?\d+(?:\.\d+)?)\s*-\s*"
    r"(?P<hi2>-?\d+(?:\.\d+)?)",
    re.I,
)
_TIME = re.compile(
    r"(?:\b\d{8}-)?\b\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?\b"
)  # 09:25:00, 20260101-09:30:00
_TAGCELL = re.compile(r"^(?P<lead>(?:FIX-?\s*|[^\w\s]+\s*)*)(?P<tag>\d+)$", re.I)
_YES = {"y", "yes", "required", "mandatory", "true", "r"}
_NO = {"n", "no", "optional", "false", "o"}
_INDENT_STEP = 3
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
    section: str | None = None  # the nearest heading above the row, e.g. "7.1 New Order - Single"
    msg_type: str | None = None  # from "MsgType = D" or "[35=D]" in the section
    min_value: str | None = None  # "Valid values between 1 and 100" (item 36)
    max_value: str | None = None
    range_citation: Citation | None = None


@dataclass
class TableReport:
    facts: list[FieldFact] = field(default_factory=list)
    tables: int = 0  # tables with a recognised header
    rows_seen: int = 0  # data rows in those tables
    skipped_non_integer: int = 0
    unquoted: int = 0  # rows whose quote did not verify against the page text
    warnings: list[str] = field(default_factory=list)  # for example a repeated code, new meaning

    def to_dict(self) -> dict[str, Any]:
        return {
            "tables": self.tables,
            "rows_seen": self.rows_seen,
            "facts": len(self.facts),
            "skipped_non_integer": self.skipped_non_integer,
            "unquoted": self.unquoted,
            "warnings": len(self.warnings),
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
        if "YYYY" in cell:
            continue  # a date or time format such as YYYYMMDD-HH:MM:SS, not a list of codes
        # Times and timestamps are not code lists: blank them out (same length, so offsets hold).
        masked = _TIME.sub(lambda t: "\u2400" * len(t.group()), cell)
        for m in _ENUM.finditer(masked):
            if m["value"].upper() in _FORMAT_PARTS:
                continue
            meaning = _trim_meaning(cell[m.start("text") : m.end("text")].strip(), m["value"])
            if not meaning:
                continue
            # The quote is the cell's own text from the value to the end of the cleaned meaning.
            start = m.start("text") - m.start()
            raw = cell[m.start() : m.end()]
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
        if not any(_ENUM.finditer(masked)):
            out += _for_and_bare(cell, masked, haystack, page, source_id, locator)
    return out


def _for_and_bare(
    cell: str, masked: str, haystack: str, page: Page, source_id: str, locator: str
) -> list[EnumFact]:
    """``'1' for Market '2' for Limit``, and bare quoted lists (meaning = code)."""
    found: list[EnumFact] = []

    def cite(quote: str) -> Citation | None:
        quote = quote.strip()
        if not quote or fold(quote) not in haystack:
            return None
        return Citation(source_id=source_id, page=page.number, quote=quote, locator=locator)

    for m in _FOR.finditer(masked):
        if m["value"].upper() in _FORMAT_PARTS:
            continue
        meaning = _trim_meaning(cell[m.start("text") : m.end("text")].strip(), m["value"])
        cit = cite(cell[m.start() : m.start("text")] + meaning)
        if meaning and cit:
            found.append(EnumFact(m["value"], meaning, cit))
    if found:
        return found
    for m in _BARE.finditer(masked):
        value = m["value"]
        if value.upper() in _FORMAT_PARTS or "\u2400" in value:
            continue
        cit = cite(cell[m.start() : m.end()])
        if cit:
            found.append(EnumFact(value, value, cit))
    return found


def _range(
    cells: list[str], page: Page, source_id: str, locator: str
) -> tuple[str, str, Citation] | None:
    """(min, max, citation) from "Valid values between 1 and 100", or None."""
    haystack = fold(page.text)
    for cell in cells:
        m = _RANGE.search(cell)
        if m is None:
            continue
        lo, hi = m["lo"] or m["lo2"], m["hi"] or m["hi2"]
        quote = m.group().strip()
        if fold(quote) in haystack:
            cit = Citation(source_id=source_id, page=page.number, quote=quote, locator=locator)
            return lo, hi, cit
    return None


_FORMAT_PARTS = {"HH", "MM", "SS", "SSS", "DD", "YY", "YYYY"}
_HEADING = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z][A-Za-z]")
_NUMBERING = re.compile(r"^\d+(?:\.\d+)*\.?$")
_TITLE_WORDS = 8


def is_heading(text: str) -> bool:
    """A number followed by a short title (``7.1 New Order - Single``), not a sentence."""
    if not _HEADING.match(text):
        return False
    title = text.split(None, 1)[1]
    return (
        len(title.split()) <= _TITLE_WORDS
        and not re.search(r"[.,;:]\s", title)
        and not title.endswith((".", ",", ";", ":"))
    )


_MSGTYPE = re.compile(r"(?:\b35\s*=\s*|MsgType\s*=\s*)(?P<t>[A-Za-z0-9]{1,3})\b")
_PAREN_TYPE = re.compile(r"\(([A-Z0-9]{1,2})\)\s*$")  # a heading such as "New Order Single (D)"
_TOL = 8  # characters of slack when matching a cell to a header column
_PROSE_WORDS = 6  # a lone cell with more words than this at the left edge is prose, not a fragment


@dataclass
class _Row:
    line: int
    cells: list[str]  # the first line's cells, in order (the quote comes from these)
    cols: dict[int, list[str]]  # header column index -> text pieces, wrapped lines appended
    depth: int
    section: str | None
    msg_type: str | None
    table: int
    ordinal: int
    colmap: dict[str, int]  # the header's column map this row was read under


def _column_of(x: int, starts: list[int]) -> int | None:
    """The header column a cell at ``x`` belongs to: the nearest start it is not left of (give or
    take ``_TOL``), so adjacent narrow columns do not swallow each other's cells."""
    near = [(abs(x - start), j) for j, start in enumerate(starts) if x >= start - _TOL]
    return min(near)[1] if near else None


def _heading_msg_type(heading: str) -> str | None:
    """A message type named by a heading: ``35=D``, ``MsgType = D`` or a trailing ``(D)``."""
    m = _MSGTYPE.search(heading) or _PAREN_TYPE.search(heading)
    return (m["t"] if "t" in m.groupdict() else m[1]) if m else None


def _join_name(parts: list[str], page_text: str) -> tuple[str, str]:
    """A name cell with its wrapped fragments: (the name, the name as the page prints it).

    A fragment is joined only where the page text confirms it. When the page prints a space where
    the cell broke (``MinParticpationRat e``) and the fragment continues the word, the name has no
    space but the quote keeps the page's spelling, so the quote still verifies.
    """
    haystack = fold(page_text)
    name = quoted = parts[0]
    for frag in parts[1:]:
        if " " not in frag and fold(name + frag) in haystack:
            name, quoted = name + frag, quoted + frag  # a word cut by the cell width
        elif fold(f"{quoted} {frag}") in haystack:
            continues = " " not in frag and name[-1:].isalpha() and frag[:1].islower()
            name = name + frag if continues else f"{name} {frag}"
            quoted = f"{quoted} {frag}"
        else:
            break
    return name, quoted


def _scan_page(page: Page, state: dict[str, Any], report: TableReport, rows: list[_Row]) -> None:
    """Walk one page's layout lines, carrying the header, section and message type across pages."""
    table_no = 0
    in_table = False
    current: _Row | None = None
    if page.locator:  # an HTML page is one h1/h2 section: its heading is the section
        state.update(header=None, section=page.locator, msg_type=None)
        state["msg_type"] = _heading_msg_type(page.locator)
    lines = page.layout_text.splitlines()
    for number, line in enumerate(lines):
        cells = _cells(line)
        if not cells:
            continue  # blank lines are gaps inside a table
        texts = [t for _, t in cells]
        header = _columns(texts) if len(cells) >= 2 else None
        if header is not None:
            state.update(header=header, starts=[x for x, _ in cells], base=cells[0][0])
            table_no += 1
            in_table, current = True, None
            report.tables += 1
            state["table"], state["ordinal"] = table_no, 0
            continue
        heading = " ".join(texts) if len(cells) == 2 and _NUMBERING.match(texts[0]) else texts[0]
        if len(cells) <= 2 and is_heading(heading) and cells[0][0] <= _TOL:
            state.update(header=None, section=heading, msg_type=_heading_msg_type(heading))
            in_table, current = False, None
            continue
        if state.get("header") is None:
            m = _MSGTYPE.search(line)
            if m and state.get("section"):
                state["msg_type"] = state.get("msg_type") or m["t"]
            continue
        starts: list[int] = state["starts"]
        cols: dict[str, int] = state["header"]
        first_x = cells[0][0]
        tag_text = next((t for x, t in cells if _column_of(x, starts) == cols["tag"]), "")
        parsed = parse_tag(tag_text)
        tag_first = cols["tag"] == 0
        looks_like_row = (
            tag_first
            and len(cells) >= 3
            and len(texts[0].split()) <= 4
            and not is_heading(texts[0])
            and _column_of(cells[1][0], starts) == 1
        )  # a row whose tag cell is not a number (counted and skipped)
        in_column = _column_of(first_x, starts) is not None
        pending = current.cols.get(cols["tag"], []) if current is not None else []
        if pending and re.fullmatch(r"FIX-?", pending[-1], re.I) and texts[0].isdigit():
            # The number of a tag cell that wrapped after "FIX-": this line continues that row.
            pending.append(texts[0])
            for x, t in cells[1:]:
                j = _column_of(x, starts)
                if j is not None and current is not None:
                    current.cols.setdefault(j, []).append(t)
            continue
        if (parsed is not None and in_column) or looks_like_row:
            in_table = True
            state["ordinal"] = state.get("ordinal", 0) + 1
            pieces: dict[int, list[str]] = {}
            for i, (x, t) in enumerate(cells):
                # A full row maps by position (glyph widths make x drift); a short one by x.
                j = i if len(cells) == len(starts) else _column_of(x, starts)
                if j is not None:
                    pieces.setdefault(j, []).append(t)
            depth = 1 if first_x - state["base"] > _INDENT_STEP else 0
            current = _Row(
                number, texts, pieces, depth, state.get("section"), state.get("msg_type"),
                state.get("table", 1), state["ordinal"], cols,
            )  # fmt: skip
            rows.append(current)
            m = _MSGTYPE.search(line)
            if m and state.get("msg_type") is None:
                state["msg_type"] = m["t"]
                for r in rows:  # rows above it in the same section share the message type
                    if r.section == state.get("section") and r.msg_type is None:
                        r.msg_type = m["t"]
            continue
        # not a row start: a wrapped line of the current row, or prose that ends the table
        lone_prose = len(cells) == 1 and first_x <= _TOL and len(texts[0].split()) > _PROSE_WORDS
        aligned = all(_column_of(x, starts) is not None for x, _ in cells)
        if all(_column_of(x, starts) == cols["tag"] for x, _ in cells):
            # text that sits only in the tag column but is not a tag is prose, not a wrapped cell
            aligned = aligned and all(re.fullmatch(r"(?:FIX-?\s*)?\d*\W*", t, re.I) for t in texts)
        if current is not None and aligned and in_table and not lone_prose:
            for x, t in cells:
                j = _column_of(x, starts)
                if j is not None:
                    current.cols.setdefault(j, []).append(t)
        else:
            in_table, current = False, None  # prose; the header map still carries (page break)
        m = _MSGTYPE.search(line)
        if m and state.get("msg_type") is None and state.get("section"):
            state["msg_type"] = m["t"]


def _dedupe_values(values: list[EnumFact], warnings: list[str], where: str) -> list[EnumFact]:
    """Keep the first of a repeated code; warn when a repeat means something else."""
    kept: dict[str, EnumFact] = {}
    for e in values:
        first = kept.setdefault(e.value, e)
        if first is not e and fold(first.meaning) != fold(e.meaning):
            warnings.append(
                f"{where}: value {e.value!r} is {first.meaning!r} and {e.meaning!r}; kept the first"
            )
    return list(kept.values())


def _adopt_leading_fragments(rows: list[_Row], page_text: str) -> None:
    """Move a name fragment printed above its row (a vertically centred cell) to that row.

    The line above ``ansactionId`` carries ``AllocTradingVenueTr`` in the name column, which the
    scan attached to the previous row; if the two joined are in the page text they are one name.
    """
    haystack = fold(page_text)
    for prev, row in itertools.pairwise(rows):
        tag_col = row.colmap["tag"]
        above = prev.cols.get(tag_col, [])
        if len(above) > 1 and re.fullmatch(r"FIX-?", above[-1], re.I):
            row.cols.setdefault(tag_col, []).insert(0, above.pop())  # "FIX-" printed above its row
        name_col = row.colmap.get("name")
        if name_col is None or len(prev.cols.get(name_col, [])) < 2:
            continue
        parts = row.cols.get(name_col, [])
        head = prev.cols[name_col][-1]
        if parts and parts[0][:1].islower() and fold(head + parts[0]) in haystack:
            parts[0] = head + parts[0]
            prev.cols[name_col].pop()
            row.cells = [parts[0] if c == parts[0][len(head) :] else c for c in row.cells]


def extract_fields(pages: Sequence[Page], source_id: str) -> TableReport:
    """Turn every recognised field table of ``pages`` into cited facts.

    The header row of a table sets the column positions; they carry to headerless rows below it,
    over blocks the table reader would split and over page breaks, until a new heading or header.
    """
    report = TableReport()
    state: dict[str, Any] = {}
    for page in pages:
        rows: list[_Row] = []
        _scan_page(page, state, report, rows)
        parent: int | None = None
        _adopt_leading_fragments(rows, page.text)
        for row in rows:
            report.rows_seen += 1
            key_cols = row.colmap
            names = {k: " ".join(row.cols.get(i, [])).strip() or None for k, i in key_cols.items()}
            parsed = parse_tag(names.get("tag") or "")
            if parsed is None:
                report.skipped_non_integer += 1
                continue
            tag, nested = parsed
            is_member = row.depth >= 1 or nested
            if not is_member:
                parent = tag
            name_parts = row.cols.get(key_cols["name"], []) if "name" in key_cols else []
            name, quoted_name = _join_name(name_parts, page.text) if name_parts else (None, None)
            cells = [quoted_name if name and c == name_parts[0] else c for c in row.cells]
            tag_parts = row.cols.get(key_cols["tag"], [])
            if len(tag_parts) > 1 and cells and cells[0] in tag_parts:
                cells[0] = " ".join(tag_parts)  # "FIX-" + "8": the tag as one cell
            cells = repair_split_glyphs(Table(page.number, [cells]), page.text).rows[0]
            quote = _quote(cells, page.text)
            if quote is None:
                report.unquoted += 1
                continue
            # An HTML page is a section: its heading is the locator (D25, D26), so it verifies.
            locator = page.locator or f"table {row.table} row {row.ordinal}"
            values_cells = [names[k] for k in ("values", "description") if names.get(k)]
            where = f"tag {tag} {locator} p.{page.number}"
            enums = _enums([names["values"]] if names.get("values") else values_cells,
                           page, source_id, locator)  # fmt: skip
            if not enums and names.get("values") and names.get("description"):
                enums = _enums([names["description"]], page, source_id, locator)
            bounds = _range(values_cells, page, source_id, locator)
            report.facts.append(
                FieldFact(
                    tag=tag,
                    name=_clean_name(name),
                    type=names.get("type"),
                    required=_required(names.get("required")),
                    values=_dedupe_values(enums, report.warnings, where),
                    description=names.get("description"),
                    group_tag=parent if is_member else None,
                    citation=Citation(
                        source_id=source_id, page=page.number, quote=quote, locator=locator
                    ),
                    section=row.section,
                    msg_type=row.msg_type,
                    min_value=bounds[0] if bounds else None,
                    max_value=bounds[1] if bounds else None,
                    range_citation=bounds[2] if bounds else None,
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
    section: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "tag": self.tag, "message": self.message,
                "section": self.section,
                "citation": self.citation.model_dump(exclude_none=True)}  # fmt: skip


def audit_fields(
    facts: Sequence[FieldFact], dictionary: FixDictionary | None
) -> list[AuditFinding]:
    """Compare the facts with the FIX dictionary (when given) and with each other."""
    findings: list[AuditFinding] = []
    seen: dict[tuple[str | None, int], FieldFact] = {}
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
                findings.append(AuditFinding("name_differs", f.tag, msg, f.citation, f.section))
            theirs = dictionary.base_type(f.tag) or ""
            if f.type and types_conflict(f.type.strip(), theirs) is not None:
                msg = f"type {f.type!r} conflicts with {theirs!r} ({entry.name})"
                findings.append(AuditFinding("type_mismatch", f.tag, msg, f.citation, f.section))
            codes = dictionary.codes(f.tag)
            for e in f.values if codes else []:
                if e.value not in codes.values and not value_allowed(e.value, entry.union):
                    msg = f"value {e.value!r} is not in code set {codes.name}: an extension"
                    findings.append(
                        AuditFinding("extension_value", f.tag, msg, e.citation, f.section)
                    )
        # a tag may legitimately differ between messages, so compare within one message context
        first = seen.setdefault((f.msg_type or f.section, f.tag), f)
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
                findings.append(AuditFinding("inconsistent", f.tag, msg, f.citation, f.section))
    findings.sort(key=lambda a: (a.section or "", a.tag, a.kind, a.citation.page or 0, a.message))
    return findings


# --------------------------------------------------------------------------- output


def fields_json(report: TableReport, findings: Sequence[AuditFinding]) -> str:
    sections: dict[str, dict[str, Any]] = {}
    for f in report.facts:
        key = f.section or "(no heading)"
        entry = sections.setdefault(key, {"section": key, "msg_type": f.msg_type, "fields": 0})
        entry["fields"] += 1
        entry["msg_type"] = entry["msg_type"] or f.msg_type
    data = {
        "summary": report.to_dict(),
        "sections": list(sections.values()),
        "facts": [
            {**asdict(f), "citation": f.citation.model_dump(exclude_none=True),
             "range_citation": f.range_citation.model_dump(exclude_none=True)
             if f.range_citation else None,
             "values": [{"value": e.value, "meaning": e.meaning,
                         "citation": e.citation.model_dump(exclude_none=True)} for e in f.values]}
            for f in report.facts
        ],
        "audit": [a.to_dict() for a in findings],
    }  # fmt: skip
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def audit_html(report: TableReport, findings: Sequence[AuditFinding], title: str) -> str:
    """Findings grouped by the section (message) they were found in. No JavaScript."""
    head = "".join(f"<th>{h}</th>" for h in ("Tag", "Finding", "Detail", "Where", "Quote"))
    groups: dict[str, list[AuditFinding]] = {}
    for a in findings:
        groups.setdefault(a.section or "(no heading)", []).append(a)
    body = []
    for section, items in groups.items():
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
            for a in items
        )  # fmt: skip
        body.append(
            f"<h2>{html.escape(section)} ({len(items)})</h2>"
            f"<table><tr>{head}</tr>\n{rows}\n</table>"
        )
    s = report.to_dict()
    summary = (
        f"{s['facts']} fields from {s['tables']} tables ({s['rows_seen']} rows; "
        f"{s['skipped_non_integer']} non-integer tags, {s['unquoted']} without a verifiable quote)"
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        "body{font:15px system-ui,sans-serif;margin:2rem auto;max-width:75rem;padding:0 1rem}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #888;padding:.3rem .5rem;"
        "text-align:left;vertical-align:top}</style></head>\n"
        f"<body><h1>{html.escape(title)}</h1><p>{html.escape(summary)}. "
        f"{len(findings)} audit findings.</p>\n" + "\n".join(body) + "\n</body></html>\n"
    )
