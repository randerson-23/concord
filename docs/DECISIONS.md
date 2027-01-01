# Decisions

Settled questions. Automated sessions do not reverse these; they propose
changes under *Needs owner* in `docs/STATUS.md`.

## D1 · 2026-11-01 · Wedge: broker algo specs first, pipeline built generically

*Owner decision.* Start with broker algo specifications — the acute,
two-sided problem where every OMS/EMS maps every broker's algo parameters by
hand, and FIXatdl already exists as the machine-readable target. Build the
pipeline generically (format-neutral IR) so it widens to full rules of
engagement and FIX Orchestra later.

## D2 · 2026-11-01 · Public sources only

*Owner decision.* All development and test material comes from documents
their owners publish openly. Nothing from the owner's employer, nothing under
NDA, nothing marked confidential. Protects the owner from trade-secret and
IP-assignment claims, and the public library doubles as the marketing asset.
Enforced by hard rule 1 in CLAUDE.md.

## D3 · 2026-11-01 · Daily automated runs, weekdays 05:37 US Central

*Owner decision.* A scheduled session runs each weekday morning, results ready
before the workday. To stop daily output outrunning the owner's review time,
runs drop to `[safe]` work once five unreviewed runs are waiting (CLAUDE.md,
review gate).

## D4 · 2026-11-01 · Branch model: `main` reviewed, `dev` automated, one rolling PR

Automated runs commit to `dev` and keep a single open PR `dev → main` with a
running summary. The owner reviews and merges in batches. Continuity between
runs is preserved because `dev` always carries yesterday's work, merged or not.

## D5 · 2026-11-01 · Stack: Python 3.11, uv, pydantic v2, lxml

Python has the strongest PDF, XML and LLM tooling. Pydantic gives the IR
validation and a JSON Schema for free. A TypeScript front end may come later
for the review UI and spec portal; the engine stays Python.

## D6 · 2026-11-01 · Everything goes through the IR

Every input format produces an `AlgoSpec`; every output consumes one. Readers
never talk to writers directly. Adding a format means writing one reader or
one writer, never N×M converters. The IR stores wire-level values as strings
so nothing is lost in transit.

## D7 · 2026-11-01 · Third-party schemas stay out of the repo until licensed

The FIXatdl 1.1 XSDs are © FIX Protocol Limited with use "subject to the
disclaimer" in the written specification, which has not been reviewed. Tests
that need them are opt-in via `CONCORD_FIXATDL_XSD_DIR`. FIX Orchestra
artifacts are Apache 2.0 and may be vendored with attribution.

## D8 · 2026-11-01 · No copyleft dependencies

Concord is proprietary software. GPL, AGPL and LGPL packages are excluded.
Notably PyMuPDF (AGPL) — use `pypdf` or `pdfplumber`.

## D9 · 2026-11-02 · Diff classification rules

Matching: strategies by `name`; parameters by `name`, with a removed+added pair
sharing a `fix_tag` treated as a cosmetic rename. Bounds (min/max value,
length, precision) compare numerically; a new bound is breaking, a removed
bound additive. A changed `default_value` is *additive* (the wire contract is
unchanged; the client may still send its own value). A new or changed rule
(StrategyEdit) is breaking; a removed one additive. Unlisted applicability is
unrestricted unless the spec lists included items of that kind. Any of these
may be proposed for change under *Needs owner* if they read wrong in practice.

**D9 addendum · 2026-11-06 · Strategy rename by wire value.** A removed+added
strategy pair sharing a non-empty `wire_value` is a cosmetic `strategy_renamed`;
the pair is diffed as usual and reported under the new name. Matching only
happens when exactly one removed and one added strategy carry that wire value;
otherwise they are reported as removed/added.

## D10 · 2026-11-03 · Citation verification is exact after folding

Quotes are compared case-sensitively against the cited page's text after NFKC,
typographic-character folding, whitespace collapse and line-break de-hyphenation.
No fuzzy scoring: a near-miss is a failure for human review, not a pass.
Uncheckable citations (no page/quote/source) fail rather than pass silently.

## D11 · 2026-11-04 · Extraction keeps only verified facts; SDK is an optional extra

A fact enters the extracted spec only with at least one citation that passes the
verifier (D10); failed citations are stripped, failed facts go to the review list.
The model backend is a protocol so CI uses recorded responses. The `anthropic`
SDK is an optional extra (`llm`), not a core dependency. First page's value wins
on a merge disagreement and the disagreement is reviewed.

## D12 · 2026-11-04 · PM + worker agents; runs auto-merge to `main`

*Owner decision.* Each run uses two subagents defined in `.claude/agents/`:
`product-manager` (Opus 5.5) researches and owns the roadmap in
`docs/BACKLOG.md`; `worker` (Sonnet 5.5) builds the top unblocked item. The
orchestrating session commits, pushes `dev`, and merges the `dev → main` PR
itself with a merge commit once checks are green — "for now", until the owner
revokes this. This amends D3 (the review gate is suspended) and D4 (runs, not
the owner, merge). Direct pushes to `main` and force-pushes remain forbidden.

## D13 · 2026-11-04 · Sessions start CI by hand before merging

Repo Actions are enabled and `ci.yml` passes (manual run 41898654875), but
pushes and merges made by Claude sessions never trigger it: no run exists for
any of their push or pull_request events. `ci.yml` therefore also accepts
`workflow_dispatch`, and each run triggers it on `dev` and waits for success
before merging (CLAUDE.md step 7). Pushes the owner makes trigger CI as usual.

## D14 · 2026-11-06 · PM and Worker run as two persistent sessions

*Owner request.* So both are visible and followable on mobile, the PM and the
Worker are separate long-lived sessions ("Concord PM", Opus 5.5, 05:07 CT;
"Concord Worker", Sonnet 5.5, 05:37 CT), each woken daily by its own
scheduled task, instead of subagents inside one fresh session per day. The
role definitions in `.claude/agents/` are unchanged in substance. The PM
commits and pushes its own planning changes to `dev`; only the Worker merges
(D12 unchanged). The old single "Concord daily build" task is disabled, not
deleted, so its run history is kept.

## D15 · 2026-11-07 · Public sample repos: fetched by pinned commit, opt-in tests

Public GitHub sample sets (corpus kind `fixatdl`) are read by `tests/test_public_samples.py`,
gated on `CONCORD_PUBLIC_SAMPLES=1` and skipped offline. Each repo is fetched with
`git init` + `git fetch --depth 1 <url> <sha>` + `git checkout FETCH_HEAD` into the
git-ignored `corpus/cache/<id>/`, reused when HEAD already equals the pinned sha (hard rule 2:
nothing committed). Item 9b (Orchestra XSD) should use the same approach. Round-trip equality
allows two documented writer normalisations: an `enumID` that is not a legal XML identifier
is regenerated, and an unlabeled enum value is written with its wire value as `uiRep`.

## D16 · 2026-11-11 · Wire-contract attributes on `<Strategies>` are in the IR

`tag957Support`, `changeStrategyOnCxlRpl` and `draftFlagIdentifierTag` are `AlgoSpec` fields
(`tag957_support`, `change_strategy_on_cxl_rpl`, `draft_flag_identifier_tag`, all optional,
no IR_VERSION bump). They are written only when set, so output stays byte-stable.
`imageLocation` is UI-only and is dropped on purpose. A parameter with no `fixTag` can only
travel in the 957 group, so the FIXatdl reader raises `FixatdlError` naming
`Strategy/Parameter` unless `tag957Support="true"`; none of the 29 public samples breaks this.
Diff (D9 style): losing `tag957_support` or `change_strategy_on_cxl_rpl` (true to not-true) is
breaking and gaining it is additive; unset and false are the same; a changed or removed
`draft_flag_identifier_tag` is breaking and a new one is additive. `parameter_transport(param)`
returns `tag` or `957-group` for the Orchestra writer. `848-pairs` has no FIXatdl form and
waits for PDF extraction.

## D17 · 2026-11-12 · Orchestra writer targets 1.0 (2020 namespace); fields and code sets first

`concord.orchestra.write_orchestra(spec)` writes Orchestra **1.0** (namespace
`http://fixprotocol.io/2020/orchestra/repository`, repo tag `v1.6`, commit `68ce876`), the
published standard that tools read. 1.1 is still a release candidate; the namespace is one
constant (`NS_REPOSITORY`) so moving is a one-line change. Revisit when 1.1 is final.
Rules: one field per distinct `fix_tag`; a tag defined differently by two strategies (name,
type or enum values) raises `OrchestraError` naming both, never a guess (item 20 may relax
this); field names are made legal (`[A-Za-z][A-Za-z0-9_]*`) and must stay unique; one code set
per enum parameter (`<Field>CodeSet`, id = tag) and one for the strategy identifier; code id =
tag * 1000 + position; tags under 5000 carry an annotation saying they are standard FIX fields;
no timestamps. The schema requires a repository `version` matching `major.minor`, so it is
`1.0`. The schema also requires at least one message, so 9a emits a `NewOrderSingle` whose
structure holds only the strategy identifier; item 9b fills it in. Parameters with no tag
(957 group) are not fields and are returned in `OrchestraResult.group_parameters`.
Schema validation is opt-in with `CONCORD_ORCHESTRA_XSD_DIR` (the D15 method: fetch the pinned
commit into git-ignored `corpus/cache`, point the variable at `repository/src/main/resources/xsd`).
The XSD imports `xml.xsd` from w3.org, so the test fixture redirects that one import to the
local copy. The XSDs stay out of the repo (Apache-2.0 would allow vendoring with a NOTICE).

## D18 · 2026-11-13 · Orchestra messages: one NewOrderSingle per strategy, as a scenario

Each strategy is written as `NewOrderSingle` (`msgType="D"`, id 14) with `scenario` set to the
strategy name made legal (`sanitize_name`; two strategies that collapse to one name raise
`OrchestraError`). Orchestra 1.0 (v1.6) has no `fixr:scenarios` element: the `scenario`
attribute alone declares it, and keys are unique on name + scenario. The strategy identifier is a
`fieldRef` with `presence="constant"` and `value` = wire value. Each tagged parameter is a
`fieldRef`: `required` when `required`, `constant` plus `value` for `const_value`, and
`minInclusive` / `maxInclusive` from the IR bounds (otherwise the default, optional).
957-group parameters go in one `group` (id 957, `StrategyParametersGrp`) with `numInGroup` 957
and fieldRefs 958 / 959 / 960; 958 has a code set of every parameter name used by any strategy;
a strategy gets a `groupRef` only when it has such parameters. A spec with no strategies gets one
base message holding the identifier, because the schema needs a message. `concord convert FILE
--to orchestra` writes the XML to stdout; `OrchestraError` exits 1. Supersedes the "minimal
message" note in D17. StrategyEdits as rules are item 9c.

