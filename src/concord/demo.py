"""``concord demo saxo``: the Saxo end-to-end story in one folder, offline (item 40, D53).

Runs from the cache and the *recorded* model responses, so it needs no key and no network (it runs
inside the D43 no-network guard): tag page to table spec, guide to spec by replay, merge with
replayed suggestions, a small set of recorded human decisions, then FIXatdl, Orchestra, site,
review page, merge report and a lint summary, tied together by ``index.html``. The documents and
the recordings stay in the git-ignored cache (hard rule 2); only the decisions file (card ids) is
committed. Same inputs, same bytes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Any

from concord.decisions import apply_to_folder, atomic_write, load_decisions
from concord.extract import ReplayBackend, ReviewItem, extract_spec
from concord.fixdict import dictionary_path, load_dictionary
from concord.html import read_html
from concord.ir import AlgoSpec, SourceDocument
from concord.library import fact_counts
from concord.lint import lint_spec
from concord.merge import merge_specs, render_report
from concord.merge_suggest import suggest_pairs
from concord.pdf import Page, read_pdf
from concord.review import build_review
from concord.roe_kit import no_network
from concord.tables import extract_fields
from concord.tables_spec import build_algo_spec
from concord.verify import verify_spec

# claude-opus-5-5 list prices, USD per million tokens (claude-api skill table, 2026-11-03)
PRICE_IN, PRICE_OUT = 4.0, 20.0


class DemoMissing(Exception):
    """An input is absent; the message lists the commands that make it."""


@dataclass(frozen=True)
class DemoInputs:
    provider: str
    tags_id: str
    tags_doc: Path
    guide_id: str
    guide_doc: Path
    guide_responses: Path
    suggest_responses: Path
    decisions: Path
    dict_dir: Path | None = None
    fetch_commands: list[str] = field(default_factory=list)


def check_inputs(inp: DemoInputs) -> None:
    """Raise :class:`DemoMissing` naming what is absent and the exact commands to make it."""
    missing: list[str] = []
    for label, path in (
        ("tag page", inp.tags_doc),
        ("guide", inp.guide_doc),
        ("decisions file", inp.decisions),
    ):
        if not path.is_file():
            missing.append(f"{label}: {path}")
    for label, path in (
        ("recorded guide responses", inp.guide_responses),
        ("recorded suggestion responses", inp.suggest_responses),
    ):
        if not (path.is_dir() and any(path.glob("page-*.json"))):
            missing.append(f"{label}: {path}")
    if missing:
        how = [
            *inp.fetch_commands,
            f"concord extract {inp.guide_doc} --id {inp.guide_id} --title <title> --record "
            f"{inp.guide_responses} --out <spec.json>   # live: needs CONCORD_ANTHROPIC_API_KEY",
            "concord merge <table spec> <guide spec> --suggest --record "
            f"{inp.suggest_responses} --out <dir>   # live",
        ]
        raise DemoMissing(
            "missing:\n  " + "\n  ".join(missing) + "\nmake them with:\n  " + "\n  ".join(how)
        )


def _pages(path: Path) -> list[Page]:
    return read_html(path) if path.suffix.lower() in (".html", ".htm") else read_pdf(path)


def _tokens(directory: Path) -> tuple[int, int]:
    tin = tout = 0
    for f in sorted(directory.glob("page-*.usage.json")):
        u = json.loads(f.read_text(encoding="utf-8"))
        tin += int(u.get("input_tokens", 0)) + int(u.get("cache_creation_input_tokens", 0))
        tin += int(u.get("cache_read_input_tokens", 0))
        tout += int(u.get("output_tokens", 0))
    return tin, tout


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, text.encode("utf-8"))


def _spec_folder(root: Path, spec: AlgoSpec, items: list[ReviewItem]) -> None:
    _write(root / "spec.json", spec.model_dump_json(indent=2, exclude_none=True) + "\n")
    _write(root / "review.json", json.dumps([i.to_dict() for i in items], indent=2) + "\n")


def build_demo(out: str | Path, inp: DemoInputs) -> dict[str, Any]:
    """Build the demo folder and return the numbers shown on its landing page."""
    check_inputs(inp)
    root = Path(out)
    with no_network():
        try:
            wanted = load_dictionary(dictionary_path("latest", inp.dict_dir))
        except (ValueError, OSError):
            wanted = None
        tag_pages = _pages(inp.tags_doc)
        table, table_items = build_algo_spec(
            extract_fields(tag_pages, inp.tags_id).facts,
            inp.tags_id,
            kind="html" if inp.tags_doc.suffix.lower() in (".html", ".htm") else "pdf",
            provider=inp.provider,
            dictionary=wanted,
        )
        _spec_folder(root / "tables", table, table_items)

        guide_pages = _pages(inp.guide_doc)
        source = SourceDocument(
            id=inp.guide_id,
            title=inp.guide_id,
            kind="html" if inp.guide_doc.suffix.lower() in (".html", ".htm") else "pdf",
        )
        done = extract_spec(
            guide_pages, source, ReplayBackend(inp.guide_responses), provider=inp.provider
        )
        verified = verify_spec(done.spec, {inp.guide_id: guide_pages})
        _spec_folder(root / "guide", done.spec, done.review)

        merged = merge_specs(table, done.spec)
        stats = suggest_pairs(merged, ReplayBackend(inp.suggest_responses))
        mdir = root / "merge"
        _spec_folder(mdir, merged.spec, merged.review)
        _write(mdir / "merge-report.html", render_report(merged))
        atomic_write(mdir / "decisions.json", inp.decisions.read_bytes())
        applied = apply_to_folder(mdir)
        build_review(mdir)
        final = AlgoSpec.model_validate_json((mdir / "spec.json").read_text(encoding="utf-8"))

        lint_note = "lint skipped: the FIX dictionary is not in the cache"
        text = lint_note + "\n"
        if wanted is not None:
            findings = lint_spec(final, wanted, None)
            errors = sum(1 for f in findings if f.severity == "error")
            lint_note = f"{errors} errors, {len(findings) - errors} warnings"
            text = "\n".join(f.to_text() for f in findings) + "\n"
        _write(root / "lint.txt", text)

    n_ok = len(verified.results) - len(verified.failures)
    accepted = sum(1 for a in applied.applied if a["decision"] == "accept")
    cited, total = fact_counts(final)
    gin, gout = _tokens(inp.guide_responses)
    sin, sout = _tokens(inp.suggest_responses)
    cost = (gin + sin) * PRICE_IN / 1e6 + (gout + sout) * PRICE_OUT / 1e6
    facts = {
        "table_strategies": len(table.strategies),
        "table_parameters": sum(len(s.parameters) for s in table.strategies),
        "guide_strategies": len(done.spec.strategies),
        "guide_citations": f"{n_ok} / {len(verified.results)}",
        "matched": merged.report.count("matched"),
        "suggested": stats.kept,
        "suggestions_dropped": stats.dropped,
        "accepted": accepted,
        "open_cards": len(applied.open_cards),
        "cited": f"{cited} / {total}",
        "tokens_in": gin + sin,
        "tokens_out": gout + sout,
        "cost_usd": round(cost, 2),
        "lint": lint_note,
    }
    _write(
        root / "index.html",
        render_index(
            inp.provider,
            facts,
            (mdir / "strategies.xml").is_file(),
            (mdir / "orchestra.xml").is_file(),
        ),
    )
    atomic_write(root / "demo.json", (json.dumps(facts, indent=2) + "\n").encode())
    return facts


_CSS = (
    "body{font:16px/1.55 system-ui,sans-serif;margin:0 auto;max-width:56rem;padding:0 16px;"
    "color:#1b1b1b;background:#fff}@media(prefers-color-scheme:dark){body{color:#e6e6e6;"
    "background:#161616}a{color:#8ab4f8}}li{margin:.5rem 0}code{font-size:14px}"
)


def render_index(provider: str, f: dict[str, Any], has_atdl: bool, has_orchestra: bool) -> str:
    """The landing page: every step, linked, with its numbers. Static, no JavaScript."""
    steps = [
        (
            "tables/spec.json",
            "1. Tag page to a table spec",
            f"{f['table_strategies']} strategies, {f['table_parameters']} parameters, each cited "
            "to its table row. No model was used.",
        ),
        (
            "guide/spec.json",
            "2. User guide to a spec",
            f"{f['guide_strategies']} strategies read from prose; citations verified "
            f"{f['guide_citations']}. Wire values the guide does not state are left out, "
            "not guessed.",
        ),
        (
            "merge/merge-report.html",
            "3. Merge report",
            f"{f['matched']} matches; {f['suggested']} label-to-tag pairs suggested by a model "
            f"({f['suggestions_dropped']} dropped by guards). Nothing is applied without a person.",
        ),
        (
            "merge/review/index.html",
            "4. Review page",
            f"{f['accepted']} suggestions accepted by a person, "
            f"{f['open_cards']} cards still open.",
        ),
        (
            "merge/site/index.html",
            "5. Browsable spec",
            f"{f['cited']} facts cited or human-verified.",
        ),
    ]
    if has_atdl:
        steps.append(("merge/strategies.xml", "6. FIXatdl", "Strategies with wire values only."))
    if has_orchestra:
        steps.append(("merge/orchestra.xml", "7. FIX Orchestra", "Fields, code sets, scenarios."))
    steps.append(("lint.txt", "8. Lint against the FIX dictionary", f["lint"] + "."))
    items = "\n".join(
        f'<li><a href="{escape(h)}"><strong>{escape(t)}</strong></a><br>{escape(d)}</li>'
        for h, t, d in steps
    )
    live = (
        f"The two live model runs behind this folder used {f['tokens_in']:,} input and "
        f"{f['tokens_out']:,} output tokens, about ${f['cost_usd']:.2f} at list price."
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(provider)} demo</title><style>{_CSS}</style></head><body>"
        f"<h1>{escape(provider)}: from public documents to a verified spec</h1>"
        f"<ul>{items}</ul><p>{escape(live)}</p>"
        "<p>Built offline from recorded responses: no network, no key.</p></body></html>\n"
    )


def default_inputs(cache: Path, decisions: Path, sources_note: str = "") -> DemoInputs:
    """The real Saxo inputs under ``corpus/cache`` (the newest recorded run of the guide)."""
    guide_dir = cache / "saxotraderpro-algoguide"
    runs = sorted(p for p in guide_dir.glob("run-*") if (p / "responses").is_dir())
    run = runs[-1] if runs else guide_dir / "run-missing"
    return DemoInputs(
        provider="Saxo",
        tags_id="saxo-algo-order-fix-tags",
        tags_doc=cache / "saxo-algo-order-fix-tags" / "doc.html",
        guide_id="saxotraderpro-algoguide",
        guide_doc=guide_dir / "doc.pdf",
        guide_responses=run / "responses",
        suggest_responses=run / "suggest-responses",
        decisions=decisions,
        dict_dir=cache / "fix-orchestra-dictionaries" / "FIX Standard",
        fetch_commands=[
            "concord corpus fetch saxo-algo-order-fix-tags saxotraderpro-algoguide",
        ],
    )


__all__ = [
    "DemoInputs",
    "DemoMissing",
    "build_demo",
    "check_inputs",
    "default_inputs",
    "load_decisions",
]
