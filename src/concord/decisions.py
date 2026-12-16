"""Human decisions on review cards, applied to a spec (item 16b, D31).

``decisions.json`` in a ``corpus convert`` folder maps a review card id to a decision::

    {"<card id>": {"decision": "accept" | "reject" | "correct", "reviewer": "...",
                   "at": "YYYY-MM-DD", "note": "...", "corrections": {"max_value": "100"}}}

``apply_to_folder`` starts from ``spec.extracted.json`` (a copy of the first ``spec.json``, so
applying twice gives the same result), records an accept or correction as a :class:`Review` on the
fact, drops a rejected fact, rewrites ``spec.json``, ``strategies.xml``, ``orchestra.xml`` and
``site/``, and writes ``applied.json``. It never calls a model and is deterministic.
A decision about a fact that is not in the spec (a fact the extractor already dropped, an edit, a
run-level item) cannot be applied; it is listed as unapplied with the reason.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from concord.fixatdl import write_fixatdl
from concord.ir import AlgoSpec, EnumValue, Parameter, Review, Strategy, StrategyEdit
from concord.orchestra import OrchestraError, write_orchestra
from concord.review import card_ids, load_items
from concord.site import write_site

DECISIONS = ("accept", "reject", "correct")
_SEG = re.compile(r"(Strategy|Parameter|EnumValue)\[@(?:name|wireValue)='([^']*)'\]")
_EDIT = re.compile(r"/StrategyEdit\[\d+\]$")
_PROTECTED = {"citations", "review"}  # a correction never rewrites provenance


@dataclass
class ApplyResult:
    spec: AlgoSpec
    applied: list[dict[str, str]] = field(default_factory=list)
    unapplied: list[dict[str, str]] = field(default_factory=list)
    open_cards: list[str] = field(default_factory=list)

    @property
    def resolved(self) -> bool:
        return not self.unapplied and not self.open_cards

    def to_dict(self) -> dict[str, Any]:
        return {"applied": self.applied, "unapplied": self.unapplied, "open": self.open_cards}


def load_decisions(path: Path) -> dict[str, dict[str, Any]]:
    """Read and validate ``decisions.json``; errors name the card id."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: could not read ({exc}); expected a JSON object") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object keyed by card id")
    for cid, d in data.items():
        if not isinstance(d, dict) or d.get("decision") not in DECISIONS:
            raise ValueError(f"{path}: card {cid}: decision must be one of {list(DECISIONS)}")
        if not isinstance(d.get("reviewer"), str) or not d["reviewer"].strip():
            raise ValueError(f"{path}: card {cid}: reviewer is required")
        try:
            date.fromisoformat(str(d.get("at"))[:10])
        except ValueError as exc:
            raise ValueError(
                f"{path}: card {cid}: 'at' must be an ISO date (YYYY-MM-DD) or timestamp"
            ) from exc
        corr = d.get("corrections")
        if d["decision"] == "correct" and not (isinstance(corr, dict) and corr):
            raise ValueError(f"{path}: card {cid}: a correction needs a non-empty 'corrections'")
        if corr and (not isinstance(corr, dict) or _PROTECTED & set(corr)):
            raise ValueError(f"{path}: card {cid}: corrections may not touch {sorted(_PROTECTED)}")
    return data


class Absent(LookupError):
    """The fact is not in the spec because it was dropped before review."""


def _find(spec: AlgoSpec, location: str) -> tuple[Strategy, Parameter | None, EnumValue | None]:
    segs = _SEG.findall(location)
    if not segs or segs[0][0] != "Strategy" or location.count("/") != len(segs) - 1:
        raise LookupError("not a fact in the spec")
    strategy = next((s for s in spec.strategies if s.name == segs[0][1]), None)
    if strategy is None:
        raise Absent("fact is not in the spec (dropped earlier)")
    if len(segs) == 1:
        return strategy, None, None
    param = next((p for p in strategy.parameters if p.name == segs[1][1]), None)
    if param is None:
        raise Absent("fact is not in the spec (dropped earlier)")
    if len(segs) == 2:
        return strategy, param, None
    enum = next((e for e in param.enum_values if e.wire_value == segs[2][1]), None)
    if enum is None:
        raise Absent("fact is not in the spec (dropped earlier)")
    return strategy, param, enum