## D19 · 2026-11-14 · StrategyEdits in Orchestra: presence rules only; the rest is annotation

A FIXatdl `StrategyEdit` is the condition under which an order is valid. Orchestra 1.0 field rules
only say when a field is required or forbidden, so `concord.score` maps two patterns and nothing
else: `F NX OR C` becomes a rule on F with `presence="forbidden"` and `when` = `!(C)`; `F EX OR C`
becomes `presence="required"` with the same `when`. The pattern must not have C read F itself (that
is a value check) and F must be a tagged parameter of the strategy, else it stays an annotation.
Every other edit is kept as a `documentation` note on the strategy's NewOrderSingle ("Not
enforceable in Orchestra 1.0: <message> Valid when: <Score>"), is returned in
`OrchestraResult.unenforced`, and is printed to stderr by `concord convert --to orchestra`, so
nothing is dropped silently. Score follows `Score.g4` at v1.6: `== != < <= > >= && || !`,
`exists F`, `^CodeName` for values of a field with a code set (the code name 9a assigned), quoted
strings, numbers; Score has no xor, so XOR is expanded; `FIX_X` is written as `X`. A parameter with
`mutable_on_cxl_rpl = False` gets a note on an `OrderCancelReplaceRequest` (msgType G, id 17)
scenario for that strategy: it must equal the value in the order being replaced (Orchestra 1.0 has
no "unchanged" rule).

## D20 · 2026-11-15 · Identity: strategies and parameters are identified by name

Extends D9 without reversing it. A strategy's identity is its `name`; a parameter's identity is its
`name` within the strategy. Two strategies may share a `wire_value` (public files tell them apart
by fixMsgType, region or market filters), and two parameters of one strategy may share a `fix_tag`
(state rules switch between them). The IR no longer rejects either; duplicate names are still
rejected. Consequences: diff matches a renamed strategy by wire value, or a renamed parameter by
tag, only when that value is not shared by any other strategy or parameter on either side, so a
shared value gives removed plus added, never a wrong rename; the FIXatdl writer writes both
unchanged; the Orchestra identifier code set holds one code per distinct wire value (named after
the first strategy) while scenarios stay keyed by strategy name; two parameters on one tag with
different names or types is still an Orchestra error (one name and type per field) naming the
strategy, tag and both parameters; the site marks a shared wire value and lists shared-tag
parameters together. Note: the public sample count is 28 files, not the 29 reported on 2026-11-07.

## D21 · 2026-11-16 · Standard-tag lint against the FIX Orchestra dictionaries

`concord.fixdict` reads only `fixr:fields` and `fixr:codeSets` of an Orchestra file (streamed with
`iterparse`, hardened like the FIXatdl reader), and `concord lint SPEC [--fix-version 4.2|4.4|latest]
[--dict-dir DIR] [--format text|json]` checks tags 1-4999 against it (5000 and above are user-defined
and never findings). The dictionaries (FIX Latest EP312, 4.4, 4.2) come from
`FIXTradingCommunity/orchestrations` at commit `cd24169a2abd8daba7c360987c7a46ca11873a12` and are NOT
committed: the repo LICENSE says Apache-2.0 but each file's `dcterms:rights` says "Copyright (c) FIX
Protocol Ltd. All Rights Reserved", the same ambiguity as D7. They are fetched into git-ignored
`corpus/cache/fix-orchestra-dictionaries/` by the D15 method; `--dict-dir` or `CONCORD_FIX_DICT_DIR`
points elsewhere, and a missing file says how to fetch it. Errors (exit 2): a standard-range tag
defined in no dictionary; a type from a different family than the dictionary's (integers and decimals,
and booleans and strings, count as compatible; two different time types is a warning); an enum value
outside a standard code set that its `unionDataType` does not admit (Reserved100Plus, 1000Plus,
4000Plus: integers at or above the number; Qty: any number; Tenor: `D5`-style). Warnings: a name that
differs from the dictionary's; a tag in FIX Latest but not in the chosen version; a strategy wire
value outside the identifier's code set. Findings carry the `Strategy/Parameter` location.

## D22 · 2026-11-17 · Corpus pipeline: fetch eligible sources once, plan before spending

`concord corpus fetch [ID ...]` downloads only `corpus/sources.yaml` entries with `use: ok` and
kind `pdf` or `html` into the git-ignored `corpus/cache/<id>/` (`doc.pdf` or `doc.html` plus
`meta.json` with url, kind, `fetched_at`, `sha256`, bytes). One request per source per run, with the
stdlib `urllib` and a plain `concord-corpus-fetch/0.1` user agent: no retry and no header tricks.
A non-200 response, an empty body, a PDF that does not start with `%PDF`, or an HTML page whose
`<title>` is a bot challenge ("Just a moment", "Attention Required", "Access Denied" and similar) is
reported as `blocked` and skipped. An existing cached document is reused with no request (and gets a
`meta.json` if it predates it). `concord corpus plan [--price-per-mtok X] [ID ...]` lists pages
(PDF) or text length (HTML), characters and estimated input tokens (characters / 4, stated as an
estimate); cost is shown only when a price is given, because a hardcoded model price goes stale.
The network is one function, `concord.corpus.http_get`, which tests replace, so CI makes no
requests. New dependency: PyYAML 6.0.3 (MIT) to read `sources.yaml`.

## D23 · 2026-11-18 · Extraction usage accounting and the input-token cap

Backends may expose `last_usage` (`Usage`: input, output, cache creation and cache read tokens).
`AnthropicBackend` fills it from the response, `ReplayBackend` reads an optional `page-N.usage.json`
next to `page-N.json`, and a backend that reports nothing gets a characters / 4 estimate marked
`estimated`. `extract_spec(..., max_input_tokens=N)` stops before the call whose estimated input
(system prompt plus page prompt) would take the running total, counted from reported usage
(cache tokens included), past N. Everything extracted so far is kept, the unread pages become one
`token_cap` review item, and the result's `stopped_at_page` says where. `concord extract` prints
per-page and total tokens to stderr, writes `<out>.usage.json`, and defaults `--max-input-tokens`
to 150000. `--record DIR` wraps any backend in `RecordingBackend`, which saves each raw response
and its usage so a live run can be replayed without the API. No price is hardcoded: cost belongs in
the STATUS report, from the current price list.

## D24 · 2026-11-19 · HTML sources become Pages, one per h1/h2 section

`concord.html.read_html(path)` returns `list[Page]` so the extractor, verifier and table finder need
no HTML-specific code. A page is one `h1`/`h2` section (text before the first heading is page 1 with no
locator); `Page.number` is the section index and `Page.locator` the heading, which the extraction
prompt tells the model to cite. Tables are written to layout text with two-space column gaps, so
`extract_tables` works unchanged; nested tables are flattened into their cell. Scripts, styles and
`<head>` are dropped; stdlib `html.parser` only; nesting over 200 or a file over 20 MB raises
`HtmlError`. The CLI picks the reader by file suffix. No new dependency.

## D25 · 2026-11-20 · `concord corpus convert`: one command, derived output stays out of git

`concord corpus convert ID` reads a `use: ok` pdf/html source from `corpus/cache/<id>/` (it never
fetches), extracts (live or `--replay`), re-verifies every citation, lints standard tags, and writes
`corpus/out/<id>/` (git-ignored: derived from a third-party document, hard rule 2). The review list
(`review.json`, exit 2 when non-empty) holds extraction items (`unverified`, `conflict`,
`invalid_response`, `token_cap`), `verify_failed` and `lint_error`; lint warnings are not review items.
The provider is the source's `publisher`. Both FIX dictionaries must be present before any model
call, so a missing one costs nothing. Output is deterministic. No new dependency.

## D26 · 2026-11-21 · Verifier: locator check, ambiguity as a warning

`verify_citation` adds `locator_mismatch` (a failure): when the cited page has a locator (an HTML
section heading) and the citation gives one, they must agree after `fold`. Pages without a locator
(every PDF page, and HTML text before the first heading) cannot check one, so a free-form locator such
as "table 4.2" passes unchanged. A quote that also appears on other pages is still `verified` (D10:
no new failure for a true quote) and is reported through `CitationResult.also_on` and
`VerifyReport.ambiguous`, in text and in JSON under `ambiguous`; the extractor and `ok` ignore it.

## D27 · 2026-11-22 · Library index: sidecar files, order-independent output

`concord library` renders each spec with `render_site` under `<provider-slug>/` (own `style.css`, so
every sub-site works alone) plus a top-level index. Entries are sorted by provider (case-insensitive)
then canonical IR JSON before slugs are assigned (`acme`, `acme-2`), so output does not depend on
argument order. "Cited" counts every fact that can carry a citation (strategies, parameters, enum
values, edits) and shows `cited / total`. Lint and review figures come from `lint.json` and
`review.json` beside the spec; `corpus convert` writes `lint.json` for this (warnings are not review
items). A malformed sidecar is an error naming the file. No new dependency.

## D28 · 2026-11-23 · MCP server: optional extra, 2.x SDK, tools return summary plus JSON

`concord mcp` needs the `mcp` extra so the core stays dependency-light (as `llm`, D11). The extra is
`mcp>=1.2`; the lock holds 2.3.0, whose server class is `mcp.server.mcpserver.MCPServer` (renamed from
FastMCP). Licences of everything the extra adds, checked 2026-11-23: mcp, mcp-types, anyio, attrs,
click, jsonschema, jsonschema-specifications, PyJWT, referencing, rpds-py, truststore: MIT/BSD;
httpx2, httpcore2, h11, idna, pycparser, sse-starlette, starlette, uvicorn: BSD; cryptography:
Apache-2.0 OR BSD-3-Clause; opentelemetry-api, python-multipart: Apache-2.0; cffi: MIT-0. None is
GPL/AGPL/LGPL. Tool logic is plain functions in `concord.mcp_tools` returning `{summary, data}` or
raising `ToolError`, so tests need no transport; the SDK file only registers them. Tools read only the
paths the caller names (20 MB cap, existing hardened readers) and never write or fetch.

## D29 · 2026-11-24 · Diff: provenance drift is opt-in and same-source only

