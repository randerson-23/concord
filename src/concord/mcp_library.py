"""Questions across a library of specs for ``concord mcp --library DIR`` (item 17b, D34).

A library is a folder tree holding ``spec.json`` files (a ``corpus convert`` output, or the same
layout written by hand) with optional ``lint.json`` and ``review.json`` beside them. It is read once
at start-up; a file that cannot be read is skipped and listed, never fatal. The tools are plain
functions of a :class:`SpecLibrary` and take no paths: callers name a provider and a strategy, so
nothing outside the library roots can be reached. Results use paths relative to a library root.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from concord.ir import AlgoSpec, Parameter, Strategy
from concord.library import LibraryEntry, entry_for, fact_counts
from concord.mcp_tools import ToolError

MAX_HITS = 200
NO_LIBRARY = "no library loaded; start the server with `concord mcp --library DIR`"


@dataclass(frozen=True)
class Loaded:
    path: str  # relative to its library root (prefixed by the root's name when there are several)
    entry: LibraryEntry

    @property
    def spec(self) -> AlgoSpec:
        return self.entry.spec

    @property
    def provider(self) -> str:
        return self.entry.provider


@dataclass
class SpecLibrary:
    specs: list[Loaded] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)

    @classmethod
    def load(cls, roots: list[Path]) -> SpecLibrary:
        lib = cls()
        for root in roots:
            base = root.resolve()
            for path in sorted(base.rglob("spec.json")):
                rel = path.relative_to(base).as_posix()
                shown = f"{base.name}/{rel}" if len(roots) > 1 else rel
                real = path.resolve()
                if base not in real.parents:
                    lib.skipped.append({"path": shown, "reason": "resolves outside the library"})
                    continue
                try:
                    spec = AlgoSpec.model_validate_json(real.read_text(encoding="utf-8"))
                    lib.specs.append(Loaded(shown, entry_for(spec, path)))
                except (ValidationError, ValueError, OSError) as exc:
                    reason = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
                    lib.skipped.append({"path": shown, "reason": reason})
        lib.specs.sort(key=lambda s: (s.provider.lower(), s.spec.model_dump_json(), s.path))
        lib.skipped.sort(key=lambda s: s["path"])
        return lib


def _need(lib: SpecLibrary | None) -> SpecLibrary:
    if lib is None:
        raise ToolError(NO_LIBRARY)
    return lib


def _evidence(strategy_or_param: Strategy | Parameter) -> Any:
    cites = strategy_or_param.citations
    if cites:
        c = cites[0]
        return {"source_id": c.source_id, "page": c.page, "quote": c.quote}
    if strategy_or_param.review is not None:
        return "human-verified"
    return "uncited"


def list_specs(lib: SpecLibrary | None) -> dict[str, Any]:
    lib = _need(lib)
    rows = []
    for s in lib.specs:
        cited, total = fact_counts(s.spec)
        e = s.entry
        rows.append(
            {
                "provider": s.provider,
                "title": s.spec.sources[0].title if s.spec.sources else None,
                "path": s.path,
                "strategies": len(s.spec.strategies),
                "cited": cited,
                "total": total,
                "open_review": None if e.review is None else len(e.review),
            }
        )
    summary = f"{len(rows)} specs, {len(lib.skipped)} skipped"
    return {"summary": summary, "data": {"specs": rows, "skipped": lib.skipped}}


def find_parameter(
    lib: SpecLibrary | None, query: str | int, strategy: str | None = None
) -> dict[str, Any]:
    """Parameters whose name contains ``query`` (any case), or whose FIX tag equals it."""
    lib = _need(lib)
    text = str(query).strip()
    if not text:
        raise ToolError("query: expected a parameter name or a FIX tag number")
    by_tag = text.isdigit()
    wanted = strategy.lower() if strategy else None
    hits: list[dict[str, Any]] = []
    for s in lib.specs:
        for st in s.spec.strategies:
            if wanted and wanted not in (st.name.lower(), (st.label or "").lower()):
                continue
            for p in st.parameters:
                match = p.fix_tag == int(text) if by_tag else text.lower() in p.name.lower()
                if match:
                    hits.append(
                        {
                            "provider": s.provider,
                            "path": s.path,
                            "strategy": st.name,
                            "wire_value": st.wire_value,
                            "parameter": p.name,
                            "fix_tag": p.fix_tag,
                            "type": p.type.value,
                            "required": p.required,
                            "enum_values": [e.wire_value for e in p.enum_values],
                            "evidence": _evidence(p),
                        }
                    )
    hits.sort(key=lambda h: (h["provider"].lower(), h["strategy"], h["parameter"], h["path"]))
    data = {"hits": hits[:MAX_HITS], "truncated": len(hits) > MAX_HITS}
    return {"summary": f"{len(hits)} hits for {text!r}", "data": data}


def compare_strategies(lib: SpecLibrary | None, names: list[str]) -> dict[str, Any]:
    """A parameter-by-provider matrix for strategies with these names (any case)."""
    lib = _need(lib)
    wanted = {n.strip().lower() for n in names if n.strip()}
    if not wanted:
        raise ToolError("names: expected at least one strategy name")
    columns: list[str] = []
    cells: dict[str, dict[str, dict[str, Any]]] = {}  # parameter -> column -> {tag, type}
    found: set[str] = set()
    for s in lib.specs:
        for st in s.spec.strategies:
            hit = {st.name.lower(), (st.label or "").lower()} & wanted
            if not hit:
                continue
            found |= hit
            column = f"{s.provider}: {st.name}"
            if column in columns:
                column = f"{column} ({s.path})"
            columns.append(column)
            for p in st.parameters:
                cells.setdefault(p.name, {})[column] = {"fix_tag": p.fix_tag, "type": p.type.value}
    if not columns:
        raise ToolError(f"no strategy named any of {sorted(wanted)} in the library")
    rows = []
    for name in sorted(cells, key=str.lower):
        row = cells[name]
        tags = sorted({c["fix_tag"] for c in row.values() if c["fix_tag"] is not None})
        types = sorted({c["type"] for c in row.values()})
        rows.append(
            {
                "parameter": name,
                "cells": {c: row.get(c) for c in columns},
                "missing_in": [c for c in columns if c not in row],
                "tag_disagreement": len(tags) > 1,
                "type_disagreement": len(types) > 1,
            }
        )
    data = {
        "columns": columns,
        "rows": rows,
        "not_found": sorted(wanted - found),
        "tag_disagreements": [r["parameter"] for r in rows if r["tag_disagreement"]],
    }
    return {"summary": f"{len(columns)} strategies, {len(rows)} parameters", "data": data}


def get_strategy(lib: SpecLibrary | None, provider: str, name: str) -> dict[str, Any]:
    """The full strategy (IR JSON, with citations) for a provider's strategy name or label."""
    lib = _need(lib)
    matches = []
    for s in lib.specs:
        if s.provider.lower() != provider.strip().lower():
            continue
        for st in s.spec.strategies:
            if name.strip().lower() in (st.name.lower(), (st.label or "").lower()):
                matches.append({"path": s.path, "strategy": st.model_dump(mode="json")})
    if not matches:
        known = sorted({s.provider for s in lib.specs}, key=str.lower)
        raise ToolError(f"no strategy {name!r} for provider {provider!r}; providers: {known}")
    return {"summary": f"{len(matches)} match(es)", "data": {"matches": matches}}
