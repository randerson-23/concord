"""Command-line entry point: ``concord <command>``."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

from lxml import etree

from concord.corpus import (
    DEFAULT_CACHE,
    DEFAULT_SOURCES,
    fetch_sources,
    load_sources,
    plan_sources,
    plan_text,
)
from concord.decisions import apply_to_folder
from concord.diagnose import verdict_line
from concord.diff import diff_specs
from concord.extract import (
    AnthropicBackend,
    RecordingBackend,
    ReplayBackend,
    extract_spec,
)
from concord.fixatdl import FixatdlError, read_fixatdl_file, write_fixatdl
from concord.fixdict import dictionary_path, load_dictionary
from concord.html import read_html
from concord.ir import AlgoSpec, SourceDocument
from concord.library import entry_for, write_library
from concord.lint import lint_spec, other_dictionaries
from concord.orchestra import write_orchestra
from concord.orchestra_read import read_orchestra
from concord.pdf import Page, read_pdf
from concord.pipeline import DEFAULT_OUT, convert_source
from concord.review import build_review
from concord.roe import build_roe, write_roe_orchestra
from concord.roe_diff import changes_html, diff_roe, roe_from_pages
from concord.roe_kit import NetworkBlockedError, run_kit
from concord.roe_read import looks_like_roe, read_roe_orchestra
from concord.roe_site import render_roe_site
from concord.site import write_site
from concord.spec_folder import write_spec_folder
from concord.tables import audit_fields, audit_html, extract_fields, fields_json
from concord.verify import verify_spec
from concord.watch import Reconvert, watch_sources


def _is_html(path: str) -> bool:
    return Path(path).suffix.lower() in (".html", ".htm")


def _read_pages(path: str) -> list[Page]:
    return read_html(path) if _is_html(path) else read_pdf(path)


def _root_element(data: bytes) -> tuple[str, str | None]:
    """(local name, namespace) of the document's root element, read without resolving anything."""
    try:
        stream = etree.iterparse(
            io.BytesIO(data),
            events=("start",),
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
        )
        for _, el in stream:
            q = etree.QName(el)
            return q.localname, q.namespace
    except etree.XMLSyntaxError as exc:
        raise ValueError(f"not well-formed XML: {exc}") from exc
    raise ValueError("empty document; expected a FIXatdl or Orchestra file")


def _write_files(files: dict[str, str], out_dir: str) -> list[Path]:
    written = []
    for rel, text in files.items():
        target = Path(out_dir) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
        written.append(target)
    return written


def _roe_file(path: str):
    """The RoeSpec of a rules-of-engagement Orchestra file, or None for any other file."""
    p = Path(path)
    if p.suffix == ".json":
        return None
    data = p.read_bytes()
    return read_roe_orchestra(data) if looks_like_roe(data) else None


def _load(path: str) -> AlgoSpec:
    p = Path(path)
    if p.suffix == ".json":
        return AlgoSpec.model_validate_json(p.read_text(encoding="utf-8"))
    data = p.read_bytes()
    local, ns = _root_element(data)
    if local == "repository" and ns and "/orchestra/repository" in ns:
        found = read_orchestra(data)
        for w in found.warnings:
            print(f"warning: {w}", file=sys.stderr)
        return found.spec
    if local != "Strategies":
        raise ValueError(
            f"{path}: root element <{local}>; expected FIXatdl <Strategies> or an "
            "Orchestra <repository>"
        )
    result = read_fixatdl_file(p)
    for w in result.warnings:
        print(f"warning: {w}", file=sys.stderr)
    return result.spec


def _inspect(spec: AlgoSpec) -> str:
    lines = [f"provider: {spec.provider or '-'}   strategy tag: {spec.strategy_identifier_tag}"]
    for s in spec.strategies:
        lines.append("")
        wire = s.wire_value if s.wire_value is not None else "(not stated)"
        lines.append(f"{s.label or s.name}  [{s.name}]  wire={wire}  v{s.version}")
        for p in s.parameters:
            tag = str(p.fix_tag) if p.fix_tag else "-"
            flags = "req" if p.required else "   "
            extra = []
            if p.enum_values:
                extra.append(
                    "{"
                    + ", ".join(
                        f"{e.wire_value}={e.label}" if e.label else e.wire_value
                        for e in p.enum_values
                    )
                    + "}"
                )
            if p.min_value or p.max_value:
                extra.append(f"[{p.min_value or ''}..{p.max_value or ''}]")
            if p.default_value is not None:
                extra.append(f"default={p.default_value}")
            if p.const_value is not None:
                extra.append(f"const={p.const_value}")
            lines.append(f"  {tag:>6} {flags} {p.name:<20} {p.type.value:<14} {' '.join(extra)}")
        for e in s.edits:
            lines.append(f"  rule: {e.message}")
    return "\n".join(lines)