def _restore(out: AlgoSpec, location: str, fact: dict[str, Any]) -> Any:
    """Insert a dropped fact (IR JSON) at the end of its parent's list and return it."""
    edit = _EDIT.search(location)
    segs = _SEG.findall(location[: edit.start()] if edit else location)
    if not segs or segs[0][0] != "Strategy":
        raise LookupError("not a fact that can be restored")
    sname = segs[0][1]
    strategy = next((s for s in out.strategies if s.name == sname), None)
    if len(segs) == 1 and not edit:
        new = Strategy.model_validate(fact)
        out.strategies.append(new)
        return new
    if strategy is None:
        raise LookupError(f"parent Strategy[@name='{sname}'] is also dropped; restore it first")
    if edit:
        new_edit = StrategyEdit.model_validate(fact)
        strategy.edits.append(new_edit)
        return new_edit
    if segs[1][0] != "Parameter":
        raise LookupError("not a fact that can be restored")
    pname = segs[1][1]
    param = next((p for p in strategy.parameters if p.name == pname), None)
    if len(segs) == 2:
        new_param = Parameter.model_validate(fact)
        strategy.parameters.append(new_param)
        return new_param
    if param is None:
        raise LookupError(f"parent Parameter[@name='{pname}'] is also dropped; restore it first")
    new_enum = EnumValue.model_validate(fact)
    param.enum_values.append(new_enum)
    return new_enum


def _replace(items: list[Any], old: Any, new: Any) -> None:
    items[next(i for i, x in enumerate(items) if x is old)] = new


def _depth(location: str) -> int:
    return len(_SEG.findall(location)) + (1 if _EDIT.search(location) else 0)


def _apply_suggestion(
    out: AlgoSpec,
    result: ApplyResult,
    cid: str,
    item: dict[str, Any],
    d: dict[str, Any],
) -> None:
    """A model-suggested pairing (D52). Reject leaves BASE as it is; Accept fills BASE's parameter
    from EXTRA's, keeping both citations, and records who confirmed it. Correct is not offered."""
    loc = item.get("location", "")

    def fail(reason: str) -> None:
        result.unapplied.append({"card_id": cid, "location": loc, "reason": reason})

    if d["decision"] == "reject":
        result.applied.append({"card_id": cid, "decision": "reject", "location": loc})
        return
    if d["decision"] != "accept":
        return fail("a suggested pairing can be accepted or rejected, not corrected")
    try:
        _, param, _ = _find(out, loc)
        extra = Parameter.model_validate(item["fact"])
    except (LookupError, KeyError, ValidationError, ValueError) as exc:
        return fail(
            f"suggestion cannot be applied: {str(exc).splitlines()[0] if str(exc) else exc}"
        )
    if param is None:
        return fail("suggestion cannot be applied: not a parameter")
    from concord.merge import fill_parameter

    skip = (lambda *a: None, lambda *a: None)  # a differing value keeps BASE; nothing to record
    fill_parameter(param, extra, loc, *skip)
    param.review = Review(
        decision="accepted",
        reviewer=d["reviewer"],
        at=date.fromisoformat(str(d["at"])[:10]),
        note=d.get("note") or f"paired with EXTRA {extra.name!r}",
        card_id=cid,
    )
    result.applied.append({"card_id": cid, "decision": "accept", "location": loc})