`concord diff --provenance` (and `diff_specs(..., provenance=True)`) adds cosmetic
`provenance_changed` entries after the normal changes. For each fact present on both sides, citations
are grouped by `source_id`; only a source named on both sides is compared, as sets of
`source:page "quote"`, so two different editions never report drift (every page would move). Facts are
matched like the main diff: strategies by name or unambiguous wire-value rename, parameters by name,
enum values by wire value. Edits (matched only by position) and parameters renamed by tag are not
covered. The value of the fact is not re-checked: any value change is already its own entry. D9
severity rules are untouched, and without the flag output is byte-identical.

## D30 · 2026-11-25 · Review page: one card per review item, quotes carried on the item

The review page reads a `corpus convert` folder only: `review.json` items, `lint.json` warnings
(`lint_warning` cards), `spec.json` (to describe a fact that was kept) and the source document found
through `source.json` or `--source`. `ReviewItem.quotes` records the (page, quote) pairs the model gave
so the left pane can show the cited page without parsing `detail`; it is written to `review.json` only
when non-empty. A quote is `<mark>`ed when it matches the page text exactly apart from whitespace;
a quote that matches only after D10 folding (hyphenation, typography) is reported "found after
normalising" and not marked, because folded positions do not map back to the original text; a quote
that does not match even then is reported as not found on that page. Card id = first 12 hex of
SHA-256 of `location|reason|page`, with `-2`, `-3` for repeats. No JS, all text escaped, no new
dependency.

## D31 · 2026-11-26 · Human verification: a Review record on the fact

IR: every cited fact (`Strategy`, `Parameter`, `EnumValue`, `StrategyEdit`) gains optional
`review: Review` (`decision` accepted/rejected/corrected, `reviewer`, `at` date, `note`, `card_id`).
Additive, so `IR_VERSION` stays 0.1. A reviewed fact (accepted or corrected) is shown as
"human-verified" with reviewer and date on the site and counts as cited in the library; the citation
verifier is unchanged (a Review never makes a quote verify). Decisions live in `decisions.json`
beside the review list, keyed by card id (D30). `concord review OUT_DIR --apply-decisions` always starts
from `spec.extracted.json` (a copy of the first `spec.json`), so it is idempotent and never calls a
model; that is why it is a `review` option and not `corpus convert --apply-decisions`. Reject drops the
fact; a correction replaces fields by name (never `citations` or `review`) and is re-validated;
Accept on a fact the extractor already dropped is reported unapplied until 16c restores it. Lint
warning cards never block (exit 2 only for open error/unverified/conflict cards or unapplied
decisions). No new dependency.

## D32 · 2026-11-27 · Restoring a dropped fact from its review card

A card for a fact the extractor dropped carries that fact as IR JSON in `ReviewItem.fact`, with all
`citations` removed: the citations did not verify, so the restored fact counts as cited only through
its `Review` (D31). It is stored only when present, so older `review.json` files load unchanged (their
Accept stays unapplied, with a message saying the file does not carry the fact). Accept or Correct
inserts the fact at the end of its parent's list (Strategy at the end of the strategies, Parameter
under its Strategy, EnumValue under its Parameter, StrategyEdit under its Strategy), which keeps the
result deterministic; a correction overlays fields by name before validation. A dropped Strategy's JSON
includes its original parameters, so restoring it restores them (uncited), and their own cards then
find them present. Decisions are applied in order of depth, parents first, so a restored Strategy
exists when its Parameter card is applied. If the parent is still absent the card is unapplied with
the parent named. No new dependency.

## D33 · 2026-11-28 · Review server: pure handler, token on every request, site-only file serving

`concord.review_server.handle` answers a request from its parts and touches only the output folder;
`make_server` binds 127.0.0.1 (port 0 by default) and wraps it. Safety rules: the Host header must be
`127.0.0.1:PORT` or `localhost:PORT` (400); every request, GETs included, carries `?t=TOKEN`
(`secrets.token_urlsafe(16)`, compared with `hmac.compare_digest`, 403); bodies over 64 KiB get 413;
request logging is off because the URL carries the token. `/site/...` serves only files that resolve
inside `OUT_DIR/site` (stricter than "inside OUT_DIR": `review.json`, `decisions.json` and the spec are
never served), so `..` and symlinks out give 404. `POST /decide` stamps `at` as a UTC timestamp
(`decisions.py` reads its date part), validates card id, decision, reviewer and correction field, and
rewrites `decisions.json` atomically with every other key unchanged. `POST /apply` runs
`apply_to_folder`; both POSTs answer 303 so a reload does not resubmit. The page is plain forms, no
JavaScript. No new dependency.

## D34 · 2026-11-29 · MCP across a library: load once, no path arguments

`concord mcp --library DIR` reads every `spec.json` under each DIR once at start-up (sidecars
`lint.json` and `review.json` via `library.entry_for`, D27). A file that does not parse, or that
resolves outside its library root through a symlink, is skipped and reported by `list_specs`; it is
never fatal. The four library tools take names, never paths (`get_strategy(provider, name)`), so a
caller cannot reach a file outside the roots; a provider like `../x` is just an unknown provider.
Results use paths relative to the root (prefixed with the root's folder name when several roots are
given). `find_parameter` matches a name by case-insensitive substring and a digit-only query as an
exact FIX tag, capped at 200 hits with `truncated`. `compare_strategies` builds a parameter-by-provider
matrix (matching strategy name or label, any case) and lists tag and type disagreements. Ordering is
the library sort of D27, so output is byte-identical between calls. Without `--library` the tools
answer with how to start the server. No new dependency.

## D35 · 2026-11-30 · Standing authority for the Worker to merge `dev` → `main`

The owner told the Worker session directly: "Please merge on your own going forward." This restores D12
for the Worker routine, whose prompt had said not to merge without the owner's word. Each run the Worker
merges the one open `dev` → `main` PR with a **merge commit** (never squash or rebase, never force-push)
only when all of these hold: local ruff and pytest are green; `ci.yml` was triggered on `dev` by
`workflow_dispatch` and succeeded on the pushed head; the PR head SHA equals local `dev` HEAD (passed as
`expectedHeadSha`). If any fails, it does not merge and records why under *Needs owner*. Nothing else
changes: no direct pushes to `main`, and decisions in this file are still the owner's to reverse.

## D36 · 2026-11-30 · Change-watch compares text, not bytes

`concord corpus watch` makes one conditional GET per cached `use: ok` pdf/html source (`If-None-Match`
and `If-Modified-Since` from `meta.json`; no retry, same user agent; D22's blocked checks apply). The
"text signature" is the SHA-256 of whitespace-collapsed text: pypdf plain text per page for a PDF, the
`plan` HTML parser for HTML, so a PDF regenerated with new timestamps is `restamped` (new bytes kept, no
history entry, no event alert) and only a text difference is `changed`. A change copies the old document
and meta to `history/<old sha256>.<ext>` / `.meta.json`, and `watch.json` gets an event
(`id`, `at`, `status`, shas, page counts); events are only added for changed, restamped, gone and blocked,
so rerunning against an unchanged server writes identical bytes. 304 is `unchanged`; 404 or 410 is
`gone`; 403, a challenge page or other errors are `blocked`, and the cache is left untouched in both.
`http_get` returns `(status, content type, body, validators)`. `corpus convert` records `text_sha256`
in `source.json`; a spec whose recorded text differs from the cached text is reported stale (an older
output without it is stale only on the run that saw the change). The command exits 0: alerts come from
the report and `watch.json`, not the exit code. No new dependency.

## D37 · 2026-12-01 · Orchestra reader reads exactly what the writer writes, and warns about the rest

`read_orchestra` inverts D17-D19. Strategies come from `NewOrderSingle` messages that have a
`scenario` (name = scenario); the first `fieldRef` must be the constant identifier (wire value and
`strategy_identifier_tag`); other `fieldRef`s become parameters (name and type from the field, enum
values from its code set with the code name as label unless it is the writer's `Code_<value>` fallback,
`required`, `constant`, `minInclusive`, `maxInclusive`). `OrderCancelReplaceRequest` scenarios set
`mutable_on_cxl_rpl=False`. Fields named `StrategyVersionIdentifier` and `StrategyDraftFlag` give the
two optional tags. A presence rule (`when` = `!(C)`) becomes `F NX|EX OR C` and the writer's "Not
enforceable in Orchestra 1.0: <message> Valid when: <Score>" annotation becomes a StrategyEdit; both go
through a recursive-descent parser for the Score subset `concord.score` prints. Identifiers that are not
parameters of the strategy come back as `FIX_<name>`. XOR was printed as an expansion and returns as
AND/OR/NOT, so the IR can differ from the original while the written bytes do not. Rule edits have no
message in Orchestra, so the rule's name is used. Anything else (other messages, components, other
groups, unknown rules, undefined or duplicate fieldRefs, no Score form) is a warning that names its
location. A 2026-namespace repository is read as the same subset with a warning. `cli._load` sniffs the
root element (`Strategies` or `repository`) instead of trusting the extension. No new dependency.

## D38 · 2026-12-02 · Table extraction without a model, and refused hosts are `blocked`

`concord.http_get` catches `URLError` and `OSError` and returns status 0 with the reason in the content
type slot, so `corpus fetch` and `corpus watch` report "network error (reason)" as `blocked` and carry on
(D22). `concord.tables.extract_fields` finds a header row (in the first three rows of a table) with a
`Tag` column and at least one of name, type, required, values or description, matching cells after
dropping punctuation and case (`Req'd` and `Req’d` both mean required). A tag cell may be `448`,
`FIX- 49` or `⇒ 448` (a leading arrow or bullet marks a repeating-group member, whose `group_tag` is the
last top-level tag above it). The citation is the source id, the page, a quote and the locator
`table N row M`. The quote is the longest run of leading cells that the page text contains after
`verify.fold`; it also tries the first cell without a trailing note like `(repeating group)`, and a tag
broken over two lines as `FIX-` newline `109`. A row with no quote that verifies is counted
(`unquoted`) and left out, so every emitted fact passes D10. Enum values come from `X = Meaning` and
`X: Meaning` in the values and description cells, each with its own quote, with trailing per-column
marks (`d d d`, `Yes Yes`) trimmed. Rows are mapped by column position; an empty middle cell can
shift columns, which is why the audit exists. `audit_fields` reports a name that differs from the
dictionary (a name that is only a clipped prefix of at least eight letters is not a difference), a type
conflict (`lint.types_conflict`), an enum value outside the code set (an extension, not an error), tags
in the user-defined ranges 5000-9999 and 20000-39999, and a tag documented with different names or types
(group members excluded). Findings are sorted, so output is byte-identical. Local check on the five
cached PDFs (2026-12-02): 187 field tables, 836 data rows, 710 facts (85%), 88 rows with a non-integer
tag skipped, 38 rows (4.5%) without a verifiable quote, 446 enum values; every emitted quote passes
`verify`. Per document: CommanderFX 242 of 242, NYSE Floor Broker 166 of 179, NYSE Gateway 174 of 246,
NYSE To Algo 26 of 27, Quod 102 of 142. Audit: CommanderFX 4 name differences (for example
`SubscriptionsRequestType`, `NoMDEntryType`), Quod 4, NYSE To Algo 0. Saxo and Standard Chartered have no
tag tables (prose). No new dependency.

