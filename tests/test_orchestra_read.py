"""Orchestra reader (item 28, D37): round trips, warnings, hostile input and the CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from concord.cli import _load, main
from concord.fixatdl import read_fixatdl_file, write_fixatdl
from concord.ir import AlgoSpec, Edit, EnumValue, Parameter, ParamType, Strategy, StrategyEdit
from concord.orchestra import NS_REPOSITORY, write_orchestra
from concord.orchestra_read import (
    NS_RC,
    OrchestraReadError,
    ScoreParseError,
    _Parser,
    read_orchestra,
)

FIXTURE = Path(__file__).parent / "fixtures" / "fixatdl" / "example_broker.xml"


def _fixture() -> AlgoSpec:
    return read_fixatdl_file(FIXTURE).spec


def _key(spec: AlgoSpec) -> list:
    """What Orchestra carries: names, wire values, tags, types, enums, bounds, requiredness."""
    return [
        (
            s.name,
            s.wire_value,
            [
                (p.name, p.fix_tag, p.type, p.required, p.const_value, p.min_value, p.max_value)
                for p in s.parameters
            ],
            [[e.wire_value for e in p.enum_values] for p in s.parameters],
        )
        for s in spec.strategies
    ]


def test_round_trip_is_byte_identical_and_matches_field_for_field() -> None:
    spec = _fixture()
    first = write_orchestra(spec).xml
    back = read_orchestra(first)
    assert back.warnings == []
    assert write_orchestra(back.spec).xml == first
    from re import sub

    def sanitized(strategies):  # Orchestra names are letters, digits and underscores
        return [(sub(r"[^A-Za-z0-9_]+", "_", k[0]), *k[1:]) for k in strategies]

    assert _key(back.spec) == sanitized(_key(spec))
    assert back.spec.provider == spec.provider
    assert back.spec.strategy_identifier_tag == spec.strategy_identifier_tag


def test_edits_come_back_as_edits() -> None:
    spec = _fixture()
    back = read_orchestra(write_orchestra(spec).xml).spec
    assert [len(s.edits) for s in back.strategies] == [len(s.edits) for s in spec.strategies]
    assert [e.message for s in back.strategies for e in s.edits] == [
        e.message for s in spec.strategies for e in s.edits
    ]


def test_fixatdl_to_orchestra_to_ir_to_fixatdl_keeps_the_contract() -> None:
    spec = _fixture()
    again = read_orchestra(write_orchestra(spec).xml).spec
    out = read_fixatdl_file_bytes(write_fixatdl(again))
    assert _key(out) == _key(again)
    assert [e.wire_value for e in out.strategies[0].parameters[0].enum_values] == [
        e.wire_value for e in again.strategies[0].parameters[0].enum_values
    ]
    assert [len(s.edits) for s in out.strategies] == [len(s.edits) for s in again.strategies]


def read_fixatdl_file_bytes(data: bytes) -> AlgoSpec:
    from concord.fixatdl import read_fixatdl

    return read_fixatdl(data).spec


def test_presence_rules_and_cancel_replace_come_back() -> None:
    spec = AlgoSpec(
        provider="Acme",
        strategies=[
            Strategy(
                name="VWAP",
                wire_value="V",
                parameters=[
                    Parameter(name="Urgency", type=ParamType.STRING, fix_tag=9100,
                              enum_values=[EnumValue(wire_value="H", label="High"),
                                           EnumValue(wire_value="L", label="Low")]),
                    Parameter(name="StartTime", type=ParamType.UTC_TIMESTAMP, fix_tag=9101,
                              mutable_on_cxl_rpl=False, required=True),
                ],
                edits=[
                    StrategyEdit(
                        message="StartTime only for High urgency",
                        edit=Edit(
                            logic="OR",
                            children=[
                                Edit(field="StartTime", operator="NX"),
                                Edit(field="Urgency", operator="EQ", value="H"),
                            ],
                        ),
                    )
                ],
            )
        ],
    )  # fmt: skip
    xml = write_orchestra(spec).xml
    back = read_orchestra(xml).spec
    (edit,) = back.strategies[0].edits
    assert edit.edit.logic == "OR" and edit.edit.children[0].operator == "NX"
    assert edit.edit.children[1].value == "H"  # ^High resolved through the code set
    assert back.strategies[0].parameters[1].mutable_on_cxl_rpl is False
    assert write_orchestra(back).xml == xml


def test_score_parser_shapes_and_errors() -> None:
    p = lambda text: _Parser(text, lambda n: n, lambda f, c: {"High": "H"}.get(c)).parse()  # noqa: E731
    assert p("!exists A").operator == "NX" and p("exists A").operator == "EX"
    assert p("!(exists A)").logic == "NOT"
    assert p('A == 5 && (B != "x\\"y" || C >= D)').children[1].children[0].value == 'x"y'
    assert p("A == ^High").value == "H"
    for bad in ("A ==", "A == ^Nope", "A ~ 1", "(A == 1", "A == 1 B"):
        with pytest.raises(ScoreParseError):
            p(bad)


def test_unsupported_content_is_kept_as_warnings_and_does_not_crash() -> None:
    xml = f"""<?xml version="1.0"?>
