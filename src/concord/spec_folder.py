"""A tabular algo document to a spec folder: the ``concord tables --to spec`` path as a function.

Used by the command line and by ``concord app`` (D56), so both write the same bytes. Writes
``spec.json``, ``strategies.xml``, ``orchestra.xml`` (when it can be), ``site/``, ``review.json``
and ``source.json`` into ``out``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from concord.combine import CombineResult, combine_specs
from concord.decisions import atomic_write, write_outputs
from concord.diagnose import Diagnosis, diagnose
from concord.diagnose import write as write_diagnosis
from concord.extract import ReviewItem
from concord.fixdict import dictionary_path, load_dictionary
from concord.html import read_html
from concord.ir import AlgoSpec
from concord.outline import read_outline
from concord.pdf import read_pdf
from concord.site import write_site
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
    outlined: tuple[AlgoSpec, list[ReviewItem]] | None = None
    if not algo.strategies and not html:
        outlined = read_outline(pages, source_id, title=title)
    diagnosis = diagnose(
        pages,
        report,
        mode="algo",
        strategy_table=not any(i.reason == "no_identifier" for i in items),
        strategies=len(algo.strategies),
        parameters=pcount,
        outline=len(outlined[0].strategies) if outlined else 0,
    )
    if diagnosis.verdict == "outline" and outlined is not None:
        # A prose guide of per-strategy pages: its outline is the result, to be merged (item 53).
        algo, items = outlined[0], [*items, *outlined[1]]
        count = sum(len(s.parameters) for s in algo.strategies)
        diagnosis = replace(diagnosis, strategies=len(algo.strategies), parameters=count)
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
    if doc.diagnosis.verdict == "outline":
        # no tags or wire values, so no FIXatdl or Orchestra yet: the spec and its pages only
        atomic_write(
            root / "spec.json", (algo.model_dump_json(indent=2, exclude_none=True) + "\n").encode()
        )
        write_site(algo, root / "site")
        problem = None
    else:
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


@dataclass
class CombinedFolder:
    out: Path
    result: CombineResult
    files: list[dict[str, object]]  # per input: label, strategies, parameters, verdict
    notes: list[str] = field(default_factory=list)

    @property
    def strategies(self) -> int:
        return len(self.result.spec.strategies)

    @property
    def parameters(self) -> int:
        return sum(len(st.parameters) for st in self.result.spec.strategies)


def write_combined(
    result: CombineResult, out: str | Path, files: list[dict[str, object]]
) -> CombinedFolder:
    """Write a combined spec with the same writer as a single conversion (spec, FIXatdl, ...)."""
    root = Path(out)
    root.mkdir(parents=True, exist_ok=True)
    items = list(result.review)
    problem = write_outputs(root, result.spec)
    if problem:
        items.append(
            ReviewItem(
                None, "AlgoSpec", "orchestra_conflict", f"orchestra.xml not written: {problem}"
            )
        )
    review = [i.to_dict() for i in items]
    (root / "review.json").write_text(
        json.dumps(review, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (root / "combine.json").write_text(
        json.dumps({"files": files}, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return CombinedFolder(
        root, CombineResult(result.spec, items, result.notes), files, result.notes
    )


def combine_documents(
    sources: list[str | Path],
    prefix: str,
    out: str | Path,
    *,
    name: str,
    fix_version: str = "latest",
    dict_dir: str | Path | None = None,
) -> CombinedFolder:
    """Convert each PDF or HTML file (source id ``<prefix>-<slug of its name>``), then combine."""
    from concord.site import slugify

    docs: list[tuple[str, Path, DocSpec]] = []
    for src in sources:
        path = Path(src)
        sid = f"{prefix}-{slugify(path.stem) or 'document'}"
        docs.append(
            (sid, path, spec_from_document(path, sid, fix_version=fix_version, dict_dir=dict_dir))
        )
    docs.sort(key=lambda d: d[0])
    ids = [d[0] for d in docs]
    for sid in sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"two files give the source id {sid!r}; rename one so ids are unique")
    result = combine_specs([d[2].spec for d in docs], name=name, labels=ids)
    result.review.extend(i for d in docs if d[2].spec.strategies for i in d[2].review)
    result.notes.extend(dict.fromkeys(n for _, _, d in docs for n in d.notes))
    files: list[dict[str, object]] = [
        {
            "label": sid,
            "file": path.name,
            "strategies": len(doc.spec.strategies),
            "parameters": sum(len(x.parameters) for x in doc.spec.strategies),
            "verdict": doc.diagnosis.verdict,
        }
        for sid, path, doc in docs
    ]
    return write_combined(result, out, files)


@dataclass
class MergedFolder:
    out: Path
    strategies: int
    parameters: int
    summary: str  # the merge report's counts
    review: list[ReviewItem]
    notes: list[str] = field(default_factory=list)


def write_merged(
    table_source: str | Path,
    guide_source: str | Path,
    table_id: str,
    guide_id: str,
    out: str | Path,
    *,
    fix_version: str = "latest",
    dict_dir: str | Path | None = None,
) -> MergedFolder:
    """A broker's tag table plus its prose guide: tables, outline, then merge (item 54, D67).

    The table is the authority on tags, types and wire values; the guide adds which parameters
    are mandatory and its notes. Everything is offline.
    """
    from concord.merge import merge_specs, render_report

    table = spec_from_document(table_source, table_id, fix_version=fix_version, dict_dir=dict_dir)
    if not table.spec.strategies:
        raise ValueError(f"{Path(table_source).name}: no strategies found in the tag table")
    pages = read_pdf(guide_source)
    guide, guide_review = read_outline(pages, guide_id)
    if not guide.strategies:
        raise ValueError(f"{Path(guide_source).name}: no strategy outline found in the guide")
    result = merge_specs(table.spec, guide, rules=True)
    root = Path(out)
    root.mkdir(parents=True, exist_ok=True)
    items = [*table.review, *result.review]
    problem = write_outputs(root, result.spec)
    if problem:
        items.append(ReviewItem(None, "AlgoSpec", "orchestra_conflict", problem))
    (root / "review.json").write_text(
        json.dumps([i.to_dict() for i in items], indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (root / "merge-report.html").write_text(render_report(result), encoding="utf-8", newline="\n")
    del guide_review  # its "needs a table" items are answered by the merge
    count = sum(len(s.parameters) for s in result.spec.strategies)
    return MergedFolder(
        root, len(result.spec.strategies), count, result.report.summary(), items, table.notes
    )