def apply_decisions(
    spec: AlgoSpec, items: list[dict[str, Any]], decisions: dict[str, dict[str, Any]]
) -> ApplyResult:
    """Apply ``decisions`` (keyed by card id) to a copy of ``spec``."""
    out = spec.model_copy(deep=True)
    result = ApplyResult(out)
    ids = card_ids(items)
    by_id = dict(zip(ids, items, strict=True))
    for cid in sorted(set(decisions) - set(by_id)):
        result.unapplied.append({"card_id": cid, "location": "", "reason": "unknown card id"})
    # Parents before children, so a restored Strategy exists when its Parameter is restored.
    for cid in sorted(ids, key=lambda c: _depth(by_id[c].get("location", ""))):
        d = decisions.get(cid)
        loc = by_id[cid].get("location", "")
        if d is None:
            if by_id[cid].get("reason") != "lint_warning":  # warnings never block
                result.open_cards.append(cid)
            continue
        if by_id[cid].get("reason") == "merge_suggested":
            _apply_suggestion(out, result, cid, by_id[cid], d)
            continue
        try:
            strategy, param, enum = _find(out, loc)
            fact = enum or param or strategy
            if d["decision"] == "reject":
                if enum is not None and param is not None:
                    param.enum_values.remove(enum)
                elif param is not None:
                    strategy.parameters.remove(param)
                else:
                    out.strategies.remove(strategy)
            else:
                if d["decision"] == "correct":
                    data = {**fact.model_dump(), **d["corrections"]}
                    new = type(fact).model_validate(data)
                    if enum is not None and param is not None:
                        _replace(param.enum_values, enum, new)
                    elif param is not None:
                        _replace(strategy.parameters, param, new)
                    else:
                        _replace(out.strategies, strategy, new)
                    fact = new
                verdict = "accepted" if d["decision"] == "accept" else "corrected"
                fact.review = Review(
                    decision=verdict,
                    reviewer=d["reviewer"],
                    at=date.fromisoformat(str(d["at"])[:10]),
                    note=d.get("note"),
                    card_id=cid,
                )
        except Absent as exc:
            if d["decision"] == "reject":  # nothing to drop: the fact is already absent
                result.applied.append({"card_id": cid, "decision": "reject", "location": loc})
                continue
            fact = by_id[cid].get("fact")
            if not isinstance(fact, dict):
                reason = f"{exc}; this review file does not carry the dropped fact"
                result.unapplied.append({"card_id": cid, "location": loc, "reason": reason})
                continue
            try:
                restored = _restore(out, loc, {**fact, **(d.get("corrections") or {})})
            except LookupError as inner:
                result.unapplied.append({"card_id": cid, "location": loc, "reason": str(inner)})
                continue
            except (ValidationError, ValueError) as inner:
                reason = f"restore rejected: {str(inner).splitlines()[0]}"
                result.unapplied.append({"card_id": cid, "location": loc, "reason": reason})
                continue
            restored.review = Review(
                decision="accepted" if d["decision"] == "accept" else "corrected",
                reviewer=d["reviewer"],
                at=date.fromisoformat(str(d["at"])[:10]),
                note=d.get("note"),
                card_id=cid,
            )
            result.applied.append({"card_id": cid, "decision": d["decision"], "location": loc})
            continue
        except LookupError as exc:
            result.unapplied.append({"card_id": cid, "location": loc, "reason": str(exc)})
            continue
        except (ValidationError, ValueError) as exc:
            reason = f"correction rejected: {str(exc).splitlines()[0]}"
            result.unapplied.append({"card_id": cid, "location": loc, "reason": reason})
            continue
        result.applied.append({"card_id": cid, "decision": d["decision"], "location": loc})
    return result


def atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_outputs(root: Path, spec: AlgoSpec) -> str | None:
    """Rewrite the spec-derived outputs of a convert folder.

    Returns why ``orchestra.xml`` could not be written (Orchestra allows one name and type per tag,
    so a tag documented with different codes in different strategies cannot be), else None; the
    other outputs are written either way.
    """
    atomic_write(
        root / "spec.json", (spec.model_dump_json(indent=2, exclude_none=True) + "\n").encode()
    )
    atomic_write(root / "strategies.xml", write_fixatdl(spec))
    problem: str | None = None
    try:
        atomic_write(root / "orchestra.xml", write_orchestra(spec).xml)
    except OrchestraError as exc:
        problem = str(exc)
        (root / "orchestra.xml").unlink(missing_ok=True)
    write_site(spec, root / "site")
    return problem


def apply_to_folder(out_dir: str | Path) -> ApplyResult:
    """Apply ``decisions.json`` in a convert folder and rewrite its outputs."""
    root = Path(out_dir)
    extracted = root / "spec.extracted.json"
    if not extracted.is_file():
        source = root / "spec.json"
        if not source.is_file():
            raise ValueError(f"{source}: not found; expected a `concord corpus convert` folder")
        atomic_write(extracted, source.read_bytes())
    spec = AlgoSpec.model_validate_json(extracted.read_text(encoding="utf-8"))
    decisions_path = root / "decisions.json"
    decisions = load_decisions(decisions_path) if decisions_path.is_file() else {}
    result = apply_decisions(spec, load_items(root), decisions)
    write_outputs(root, result.spec)
    report = json.dumps(result.to_dict(), indent=2) + "\n"
    atomic_write(root / "applied.json", report.encode())
    return result