<fixr:repository xmlns:fixr="{NS_REPOSITORY}" name="Hand" version="1.0">
  <fixr:fields>
    <fixr:field id="847" name="TargetStrategy" type="int"/>
    <fixr:field id="9001" name="Qty" type="Qty"/>
  </fixr:fields>
  <fixr:components><fixr:component id="1" name="Instrument"/></fixr:components>
  <fixr:messages>
    <fixr:message id="14" name="NewOrderSingle" msgType="D" scenario="VWAP">
      <fixr:structure>
        <fixr:fieldRef id="847" presence="constant" value="1"/>
        <fixr:fieldRef id="9001" presence="required">
          <fixr:rule name="odd" presence="optional"><fixr:when>x</fixr:when></fixr:rule>
        </fixr:fieldRef>
        <fixr:fieldRef id="9999"/>
        <fixr:componentRef id="1"/>
      </fixr:structure>
    </fixr:message>
    <fixr:message id="8" name="ExecutionReport" msgType="8"><fixr:structure/></fixr:message>
  </fixr:messages>
</fixr:repository>""".encode()
    result = read_orchestra(xml)
    assert [s.name for s in result.spec.strategies] == ["VWAP"]
    assert result.spec.provider == "Hand"
    text = "\n".join(result.warnings)
    assert "component[@name='Instrument']: unsupported component kept as warning" in text
    assert "message[@name='ExecutionReport'][@scenario='None']: unsupported message" in text
    assert "rule[@name='odd']: unsupported rule kept as warning" in text
    assert "fieldRef[@id='9999']: undefined field kept as warning" in text
    assert "componentRef: unsupported, kept as warning" in text


def test_the_2026_namespace_is_read_with_a_warning() -> None:
    xml = write_orchestra(_fixture()).xml.replace(NS_REPOSITORY.encode(), NS_RC.encode())
    result = read_orchestra(xml)
    assert any("1.1 release candidate" in w for w in result.warnings)
    assert len(result.spec.strategies) == 2


def test_hostile_and_wrong_documents(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET", encoding="utf-8")
    xxe = f"""<?xml version="1.0"?>
<!DOCTYPE r [<!ENTITY x SYSTEM "file://{secret}">]>
<fixr:repository xmlns:fixr="{NS_REPOSITORY}" name="&x;" version="1.0">
 <fixr:messages><fixr:message id="1" name="NewOrderSingle" msgType="D"/></fixr:messages>
</fixr:repository>""".encode()
    try:
        out = read_orchestra(xxe)
        assert "TOP-SECRET" not in repr(out.spec) and "TOP-SECRET" not in "".join(out.warnings)
    except OrchestraReadError:
        pass  # refused is also fine
    lol = (
        '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">'
        + "".join(
            f'<!ENTITY e{i} "&e{i - 1};&e{i - 1};&e{i - 1};&e{i - 1};">' for i in range(1, 12)
        ).replace("&e0;", "&a;")
        + f']><fixr:repository xmlns:fixr="{NS_REPOSITORY}" name="&e11;" version="1.0"/>'
    ).encode()
    try:
        out = read_orchestra(lol)
        assert len(out.spec.provider or "") < 1000  # never expanded
    except OrchestraReadError:
        pass
    with pytest.raises(OrchestraReadError, match="expected an Orchestra <repository>"):
        read_orchestra(b"<Strategies/>")
    with pytest.raises(OrchestraReadError, match="not well-formed"):
        read_orchestra(b"<fixr:repository")
    deep = b"<a>" * 200 + b"</a>" * 200
    with pytest.raises(OrchestraReadError):
        read_orchestra(deep)
    deep_ns = (
        f'<r:repository xmlns:r="{NS_REPOSITORY}">'.encode()
        + b"<x>" * 150
        + b"</x>" * 150
        + b"</r:repository>"
    )
    with pytest.raises(OrchestraReadError, match="nesting"):
        read_orchestra(deep_ns)


def test_cli_loads_orchestra_files_everywhere(tmp_path: Path, capsys) -> None:
    spec = _fixture()
    old = tmp_path / "old.xml"
    old.write_bytes(write_orchestra(spec).xml)
    changed = spec.model_copy(deep=True)
    changed.strategies[0].parameters[0].required = not changed.strategies[0].parameters[0].required
    new = tmp_path / "new.xml"
    new.write_bytes(write_orchestra(changed).xml)

    assert _load(str(old)).strategy_identifier_tag == spec.strategy_identifier_tag
    assert main(["inspect", str(old)]) == 0
    capsys.readouterr()
    assert main(["diff", str(old), str(new), "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["breaking"] + out["summary"]["additive"] >= 1
    assert main(["diff", str(old), str(old)]) == 0
    assert "No differences." in capsys.readouterr().out
    assert main(["convert", str(old), "--to", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["strategies"]
    assert main(["convert", str(old), "--to", "fixatdl"]) == 0
    assert b"<" in capsys.readouterr().out.encode()
    assert main(["site", str(old), str(tmp_path / "site")]) == 0
    assert main(["library", str(tmp_path / "lib"), str(old)]) == 0
    capsys.readouterr()
    junk = tmp_path / "junk.xml"
    junk.write_text("<html/>", encoding="utf-8")
    assert main(["inspect", str(junk)]) == 1
    assert "expected FIXatdl <Strategies> or an Orchestra <repository>" in capsys.readouterr().err
