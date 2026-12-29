"""``concord doctor``: will this broker FIXatdl file load and behave? Offline, no PDF needed (item 47, D60).

Every problem is a finding with a severity, a kind and a location, never an exception: a desk runs it
over a folder of files it received and wants the whole list. Checks run in this order: the XML parses
and has no DOCTYPE; the FIXatdl 1.1 schema when ``CONCORD_FIXATDL_XSD_DIR`` is set (D7: fetched, never
committed); structure the schema cannot see (duplicate enum values, a required parameter nobody can set,
state rules naming a control that does not exist); then, if the reader can read the file, the reader's
warnings, duplicate tags and wire values, bounds and defaults, and the FIX dictionary lint.
"""

from __future__ import annotations

import html
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

from concord.fixatdl import FixatdlError, read_fixatdl
from concord.fixdict import dictionary_path, load_dictionary
from concord.ir import AlgoSpec, Parameter, ParamType
from concord.lint import lint_spec, other_dictionaries

XSD_ENV = "CONCORD_FIXATDL_XSD_DIR"
_INT_TYPES = {
    ParamType.INT,
    ParamType.LENGTH,
    ParamType.NUM_IN_GROUP,
    ParamType.SEQ_NUM,
    ParamType.TAG_NUM,
}
_NUMBER_TYPES = _INT_TYPES | {
    ParamType.FLOAT,
    ParamType.QTY,
    ParamType.PRICE,
    ParamType.PRICE_OFFSET,
    ParamType.AMT,
    ParamType.PERCENTAGE,
}
_BOOL_WORDS = {"y", "n", "true", "false", "1", "0"}


@dataclass(frozen=True)
class Finding:
    severity: str  # error | warning | note
    kind: str
    location: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "kind": self.kind,
            "location": self.location,
            "message": self.message,
        }

    def to_text(self) -> str:
        return f"{self.severity}: {self.kind}: {self.location}: {self.message}"


@dataclass
class DoctorReport:
    file: str
    findings: list[Finding] = field(default_factory=list)
    strategies: int = 0
    parameters: int = 0

    @property
    def errors(self) -> int:
        return sum(1 for f in self.findings if f.severity == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for f in self.findings if f.severity == "warning")

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "strategies": self.strategies,
            "parameters": self.parameters,
            "errors": self.errors,
            "warnings": self.warnings,
            "findings": [f.to_dict() for f in self.findings],
        }


def _local(el: etree._Element) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _kids(el: etree._Element, name: str) -> list[etree._Element]:
    return [c for c in el if _local(c) == name]


def _num(text: str | None) -> float | None:
    try:
        return float(text) if text is not None else None
    except ValueError:
        return None


def _hardened() -> etree.XMLParser:
    return etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, remove_comments=True
    )


def _xsd_findings(tree: etree._ElementTree) -> list[Finding]:
    folder = os.environ.get(XSD_ENV)
    if not folder:
        return [
            Finding("note", "schema_not_checked", "", f"schema not checked: {XSD_ENV} is not set")
        ]
    core = Path(folder) / "fixatdl-core-1-1.xsd"
    try:
        schema = etree.XMLSchema(etree.parse(str(core), _hardened()))
    except (OSError, etree.XMLSyntaxError, etree.XMLSchemaParseError) as exc:
        return [Finding("note", "schema_not_checked", "", f"schema not checked: {core}: {exc}")]
    if schema.validate(tree):
        return []
    return [Finding("error", "schema_error", f"line {e.line}", e.message) for e in schema.error_log]


