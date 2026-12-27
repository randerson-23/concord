"""A tabular algo document to a spec folder: the ``concord tables --to spec`` path as a function.

Used by the command line and by ``concord app`` (D56), so both write the same bytes. Writes
``spec.json``, ``strategies.xml``, ``orchestra.xml`` (when it can be), ``site/``, ``review.json``
and ``source.json`` into ``out``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from concord.decisions import write_outputs
from concord.diagnose import Diagnosis, diagnose
from concord.diagnose import write as write_diagnosis
from concord.extract import ReviewItem
from concord.fixdict import dictionary_path, load_dictionary
from concord.html import read_html
from concord.ir import AlgoSpec
from concord.pdf import read_pdf
from concord.tables import extract_fields
from concord.tables_spec import build_algo_spec


@dataclass
class SpecFolder:
    out: Path
    strategies: int
    parameters: int
    review: list[ReviewItem]
    diagnosis: Diagnosis
    notes: list[str] = field(default_factory=list)  # for stderr: what was skipped or inferred


def _is_html(path: Path) -> bool:
    return path.suffix.lower() in (".html", ".htm")


@dataclass
class DocSpec:
    """The spec read from one document, before anything is written."""

    spec: AlgoSpec
    review: list[ReviewItem]
    diagnosis: Diagnosis
    notes: list[str]


def spec_from_document(
    source: str | Path,
    source_id: str,
    *,
    fix_version: str = "latest",
    dict_dir: str | Path | None = None,
) -> DocSpec:
    """Tables to a spec: the part of ``concord tables --to spec`` that needs no output folder."""
    src = Path(source)
    html = _is_html(src)
    kind = "html" if html else "pdf"
    pages = read_html(src) if html else read_pdf(src)
    report = extract_fields(pages, source_id)
    notes: list[str] = []
    try:
        wanted = load_dictionary(dictionary_path(fix_version, dict_dir))
    except ValueError as exc:  # no dictionary: types the table omits stay String
        notes.append(f"note: types left as String where a table omits them: {exc}")
        wanted = None
    typed: list[str] = []
    first = pages[0] if pages else None
    title = None
    if first is not None:
        title = first.locator or next(
            (x.strip() for x in first.text.splitlines() if x.strip()), None
        )
    algo, items = build_algo_spec(
        report.facts, source_id, kind=kind, dictionary=wanted, typed=typed, title=title
    )
    if typed and wanted is not None:
        notes.append(
            f"types from the FIX dictionary ({wanted.label}) where the table states none: "
            + "; ".join(typed)
        )
    pcount = sum(len(st.parameters) for st in algo.strategies)
    diagnosis = diagnose(
        pages,
        report,
        mode="algo",
        strategy_table=not any(i.reason == "no_identifier" for i in items),
        strategies=len(algo.strategies),
        parameters=pcount,
    )
    return DocSpec(algo, items, diagnosis, notes)


def write_spec_folder(
    source: str | Path,
    source_id: str,
    out: str | Path,
    *,
    fix_version: str = "latest",
    dict_dir: str | Path | None = None,
) -> SpecFolder:
    src = Path(source)
    doc = spec_from_document(src, source_id, fix_version=fix_version, dict_dir=dict_dir)
    algo, items, notes, diagnosis = doc.spec, doc.review, doc.notes, doc.diagnosis
    kind = "html" if _is_html(src) else "pdf"
    root = Path(out)
    root.mkdir(parents=True, exist_ok=True)
    problem = write_outputs(root, algo)
    if problem:
        detail = f"orchestra.xml not written: {problem}"
        items.append(ReviewItem(None, "AlgoSpec", "orchestra_conflict", detail))
    review = [i.to_dict() for i in items]
    (root / "review.json").write_text(
        json.dumps(review, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    info = {"id": source_id, "kind": kind, "path": str(src.resolve())}
    (root / "source.json").write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    pcount = sum(len(st.parameters) for st in algo.strategies)
    write_diagnosis(root / "diagnosis.json", diagnosis)
    return SpecFolder(root, len(algo.strategies), pcount, items, diagnosis, notes)