def _utf8_streams() -> None:
    """Print UTF-8 with Unix newlines whatever the console default is (cp1252 on Windows)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):  # one that cannot change keeps its own
                reconfigure(encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    ap = argparse.ArgumentParser(prog="concord", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inspect", help="summarise a FIXatdl or IR JSON file")
    i.add_argument("file")
    c = sub.add_parser("convert", help="convert between FIXatdl and IR JSON")
    c.add_argument("file")
    c.add_argument("--to", choices=["json", "fixatdl", "orchestra"], required=True)
    d = sub.add_parser("diff", help="classify the changes between two specs")
    d.add_argument("old")
    d.add_argument("new")
    d.add_argument("--format", choices=["text", "json"], default="text")
    d.add_argument(
        "--fail-on-breaking", action="store_true", help="exit 2 if any breaking change is found"
    )
    d.add_argument(
        "--provenance",
        action="store_true",
        help="also report citations that moved (page or quote) for the same source",
    )
    d.add_argument("--out", help="also write diff.json and diff.html into this folder")
    v = sub.add_parser("verify", help="check every citation quote appears on its cited PDF page")
    v.add_argument("spec")
    v.add_argument(
        "--source",
        action="append",
        default=[],
        metavar="ID=PDF",
        help="map a source id to its PDF (repeatable)",
    )
    v.add_argument("--format", choices=["text", "json"], default="text")
    x = sub.add_parser("extract", help="extract an AlgoSpec from a PDF (LLM; citations verified)")
    x.add_argument("pdf")
    x.add_argument("--id", required=True, help="source id used in citations")
    x.add_argument("--title", required=True)
    x.add_argument("--url", help="public URL the PDF was published at")
    x.add_argument("--provider")
    x.add_argument("--out", required=True, help="where to write the IR JSON")
    x.add_argument("--review-out", help="where to write the review list (JSON)")
    x.add_argument("--replay", metavar="DIR", help="use recorded page-N.json responses, no API")
    x.add_argument("--record", metavar="DIR", help="save raw responses and usage (live runs)")
    x.add_argument(
        "--max-input-tokens",
        type=int,
        default=150_000,
        help="stop before the call that would exceed this many input tokens (default 150000)",
    )
    co = sub.add_parser("corpus", help="fetch the public sources and plan extraction")
    cosub = co.add_subparsers(dest="corpus_cmd", required=True)
    for name, text in (
        ("fetch", "download eligible sources into the cache"),
        ("plan", "size them"),
    ):
        cp = cosub.add_parser(name, help=text)
        cp.add_argument("ids", nargs="*", help="source ids (default: all)")
        cp.add_argument("--sources", default=str(DEFAULT_SOURCES))
        cp.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
        if name == "plan":
            cp.add_argument("--price-per-mtok", type=float, help="price per million input tokens")
    wt = cosub.add_parser("watch", help="check cached sources for changed text (one GET each)")
    wt.add_argument("ids", nargs="*", help="source ids (default: all)")
    wt.add_argument("--sources", default=str(DEFAULT_SOURCES))
    wt.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    wt.add_argument("--out-dir", default=str(DEFAULT_OUT), help="where convert outputs are")
    wt.add_argument(
        "--reconvert",
        action="store_true",
        help="re-extract changed sources that have converted output, then diff (spends tokens)",
    )
    wt.add_argument("--max-input-tokens", type=int, default=150_000)
    wt.add_argument("--fix-version", choices=["4.2", "4.4", "latest"], default="latest")
    wt.add_argument("--dict-dir", help="directory holding the Orchestra dictionary files")
    cv = cosub.add_parser(
        "convert", help="extract, verify, lint and write every output for a source"
    )
    cv.add_argument("id", help="source id from corpus/sources.yaml (fetch it first)")
    cv.add_argument("--sources", default=str(DEFAULT_SOURCES))
    cv.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    cv.add_argument("--out-dir", default=str(DEFAULT_OUT), help="default corpus/out")
    cv.add_argument("--replay", metavar="DIR", help="use recorded page-N.json responses, no API")
    cv.add_argument("--record", metavar="DIR", help="save raw responses and usage (live runs)")
    cv.add_argument("--max-input-tokens", type=int, default=150_000)
    cv.add_argument("--fix-version", choices=["4.2", "4.4", "latest"], default="latest")
    cv.add_argument("--dict-dir", help="directory holding the Orchestra dictionary files")
    li = sub.add_parser("lint", help="check standard FIX tags against the FIX dictionary")
    li.add_argument("spec")
    li.add_argument("--fix-version", choices=["4.2", "4.4", "latest"], default="latest")
    li.add_argument("--dict-dir", help="directory holding the Orchestra dictionary files")
    li.add_argument("--format", choices=["text", "json"], default="text")
    st = sub.add_parser("site", help="render a spec as a static HTML site")
    st.add_argument("spec")
    st.add_argument("out_dir")
    st.add_argument("--diff", metavar="OLD", help="previous version; adds a changes.html report")
    lb = sub.add_parser("library", help="render many specs and a cross-spec index")
    lb.add_argument("out_dir")
    lb.add_argument("specs", nargs="*", help="FIXatdl or IR JSON files")
    lb.add_argument("--from-corpus", metavar="DIR", help="also take every DIR/*/spec.json")
    rv = sub.add_parser("review", help="write a read-only review page for a corpus convert folder")
    rv.add_argument("out_dir", help="a corpus/out/<id> folder")
    rv.add_argument("--source", help="the source PDF or HTML (default: path in source.json)")
    rv.add_argument("--serve", action="store_true", help="serve the page locally with forms")
    rv.add_argument("--port", type=int, default=0, help="port for --serve (default: any free port)")
    rv.add_argument(
        "--apply-decisions",
        action="store_true",
        help="apply decisions.json to the spec and rewrite the outputs (no model call)",
    )
    tb = sub.add_parser("tables", help="extract FIX field tables from a PDF or HTML, no model call")
    tb.add_argument(
        "source", nargs="+", help="a PDF or HTML specification (several with --to spec: combined)"
    )
    tb.add_argument(
        "--source-id",
        required=True,
        help="source id used in citations (several files: a prefix, <prefix>-<file name>)",
    )
    tb.add_argument("--name", help="several files: the broker's name for the combined spec")
    tb.add_argument("--fix-version", choices=["4.2", "4.4", "latest"], default="latest")
    tb.add_argument("--dict-dir", help="directory holding the Orchestra dictionary files")
    tb.add_argument("--out", help="write fields.json here and audit.html beside it")
    tb.add_argument(
        "--to",
        choices=["orchestra", "spec"],
        help="orchestra: also write the messages; spec: build an algo spec, --out is a folder",
    )
    tb.add_argument("--roe-out", metavar="FILE", help="where --to orchestra writes (roe.xml)")
    tb.add_argument(
        "--site", metavar="DIR", help="also write browsable pages (needs --to orchestra)"
    )
    cb = sub.add_parser("combine", help="combine one broker's specs (many documents) into one")
    cb.add_argument("inputs", nargs="+", help="spec.json files or conversion folders")
    cb.add_argument("--name", required=True, help="the broker's name")
    cb.add_argument("--out", required=True, help="folder for the combined spec and outputs")
    dr = sub.add_parser("doctor", help="health-check broker FIXatdl files: offline, no PDF needed")
    dr.add_argument("paths", nargs="+", help="FIXatdl files, or folders of *.xml files")
    dr.add_argument("--out", help="folder for doctor.json and doctor.html")
    dr.add_argument("--format", choices=["text", "json"], default="text")
    ck = sub.add_parser(
        "check", help="does a broker's FIXatdl match its own PDF? offline, with page citations"
    )
    ck.add_argument("fixatdl", help="the broker's FIXatdl file")
    ck.add_argument("pdf", help="the broker's specification PDF")
    ck.add_argument("--source-id", help="id used in citations (default: the PDF's file name)")
    ck.add_argument("--out", help="folder for check.json and check.html")
    ck.add_argument("--format", choices=["text", "json"], default="text")
    ck.add_argument("--fix-version", choices=["4.2", "4.4", "latest"], default="latest")
    ck.add_argument("--dict-dir", help="directory holding the Orchestra dictionary files")
    dc = sub.add_parser("dict", help="the FIX dictionary used to check and type standard tags")
    dcs = dc.add_subparsers(dest="dict_cmd", required=True)
    df = dcs.add_parser(
        "fetch",
        help="download the FIX dictionary once (uses the network; the only part of it that does)",
        description="Download the three FIX Orchestra dictionary files from a pinned commit, "
        "check each against a recorded SHA-256, and save them. This command uses the network.",
    )
    df.add_argument("--dir", help="where to save them (default: a per-user folder)")
    df.add_argument("--version", choices=["4.2", "4.4", "latest", "all"], default="all")
    ap_ = sub.add_parser("app", help="a local page: pick a PDF, get the converted spec (offline)")
    ap_.add_argument("--root", default="concord-app", help="folder for uploads and results")
    ap_.add_argument("--port", type=int, default=0, help="port (default: any free one)")
    ap_.add_argument("--no-open", action="store_true", help="do not open the browser")
    dm = sub.add_parser("demo", help="rebuild a worked end-to-end example offline")
    dm.add_argument("which", choices=["saxo"])
    dm.add_argument("--out", required=True, help="folder to write; open index.html")
    dm.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    dm.add_argument("--sources", default=str(DEFAULT_SOURCES))
    dm.add_argument(
        "--decisions", default="docs/demo/saxo-decisions.json", help="recorded human decisions"
    )
    dm.add_argument(
        "--fetch", action="store_true", help="first fetch the two public pages (never a model)"
    )
    mg = sub.add_parser("merge", help="merge a prose guide (EXTRA) into a table spec (BASE)")
    mg.add_argument("base", help="spec with wire values and tags: the authority")
    mg.add_argument("extra", help="spec that fills labels, descriptions and bounds")
    mg.add_argument("--out", required=True, help="folder for spec.json, review.json, report")
    mg.add_argument(
        "--outline",
        action="store_true",
        help="EXTRA is a prose outline: also match parameters by name words and description",
    )
    mg.add_argument(
        "--suggest",
        action="store_true",
        help="ask a model to pair unmatched labels with BASE tags; a person confirms each",
    )
    mg.add_argument("--replay", metavar="DIR", help="with --suggest: recorded responses, no API")
    mg.add_argument("--record", metavar="DIR", help="with --suggest: save raw responses")
    mg.add_argument("--max-input-tokens", type=int, default=150_000)
    td = sub.add_parser("tables-diff", help="diff the rules of engagement of two PDF versions")
    td.add_argument("old")
    td.add_argument("new")
    td.add_argument("--source-id", required=True, help="source id used in citations")
    td.add_argument("--format", choices=["text", "json"], default="text")
    td.add_argument("--html", help="also write the changes page here")
    td.add_argument("--provenance", action="store_true", help="also report moved citations")
    td.add_argument("--fail-on-breaking", action="store_true", help="exit 2 on a breaking change")
    rk = sub.add_parser(
        "roe", help="convert your own spec PDF locally: fields, audit, Orchestra, pages"
    )
    rk.add_argument("pdf", help="the specification (PDF or HTML)")
    rk.add_argument("--out", required=True, help="folder for the outputs")
    rk.add_argument("--source-id", help="id used in citations (default: the file name)")
    rk.add_argument("--fix-version", choices=["4.2", "4.4", "latest"], default="latest")
    rk.add_argument("--dict-dir", help="folder with the Orchestra dictionary files (never fetched)")
    rk.add_argument("--old", help="an earlier version of the same document, for changes.html")
    mc = sub.add_parser("mcp", help="run a read-only MCP server on stdio (needs the mcp extra)")
    mc.add_argument(
        "--library",
        action="append",
        default=[],
        metavar="DIR",
        help="a folder of spec.json files to answer questions across (repeatable)",
    )
    sub.add_parser("schema", help="print the IR JSON Schema")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "schema":
            print(json.dumps(AlgoSpec.model_json_schema(), indent=2))
        elif args.cmd == "inspect":
            print(_inspect(_load(args.file)))
        elif args.cmd == "doctor":
            from concord import doctor
            from concord.roe_kit import no_network
            from concord.site import STYLE_CSS

            try:
                files = doctor.collect(args.paths)
            except OSError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            with no_network():
                reports = [doctor.doctor_file(f) for f in files]
            if args.out:
                folder = Path(args.out)
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "doctor.json").write_text(
                    doctor.to_json(reports), encoding="utf-8", newline="\n"
                )
                (folder / "doctor.html").write_text(
                    doctor.to_html(reports), encoding="utf-8", newline="\n"
                )
                (folder / "style.css").write_text(STYLE_CSS, encoding="utf-8", newline="\n")
            print(doctor.to_json(reports) if args.format == "json" else doctor.to_text(reports))
            return 1 if any(r.errors for r in reports) else 0
        elif args.cmd == "check":
            from concord.check import run_check

            result = run_check(
                args.fixatdl,
                args.pdf,
                source_id=args.source_id,
                out=args.out,
                fix_version=args.fix_version,
                dict_dir=args.dict_dir,
            )
            for note in result.notes:
                print(note, file=sys.stderr)
            if result.blocked is not None:
                print(f"error: {result.blocked}", file=sys.stderr)
                return 2
            print(result.report.to_json() if args.format == "json" else result.report.to_text())
            return 1 if result.report.findings else 0
        elif args.cmd == "dict":
            from concord.dictfetch import fetch_dictionaries

            wanted_versions = ("latest", "4.4", "4.2") if args.version == "all" else (args.version,)
            for got in fetch_dictionaries(args.dir, wanted_versions):
                print(got.to_text())
        elif args.cmd == "app":
            from concord.app_server import serve as serve_app

            serve_app(args.root, args.port, open_browser=not args.no_open)
        elif args.cmd == "demo":
            from concord.demo import DemoMissing, build_demo, default_inputs

            if args.fetch:
                got = fetch_sources(
                    load_sources(args.sources),
                    args.cache_dir,
                    ["saxo-algo-order-fix-tags", "saxotraderpro-algoguide"],
                )
                print("\n".join(r.to_text() for r in got))
            try:
                facts = build_demo(
                    args.out, default_inputs(Path(args.cache_dir), Path(args.decisions))
                )
            except DemoMissing as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            print(
                f"wrote {args.out}/index.html ({facts['table_strategies']} strategies, "
                f"{facts['suggested']} suggestions, {facts['accepted']} accepted)"
            )
        elif args.cmd == "merge":
            from concord.merge import merge_specs, render_report

            result = merge_specs(_load(args.base), _load(args.extra), rules=args.outline)
            if args.suggest:
                from concord.merge_suggest import suggest_pairs

                backend = ReplayBackend(args.replay) if args.replay else AnthropicBackend()
                if args.record:
                    backend = RecordingBackend(backend, args.record)
                stats = suggest_pairs(result, backend, max_input_tokens=args.max_input_tokens)
                print(
                    f"suggest: {stats.calls} calls, input {stats.usage.total_input}, "
                    f"output {stats.usage.output_tokens}, {stats.kept} kept, "
                    f"{stats.dropped} dropped" + (f"; {stats.stopped}" if stats.stopped else ""),
                    file=sys.stderr,
                )
            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            (out / "spec.json").write_text(
                result.spec.model_dump_json(indent=2, exclude_none=True),
                encoding="utf-8",
                newline="\n",
            )
            (out / "review.json").write_text(
                json.dumps([r.to_dict() for r in result.review], indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            (out / "merge-report.html").write_text(render_report(result), encoding="utf-8")
            print(f"{result.report.summary()}; wrote {out}")
            return 2 if result.review else 0
        elif args.cmd == "diff":
            old_roe, new_roe = _roe_file(args.old), _roe_file(args.new)
            if (old_roe is None) != (new_roe is None):
                raise ValueError("cannot compare a rules-of-engagement file with an algo spec")
            if old_roe is not None and new_roe is not None:
                report = diff_roe(old_roe, new_roe, provenance=args.provenance)
            else:
                report = diff_specs(_load(args.old), _load(args.new), provenance=args.provenance)
            print(report.to_json() if args.format == "json" else report.to_text())
            if args.out:
                from concord.diff_html import render_diff
                from concord.site import STYLE_CSS

                folder = Path(args.out)
                folder.mkdir(parents=True, exist_ok=True)
                names = (Path(args.old).name, Path(args.new).name)
                (folder / "diff.json").write_text(
                    report.to_json() + "\n", encoding="utf-8", newline="\n"
                )
                (folder / "diff.html").write_text(
                    render_diff(report, *names), encoding="utf-8", newline="\n"
                )
                (folder / "style.css").write_text(STYLE_CSS, encoding="utf-8", newline="\n")
            if args.fail_on_breaking and report.has_breaking:
                return 2
        elif args.cmd == "verify":
            docs = {}
            for item in args.source:
                sid, sep, path = item.partition("=")
                if not sep or not sid or not path:
                    raise ValueError(f"--source {item!r}: expected ID=PDF_PATH")
                docs[sid] = _read_pages(path)
            vr = verify_spec(_load(args.spec), docs)
            print(vr.to_json() if args.format == "json" else vr.to_text())
            if not vr.ok:
                return 2
        elif args.cmd == "extract":
            backend = ReplayBackend(args.replay) if args.replay else AnthropicBackend()
            if args.record:
                backend = RecordingBackend(backend, args.record)
            kind = "html" if _is_html(args.pdf) else "pdf"
            src = SourceDocument(id=args.id, title=args.title, kind=kind, url=args.url)
            res = extract_spec(
                _read_pages(args.pdf),
                src,
                backend,
                provider=args.provider,
                max_input_tokens=args.max_input_tokens,
            )
            Path(args.out).write_text(
                res.spec.model_dump_json(indent=2, exclude_none=True),
                encoding="utf-8",
                newline="\n",
            )
            Path(f"{args.out}.usage.json").write_text(
                json.dumps(res.usage_dict(args.max_input_tokens), indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            print(res.usage_text(), file=sys.stderr)
            if args.review_out:
                Path(args.review_out).write_text(
                    json.dumps([r.to_dict() for r in res.review], indent=2),
                    encoding="utf-8",
                    newline="\n",
                )
            print(res.review_text())
            if res.review:
                return 2
        elif args.cmd == "corpus":
            if args.corpus_cmd == "convert":
                backend = ReplayBackend(args.replay) if args.replay else AnthropicBackend()
                record = args.record or (
                    None if args.replay else Path(args.out_dir) / args.id / "responses"
                )
                if record:  # live runs are recorded, so change-watch can replay them later
                    backend = RecordingBackend(backend, record)
                done = convert_source(
                    args.id,
                    backend,
                    sources=args.sources,
                    cache_dir=args.cache_dir,
                    out_root=args.out_dir,
                    fix_version=args.fix_version,
                    dict_dir=args.dict_dir,
                    max_input_tokens=args.max_input_tokens,
                )
                if done.extraction is not None:
                    print(done.extraction.usage_text(), file=sys.stderr)
                print(f"wrote {done.out_dir}")
                print(done.review_text())
                return 2 if done.review else 0
            sources = load_sources(args.sources)
            if args.corpus_cmd == "watch":
                again = None
                if args.reconvert:
                    again = Reconvert(
                        lambda sid: RecordingBackend(
                            AnthropicBackend(), Path(args.out_dir) / sid / "responses"
                        ),
                        args.sources,
                        args.max_input_tokens,
                        args.fix_version,
                        args.dict_dir,
                    )
                found = watch_sources(
                    sources, args.cache_dir, args.ids, out_root=args.out_dir, reconvert=again
                )
                print("\n".join(r.to_text() for r in found))
                tally = Counter(r.status for r in found)
                print(", ".join(f"{n} {k}" for k, n in sorted(tally.items())))
                return 0
            if args.corpus_cmd == "fetch":
                results = fetch_sources(sources, args.cache_dir, args.ids)
                print("\n".join(r.to_text() for r in results))
                tally = Counter(r.status for r in results)
                print(", ".join(f"{n} {k}" for k, n in sorted(tally.items())))
            else:
                rows = plan_sources(sources, args.cache_dir, args.ids)
                print(plan_text(rows, args.price_per_mtok))
        elif args.cmd == "lint":
            version = args.fix_version
            wanted = load_dictionary(dictionary_path(version, args.dict_dir))
            latest = None
            if version != "latest":
                latest = load_dictionary(dictionary_path("latest", args.dict_dir))
            findings = lint_spec(
                _load(args.spec), wanted, latest, other_dictionaries(version, args.dict_dir)
            )
            if args.format == "json":
                print(json.dumps([f.to_dict() for f in findings], indent=2))
            else:
                print("\n".join(f.to_text() for f in findings) or "no findings")
            if any(f.severity == "error" for f in findings):
                return 2
        elif args.cmd == "site":
            roe = _roe_file(args.spec)
            if roe is not None:
                if args.diff:
                    raise ValueError("--diff is not available for a rules-of-engagement file")
                written = _write_files(render_roe_site(roe), args.out_dir)
                print(f"wrote {len(written)} files to {args.out_dir}")
            else:
                old = _load(args.diff) if args.diff else None
                files = write_site(_load(args.spec), args.out_dir, old)
                print(f"wrote {len(files)} files to {args.out_dir}")
        elif args.cmd == "review":
            if args.serve:
                from concord.review_server import serve

                serve(args.out_dir, args.port)
            elif args.apply_decisions:
                done = apply_to_folder(args.out_dir)
                print(
                    f"applied {len(done.applied)}, unapplied {len(done.unapplied)}, "
                    f"open {len(done.open_cards)}"
                )
                for u in done.unapplied:
                    print(f"  unapplied {u['card_id']} {u['location']}: {u['reason']}")
                if not done.resolved:
                    return 2
            else:
                files = build_review(args.out_dir, args.source)
                print(f"wrote {len(files)} files to {Path(args.out_dir) / 'review'}")
        elif args.cmd == "roe":
            kit = run_kit(
                args.pdf,
                args.out,
                source_id=args.source_id,
                fix_version=args.fix_version,
                dict_dir=args.dict_dir,
                old=args.old,
            )
            print(kit.summary)
            if (line := verdict_line(kit.diagnosis)) is not None:
                print(line, file=sys.stderr)
            print(f"wrote {len(kit.files)} files to {kit.out_dir}")
        elif args.cmd == "tables-diff":
            tables_report = diff_roe(
                roe_from_pages(_read_pages(args.old), args.source_id),
                roe_from_pages(_read_pages(args.new), args.source_id),
                provenance=args.provenance,
            )
            if args.html:
                target = Path(args.html)
                target.parent.mkdir(parents=True, exist_ok=True)
                title = f"{args.source_id}: what changed in the rules of engagement"
                target.write_text(changes_html(tables_report, title), encoding="utf-8")
            text = tables_report.to_json() if args.format == "json" else tables_report.to_text()
            print(text)
            if args.fail_on_breaking and tables_report.has_breaking:
                return 2
        elif args.cmd == "combine":
            from concord.combine import combine_specs
            from concord.spec_folder import write_combined

            paths = [Path(p) / "spec.json" if Path(p).is_dir() else Path(p) for p in args.inputs]
            loaded = [_load(str(p)) for p in paths]
            labels = [(p.resolve().parent.name if p.stem == "spec" else p.stem) for p in paths]
            combined = combine_specs(loaded, name=args.name, labels=labels)
            files: list[dict[str, object]] = [
                {"label": lb, "strategies": len(sp.strategies)}
                for lb, sp in zip(labels, loaded, strict=True)
            ]
            made = write_combined(combined, args.out, sorted(files, key=lambda f: str(f["label"])))
            for note in made.notes:
                print(note, file=sys.stderr)
            print(
                f"{made.strategies} strategies, {made.parameters} parameters, "
                f"{len(made.result.review)} review items; wrote {made.out}"
            )
            return 2 if made.result.review else 0
        elif args.cmd == "tables":
            if args.to == "spec" and len(args.source) > 1:
                if not args.out or not args.name:
                    raise ValueError("several files with --to spec need --out DIR and --name NAME")
                from concord.spec_folder import combine_documents

                made = combine_documents(
                    args.source,
                    args.source_id,
                    args.out,
                    name=args.name,
                    fix_version=args.fix_version,
                    dict_dir=args.dict_dir,
                )
                for note in made.notes:
                    print(note, file=sys.stderr)
                print(
                    f"{made.strategies} strategies, {made.parameters} parameters, "
                    f"{len(made.result.review)} review items; wrote {made.out}"
                )
                return 2 if made.result.review else 0
            if len(args.source) > 1:
                raise ValueError("several files need --to spec")
            args.source = args.source[0]
            if args.to == "spec":
                if not args.out:
                    raise ValueError("--to spec needs --out DIR")
                folder = write_spec_folder(
                    args.source,
                    args.source_id,
                    args.out,
                    fix_version=args.fix_version,
                    dict_dir=args.dict_dir,
                )
                for note in folder.notes:
                    print(note, file=sys.stderr)
                if (line := verdict_line(folder.diagnosis)) is not None:
                    print(line, file=sys.stderr)
                print(
                    f"{folder.strategies} strategies, {folder.parameters} parameters, "
                    f"{len(folder.review)} review items; wrote {folder.out}"
                )
                return 2 if folder.review else 0
            report = extract_fields(_read_pages(args.source), args.source_id)
            dictionary = None
            try:
                dictionary = load_dictionary(dictionary_path(args.fix_version, args.dict_dir))
            except ValueError as exc:  # no dictionary fetched: audit only what needs none
                print(f"note: dictionary audit skipped: {exc}", file=sys.stderr)
            findings = audit_fields(report.facts, dictionary)
            if args.out:
                out = Path(args.out)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(fields_json(report, findings), encoding="utf-8")
                title = f"Field audit: {args.source_id}"
                out.with_name("audit.html").write_text(
                    audit_html(report, findings, title), encoding="utf-8"
                )
            if args.to == "orchestra":
                roe = build_roe(report.facts, args.source_id, dictionary)
                if not args.roe_out:
                    raise ValueError("--to orchestra needs --roe-out FILE")
                target = Path(args.roe_out)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(write_roe_orchestra(roe))
                if args.site:
                    _write_files(render_roe_site(roe), args.site)
                print(
                    f"wrote {target}: {len(roe.messages)} messages, {len(roe.fields)} fields, "
                    f"{roe.unplaced} facts without a message type"
                )
                for w in roe.warnings + report.warnings:
                    print(f"warning: {w}", file=sys.stderr)
            s = report.to_dict()
            print(
                f"{s['facts']} fields from {s['tables']} tables ({s['rows_seen']} rows; "
                f"{s['skipped_non_integer']} non-integer tags, {s['unquoted']} unverifiable quotes)"
            )
            kinds = Counter(f.kind for f in findings)
            print("audit: " + (", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) or "clean"))
        elif args.cmd == "mcp":
            from concord.mcp_server import serve

            serve([Path(d) for d in args.library])
        elif args.cmd == "library":
            paths = [*args.specs]
            if args.from_corpus:
                paths += [str(p) for p in sorted(Path(args.from_corpus).glob("*/spec.json"))]
            if not paths:
                raise ValueError("no specs: give SPEC files or --from-corpus DIR with */spec.json")
            roes = [(p, _roe_file(p)) for p in paths]
            algo = [p for p, r in roes if r is None]
            files = write_library(
                [entry_for(_load(p), p) for p in algo],
                args.out_dir,
                [r for _, r in roes if r is not None],
            )
            print(f"wrote {len(files)} files to {args.out_dir}")
        elif args.cmd == "convert":
            spec = _load(args.file)
            if args.to == "json":
                print(spec.model_dump_json(indent=2, exclude_none=True))
            elif args.to == "orchestra":
                result = write_orchestra(spec)
                sys.stdout.buffer.write(result.xml)
                for strategy_name, message in result.unenforced:
                    print(
                        f"note: not enforceable in Orchestra 1.0 (kept as annotation): "
                        f"{strategy_name}: {message}",
                        file=sys.stderr,
                    )
            else:
                sys.stdout.buffer.write(write_fixatdl(spec))
    except (FixatdlError, ValueError, OSError, RuntimeError, NetworkBlockedError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