def _structure_findings(root: etree._Element) -> list[Finding]:
    """What the schema cannot see, read straight from the XML so it works even when the reader fails."""
    out: list[Finding] = []
    for strategy in (e for e in root.iter() if _local(e) == "Strategy"):
        sname = strategy.get("name") or "?"
        where = f"Strategy[@name='{sname}']"
        params = _kids(strategy, "Parameter")
        controls = [c for c in strategy.iter() if _local(c) == "Control"]
        control_ids = {c.get("ID") for c in controls if c.get("ID")}
        referenced = {c.get("parameterRef") for c in controls if c.get("parameterRef")}
        names = {p.get("name") for p in params}
        for p in params:
            pwhere = f"{where}/Parameter[@name='{p.get('name')}']"
            pairs = _kids(p, "EnumPair")
            for attr, kind in (
                ("wireValue", "duplicate_enum_wire_value"),
                ("enumID", "duplicate_enum_id"),
            ):
                seen: set[str] = set()
                for ep in pairs:
                    value = ep.get(attr)
                    if value is None:
                        continue
                    if value in seen:
                        out.append(
                            Finding(
                                "error",
                                kind,
                                pwhere,
                                f"{attr} {value!r} appears twice in this parameter's EnumPairs",
                            )
                        )
                    seen.add(value)
            if (
                p.get("use") == "required"
                and p.get("constValue") is None
                and p.get("name") not in referenced
            ):
                out.append(Finding("error", "required_not_settable", pwhere,
                                   "required parameter has no control in the layout and no constValue, so the trader cannot set it"))  # fmt: skip
        for rule in (e for e in strategy.iter() if _local(e) == "StateRule"):
            for edit in (e for e in rule.iter() if _local(e) == "Edit"):
                for attr in ("field", "field2"):
                    ref = edit.get(attr)
                    if ref and not ref.startswith("FIX_") and ref not in control_ids | names:
                        out.append(Finding("error", "bad_reference", where,
                                           f"StateRule refers to {attr} {ref!r}, which is not a control or a parameter of this strategy"))  # fmt: skip
    return out


def _value_findings(spec: AlgoSpec) -> list[Finding]:
    out: list[Finding] = []
    wires: dict[str, str] = {}
    for s in spec.strategies:
        where = f"Strategy[@name='{s.name}']"
        if s.wire_value is not None:
            if s.wire_value in wires:
                out.append(Finding("warning", "duplicate_wire_value", where,
                                   f"wire value {s.wire_value!r} is also used by strategy {wires[s.wire_value]!r}"))  # fmt: skip
            wires.setdefault(s.wire_value, s.name)
        tags: dict[int, str] = {}
        for p in s.parameters:
            if p.fix_tag is not None:
                if p.fix_tag in tags:
                    out.append(Finding("warning", "duplicate_tag", f"{where}/Parameter[@name='{p.name}']",
                                       f"tag {p.fix_tag} is also used by parameter {tags[p.fix_tag]!r} in this strategy"))  # fmt: skip
                tags.setdefault(p.fix_tag, p.name)
            out.extend(_param_findings(f"{where}/Parameter[@name='{p.name}']", p))
    return out


def _param_findings(where: str, p: Parameter) -> list[Finding]:
    out: list[Finding] = []
    lo, hi = _num(p.min_value), _num(p.max_value)
    if lo is not None and hi is not None and lo > hi:
        out.append(
            Finding(
                "error",
                "min_gt_max",
                where,
                f"minValue {p.min_value} is greater than maxValue {p.max_value}",
            )
        )
    wires = {e.wire_value for e in p.enum_values}
    for label, value in (("default", p.default_value), ("constValue", p.const_value)):
        if value is None or value in ("", "{NULL}"):  # FIXatdl's own spelling of "no default"
            continue
        if wires and value not in wires:
            out.append(
                Finding(
                    "error",
                    "default_outside_enum",
                    where,
                    f"{label} {value!r} is not one of the enum wire values {sorted(wires)}",
                )
            )
        elif p.type in _NUMBER_TYPES:
            n = _num(value)
            ok_int = p.type not in _INT_TYPES or (n is not None and n == int(n))
            if n is None or not ok_int:
                out.append(
                    Finding(
                        "error",
                        "default_not_type",
                        where,
                        f"{label} {value!r} is not a valid {p.type.value}",
                    )
                )
            elif _out_of_range(n, lo, hi, p.multiply_by_100):
                out.append(
                    Finding(
                        "error",
                        "default_out_of_range",
                        where,
                        f"{label} {value} is outside minValue {p.min_value} and maxValue {p.max_value}",
                    )
                )
        elif p.type is ParamType.BOOLEAN:
            allowed = _BOOL_WORDS | {
                w.lower() for w in (p.true_wire_value, p.false_wire_value) if w
            }
            if value.lower() not in allowed:
                out.append(
                    Finding(
                        "error",
                        "default_not_type",
                        where,
                        f"{label} {value!r} is not a valid Boolean",
                    )
                )
    return out


def _out_of_range(n: float, lo: float | None, hi: float | None, pct: bool | None) -> bool:
    """A percentage entered as 25 may mean 0.25 on the wire, so either reading may fit the bounds."""

    def outside(x: float) -> bool:
        return (lo is not None and x < lo) or (hi is not None and x > hi)

    return outside(n) and (not pct or outside(n / 100))


