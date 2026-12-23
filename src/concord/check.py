"""Does a broker's FIXatdl match its own PDF? (item 46, D59)

``check_specs(atdl, doc)`` compares the spec read from a broker's FIXatdl file with the spec read
from the broker's document and reports each difference as "the FIXatdl says X, the document says Y
(page N, quote)". It is a framing of the matching a diff does, not a change report: neither side is
"old". A finding about a fact the document does not cite is never reported as a mismatch; it goes to
``unverified``, because Concord does not ship guesses.

Matching: strategies by wire value (when it names exactly one strategy on each side), then by name;
parameters by tag (exactly one on each side), then by name. These are the keys ``diff_specs`` uses,
in the order a check needs: the identifier first. Nothing is read from the network.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from concord.ir import AlgoSpec, Citation, Parameter, ParamType, Strategy
from concord.lint import types_conflict
from concord.orchestra import datatype_name

KINDS = (
    "missing_in_atdl",
    "extra_in_atdl",
    "wire_value_differs",
    "tag_differs",
    "type_differs",
    "required_differs",
    "enum_missing_in_atdl",
    "enum_extra_in_atdl",
)
_NONALNUM = re.compile(r"[^a-z0-9]")


@dataclass(frozen=True)
class Finding:
    kind: str
    location: str
    atdl: str | None  # what the FIXatdl says (None: it has nothing there)
    doc: str | None  # what the document says (None: it has nothing there)
    citation: Citation | None = None  # the document's page and quote, when it has one

    def to_dict(self) -> dict[str, object]:
        out: dict[str, object] = {
            "kind": self.kind,
            "location": self.location,
            "atdl": self.atdl,
            "doc": self.doc,
        }
        if self.citation is not None:
            out["page"] = self.citation.page
            out["quote"] = self.citation.quote
        return out

    def to_text(self) -> str:
        where = ""
        if self.citation is not None:
            page = f"p.{self.citation.page} " if self.citation.page else ""
            where = f'  [{page}"{self.citation.quote}"]' if self.citation.quote else f"  [{page}]"
        return (
            f"{self.kind}: {self.location}: FIXatdl {_show(self.atdl)}, "
            f"document {_show(self.doc)}{where}"
        )


@dataclass
class CheckReport:
    findings: list[Finding] = field(default_factory=list)
    unverified: list[Finding] = field(default_factory=list)  # the document does not cite the fact

    def by_kind(self) -> dict[str, int]:
        return {k: n for k in KINDS if (n := sum(1 for f in self.findings if f.kind == k))}

    def to_dict(self) -> dict[str, object]:
        return {
            "summary": self.by_kind(),
            "findings": [f.to_dict() for f in self.findings],
            "unverified": [f.to_dict() for f in self.unverified],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"

    def to_text(self) -> str:
        if not self.findings and not self.unverified:
            return "The FIXatdl matches the document: no differences found."
        lines = [
            f"{len(self.findings)} difference(s): "
            + ", ".join(f"{n} {k}" for k, n in self.by_kind().items())
            if self.findings
            else "No differences."
        ]
        lines += [f"  {f.to_text()}" for f in self.findings]
        if self.unverified:
            lines.append(
                f"{len(self.unverified)} difference(s) the document does not cite (not judged):"
            )
            lines += [f"  {f.to_text()}" for f in self.unverified]
        return "\n".join(lines)


def _show(v: str | None) -> str:
    return "has nothing" if v is None else repr(v)


def _norm(name: str) -> str:
    return _NONALNUM.sub("", name.lower())


def _first(cites: list[Citation]) -> Citation | None:
    return next((c for c in cites if c.quote or c.page), None)


def _spath(s: Strategy) -> str:
    return f"Strategy[@name='{s.name}']"


def _ppath(s: Strategy, p: Parameter) -> str:
    return f"{_spath(s)}/Parameter[@name='{p.name}']"


def match_strategies(
    atdl: list[Strategy], doc: list[Strategy]
) -> tuple[list[tuple[Strategy, Strategy]], list[Strategy], list[Strategy]]:
    """Pairs (atdl, doc), then the document strategies and the FIXatdl strategies left over."""
    pairs: list[tuple[Strategy, Strategy]] = []
    left_a, left_d = list(atdl), list(doc)
    for key in (lambda s: s.wire_value, lambda s: _norm(s.name)):
        for d in list(left_d):
            k = key(d)
            if k is None:
                continue
            a_hits = [a for a in left_a if key(a) == k]
            d_hits = [x for x in left_d if key(x) == k]
            if len(a_hits) == 1 and len(d_hits) == 1:
                pairs.append((a_hits[0], d))
                left_a.remove(a_hits[0])
                left_d.remove(d)
    order = {id(s): i for i, s in enumerate(doc)}
    pairs.sort(key=lambda p: order[id(p[1])])
    return pairs, left_d, left_a


def match_parameters(
    atdl: list[Parameter], doc: list[Parameter]
) -> tuple[list[tuple[Parameter, Parameter]], list[Parameter], list[Parameter]]:
    pairs: list[tuple[Parameter, Parameter]] = []
    left_a, left_d = list(atdl), list(doc)
    for key in (lambda p: p.fix_tag, lambda p: _norm(p.name)):
        for d in list(left_d):
            k = key(d)
            if k is None:
                continue
            a_hits = [a for a in left_a if key(a) == k]
            d_hits = [x for x in left_d if key(x) == k]
            if len(a_hits) == 1 and len(d_hits) == 1:
                pairs.append((a_hits[0], d))
                left_a.remove(a_hits[0])
                left_d.remove(d)
    order = {id(p): i for i, p in enumerate(doc)}
    pairs.sort(key=lambda p: order[id(p[1])])
    return pairs, left_d, left_a


def _type_name(t: ParamType) -> str:
    return datatype_name(t)


def check_specs(atdl: AlgoSpec, doc: AlgoSpec) -> CheckReport:
    report = CheckReport()

    def add(kind, location, a, d, fact_cites: list[Citation] | None) -> None:
        """A finding; if the document side is a fact it does not cite, it is only unverified."""
        cite = _first(fact_cites) if fact_cites is not None else None
        finding = Finding(kind, location, a, d, cite)
        if fact_cites is not None and cite is None:
            report.unverified.append(finding)
        else:
            report.findings.append(finding)

    pairs, only_doc, only_atdl = match_strategies(atdl.strategies, doc.strategies)
    for d in only_doc:
        add("missing_in_atdl", _spath(d), None, d.wire_value or d.name, d.citations)
    for a in only_atdl:
        add("extra_in_atdl", _spath(a), a.wire_value or a.name, None, None)
    for a, d in pairs:
        if a.wire_value is not None and d.wire_value is not None and a.wire_value != d.wire_value:
            add("wire_value_differs", _spath(d), a.wire_value, d.wire_value, d.citations)
        _check_parameters(a, d, add)
    report.findings.sort(key=lambda f: (KINDS.index(f.kind), f.location))
    report.unverified.sort(key=lambda f: (KINDS.index(f.kind), f.location))
    return report


def _check_parameters(a: Strategy, d: Strategy, add) -> None:
    pairs, only_doc, only_atdl = match_parameters(a.parameters, d.parameters)
    for p in only_doc:
        add("missing_in_atdl", _ppath(d, p), None, _tag(p), p.citations)
    for p in only_atdl:
        add("extra_in_atdl", _ppath(a, p), _tag(p), None, None)
    for pa, pd in pairs:
        loc = _ppath(d, pd)
        if pa.fix_tag is not None and pd.fix_tag is not None and pa.fix_tag != pd.fix_tag:
            add("tag_differs", loc, str(pa.fix_tag), str(pd.fix_tag), pd.citations)
        # A document type of String is the default when a table says nothing: it claims nothing.
        if (
            pd.type is not ParamType.STRING
            and pa.type is not pd.type
            and types_conflict(_type_name(pa.type), _type_name(pd.type)) == "error"
        ):
            add("type_differs", loc, pa.type.value, pd.type.value, pd.citations)
        # An unstated Required reads as False, so only "the document calls it required" is judged.
        if pd.required and not pa.required:
            add("required_differs", loc, "optional", "required", pd.citations)
        _check_enums(pa, pd, loc, add)


def _check_enums(pa: Parameter, pd: Parameter, loc: str, add) -> None:
    if not pd.enum_values:
        return  # the document lists no values, so there is nothing to compare
    have = {e.wire_value for e in pa.enum_values}
    want = {e.wire_value: e for e in pd.enum_values}
    for value, e in want.items():
        if value not in have:
            add("enum_missing_in_atdl", f"{loc}/EnumValue[@wireValue='{value}']", None, value,
                e.citations or pd.citations)  # fmt: skip
    for value in sorted(have - want.keys()):
        add("enum_extra_in_atdl", f"{loc}/EnumValue[@wireValue='{value}']", value, None, None)


def _tag(p: Parameter) -> str:
    return f"tag {p.fix_tag}" if p.fix_tag is not None else p.name


def render_html(report: CheckReport, title: str = "FIXatdl check") -> str:
    """A static page: counts by kind, then one row per finding with its page and quote."""

    def rows(items: list[Finding]) -> str:
        out = []
        for f in items:
            cite = ""
            if f.citation is not None:
                page = f"p.{f.citation.page} " if f.citation.page else ""
                cite = f"{page}{html.escape(f.citation.quote or '')}"
            out.append(
                f"<tr><td>{html.escape(f.kind)}</td><td><code>{html.escape(f.location)}</code></td>"
                f"<td>{html.escape(_show(f.atdl))}</td><td>{html.escape(_show(f.doc))}</td>"
                f"<td>{cite}</td></tr>"
            )
        return "".join(out)

    head = (
        "<tr><th>Kind</th><th>Where</th><th>FIXatdl says</th><th>Document says</th>"
        "<th>Page and quote</th></tr>"
    )
    counts = ", ".join(f"{n} {k}" for k, n in report.by_kind().items()) or "no differences"
    body = [f"<h1>{html.escape(title)}</h1>", f"<p>{html.escape(counts)}.</p>"]
    if report.findings:
        body.append(f"<table>{head}{rows(report.findings)}</table>")
    if report.unverified:
        body.append(
            f"<h2>Not judged: the document does not cite these ({len(report.unverified)})</h2>"
            f"<table>{head}{rows(report.unverified)}</table>"
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(title)}</title><link rel="stylesheet" href="style.css"></head><body>'
        + "".join(body)
        + "</body></html>\n"
    )


@dataclass
class CheckRun:
    report: CheckReport
    notes: list[str]
    blocked: str | None  # why the PDF could not be checked (its diagnosis was not ok)


def run_check(
    fixatdl: str | Path,
    pdf: str | Path,
    *,
    source_id: str | None = None,
    out: str | Path | None = None,
    fix_version: str = "latest",
    dict_dir: str | Path | None = None,
) -> CheckRun:
    """Compare a FIXatdl with a PDF inside the no-network guard; optionally write the report."""
    from concord.diagnose import message
    from concord.fixatdl import read_fixatdl_file
    from concord.roe_kit import no_network
    from concord.site import STYLE_CSS, slugify
    from concord.spec_folder import spec_from_document

    sid = source_id or slugify(Path(pdf).stem)
    with no_network():
        atdl = read_fixatdl_file(fixatdl).spec
        doc = spec_from_document(pdf, sid, fix_version=fix_version, dict_dir=dict_dir)
        if doc.diagnosis.verdict != "ok":
            return CheckRun(CheckReport(), doc.notes, "the PDF has no strategy table to check "
                            f"against. {message(doc.diagnosis)}")  # fmt: skip
        report = check_specs(atdl, doc.spec)
    if out is not None:
        folder = Path(out)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "check.json").write_text(report.to_json(), encoding="utf-8", newline="\n")
        (folder / "check.html").write_text(render_html(report), encoding="utf-8", newline="\n")
        (folder / "style.css").write_text(STYLE_CSS, encoding="utf-8", newline="\n")
    return CheckRun(report, doc.notes, None)
