"""`concord doctor` (item 47, D60): one clean file, mutated in code, one finding per check."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from lxml import etree

from concord.cli import main
from concord.doctor import collect, doctor_bytes, doctor_file
from concord.fixatdl import write_fixatdl
from concord.ir import AlgoSpec, EnumValue, Parameter, ParamType, Strategy


def clean_spec() -> AlgoSpec:
    return AlgoSpec(
        provider="Acme",
        strategy_identifier_tag=847,
        strategies=[
            Strategy(
                name="VWAP",
                wire_value="1",
                parameters=[
                    Parameter(name="MaxPct", type=ParamType.PERCENTAGE, fix_tag=5001,
                              min_value="1", max_value="100"),
                    Parameter(name="Style", type=ParamType.CHAR, fix_tag=5002, required=True,
                              enum_values=[EnumValue(wire_value="P", enum_id="P"),
                                           EnumValue(wire_value="A", enum_id="A")]),
                ],
            ),
            Strategy(name="TWAP", wire_value="2"),
        ],
    )  # fmt: skip


def clean_xml() -> str:
    return write_fixatdl(clean_spec()).decode("utf-8")


def kinds(report) -> list[tuple[str, str, str]]:
    return [(f.severity, f.kind, f.location) for f in report.findings if f.severity != "note"]


@pytest.fixture(autouse=True)
def isolated(no_dictionary, monkeypatch):
    monkeypatch.delenv("CONCORD_FIXATDL_XSD_DIR", raising=False)


def run(xml: str):
    return doctor_bytes(xml.encode("utf-8"), "f.xml")


def test_a_clean_file_has_no_errors_and_notes_what_was_not_checked() -> None:
    report = run(clean_xml())
    assert report.errors == 0 and report.warnings == 0
    assert (report.strategies, report.parameters) == (2, 2)
    notes = [f.kind for f in report.findings if f.severity == "note"]
    assert notes == ["schema_not_checked", "dictionary_not_found"]


def test_malformed_xml_and_an_xxe_attempt_are_findings_not_crashes(tmp_path: Path) -> None:
    bad = run("<Strategies><Strategy></Strategies>")
    assert [(f.severity, f.kind) for f in bad.findings] == [("error", "parse_failure")]
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET", encoding="utf-8")
    xxe = (
        f'<?xml version="1.0"?><!DOCTYPE s [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
        '<Strategies strategyIdentifierTag="847"><Description>&x;</Description>'
        '<Strategy name="S" wireValue="1" version="1"/></Strategies>'
    )
    report = run(xxe)
    assert any(f.kind == "doctype" and f.severity == "error" for f in report.findings)
    assert "TOP-SECRET" not in json.dumps(report.to_dict())  # nothing was read or fetched


def test_each_check_gives_its_finding_at_the_right_place() -> None:
    xml = clean_xml()
    vwap = "Strategy[@name='VWAP']"

    # two parameters on one tag, two strategies on one wire value
    dup_tag = re.sub(r'fixTag="5002"', 'fixTag="5001"', xml)
    assert kinds(run(dup_tag)) == [("warning", "duplicate_tag", f"{vwap}/Parameter[@name='Style']")]
    dup_wire = xml.replace('wireValue="2"', 'wireValue="1"')
    assert kinds(run(dup_wire)) == [("warning", "duplicate_wire_value", "Strategy[@name='TWAP']")]

    # duplicate enum wireValue and enumID in one parameter
    dup_enum = xml.replace('wireValue="A"', 'wireValue="P"')
    found = kinds(run(dup_enum))
    assert ("error", "duplicate_enum_wire_value", f"{vwap}/Parameter[@name='Style']") in found
    assert not any(k == "read_failure" for _, k, _ in found)  # reported by name, not twice
    dup_id = xml.replace('enumID="A"', 'enumID="P"')
    assert ("error", "duplicate_enum_id", f"{vwap}/Parameter[@name='Style']") in kinds(run(dup_id))

    # minValue greater than maxValue
    swapped = xml.replace('minValue="1"', 'minValue="500"')
    assert kinds(run(swapped)) == [("error", "min_gt_max", f"{vwap}/Parameter[@name='MaxPct']")]

    # a required parameter with no control and no constValue
    root = etree.fromstring(xml.encode())
    for el in list(root.iter()):
        if etree.QName(el).localname == "StrategyLayout":
            el.getparent().remove(el)
    unset = etree.tostring(root).decode()
    assert ("error", "required_not_settable", f"{vwap}/Parameter[@name='Style']") in kinds(
        run(unset)
    )

    # a state rule naming a control that does not exist
    root = etree.fromstring(xml.encode())
    ctrl = next(e for e in root.iter() if etree.QName(e).localname == "Control")
    rule = etree.SubElement(ctrl, "StateRule", enabled="true")
    etree.SubElement(rule, "Edit", field="NoSuchControl", operator="EX")
    found = kinds(run(etree.tostring(root).decode()))
    assert ("error", "bad_reference", vwap) in found


def test_defaults_outside_the_enum_the_range_or_the_type() -> None:
    def with_default(value: str):
        spec = clean_spec()
        spec.strategies[0].parameters[0].default_value = value
        return doctor_bytes(write_fixatdl(spec), "f.xml")

    where = "Strategy[@name='VWAP']/Parameter[@name='MaxPct']"
    assert kinds(with_default("10")) == []
    assert kinds(with_default("500")) == [("error", "default_out_of_range", where)]
    assert kinds(with_default("ten")) == [("error", "default_not_type", where)]
    # a constValue outside the enum (a default on an enum control is always one of its values)
    xml = re.sub(r'(<Parameter [^>]*name="Style")', r'\1 constValue="Z"', clean_xml(), count=1)
    style = "Strategy[@name='VWAP']/Parameter[@name='Style']"
    assert ("error", "default_outside_enum", style) in kinds(run(xml))


def test_the_readers_own_warning_about_an_unknown_parameter_is_an_error() -> None:
    xml = clean_xml().replace('parameterRef="Style"', 'parameterRef="Nope"', 1)
    report = run(xml)
    assert any(k == "bad_reference" and s == "error" for s, k, _ in kinds(report))


def test_a_folder_run_counts_and_exit_codes(tmp_path: Path, capsys) -> None:
    (tmp_path / "clean.xml").write_text(clean_xml(), encoding="utf-8")
    (tmp_path / "faulty.xml").write_text(
        clean_xml().replace('minValue="1"', 'minValue="500"'), encoding="utf-8"
    )
    (tmp_path / "junk.xml").write_text("this is not xml", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    assert [p.name for p in collect([str(tmp_path)])] == ["clean.xml", "faulty.xml", "junk.xml"]
    out = tmp_path / "out"
    assert main(["doctor", str(tmp_path), "--out", str(out), "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    per = {Path(f["file"]).name: (f["errors"], f["warnings"]) for f in data["files"]}
    assert per == {"clean.xml": (0, 0), "faulty.xml": (1, 0), "junk.xml": (1, 0)}
    assert data["file_count"] == 3 and data["errors"] == 2
    page = (out / "doctor.html").read_text(encoding="utf-8")
    assert "<script" not in page and "3 files, 2 errors" in page and (out / "style.css").is_file()
    assert (out / "doctor.json").read_bytes() == (out / "doctor.json").read_bytes()
    assert main(["doctor", str(tmp_path / "clean.xml")]) == 0
    assert "0 errors, 0 warnings" in capsys.readouterr().out
    assert main(["doctor", str(tmp_path / "missing.xml")]) == 2
    assert "not a file or folder" in capsys.readouterr().err
    assert doctor_file(tmp_path / "clean.xml").errors == 0


def test_fixatdl_null_and_percent_scaling_are_not_defects() -> None:
    def with_default(value: str, *, pct: bool = False):
        spec = clean_spec()
        p = spec.strategies[0].parameters[0]
        p.default_value, p.min_value, p.max_value = value, "0.01", "0.99"
        p.multiply_by_100 = pct or None
        return doctor_bytes(write_fixatdl(spec), "f.xml")

    assert kinds(with_default("{NULL}")) == []  # FIXatdl's "no default"
    assert kinds(with_default("25", pct=True)) == []  # 25 percent is 0.25 on the wire
    assert [k for _, k, _ in kinds(with_default("25"))] == ["default_out_of_range"]