def _lint_findings(spec: AlgoSpec) -> list[Finding]:
    try:
        wanted = load_dictionary(dictionary_path("latest"))
    except ValueError:
        return [
            Finding(
                "note",
                "dictionary_not_found",
                "",
                "standard tags not checked: the FIX dictionary was not found (run `concord dict fetch`)",
            )
        ]
    return [
        Finding(f.severity, f.kind or "lint", f.location, f.message)
        for f in lint_spec(spec, wanted, None, other_dictionaries("latest"))
    ]


def doctor_bytes(data: bytes, name: str = "(bytes)") -> DoctorReport:
    report = DoctorReport(name)
    add = report.findings.append
    try:
        tree = etree.ElementTree(etree.fromstring(data, _hardened()))
    except etree.XMLSyntaxError as exc:
        add(
            Finding(
                "error", "parse_failure", f"line {exc.lineno}", f"not well-formed XML: {exc.msg}"
            )
        )
        return report
    root = tree.getroot()
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        add(
            Finding(
                "error",
                "doctype",
                "",
                "FIXatdl has no DOCTYPE; entities are never resolved here, so this file is refused as unsafe",
            )
        )
    for f in _xsd_findings(tree):
        add(f)
    structure = _structure_findings(root)
    for f in structure:
        add(f)
    try:
        read = read_fixatdl(data)
    except FixatdlError as exc:
        if not any(
            f.kind.startswith("duplicate_enum") for f in structure
        ):  # already reported, by name
            add(Finding("error", "read_failure", "", str(exc)))
        return report
    spec = read.spec
    report.strategies = len(spec.strategies)
    report.parameters = sum(len(s.parameters) for s in spec.strategies)
    for w in read.warnings:
        kind, sev = (
            ("bad_reference", "error")
            if "refers to unknown" in w
            else ("reader_warning", "warning")
        )
        add(Finding(sev, kind, w.split(":", 1)[0] if ":" in w else "", w))
    for f in _value_findings(spec):
        add(f)
    for f in _lint_findings(spec):
        add(f)
    return report


def doctor_file(path: str | Path) -> DoctorReport:
    p = Path(path)
    return doctor_bytes(p.read_bytes(), str(p))


def collect(paths: list[str]) -> list[Path]:
    """Files named, and the ``*.xml`` files directly inside any folder named (not recursive)."""
    files: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files += sorted(x for x in p.iterdir() if x.is_file() and x.suffix.lower() == ".xml")
        elif p.is_file():
            files.append(p)
        else:
            raise OSError(
                f"{raw}: not a file or folder; expected a FIXatdl file or a folder of them"
            )
    return files


def to_text(reports: list[DoctorReport]) -> str:
    lines: list[str] = []
    for r in reports:
        lines.append(f"{r.file}: {r.errors} errors, {r.warnings} warnings")
        lines += [f"  {f.to_text()}" for f in r.findings]
    return "\n".join(lines)


def to_json(reports: list[DoctorReport]) -> str:
    body = {"files": [r.to_dict() for r in reports], **_totals(reports)}
    return json.dumps(body, indent=2, ensure_ascii=False) + "\n"


def _totals(reports: list[DoctorReport]) -> dict[str, int]:
    return {
        "file_count": len(reports),
        "errors": sum(r.errors for r in reports),
        "warnings": sum(r.warnings for r in reports),
        "strategies": sum(r.strategies for r in reports),
        "parameters": sum(r.parameters for r in reports),
    }


def to_html(reports: list[DoctorReport]) -> str:
    t = _totals(reports)
    body = [
        "<h1>FIXatdl health check</h1>",
        f"<p>{t['file_count']} files, {t['errors']} errors, {t['warnings']} warnings, "
        f"{t['strategies']} strategies, {t['parameters']} parameters.</p>",
    ]
    for r in reports:
        body.append(f"<h2>{html.escape(r.file)}</h2>")
        body.append(
            f"<p>{r.errors} errors, {r.warnings} warnings, {r.strategies} strategies, {r.parameters} parameters.</p>"
        )
        if r.findings:
            rows = "".join(
                f"<tr><td>{html.escape(f.severity)}</td><td>{html.escape(f.kind)}</td>"
                f"<td><code>{html.escape(f.location)}</code></td><td>{html.escape(f.message)}</td></tr>"
                for f in r.findings
            )
            body.append(
                f"<table><tr><th>Severity</th><th>Kind</th><th>Where</th><th>What</th></tr>{rows}</table>"
            )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>FIXatdl health check</title><link rel="stylesheet" href="style.css"></head><body>'
        + "".join(body)
        + "</body></html>\n"
    )
