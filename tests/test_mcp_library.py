"""MCP tools across a spec library (item 17b): three synthetic providers, no transport needed."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from concord.ir import (
    AlgoSpec,
    Citation,
    EnumValue,
    Parameter,
    ParamType,
    SourceDocument,
    Strategy,
)
from concord.mcp_library import (
    NO_LIBRARY,
    SpecLibrary,
    compare_strategies,
    find_parameter,
    get_strategy,
    list_specs,
)
from concord.mcp_tools import ToolError


def _cite(sid: str) -> list[Citation]:
    return [Citation(source_id=sid, page=4, quote="MaxPctVolume is tag")]


def _provider(
    name: str, sid: str, vwap_tag: int, *, custom: int | None = None, cited: bool = True
) -> AlgoSpec:
    params = [
        Parameter(
            name="MaxPctVolume",
            type=ParamType.PERCENTAGE,
            fix_tag=vwap_tag,
            required=True,
            citations=_cite(sid) if cited else [],
        ),
        Parameter(
            name="Style",
            type=ParamType.STRING,
            fix_tag=9100,
            enum_values=[EnumValue(wire_value="P"), EnumValue(wire_value="A")],
        ),
    ]
    if custom:
        params.append(Parameter(name="BrokerOnly", type=ParamType.INT, fix_tag=custom))
    return AlgoSpec(
        provider=name,
        sources=[SourceDocument(id=sid, title=f"{name} guide", kind="pdf")],
        strategies=[
            Strategy(name="VWAP", wire_value="V", parameters=params, citations=_cite(sid)),
            Strategy(name="TWAP", wire_value="T", label="Time Weighted"),
        ],
    )


@pytest.fixture
def lib_dir(tmp_path: Path) -> Path:
    root = tmp_path / "library"
    for folder, spec in [
        ("acme", _provider("Acme", "a", 7001)),
        ("bolt", _provider("Bolt", "b", 7002, custom=7777)),
        ("crest", _provider("Crest", "c", 7001, cited=False)),
    ]:
        (root / folder).mkdir(parents=True)
        (root / folder / "spec.json").write_text(
            spec.model_dump_json(exclude_none=True), encoding="utf-8"
        )
    (root / "acme" / "review.json").write_text(
        json.dumps([{"reason": "conflict"}]), encoding="utf-8"
    )
    (root / "broken").mkdir()
    (root / "broken" / "spec.json").write_text("{not json", encoding="utf-8")
    return root


@pytest.fixture
def lib(lib_dir: Path) -> SpecLibrary:
    return SpecLibrary.load([lib_dir])


def test_list_specs_sorted_with_counts_and_a_skipped_file(lib: SpecLibrary) -> None:
    out = list_specs(lib)["data"]
    assert [s["provider"] for s in out["specs"]] == ["Acme", "Bolt", "Crest"]
    acme = out["specs"][0]
    assert acme["path"] == "acme/spec.json" and acme["strategies"] == 2
    assert acme["title"] == "Acme guide" and acme["open_review"] == 1
    assert out["specs"][1]["open_review"] is None  # no review.json beside it
    assert out["specs"][2]["cited"] < acme["cited"]  # Crest has an uncited parameter
    assert [s["path"] for s in out["skipped"]] == ["broken/spec.json"]


def test_find_parameter_by_name_and_by_tag(lib: SpecLibrary) -> None:
    by_name = find_parameter(lib, "maxpct")["data"]["hits"]
    assert [(h["provider"], h["fix_tag"]) for h in by_name] == [
        ("Acme", 7001),
        ("Bolt", 7002),
        ("Crest", 7001),
    ]
    assert by_name[0]["evidence"] == {"source_id": "a", "page": 4, "quote": "MaxPctVolume is tag"}
    assert by_name[2]["evidence"] == "uncited" and by_name[0]["required"] is True
    by_tag = find_parameter(lib, 7777)["data"]["hits"]
    assert [(h["provider"], h["parameter"]) for h in by_tag] == [("Bolt", "BrokerOnly")]
    assert find_parameter(lib, "7001")["data"]["hits"][0]["provider"] == "Acme"
    style = find_parameter(lib, "style", strategy="vwap")["data"]["hits"]
    assert style[0]["enum_values"] == ["P", "A"] and len(style) == 3
    assert find_parameter(lib, "nothing")["data"]["hits"] == []
    with pytest.raises(ToolError, match="query"):
        find_parameter(lib, "  ")


def test_compare_strategies_flags_the_tag_disagreement(lib: SpecLibrary) -> None:
    data = compare_strategies(lib, ["vwap"])["data"]
    assert data["columns"] == ["Acme: VWAP", "Bolt: VWAP", "Crest: VWAP"]
    assert data["tag_disagreements"] == ["MaxPctVolume"]
    rows = {r["parameter"]: r for r in data["rows"]}
    assert rows["MaxPctVolume"]["cells"]["Bolt: VWAP"] == {"fix_tag": 7002, "type": "Percentage"}
    assert rows["Style"]["tag_disagreement"] is False
    assert rows["BrokerOnly"]["missing_in"] == ["Acme: VWAP", "Crest: VWAP"]
    mixed = compare_strategies(lib, ["Time Weighted", "ghost"])["data"]  # by label; one unknown
    assert len(mixed["columns"]) == 3 and mixed["not_found"] == ["ghost"]
    with pytest.raises(ToolError, match="no strategy named"):
        compare_strategies(lib, ["ghost"])


def test_get_strategy_returns_ir_with_citations_and_refuses_paths(lib: SpecLibrary) -> None:
    (match,) = get_strategy(lib, "bolt", "vwap")["data"]["matches"]
    assert match["path"] == "bolt/spec.json" and match["strategy"]["wire_value"] == "V"
    assert match["strategy"]["parameters"][0]["citations"][0]["page"] == 4
    for bad in ("../acme", "..", "/etc", "acme/../bolt"):
        with pytest.raises(ToolError, match="no strategy"):
            get_strategy(lib, bad, "VWAP")
    with pytest.raises(ToolError, match="providers: \\['Acme', 'Bolt', 'Crest'\\]"):
        get_strategy(lib, "Acme", "Iceberg")


def test_no_library_gives_a_clear_error() -> None:
    for call in (
        lambda: list_specs(None),
        lambda: find_parameter(None, "x"),
        lambda: compare_strategies(None, ["x"]),
        lambda: get_strategy(None, "a", "b"),
    ):
        with pytest.raises(ToolError, match=NO_LIBRARY.split(";")[0]):
            call()


def test_output_is_deterministic_and_a_symlink_out_is_skipped(
    lib_dir: Path, tmp_path: Path
) -> None:
    first = json.dumps(list_specs(SpecLibrary.load([lib_dir])), sort_keys=True)
    outside = tmp_path / "elsewhere.json"
    outside.write_text(_provider("Evil", "e", 1).model_dump_json(), encoding="utf-8")
    (lib_dir / "evil").mkdir()
    (lib_dir / "evil" / "spec.json").symlink_to(outside)
    again = SpecLibrary.load([lib_dir])
    assert {"path": "evil/spec.json", "reason": "resolves outside the library"} in again.skipped
    assert "Evil" not in json.dumps(find_parameter(again, "maxpct"))
    fresh = json.dumps(list_specs(SpecLibrary.load([lib_dir]))["data"]["specs"], sort_keys=True)
    assert fresh == json.dumps(list_specs(again)["data"]["specs"], sort_keys=True)
    assert json.loads(first)["data"]["specs"] == json.loads(fresh)


def test_two_roots_prefix_their_name(lib_dir: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    (other / "dash").mkdir(parents=True)
    (other / "dash" / "spec.json").write_text(
        _provider("Dash", "d", 7003).model_dump_json(), encoding="utf-8"
    )
    both = SpecLibrary.load([lib_dir, other])
    assert {s.path for s in both.specs} >= {"library/acme/spec.json", "other/dash/spec.json"}


def test_stdio_smoke_list_specs_and_the_new_tools(lib_dir: Path) -> None:
    pytest.importorskip("mcp")
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    code = (
        "from concord.cli import main; "
        f"raise SystemExit(main(['mcp', '--library', {str(lib_dir)!r}]))"
    )
    params = StdioServerParameters(command=sys.executable, args=["-c", code])

    async def go() -> tuple[list[str], str]:
        async with Client(params) as client:
            names = sorted(t.name for t in (await client.list_tools()).tools)
            res = await client.call_tool("list_specs", {})
            return names, json.dumps(res.model_dump(mode="json"))

    names, text = asyncio.run(asyncio.wait_for(go(), 60))
    assert {"list_specs", "find_parameter", "compare_strategies", "get_strategy"} <= set(names)
    assert "Acme" in text and "broken/spec.json" in text