## D39 · 2026-12-03 · Table extraction reads layout lines, so a header carries

`pdf.extract_tables` splits one printed table into blocks (a block's rows must line up with its first
row), so `concord tables` stopped using `Page.tables`. `tables._scan_page` walks `layout_text` lines:
a header line (a `Tag` column plus another known column) sets the column map and cell positions; later
lines whose tag cell parses as a tag start a row, and lines aligned with the columns extend the current
row (wrapped text). Rows with as many cells as the header map by position (glyph widths make x drift in
pypdf's layout), shorter ones by x. The map carries across page breaks and prose until a numbered
heading (`7.1 New Order - Single`) or a new header; prose that sits only in the tag column ends the
current row. A heading sets `section`; `MsgType = D`, `[35=D]` or `(35=F)` in the heading, the lines
under it or the first rows sets `msg_type` for the section (rows above it in the same section get it
too). Fixes for what real PDFs print: a tag split as `FIX-` above or beside its number is joined; a
name cut by its cell is joined with a fragment printed below it or above the next row, only when the
joined word is in the page text after `fold`; the quote uses the joined name and tag so it still
verifies. Enum codes must be an integer or at most four characters, and come from the values column
when there is one. The audit judges an inconsistent tag per message (`msg_type`, else section).
Local check on the five cached PDFs (2026-12-03, not a test): rows in tag tables 1,370; facts 1,238
(was 710 of 836 under D38); non-integer tag rows 119 (mostly `Component` rows and bare words);
unverifiable quotes 13 (about 1%); enum values 1,134. Per document: CommanderFX 523 of 523 (was 242),
NYSE Floor Broker 305 of 320, NYSE Gateway 201 of 232 (was 174 of 246), NYSE To Algo 101 of 106 (was 26
of 27), Quod 108 of 189 (77 `Component` and similar rows). Unverifiable quotes are not 0, because a
few rows' cells are ordered differently in the page text; they are counted and left out. No new
dependency.

## D40 · 2026-12-04 · Rules of engagement as a second model, written as cited Orchestra

`concord.roe.RoeSpec` is not the algo IR: an `AlgoSpec` describes strategies and their parameters, while
a rules-of-engagement document describes messages and the fields they carry. It still goes through a
model (CLAUDE.md): table facts in, `RoeSpec` out, Orchestra written from it. Messages are keyed by
`msg_type` (the first section naming it gives the message name, for example `7.1 New Order - Single`
gives `NewOrderSingle`); a section whose title has Header or Trailer becomes the component
`StandardHeader` or `StandardTrailer`, referenced by every message; a fact in a section with no message
type is counted as unplaced. A field ref is `required` when Req'd is Y and `optional` otherwise; a
conditional (`C`) is optional with a note; a tag appears once per message (first row wins); group members
are flat refs with a note naming the group tag. Fields are by tag; a standard tag takes the dictionary's
name and type when a dictionary is loaded, otherwise the document's name and the type mapped to an
Orchestra data type (unknown types are written as String with a warning). Code sets come from the
enum facts, first meaning wins, code ids `tag * 1000 + position` as in D17. Every field, code, message
and field ref has a `SYNOPSIS` annotation `source p.N: "quote"` with the table row's own text, and the
quotes pass the same fold check as `verify`. Clean-ups to `tables`: a name cut by a cell has no space at
the cut when the fragment continues the word (the quote keeps the page's spelling); a cell with `YYYY` or
the parts `HH MM SS DD YY` yields no enum codes; a repeated code keeps its first meaning and adds a
warning; a heading is a number plus a title of at most eight words with no sentence punctuation. Local
check on the five cached PDFs (2026-12-04, not a test; every output validates against the Orchestra 1.0
schema and `concord inspect` loads it, with one warning per message): CommanderFX 2 messages and 184 fields
(6 unplaced facts), NYSE Floor Broker 5 and 85 (1), NYSE Gateway 7 and 48 (103), NYSE To Algo 6 and 60
(13), Quod 2 and 56 (4). No new dependency.

## D41 · 2026-12-05 · Rules-of-engagement diff: classification, reader and watch

`diff_roe(old, new)` matches messages by `msg_type`, field refs by tag (header and trailer as
`Header` and `Trailer`), fields by tag and codes by value, and reuses `Change`/`DiffReport`. Breaking: a
message removed; a field ref removed; a new required field; optional becoming required; a field's type
changed; a code removed. Additive: a message added; a new optional field; required becoming optional; a
code added. Cosmetic: a message, field or code renamed, and (only with `provenance=True`, as D29) a
citation whose page or quote moved for the same source. Every change carries `old_citation` and
`new_citation` (the `source p.N: "quote"` text of the row it came from; absent for an addition's old side
and a removal's new side); the two fields are left out of JSON when empty so algo-spec diffs keep their
bytes. `read_roe_orchestra` reads only what `write_roe_orchestra` writes (title ends `rules of
engagement`; every element needs a `SYNOPSIS` annotation), is hardened like the other readers, and
real outputs round-trip byte for byte (the code-name rule keeps underscores so `C_45` is stable).
`concord diff` compares two RoE files with `diff_roe` and refuses an RoE file against an algo spec.
`tables-diff` extracts and diffs two PDFs in one step. `corpus watch`, on a `changed` PDF, diffs the
history copy against the new one; if both have tag tables it writes the changes page next to the
document and records `changes_page` and `breaking` for the source and the event, and if not (no tables,
unreadable) it records only the text change. No new dependency.

## D42 · 2026-12-06 · RoE pages: same house style, every element shows its quote

`render_roe_site` reuses `site.STYLE_CSS` and `slugify` and writes `index.html` (counts, one row per
message with required and optional counts), `messages/<slug>.html` (refs in document order: tag, name,
type, presence with a conditional or group note, a code-set link, source page and quote),
`components.html` (header and trailer once, linked from every message), `fields.html` (every field by
tag with the messages that use it, a `user-defined` badge for tags 5000-9999 and 20000-39999, and a
`document says X` badge when the dictionary's name replaced the document's, kept in
`RoeField.doc_name`) and `codesets.html` (value, meaning, source). Every quote is escaped; there is no
JavaScript; output is deterministic. `concord library` accepts RoE Orchestra files as well as algo specs
(`library.render_library(entries, roe)`): RoE files get `roe-<source>/` pages and a "Rules of
engagement" table (messages, fields, user-defined fields, cited elements, sorted by source id). Every
RoE element carries a quote by construction, so the cited share reads 100%. Local check on the five
cached PDFs (2026-12-06, not a test): library of 47 files; messages / fields / user-defined / cited
elements: CommanderFX 2 / 184 / 42 / 379 of 379; NYSE Floor Broker 5 / 85 / 38 / 448 of 448; NYSE Gateway
7 / 48 / 10 / 240 of 240; NYSE To Algo 6 / 60 / 8 / 250 of 250; Quod 2 / 56 / 0 / 121 of 121. No new
dependency.

## D43 · 2026-12-07 · The local kit proves "nothing leaves the machine" in code

Some venues' spec terms allow conversion only for internal business purposes (STATUS Needs owner 10),
so the product a desk can use is a converter it runs in-house. `concord roe` does everything from items
29-34 in one command, and runs it inside `roe_kit.no_network()`, which replaces `socket.socket.connect`,
`connect_ex`, `socket.create_connection` and `socket.getaddrinfo` with a function that raises
`NetworkBlockedError` ("a network connection was attempted; `concord roe` runs entirely on this machine
and makes none"), and restores them afterwards. Outputs are built in memory and written only after the
guarded block, so a blocked run leaves nothing half-written. The FIX dictionary is read only from
`--dict-dir` or `CONCORD_FIX_DICT_DIR` (no default folder, no fetch); without one the audit runs its
dictionary-free checks and the summary says it was skipped. Nothing in the output is time-stamped, so two
runs are byte-identical, and `summary.txt` always ends "No network access was made." The guard is
in-process; it does not stop a sub-process, but the command starts none. No new dependency.

## D44 · 2026-12-08 · Tables to an algo spec: codes make strategies, sections make parameters

`build_algo_spec(facts, source_id)` reads a tabular algo document. The identifier is the tag 847 fact
with codes (else a user-defined `*Strategy*` tag with codes); its cited codes are the only source of
strategies and wire values. A section matches a code by the strongest evidence first: the section's own
identifier row naming exactly one code, else the heading compared with the code's label after dropping
case and punctuation, with and without the parenthesised part, and the parenthesised part alone
(`TWAP (Time Weighted Average Price)` matches `TWAP`). A matched section's rows become that strategy's
parameters (type from the column, else `(Integer)`, `(Decimal)`, `(Boolean)` hints in the text, else
String; required from Required; codes from the row), each cited. The identifier tag is never a
parameter. Tables before the first matched section, and the General section, are shared: their tags are
added to every strategy (a tag appears once per strategy, first row wins). This differs from the
backlog's "a code with no section is a strategy with no parameters": it has the shared ones only, plus a
review item. A section with no code gives a review item and no strategy: no wire value is ever invented.
Orchestra allows one name and type per tag, so when strategies give one tag different codes
`orchestra.xml` is not written and an `orchestra_conflict` review item says why (the other outputs are
unaffected). HTML pages: the h1 or h2 heading is the section and the citation's locator, so citations pass
the D26 locator check; a heading ending `(D)` gives the message type; codes may be quoted (`'1' =
VWAP`, `"Y" = Yes`, curly quotes) and `09:25:00` or `YYYYMMDD-HH:MM:SS` text never yields codes.
Local check (2026-12-08, not a test, fresh fetch of the public documents): Saxo
`algo-order-fix-tags` gives 20 strategies and 236 parameters (12 each, 8 for one code with no section),
2 review items (that code, and the Orchestra conflict on tag 775 BookingType). Coinbase Prime rows
without a message type fell from 99 to 31 of 115. PDFs unchanged or better: 1,253 facts (was 1,238),
unverifiable quotes 13 (the same), enum values 1,217. No new dependency.

## D45 · 2026-12-09 · Value patterns, section-specific rows, and Orchestra scenario code sets

Extends D17 and D44; reverses neither. **Values:** a cell's codes may also be written `'1' for Market`
(any spacing, quotes optional) or as a bare quoted list `'LOW', 'MEDIUM', 'HIGH'` (the meaning is the
code); each code carries its own verbatim quote, and times still never become codes. `Valid values between
N and M` (also `from N to M`) becomes `min_value`/`max_value` on the parameter with its own citation. Codes
are read from the values column, else from the description column. **Rows:** where a strategy's own
section lists a tag the General table also lists, the section's row is used (it is the more specific one)
unless it is a bare restatement with no values or range of its own. **Orchestra:** when strategies give one
tag different codes, the field is written once with the union code set, and each strategy that differs
gets a scenario-specific code set and field (`scenario=<strategy>`, name `<Field>CodeSet_<scenario>`) that
its `fieldRef` points at; the item-28 reader resolves them. Bounds already sit on each `fieldRef`.
`OrchestraError` (and the `orchestra_conflict` review item) now only fires when one tag has different
names or base types. Local check (2026-12-09, not a test): cached Saxo gives 20 strategies and 236
parameters, 138 of them with enum values or a range (849 ParticipationRate 1-100 on VWAP, 2-70 on
With_Volume; 40/59/167/848 now filled), `orchestra.xml` is written, and 1 review item remains (the code
with no section). No new dependency.

## D46 · 2026-12-10 · Owner: a strategy gets only the parameters its own section lists

Owner's answer to Needs owner 11 (2026-12-10): **Fix**. This amends D44's sharing rule. In a tabular
algo document, the General (or pre-strategy) tables *define* tags: their name, type and description. A
strategy gets a tag only when its own section lists it; the strategy's own row wins on required, codes
and bounds, and the General row fills in only a missing name, type or description. Exception, also the
owner's choice: a strategy code with **no section of its own** (Saxo's 1010 After-Market Limit) keeps
today's behaviour. It gets the General tags, and its `code_without_section` review item says these were
assumed and need confirming.

Implemented 2026-12-11. A section's rows are the strategy's parameters, in the section's order. Where the
section's row for a tag lacks a name, type or description, the General row's fills it; a section row that
merely restates a tag the General table gives codes or a range for keeps General's codes and range (D45
kept). `Parameter.description` is now taken from the row. Local check (cached Saxo, not a test): 20
strategies and 124 parameters (236 before); TWAP 10 (was 12); `orchestra.xml` written; 1 review item (the
code with no section, reworded "General parameters assumed; confirm against the source"). No new dependency.

## D47 · 2026-12-10 · Owner: lead with the tool; publish converted specs only where terms allow

Owner's answer to Needs owner 10 (2026-12-10): **Tool**. Concord's product is the local converter, the
review screen and the change reports that a customer runs on documents it is licensed for. Concord
publishes a converted third-party spec (library, site, hosted portal) only when the publisher's terms
allow it: today that means copyright notice only, as with NYSE, Quod and CommanderFX. A spec whose
terms forbid derivative works (Cboe) is never published or hosted by us. Each publishable source keeps
its terms recorded in `corpus/sources.yaml`. Item 18 (hosted portal) is scoped to those sources plus
customer-private workspaces. Asking venues for permission is out of scope for now.


## D48 · 2026-12-12 · First live extraction (backlog 26b) on `saxotraderpro-algoguide`

Run with `CONCORD_ANTHROPIC_API_KEY`, model `claude-opus-5-5`, 12 pages, cap 150,000 not reached. **Finding:**
Opus 5.5 returns a 400 for a forced `tool_choice`, so `AnthropicBackend` now tries the forced call once, and on
that error asks with `tool_choice: auto` plus a system-prompt line, remembering the choice (test added).
**Numbers:** 74,360 input and 13,905 output tokens; at $4 / $20 per million (claude-api skill table, cached
2026-11-03) about $0.30 + $0.28 = $0.58. 73 of 73 facts carry a citation; `concord verify` 84 of 84 citations
verified, 65 quotes also appear on other pages (kept, D26). Review list: 2 items, both "conflict: wire value ''
in use" (LiquiditySeeking p.6, Target Close p.9, so those two strategies were dropped). Lint (dictionary
fetched): 0 errors, 9 warnings, each "wire value is outside the tag 847 code set", because the guide names
strategies in prose and the model put the display name in `wire_value` (ImplementationShortfall got `''`).
**Scored against the table spec (D46, 20 strategies, 124 parameters):** the guide run gave 9 strategies and
44 parameters. By normalised name 6 of 9 match (Dark, Iceberg, ImplementationShortfall, TWAP, VWAP,
WithVolume): precision 6/9, recall 6/20; the 3 others (LOC, MOC, Price Peg) look like Limit_on_Close_LOC,
Market_on_Close_MOC and Peg, so with those synonyms 9/9 and 9/20. By wire value 0 match (the guide states no
FIX values). Parameter tags: 0 of 44 have a `fix_tag`, so tag precision and recall are 0; by name only about
one parameter per matched strategy agrees (guide uses UI labels like Duration and Limit Price, the table
uses FIX names). The two Saxo documents describe different things (SaxoTraderPRO UI vs FIX API), so these are
labelled differences, not extraction errors. Where extraction went wrong: invented/empty wire values (26c).
Outputs stay in `corpus/cache/` (rule 2). `anthropic` (MIT) was installed through the existing `llm` extra.

## D49 · 2026-12-13 · A strategy's wire value may be absent (additive IR change)

`Strategy.wire_value` is now `str | None` (default `None`). It is additive: every spec that has a value reads
and writes as before, so `IR_VERSION` is unchanged. Why: D48 showed the model filling it with display names or
`''` when a prose guide states no FIX value, which breaks "Concord does not ship guesses". **Extraction:** the
system prompt says to leave `wire_value` / `fix_tag` out when not stated; a post-check drops a wire value that
is blank, or equals the strategy's name or label (after normalising) and is not printed as a value in a cited
quote (in quotes or after `=`), with a `wire_value_dropped` review item; a strategy still without one at the
end gets `missing_wire_value`. Two strategies with no wire value are distinct by name, never a conflict.
**Writers:** FIXatdl and Orchestra skip such strategies (`AlgoSpec.with_wire_values_only()`), since both need
the identifier; the review items name them. **Lint:** a warning "no wire value stated in the source". **Site,
`inspect`, library, review, diff:** show "not stated"; diff matches a rename on wire value only when one exists.

## D50 · 2026-12-14 · Merging two documents of one provider: BASE is authority, EXTRA fills, nothing is silent

`concord merge BASE EXTRA --out DIR` (`concord.merge.merge_specs`) writes `spec.json`, `review.json` and a
static `merge-report.html`; it exits 2 when review items exist. **Strategies** match by normalised name, then
by a shared form from a parenthesised abbreviation (`MOC` and `Market on Close (MOC)`), then, only for a single
unmatched candidate, by one name containing the other (`Peg` and `Price Peg`), which also gets a `merge_fuzzy`
review item. **Parameters** match by tag, else by normalised name. BASE wins on wire values, tags and types.
EXTRA fills a missing strategy label, description or wire value, and a parameter's description, bounds, tag and
enum labels; each filled fact also carries EXTRA's citations, so it stays cited to both documents. Where both
state a different value, BASE is kept and a `merge_disagreement` item carries both citations' quotes.
Unmatched EXTRA strategies, parameters and enum values are `merge_unmatched` items and are never added. Two
sources with one id but different documents are refused. **Local check (2026-12-14, not a test):** the Saxo
tag page spec (D46, 20 strategies) as BASE and the guide re-read from the recorded D48 responses under D49 (11
strategies) as EXTRA: all 11 strategies matched (1 by partial name), 11 strategy fields filled (labels and
descriptions), 4 of 49 guide parameters matched (the guide names UI labels such as Duration and Limit Price,
the table names FIX fields), 45 unmatched, 4 disagreements (all the IWouldPrice description), output byte-
identical over two runs. No new dependency.

## D51 · 2026-12-15 · Change-watch part 2: opt-in re-extraction and a noise-guarded diff

`concord corpus watch --reconvert` (`watch.Reconvert`, off by default; without it behaviour is part 1's) acts on a
source that is `changed` and already has `corpus/out/<id>/spec.json`. **Cost guard:** if the `corpus plan`
estimate exceeds `--max-input-tokens` (default 150,000) it is skipped and says so; a live run is never retried, and
a failed one puts the old output back (nothing is lost). **Flow:** the old output moves to
`corpus/out/<id>/history/<old sha8>/`; the new text is converted live (`convert_source`, which now accepts
`document=` and `out_dir=`); the diff is `diff_specs` (D9) with provenance on, so citation drift shows as
`provenance_changed`, cosmetic, never breaking (D29). **Noise guard:** live conversions are recorded to
`corpus/out/<id>/responses` (the `corpus convert` default for non-replay runs); the old run's responses are
replayed over the *old* document copy with the current code, and that replayed spec is the diff baseline, so
the diff shows what the document changed rather than what a second model run varied. With no recorded
responses the old `spec.json` is the baseline and the page says so. **Output:** `changes-<old8>-<new8>.html`
and `.json` beside the spec, linked from `watch.html`; `watch.json` keeps `breaking`, `additive`, `cosmetic`,
and tokens in and out. No new dependency.

## D52 · 2026-12-16 · Model-suggested label-to-tag pairs in a merge: a person always confirms

`concord merge BASE EXTRA --suggest [--replay DIR | --record DIR] [--max-input-tokens N]` (`concord.merge_suggest`)
makes one model call per matched strategy that has unmatched EXTRA parameters (the existing backend, key and
cap; the user prompt's first line is `PAGE n`, so recording and replay work unchanged). The model sees BASE
parameters (tag, name, description) and EXTRA parameters (label, description, quote) and answers with pairs, a
reason and a confidence; an empty list is allowed. **Never auto-applied:** each surviving pair becomes a
`merge_suggested` review card at BASE's parameter, carrying both quotes and EXTRA's parameter as its `fact`,
replacing that row's `merge_unmatched` item. **Guards (deterministic, each drop reported in `merge-report.html`):**
a tag not in BASE's strategy; an EXTRA row that was not offered; two EXTRA rows for one tag (both dropped); and
types that make different claims (integer, decimal, time, boolean; a String claims nothing, so EXTRA's default
type never blocks). **Decisions:** Accept (in `decisions.json`, applied with `review --apply-decisions`) fills
BASE's parameter by the D50 rule (`merge.fill_parameter`), keeps both sources' citations and records a `Review`;
Reject leaves BASE untouched; Correct is refused with a reason. Without `--suggest` nothing changes.
**Local check (2026-12-16, not a test):** Saxo tag-page spec as BASE, guide (D49 replay) as EXTRA, live with Opus
5.5: 11 calls, 14,699 input and 3,623 output tokens, about $0.13 at $4 / $20 per million; 29 suggestions kept, 6
dropped, 16 EXTRA rows still unmatched. Spot-check by the Worker: 27 of 29 look right (Duration to TimeInForce
59, StartTime to 12103, EndTime to 12104, InOpenAuction to 12106, InCloseAuction to 12107, across strategies);
2 would be rejected (Urgency to 848 TargetStrategyParameters, a generic container). No new dependency.

## D53 · 2026-12-17 · `concord demo saxo`: the whole Saxo story, rebuilt offline from recordings

`concord demo saxo --out DIR [--cache-dir] [--decisions] [--fetch]` (`concord.demo`) rebuilds, inside the D43
no-network guard and with no key: tag page to table spec; guide to spec by replay of the D48/D49 responses; merge
(D50) with replayed suggestions (D52); a recorded `decisions.json` (card ids only, committed at
`docs/demo/saxo-decisions.json`; it accepts 3 suggestions) applied with the D31 machinery; then FIXatdl,
Orchestra, site, review page, merge report, `lint.txt`, `demo.json` and a landing page `index.html` that links
each step with its numbers. The documents and recordings stay in the git-ignored cache (hard rule 2); the
newest `run-*` of the guide with `responses/` and `suggest-responses/` is used. Missing inputs exit 2 and print
the exact commands (`corpus fetch`, the live runs with `--record`); `--fetch` fetches the two public pages
only. `docs/demo.md` is the walkthrough. **Local numbers (2026-12-17):** 20 strategies, 124 parameters from the
tag page; 11 guide strategies, 97 of 97 citations verified; 15 matches; 29 suggestions, 6 dropped, 3 accepted,
47 cards open; 285 of 285 facts cited or human-verified; lint 19 errors (all tag 775 BookingType typed String
by default, item 41); live cost behind the recordings 89,059 input and 17,528 output tokens, about $0.71.
Output is byte-identical over two runs. No new dependency.

## D54 · 2026-12-18 · Windows is a supported platform: UTF-8 everywhere, guarded in lint and in CI

The owner runs Concord on Windows (PowerShell, CPython 3.14, `uv`). **Text I/O:** every `read_text` and
`write_text` in `src/` and `tests/` now names `encoding="utf-8"` (176 calls; the 15 in `src/` were the
real risk, since Windows defaults to cp1252 and would misread a curly quote), and writes in `src/` also pass
`newline="\n"`, so output files have Unix newlines everywhere. `concord` reconfigures stdout and stderr to
UTF-8 with Unix newlines at the start of `main`, so printing a spec with `é` or `’` works on a cp1252
console and in a pipe. **Guard:** ruff rule `PLW1514` (a preview rule, enabled with `preview = true` and
`explicit-preview-rules = true`, so no other preview rule turns on) fails a new call that omits the encoding.
**Test:** `tests/test_encoding.py` runs the CLI in a subprocess with `PYTHONUTF8=0`, the C locale and no
locale coercion (ASCII defaults, stricter than Windows) and requires the same bytes as the normal run for
`convert` (all three targets), `inspect`, `diff` and `site`, with `’`, `é` and `–` in providers, labels,
descriptions and quotes. **CI:** `ci.yml` is a matrix, `ubuntu-latest` with 3.11 and `windows-latest` with
3.14; `.gitattributes` pins `eol=lf`. The first Windows run found two test-only problems (a `file://` URI built
from a backslash path, now `Path.as_uri()`, and `str(relative_to)` keys, now `as_posix()`); the library had
no Windows-specific failure beyond the encodings. No new dependency.

## D55 · 2026-12-19 · A standard tag the table gives no type takes its type from the FIX dictionary

`build_algo_spec(..., dictionary=None, typed=None)`: a parameter's type is the type the table **states** (a Type
column, or an `(Integer)`, `(Decimal)`, `(Boolean)` hint in its text) first; else, for a standard tag (1 to
4999) the dictionary defines, the dictionary's datatype (the code set's type for a code-set field), mapped by
name to `ParamType`; else String (custom tags, tags the dictionary lacks, and datatypes with no `ParamType`).
A stated type always wins, even against the dictionary. `concord tables --to spec` loads the dictionary chosen by
`--fix-version` and `--dict-dir` (without one it prints a note and keeps String), and prints each tag typed this
way, for example `775 BookingType: int`; `concord demo saxo` does the same. **No dictionary citation:** the
type is a fact about the FIX standard, not about the broker's document, and `verify` can only check quotes
against pages of the cited document, so a dictionary citation would always read as unverifiable; the table
row still carries the citation for the tag and name, and the choice is reproducible from the dictionary
version named in the output. **Local check (2026-12-19, cached Saxo):** 5 tags typed from FIX Latest (167
SecurityType, 775 BookingType, 40 OrdType, 59 TimeInForce, 848 TargetStrategyParameters); the demo's lint went
from 19 errors (all tag 775) to 0 errors and 0 warnings; output is byte-identical over two runs. No new
dependency.

## D56 · 2026-12-20 · `concord app`: a local upload page, offline

`concord app [--root DIR] [--port N] [--no-open]` (`concord.app_server`) serves a plain page on 127.0.0.1 where
you choose a PDF and **Broker algo spec** (the `tables --to spec` path, item 32) or **Rules of engagement** (the
`roe` kit, D43) and press Convert. It is built like the review server (D33): a pure `handle(method, target,
headers, body, *, root, token, port)` plus a thin `http.server` wrapper; 127.0.0.1 only, Host check, random
token, no request log. **Differences from D33:** the body cap is its own `MAX_UPLOAD` of 50 MiB (413 above it);
a GET is accepted with the token in the URL or in the `concord_token` cookie (HttpOnly, SameSite=Strict) that
the first visit sets, because the generated site's own links carry no token; a POST must carry the token in
its URL, so a cross-site form cannot upload. **Upload:** stdlib `email` parses the multipart body (the `cgi`
module is gone in 3.13); the raw file name is checked before anything is written (no `/`, `\` or `..`, 400);
the bytes must start with `%PDF-` (400); the folder is `root/<slug>-<n>/` with the first free `n`, holding
`source.pdf`, the outputs and `meta.json`. The conversion runs inside `no_network()` with the functions the
command line calls (`write_spec_folder`, new in `concord.spec_folder` and now also used by `concord tables
--to spec`, and `run_kit`), so `spec.json` equals the command line's byte for byte (tested). Any error is a 500
page naming the exception and its message, no traceback; the half-made folder is removed and the server keeps
serving. `GET /out/<folder>/...` serves only inside a conversion folder (resolved-path check). No new
dependency.

## D57 · 2026-12-21 · Say why a result is empty, and offer the other mode (`concord app`, CLI)

`concord.diagnose.diagnose(pages, report, mode=, strategies=, ...)` turns counts the extractor already has into a
`Diagnosis` written as `diagnosis.json` in every conversion folder (`tables --to spec` through
`write_spec_folder`, and `concord roe` through `run_kit`, which therefore writes 10 files, not 9). Fields: pages,
tables, fields, strategy_table, strategies, parameters, text_chars and a `verdict`. **Verdicts, first guesses kept
as named constants:** `ok` (algo mode: at least one strategy; roe mode: at least one field); `looks_like_roe`
(algo mode, no strategy, at least 20 fields); `looks_like_prose` (under 3 tables and at least 2 pages with more
than 1,500 characters of text); else `nothing_found`, which says there is no text layer and no OCR when the PDF
has no text at all. A wrong verdict changes only the advice shown, never the converted output. **App:** a
conversion now redirects to `/result/<folder>`, a page with the verdict in plain words (for prose, that live
extraction sends text to Anthropic under the user's own key, so check policy for documents under NDA), a link to
the converted pages, and, when the verdict is not `ok`, a button that posts to `/reconvert?t=...` (fields
`folder` and `kind`). `/reconvert` re-reads the saved `source.pdf` into a new `<slug>-<n>` folder with no
re-upload; the folder name must match the conversion-folder pattern and exist with a `meta.json` (400
otherwise), and the token must be in the URL. The index lists each conversion with its verdict. **CLI:** both
commands print the same one-line verdict to stderr when it is not `ok`. **Local check (2026-12-21, public PDFs,
algo mode):** `nyse-pillar-to-algo-fix` (20 pages, 22 tables, 102 fields) gives `looks_like_roe`;
`saxotraderpro-algoguide` (12 pages, 0 tables, 0 fields) gives `looks_like_prose`. No new dependency.

## D58 · 2026-12-22 · `concord dict fetch`: one command to get the FIX dictionary

`concord dict fetch [--dir DIR] [--version 4.2|4.4|latest|all]` (`concord.dictfetch`) downloads the three Orchestra
files the code reads, from `raw.githubusercontent.com` at the commit pinned in `corpus/sources.yaml`
(`cd24169a...`), through the same `corpus.http_get` as the other fetchers. Each file is checked against a byte
count and a SHA-256 recorded in code (latest 8,622,579 bytes, 4.4 1,517,010, 4.2 672,357) and written atomically
(temporary file, then rename) only if both match; a mismatch raises and leaves nothing behind, and a file that is
already correct is left alone (`current`). Its help says it uses the network, and it is the only part of the
dictionary handling that does. **Where files go:** the per-user folder, `%LOCALAPPDATA%\concord\fix-dict` on
Windows, else `$XDG_CACHE_HOME/concord/fix-dict` or `~/.cache/concord/fix-dict`, flat, with the names in
`fixdict.DICTIONARY_FILES`; never inside the repository (D7, D21). **Lookup order**, for everything that reads a
dictionary: `--dict-dir`, then `CONCORD_FIX_DICT_DIR` (both win even if empty, as before), then the repository
cache path `corpus/cache/fix-orchestra-dictionaries/FIX Standard` if the file is there, then the per-user
folder if it is there. `concord roe` and `concord app` therefore use a fetched dictionary by default; the app
index says "FIX dictionary: found" or "not found (run `uv run concord dict fetch`)". The error text for a missing
dictionary now says "run `concord dict fetch`" instead of the five-step `git` commands. Tests use a fake fetcher
and a `no_dictionary` fixture (no env var, no repo cache, an empty user folder), so they pass with or without a
developer's cache. **Live check (2026-12-22):** all three files downloaded and matched. No new dependency.

## D59 · 2026-12-23 · `concord check`: a broker's FIXatdl against its own document

`concord check FIXATDL PDF [--source-id] [--out DIR] [--format text|json] [--fix-version] [--dict-dir]`
(`concord.check`) reads the FIXatdl with the hardened reader and the document with the `tables --to spec` code
(`spec_folder.spec_from_document`, now shared by both), inside `no_network()`, and reports each difference as "the
FIXatdl says X, the document says Y (page N, quote)". **Kinds:** `missing_in_atdl`, `extra_in_atdl`,
`wire_value_differs`, `tag_differs`, `type_differs`, `required_differs`, `enum_missing_in_atdl`,
`enum_extra_in_atdl`. Each finding carries its `Strategy[...]/Parameter[...]` location, both values and the
document's `Citation` (page and quote). **Matching** is written for a check, not copied from `diff_specs`
(whose inline rename detection is tied to old/new): strategies by wire value when it names exactly one strategy on
each side, then by normalised name; parameters by tag likewise, then by name; `diff_specs` is unchanged. **Judgement
rules, so a check is not noisy:** a document type of String claims nothing (it is the default when a table says
nothing) and a type is a finding only when the two types are in incompatible families (`lint.types_conflict`);
`required_differs` is only "the document calls it required and the FIXatdl does not", because an unstated Required
column reads as false; enum comparison happens only when the document lists values. **No guesses:** a finding about a
document fact with no citation is not a mismatch, it goes to `unverified` ("not judged"). **Exit codes:** 0 no
findings, 1 findings, 2 an error or a document whose diagnosis (D57) is not `ok` (it says why instead of listing every
strategy as missing). `--out` writes `check.json`, `check.html` (counts by kind, one row per finding with its page and
quote, no JavaScript) and `style.css`. **App:** a third choice, "Check a FIXatdl against this PDF", with a second file
input; the FIXatdl must parse (400 otherwise), names are checked as for the PDF, a non-checkable PDF is a 400 with the
reason, and the result is `check.html`; `/reconvert` refuses `check`. **Local check (2026-12-23, cached Saxo tag
page):** the table spec's own FIXatdl output against the page gives no differences; changing VWAP's wire value to 99
gives one `wire_value_differs` at `Strategy[@name='VWAP']` with page 3 and the quote `'1' = VWAP`. No new dependency.

## D60 · 2026-12-24 · `concord doctor`: health-check FIXatdl files from the files alone

`concord doctor PATH... [--out DIR] [--format text|json]` (`concord.doctor`) reads each file (or each `*.xml`
directly in a folder) inside `no_network()` and reports **findings** (severity `error`, `warning` or `note`, a
kind, a `Strategy[@name=...]/Parameter[@name=...]` location and a message); a problem is never an exception.
**Checks:** `parse_failure` (hardened parser; the message gives the line); `doctype` (a DOCTYPE or internal
subset is refused, so an XXE file is a finding and nothing is read or fetched); `schema_error` against the
FIXatdl 1.1 XSDs when `CONCORD_FIXATDL_XSD_DIR` is set, else one `schema_not_checked` note (D7: the XSDs are
fetched, never committed); from the raw XML, so they work when the reader fails: `duplicate_enum_wire_value`,
`duplicate_enum_id`, `required_not_settable` (a `use="required"` parameter with no control and no `constValue`)
and `bad_reference` (a StateRule edit naming a control or parameter that does not exist); from the reader:
`read_failure` and its warnings (`bad_reference` when it says a rule or control refers to something unknown,
else `reader_warning`); from the IR: `duplicate_tag` and `duplicate_wire_value` (warnings, because D20 allows both and
public files use them), `min_gt_max`, `default_outside_enum` (default or `constValue`), `default_not_type` and
`default_out_of_range`; then `lint_spec` (D21), passed through as `lint`, or one `dictionary_not_found` note.
Two judgements: FIXatdl's own `{NULL}` (and an empty value) means "no default", and a percentage entered as 25 may be
0.25 on the wire when `multiplyBy100` is set, so either reading may fit the bounds. **Output:** text (one line per
finding, grouped by file, a count per file), JSON, and with `--out` `doctor.json`, `doctor.html` (summary of files,
errors, warnings, strategies and parameters, then one table per file) and `style.css`. **Exit:** 0 no errors, 1 errors,
2 a path that is not a file or folder. **Local check (2026-12-24):** the 28 public FIXatdl files in the two fixture
repos (`atdl4j-test-examples`, `fixportal-fixatdl-fixtures`; 84 strategies, 483 parameters): 6 errors in 3 files and
30 warnings. `invalid-schema.xml`, the deliberate negative, is flagged (`read_failure`: Strategy without @name);
`regions-enums.xml` has the 4 lint errors D24 already recorded (tags 59, 54 and 40 typed int where FIX says char);
`Example_Numeric_Tests.xml` has one default outside its bounds; the warnings are 18 shared wire values and 1 shared
tag (D20) and 11 lint warnings. No new dependency.

## D61 · 2026-12-25 · `concord app` takes FIXatdl files with no PDF: health-check one, compare two

`concord.diff_html.render_diff(report, old_name, new_name)` writes a static page (shared `style.css`, no JavaScript,
all text escaped): counts by severity at the top, then a table per severity, breaking first, one row per change with its
location, kind, old and new value. `concord diff OLD NEW --out DIR` now also writes `diff.json`, `diff.html` and
`style.css`; the text or JSON printed is unchanged. **App:** a second form, **FIXatdl files (no PDF)**, posts to
`/fixatdl` with a `mode`: `doctor` (one `.xml`, `doctor_bytes`, result `doctor.html`) or `diff` (an old and a new `.xml`,
`read_fixatdl` then `diff_specs`, result `diff.html`). The D56 rules apply: token in the URL for a POST, the upload
cap, the raw file name checked (no folders, no `..`), and everything inside `no_network()`. **Uploads must look like
XML** (first non-space character after an optional BOM is `<`; otherwise 400) **and must have no DOCTYPE** (400 for both
modes, so an XXE file is refused before anything reads it; `concord doctor` on the command line still reports it as a
finding). A file that parses badly is a `parse_failure` finding in doctor mode, but a 500 page naming the file and the
reader's message in diff mode (the half-made folder is removed and the server keeps serving). Each run is stored as
`root/<slug>-<n>/` with the uploads, the outputs and a `meta.json` (`kind` `doctor` or `diff`, a `summary` such as
"3 errors, 5 warnings" or "2 breaking, 4 other", and the `page` the index links to; the check kind now records its page
too, so its index link no longer pointed at a site that does not exist). No new dependency.

## D62 · 2026-12-26 · The no-network guard is shared and thread-safe; the app converts one file at a time

PM code read (item 49): `roe_kit.no_network()` saved the real socket functions on entry and restored them on exit, and
`concord app` runs each request on its own thread. Two overlapping conversions could save the other's `_blocked` as "the
original": the first to leave then lifted the block under the second (the D43 promise broken), and the second put the
block back for good. **Fix:** a module-level lock and an entry count. The first entry saves the real functions and
installs the block, the last exit restores them, and entries that overlap in time or nest only change the count.
**App:** the three POST routes (`/convert`, `/fixatdl`, `/reconvert`) run behind one lock, so a second request waits for
the first (the browser shows it loading) and is never refused. **Also:** pages served from `/out/...` that are HTML get a
"Back to all conversions" link added as they are served (the files on disk, which the command line also writes, are
unchanged). **Tests:** two threads forced into the order A-enter, B-enter, A-exit, B-exit (the block still holds in B and
every patched function is the original afterwards); nested use restores once; two overlapping POSTs to the real server
both succeed into `same-1` and `same-2` (the test clients connect before posting, because the guard is process-wide);
the link home is in the served page and not in the file. No new dependency.

## D63 · 2026-12-27 · A document with one strategy and no identifier table

Many brokers publish one page or PDF per algo, so there is no table of codes (item 50). `build_algo_spec` now tries
this layout only when `_identifier()` finds nothing, so every existing result, and the Saxo demo output, is
byte-identical (checked). **Identifier row:** tag 847, or a standard tag (under 5000) whose description names the
strategy or a deployment key; only when none does, one that merely says "algo". Its description must hold exactly one
quoted literal (straight or curly double or single quotes). A row with zero or several literals is not a candidate, and
two candidates in the same tier is a guess, so none is taken (a row such as `40 OrdType: "X" (Denotes custom algo order)`
therefore cannot outvote `76 BrokerID: "VWAP" (Deployment key of algo strategy)`). With a literal: the spec's
`strategy_identifier_tag` is that row's tag, the one strategy's name and `wire_value` are the literal, and its citation is
that row's own quote. **Parameters:** every row with a custom tag (5000 and up) other than the identifier, first row wins
per tag, built by the usual `_parameter` (stated types, else the dictionary, D55). The standard rows are not parameters;
one `standard_rows_not_parameters` review item lists them, so nothing is dropped silently. **No literal:** if custom tags
are present and the document has fewer than 20 field rows, one strategy is still built, named from the page title (the
first heading, else the first line, else the source id), with `wire_value` absent (D49), a `missing_wire_value` review
item, and the identifier tag left at its default 847; with 20 or more rows and no literal it stays a rules-of-engagement
file, so the diagnosis (D57) is unchanged for the NYSE document. The title is passed in by `spec_from_document`. **Local
check (2026-12-27):** `deltix-ember-algos` (the public Ember VWAP page) gives 1 strategy, VWAP, identifier tag 76, 11 custom
parameters, diagnosis `ok`, and one review item listing 8 standard rows; `nyse-pillar-to-algo-fix` (102 fields) still
says `looks_like_roe`. No new dependency.

## D64 · 2026-12-28 · Combine one broker's documents into one spec

`concord.combine.combine_specs(specs, *, name, labels=None)` is pure and deterministic (item 51). Inputs are processed in
(label, first source id) order, so the order given never changes the bytes (tested over all 6 orders). **Output:**
strategies sorted by wire value then name; `sources` the union by id (the same id defined differently is an error); every
citation keeps its own `source_id`, so each fact points at its own page. **Identifier tag:** all non-empty inputs must
share one `strategy_identifier_tag`; otherwise `CombineError` names each input and its tag. An input with 0 strategies is
skipped with a note (`note: <label>: no strategies, skipped`), not an error. **Same wire value** (or, for a strategy with
none, the same name): if the strategies are equal apart from citations and review marks they merge and keep both
documents' citations (strategy and parameters); otherwise the first by sorted label is kept and a `conflict` review item
at `Strategy[@name='X']` names both sources and the differing fields (parameters by name); nothing from the loser is
used. Never silent. **Writing:** `spec_folder.write_combined` uses the single-document writer (`write_outputs`: spec,
FIXatdl, Orchestra, site) plus `review.json` and `combine.json` (one row per input: label, strategies, parameters,
verdict). **CLI:** `concord combine SPEC_OR_FOLDER... --name N --out DIR`, and `concord tables A B C --to spec --name N
--out DIR` with `--source-id` as a prefix (each file's id is `<prefix>-<slug of its name>`; two files giving one id is an
error). Each document's own review items are carried over only for documents that gave strategies. **App:** the file
input takes several PDF or HTML files; with more than one, each is stored as `source-<n>.<ext>`, the combined spec is the
result (`combined-<n>`), and the result page lists each file with its strategy and parameter counts and its verdict, so
a file that gave 0 is visible. Several files are algo-only (a `roe` or `check` kind with several files is refused), a
file must be a PDF by its first bytes or an HTML page by its name, and the cap applies to the whole upload. A single
file behaves exactly as before. **Local check (2026-12-28):** the 12 public Deltix Ember pages combine to 5 strategies
(ICEBERG 6, PVOL 8, SOR 2, TWAP 12, VWAP 11 parameters; 39 in all), identifier tag 76, with 7 inputs skipped as empty
(mmsim, nor, rfq, rfqr, sim, simulator, xor), the same bytes in reverse order. **`concord doctor` on the combined
FIXatdl reports 1 error, not 0:** `Strategies/@strategyIdentifierTag: tag 76 ... FIX.Latest does not define it`. The
finding is true (tag 76 ExecBroker was retired after FIX 4.4) and it is Deltix's choice, so it is left as it is; see
the backlog follow-up. No new dependency.

## D65 · 2026-12-29 · Retired and deprecated tags warn; single HTML upload; broker name

(Item 52, polish from D64.) **Lint.** `fixdict.DictField` has a new optional `deprecated` (the `deprecated="FIX.x"`
attribute Orchestra puts on fields). `lint_spec(spec, dictionary, latest=None, others=None)`: when a standard tag (under
5000) is not in the chosen dictionary, it is still a warning if Latest has it (as before); else if one of `others` (the
bundled 4.4, then 4.2, when their files are present, from `lint.other_dictionaries`) defines it, the finding is a
**warning** of kind `removed_in_later_version` ("tag 76 (ExecBroker) is defined in FIX.4.2 but not in FIX.Latest ..."); in
none of them it is an **error**, as before. A tag the chosen dictionary marks deprecated gives a warning of kind
`deprecated`. `Finding` gained an optional `kind`, left out of its JSON when empty, so older output keeps its shape;
`doctor` shows the kind in place of "lint". With only Latest present nothing changes. `lint`, the MCP lint tool, the
pipeline and `doctor` all pass the older dictionaries. **Side effect, accepted:** the Saxo demo's `lint.txt` now has 17
deprecation warnings (tags 111, 848, 849) and still 0 errors; `docs/demo.md` says so. **App.** One uploaded file is
routed by what it starts with, never its name: `%PDF-` is a PDF; `<!doctype html` or `<html` (any case, after a BOM and
whitespace) is an HTML page, converted by the same code as `tables` and stored as `source.html`; anything else is a 400
naming both types, and an HTML page in any mode but algo is refused. Several files use the same check. The reconvert
button shows only when a `source.pdf` was saved. An optional "Broker or spec name" field names the spec (`provider`) and
the folder slug; without it the first file's stem is used (so a combined result is now `<first-stem>-<n>`, no longer
`combined-<n>`). **Local check (2026-12-29):** the 12 Deltix pages combine as in D64, and `concord doctor` on the
combined FIXatdl gives 0 errors and 1 warning, `removed_in_later_version` for tag 76. No new dependency.

## D66 · 2026-12-30 · Read a prose guide's strategy outlines offline (first part of item 53)

`concord.outline.read_outline(pages, source_id)` returns an `AlgoSpec` and review items, no model. **Strategy:** a page
whose first line after the running header (the first line most pages share) is followed on the same page by a
`Parameters:` line; the name and label are that heading, cited to its page and verbatim line. **Parameter:** a `-`, bullet
or en-dash bullet under `Parameters:`. `(mandatory)` and `(required)` make `required` true; `(optional)` and
`(recommended)` leave it false; a bullet with no such marker (for example `Duration (DO, GTD or GTC)`) is read as not
required, keeps the parenthesis as its description, and gets an `outline_no_marker` review item. Prose after an `o` bullet
or a `Label:` line (up to the next `-` bullet, at most 600 characters) is the description; sidebars that follow a plain
bullet are left out. Type is `String`, there is no tag and no wire value, and each parameter gets an `outline_needs_table`
item. **Enum labels are not read as `EnumValue`s:** an `EnumValue` needs a wire value and inventing one is forbidden, so a
`Low:`/`Medium:` list stays in the parameter's description; making `EnumValue.wire_value` optional (as D49 did for
strategies) is left as a follow-up. **Diagnosis:** `Diagnosis.outline` and verdict `outline` when the document would be
`looks_like_prose` and the reader finds 2 or more strategies (`OUTLINE_MIN_STRATEGIES`); `spec_from_document` then returns
the outline spec, so `concord tables --to spec` and the app's single-PDF upload give it, with the message "Found N
strategies and their parameters in prose. Tags and wire values need the broker's tag table: merge with it (`concord
merge`) or add it to the same upload." That folder has `spec.json`, `site/` and `review.json` but no FIXatdl or Orchestra
(no wire values to write). **Merge:** `fill_parameter` now sets `required` true when EXTRA says so and BASE does not (a
guide's "mandatory" only raises; the report lists it as filled). The strategy matcher already handled
"TWAP (time weighted average price)" against `TWAP` (D52 forms), and the parameter matcher is unchanged: a partial-name
tier was tried and dropped because it changed the D52 suggestion tests. **Local check (2026-12-30), `saxotraderpro-algoguide`
against `saxo-algo-order-fix-tags`:** the outline gives 11 strategies and 41 parameters; merged onto the Saxo table spec
with no model call, all 11 strategies match (by name or abbreviation) but only 4 parameters do (`IWouldPrice`, by name), 37
outline parameters are unmatched, and the 4 matched ones disagree on description (the table's is kept). Parameter names
differ between the guide and the table ("Limit Price" and "Duration" are standard tags the table does not list as
parameters; "Max Participation Rate" is `ParticipationRate`), so the offline gain is small at parameter level; the model
pairing of D52 reached 27 of 29. No new dependency. The Saxo demo output is unchanged.

## D67 · 2026-12-31 · Deterministic parameter rules for an outline, and a table-plus-guide upload (item 54, part)

`merge_specs(base, extra, *, rules=False)`; with `rules` (CLI `concord merge --outline`, and the app's guide upload) a
parameter that the exact tiers miss is matched, inside one matched strategy and only when unique, by: (1) a **composite
name** split on `/`, `and/or`, `or`, the last word of the last part shared (`Start / End Time` gives `Start Time` and `End
Time`), each part matched by rule 2, one outline parameter then filling both BASE parameters; (2) **name words**: the BASE
name split on camel case, a leading `Algo` dropped, all of its words inside the outline name (`ParticipationRate` in `Max
Participation Rate`); (3) **description names it**: the outline name as whole words in exactly one BASE description. Two
candidates match neither; a BASE parameter is used once per strategy. Each match is a `matched` report entry that says
how ("by composite name", "by name words", "by description names it"). With `rules` off the matcher is D50's exactly, so the
D52 tests and the Saxo demo bytes do not change (checked). `spec_folder.write_merged(table, guide_pdf, ...)` runs tables,
outline and merge and writes the usual folder (spec, FIXatdl, Orchestra, site, `review.json`) plus `merge-report.html`;
`concord app` accepts one table file plus a `guide` PDF (and the optional broker name), shows the result with a link to the
report, and refuses a non-PDF guide or more than one table with a guide (400, nothing written). The outline's own
"needs a table" items are dropped once merged. **Local check (2026-12-31), `saxo-algo-order-fix-tags` plus
`saxotraderpro-algoguide`, no model:** 11 of 11 strategies match; **18 of the 41 outline parameters match** (26 table
parameters: Implementation Shortfall 5 names for 7, TWAP, VWAP and With Volume 4 names for 6 each, as the PM predicted),
up from 4; 23 stay unmatched (`Limit Price`, `Duration`, `Display Quantity` and the Duration-like standard tags, left to
`--suggest`); 1 `required` flag filled (the table already agreed on the others); 26 description disagreements (the table's
is kept). `concord doctor` on the merged FIXatdl: 0 errors, 17 deprecation warnings. **Not done:** making
`EnumValue.wire_value` optional so the urgency sub-list can label the table's enum values (an IR version bump); it is
item 55. No new dependency.

## D68 · 2026-01-01 · Enum labels from a prose guide: a separate list, not an optional wire value (item 55)

Item 55 proposed making `EnumValue.wire_value` optional with an `IR_VERSION` bump. That touches about 20 places (writers,
lint, diff, verify, review, the FIXatdl reader, the MCP tools) and every one would need a guard against a value with no wire
value. Instead the IR gets a new optional field, `Parameter.enum_labels: list[EnumLabel] | None` (default `None`, so it is
left out of `spec.json` and no existing output changes), where `EnumLabel` has `label`, `description` and citations. A
field added leaves `IR_VERSION` alone (CLAUDE.md: add fields freely); no value without a wire value can reach a writer, so
the "writers skip it" work is not needed. If a later source gives labelled values that must live among the real ones, revisit.
`read_outline` now reads a `Label:` or `o Label:` line under a parameter, and the text after it up to the next label, as an
`EnumLabel` cited to its page and verbatim line; prose before the first label stays the parameter's description. **Merge**
(`fill_parameter`, any merge): each guide label is matched, ignoring case and punctuation, to exactly one of the table
parameter's enum values by wire value or label. A table label that is only the literal (`LOW` for wire value `LOW`) becomes the
guide's (`Low`); a real label (`Aggressive`) is never replaced; a missing description is filled; the guide's citation is added;
the changes are `filled` report entries. A label with no or several matches is a `merge_unmatched` review item at
`.../EnumValue[@label='X']`. **Local check (2026-01-01), the Saxo pair:** the only guide page with a sub-list is Liquidity
Seeking's `Urgency`; its three labels (Low, Medium, High) land on `848`'s LOW, MEDIUM, HIGH with their descriptions (7 fills
in all, up from 1); the merged FIXatdl has 0 errors and 17 deprecation warnings; the Saxo demo bytes are unchanged. No new
dependency.
