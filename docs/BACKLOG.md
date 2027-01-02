# Backlog

Ordered by priority. Automated runs take the highest `todo` item that is not
blocked. `[safe]` = changes no product behaviour.

States: `todo` · `doing` · `done YYYY-MM-DD` · `blocked: <reason>`

Every item must leave `uv run ruff check .`, `uv run ruff format --check .` and
`uv run pytest` green; that is implied in each acceptance list below.

## Foundation

- `done 2026-11-01` IR v0.1: strategies, parameters, enums, defaults, edits,
  applicability, citations.
- `done 2026-11-01` FIXatdl 1.1 reader (namespace-tolerant, XXE-safe, layout
  merging, EditRef resolution) and schema-valid writer.
- `done 2026-11-01` CLI: `inspect`, `convert`, `schema`. CI workflow.

## Phase A — the engine (no owner input needed)

1. `done 2026-11-02` **Spec diff engine.** `concord diff old new` comparing two
   `AlgoSpec`s. Classify every change as *breaking* (tag removed, enum value
   removed, parameter became required, range narrowed, type changed, strategy
   wire value changed), *additive* (new optional parameter, new enum value,
   range widened) or *cosmetic* (labels, descriptions). Output human-readable
   text and JSON. This is the first feature people will pay for — make the
   report read the way a FIX support engineer would want it.
   Follow-ups: diff Citation changes (provenance drift) and reorder-only
   changes; match strategies by wire value when names change; diff against
   real public FIXatdl samples once item 2 lands.
2. `done 2026-11-07` **Public FIXatdl samples: read every public sample without error.**
   Done: `tests/test_public_samples.py` (opt-in `CONCORD_PUBLIC_SAMPLES=1`, fetch
   approach in D15). 29 files: 25 read, write back and re-read equal; `invalid-schema.xml`
   raises a clean `FixatdlError`; 3 strict xfails (item 20). `malformed.atdl.xml` is not a
   negative: it parses (its own header says so). The reader now wraps IR validation errors
   as `FixatdlError` naming the strategy. Follow-up: diff real samples (item 1 follow-up).
21. `done 2026-11-07` **PDF tables: read real field tables with wrapped cells.**
    Done: `concord.pdf.extract_tables` now infers columns from a block's first row, merges
    last-column continuation lines (blank-line gaps allowed) into the row above, appends
    first-column notes such as `(repeating group)` to the first cell, and sets `Table.depths`
    (0, or 1 for an indented group member). pypdf only; no new dependency. Commander FIX page 28
    went from `[2, 2, 2]` fragments to one 17-row table. Tests: synthetic wrapped table with
    group, prose termination, and an opt-in real-spec test (`CONCORD_PUBLIC_SAMPLES=1`, fetched
    by URL into `corpus/cache`, skipped if the server returns non-PDF). Limits: a description
    line printed above its row (vertically centred cells) attaches to the previous row; a
    page-top fragment of a row split across pages is a partial row.
22. `done 2026-11-08` **PDF tables: repair split glyphs in cells from the plain text.**
    Done: `concord.pdf.repair_split_glyphs`, applied to every table in `read_pdf`. A run of 2-3
    adjacent cell tokens is joined only when the joined word is in the page's plain text and the
    split form is not. Commander FIX page 28 now yields `TrdRegPublicationType` and
    `TrdRegPublicationReason`. The extraction system prompt now says to quote from the page-text
    section, not the layout text. D10 untouched. Tests: split, three-way split, genuine two-word
    cell kept, unrelated cell untouched, and the opt-in real-page check. Limit: a cell broken
    by a page boundary (`ansactionId`) is a fragment, not a repairable split.
8. `done 2026-11-10` **Site: mark parameters that are not mutable on cancel/replace.**
   Done: parameters with `mutable_on_cxl_rpl is False` get a red "cannot amend" badge (colour
   plus text) in the name cell. Each strategy page has a "Cannot amend on cancel/replace:" line
   above the parameter table, listing those parameters or saying "none stated". Strategy pages
   also link to the previous and next strategy and, as before, back to the index. Tests: badge
   and summary with escaping and ordering, the none-stated case, index and neighbour links.
   Follow-up: item 12 (library index). Note: the repo targets Python 3.11, so f-string
   expressions must not contain backslashes (ruff catches it; local Python is 3.13).
23. `done 2026-11-09` **Site: rendered change report (`concord site NEW OUT_DIR --diff OLD`).**
    Done: `render_site(spec, old=None)` / `write_site(..., old)` and `--diff OLD` write
    `changes.html` (summary line, then Breaking, Additive, Cosmetic sections; each change shows
    `Strategy › Parameter`, message, old → new, and the raw path in small type) and link it from
    `index.html` with the counts. Severity is shown by colour and a text label. The inline CSS
    moved to one shared `style.css` with light and dark colours; every page links it. Without
    `--diff` no `changes.html` is written. Tests: one change per severity under the right
    heading, escaping, index link and counts, byte-identical output, CLI. Follow-ups: item 12
    (multi-spec library index); a strategy-level view of the report; item 8 still todo.
10. `done 2026-11-11` **IR + FIXatdl: keep the wire-contract attributes on `<Strategies>`.**
    Done (decision D16): `tag957_support`, `change_strategy_on_cxl_rpl`,
    `draft_flag_identifier_tag` read, written only when set, diffed (breaking / additive per
    D16), shown on the site index, listed by `concord schema`. `parameter_transport(param)` gives
    `tag` or `957-group`; the reader rejects a tagless parameter without `tag957Support="true"`.
    `example_broker.xml` now declares all three. Public samples (29 files): 0 set
    `tag957Support`, 2 set `changeStrategyOnCxlRpl` (`regions-enums.xml`, `tz-clock.xml`),
    0 set `draftFlagIdentifierTag`; the strictness breaks none. Follow-up: the Orchestra writer
    (9a) should use `parameter_transport`; `848-pairs` waits for PDF extraction.
9a. `done 2026-11-12` **FIX Orchestra writer, fields and codeSets.** Done (decision D17):
    `concord.orchestra.write_orchestra(spec) -> OrchestraResult` (`.xml` bytes,
    `.group_parameters`). Orchestra 1.0 / 2020 namespace in one constant. Fields per distinct tag,
    code sets for enum parameters and the strategy identifier, legal names, standard-tag
    annotation, conflicting definitions raise `OrchestraError`. The output validates against the
    real v1.6 XSD (checked locally with `CONCORD_ORCHESTRA_XSD_DIR`). The schema forces a
    message, so a minimal `NewOrderSingle` (strategy identifier only) is emitted for 9b to fill.
    No CLI yet. Follow-ups: 9b (message members, encoding, CLI); revisit at Orchestra 1.1 final.
9b. `done 2026-11-13` **FIX Orchestra writer: NewOrderSingle per strategy, 957 group, CLI.**
    Done (decision D18): one `NewOrderSingle` per strategy as a scenario, identifier constant,
    `required` / `constant` / bounds on parameter `fieldRef`s, a 957 group with a 958 code set of
    parameter names, and `concord convert FILE --to orchestra` (stdout). Note: v1.6 has no
    `fixr:scenarios` element, so the "declare scenarios" step was dropped. Both the fixture output
    and a 957-group case validate against the real v1.6 XSD when `CONCORD_ORCHESTRA_XSD_DIR` is
    set (checked locally). Follow-ups: 9c (rules); a stderr summary of skipped items.
9c. `done 2026-11-14` **FIX Orchestra writer: StrategyEdits as field rules where they fit.**
    Done (decision D19): new `concord.score` renders edits in Score (one test per operator) and
    recognises `F NX|EX OR C`; the writer turns those into `fixr:rule` presence rules and keeps all
    other edits as message annotations, returned in `OrchestraResult.unenforced` and printed on
    stderr by `concord convert --to orchestra`. Non-amendable parameters get an
    `OrderCancelReplaceRequest` scenario note. All four fixture edits read their own field, so they
    are annotations; a synthetic `StartTime NX OR Urgency == H` becomes a forbidden rule with
    `!(Urgency == ^High)`. Validates against the v1.6 XSD (opt-in, checked locally). Follow-ups:
    a CLI `--strict` that fails when anything is unenforced; revisit when Orchestra 1.1 is final.
20. `done 2026-11-15` **IR: allow a shared strategy wire value and a shared tag inside one strategy.**
    Done (decision D20): the IR drops both uniqueness checks (names stay unique); diff renames only
    on an unshared wire value or tag; the Orchestra identifier code set has one code per distinct
    wire value and a same-tag/different-type pair is an error naming both parameters; the site marks
    shared wire values and lists shared-tag parameters. The three strict xfails are gone: all 28
    public sample files pass (`CONCORD_PUBLIC_SAMPLES=1`). Tests: IR, FIXatdl round trip, two diff
    guards, Orchestra (one code; error text), site. Follow-up: represent two types on one tag in
    Orchestra (for example a String field with an annotation).
24. `done 2026-11-16` **Standard-tag check against the FIX dictionary (`concord lint`).** Done
    (decision D21): `concord.fixdict` (streaming reader, FIX Latest loads in 0.2 s) and
    `concord.lint`; `concord lint SPEC [--fix-version] [--dict-dir] [--format]` exits 2 on errors.
    Unit tests use a synthetic dictionary written in the test (no download): each error and warning
    kind and every `unionDataType` rule. An opt-in test (`CONCORD_PUBLIC_SAMPLES=1`) loads the real
    Latest and 4.2 files, lints the fixture (clean) and the 27 readable public samples: 4 errors,
    11 warnings. The four errors are real, all in FixPortal `regions-enums.xml`: `TimeInForce` (59),
    `Side` (54) and `OrdType` (40) declared Int where FIX says char. Follow-ups: run lint inside
    `concord extract` so findings reach the review list; let the Orchestra writer take names and types
    for standard fields from the dictionary instead of re-declaring them; a lint finding for a
    parameter that reuses a standard tag with a non-standard meaning.
25a. `done 2026-11-17` **Corpus pipeline, part 1: `concord corpus fetch` and `concord corpus plan`.**
    Done (decision D22). `fetch` takes only `use: ok` pdf/html entries, checks each response
    (`%PDF`, bot-challenge titles, HTTP status), writes `meta.json`, reuses the cache, and never
    retries. `plan` sizes the cache and estimates tokens; cost only with `--price-per-mtok`. Tests
    replace the network (`concord.corpus.http_get`): PDF ok, a PDF that is really a challenge
    page, HTML ok, challenge and 403, restricted/unreachable/unset-use and non-pdf/html entries
    skipped with no request, cache reuse, `meta.json`, plan on a synthetic PDF and HTML, the CLI.
    Real run 2026-11-17: all 14 eligible sources are in the cache (7 PDF, 7 HTML); a fresh fetch
    of three of them into a scratch directory succeeded (NYSE's PDF came back as a real PDF today),
    and `plan` estimated about 285,000 input tokens for the 14 (1.14 M characters, 311 PDF pages).
    New dependency: PyYAML (MIT). Follow-ups: 25b and 25c below.
26a. `done 2026-11-18` **Usage accounting and the input-token cap (first half of item 26).** Done
    (decision D23): `Usage` capture in `AnthropicBackend`, `ReplayBackend` (`page-N.usage.json`) and
    an estimate fallback; `--max-input-tokens` (default 150000) stopping before the call that would
    exceed it, keeping extracted facts and adding a `token_cap` review item; per-page and total
    tokens on stderr and in `<out>.usage.json`; `--record DIR` for raw responses. Tests (replay, no
    key): usage capture, estimate fallback, `usage_from_response`, the cap stopping early (and
    before page 1), no cap, recording round trip, the CLI.
26b. `done 2026-12-12` (see D48; follow-ups 26c) **First
    live extraction on one real spec** (second half of item 26). Retargeted 2026-12-10 to
    `saxotraderpro-algoguide`, a 12-page prose PDF and `use: ok`. Item 32 already built a
    table-derived spec from Saxo's public tag page, so this run has a **ground truth to score
    against**. NYSE Pillar to Algo, the old target, is a tabular RoE with customer-defined
    strategy names, and items 29–31 cover it without a model.
    Do this:
    - `concord corpus fetch saxotraderpro-algoguide`, then `concord corpus plan` (stay under the
      150k-input-token cap, item 26a).
    - `concord extract corpus/cache/saxotraderpro-algoguide/doc.pdf --record
      corpus/cache/saxotraderpro-algoguide/run-<date>/responses --out .../run-<date>/spec.json`,
      then `concord lint`.
    - `concord diff` the result against `concord tables corpus/cache/saxo-algo-order-fix-tags/doc.html
      --to spec`: strategies matched by wire value, and parameter tags found, missed or extra.
      The two Saxo documents may legitimately differ (the guide is for SaxoTraderPRO users), so
      label disagreements, don't "fix" them.
    - Never commit outputs (hard rule 2).
    - Report pages, input and output tokens, estimated cost (current price via the `claude-api`
      skill), verified-fact share, the review list's top 3 reasons, lint findings, and the
      diff-against-tables summary (precision and recall on strategies and parameter tags). Put
      the numbers in a DECISIONS entry and STATUS.
26c. `done 2026-12-13` **Make live extraction honest on prose guides (D48 follow-ups).** (Added 2026-12-12; sharpened
    2026-12-13.) The first live run (26b) put display names, or `''`, into `wire_value` where the guide
    states no FIX value. Two strategies were dropped as "wire value '' in use", lint warned on all
    nine, and no parameter has a `fix_tag`. The rule "Concord does not ship guesses" says a value
    the page does not state must be absent, not invented.
    Do this:
    - **IR:** `Strategy.wire_value` becomes optional (`str | None`). This is additive per the CLAUDE.md
      IR rule (no meaning change for specs that have it); add a DECISIONS entry. Merge treats two
      strategies with no wire value as distinct by name, never as a conflict. A strategy with no
      wire value gets a `missing_wire_value` review item.
    - **Writers:** the FIXatdl writer cannot write a strategy without a wire value, so it skips it
      and lists it in the result warnings (FIXatdl `wireValue` is required). Orchestra does the
      same for the scenario's identifier. The site shows "wire value not stated in source".
    - **Prompt:** "If the page does not state the FIX wire value or tag, leave `wire_value` /
      `fix_tag` out. Never use the display name as a wire value." Plus a post-check: a `wire_value`
      equal to the strategy's name or label (after normalising) that is not quoted as a value is
      dropped, with a review item.
    - **Lint:** a strategy with no wire value is a warning that names the strategy, not "outside the
      code set".
    Acceptance:
    - A synthetic prose page (test-generated) whose recorded response holds one strategy with a
      quoted value, one with the display name as its value, and one with `''`. The first keeps its
      value; the other two come out with no wire value and review items; nothing is dropped; and
      FIXatdl writes the first and warns about the other two.
    - Old specs and tests still load and pass. No new dependency.
    Done (D49): see DECISIONS. Follow-up: a CLI warning on stderr when `convert` skips strategies.
26d. `done 2026-12-14` **Merge a prose guide into a table spec: `concord merge BASE.json EXTRA.json`.**
    (Added 2026-12-13.) D48 showed the two Saxo documents are complementary. The FIX tag page has
    wire values and tags (item 32); the SaxoTraderPRO guide has what traders see: strategy
    descriptions, UI labels such as Duration and Limit Price, and behaviour. Brokers usually spread
    a spec over several documents, so reconciling them, with every fact still cited to its own
    source, is the real job and a selling point.
    Do this:
    - Match strategies by normalised name, with synonyms from a parenthesised abbreviation (the
      guide's `MOC` ↔ `Market on Close (MOC)`, `Price Peg` ↔ `Peg` as a review-flagged fuzzy
      match). Match parameters by tag, else by normalised name or label.
    - BASE wins on wire values, tags and types. EXTRA fills a missing description, label, bounds
      or enum label, each keeping EXTRA's citation (a fact can carry citations from two sources).
    - Every disagreement (both sides state a value and they differ) is a review item with both
      citations, never a silent overwrite.
    - Unmatched EXTRA strategies or parameters become review items, not new strategies.
    - Output: `spec.json` plus `merge-report.html` (matched, filled, disagreements, unmatched), with
      `concord review --serve` working on the result.
    Acceptance:
    - Two synthetic specs (test-written) covering an exact match, a parenthesised-abbreviation
      match, a fuzzy match flagged for review, a filled description with its EXTRA citation, a
      disagreement on bounds, and an unmatched EXTRA strategy.
    - Output is byte-identical over two runs.
    - Local check (not a test): merge the cached Saxo guide run into the D46 table spec and record
      matched, filled and disagreement counts in DECISIONS.
    No new dependency.
    Done (D50): `concord merge BASE EXTRA --out DIR` and `concord.merge`. Follow-up: `concord review
    --serve` on a merged folder needs a multi-source page loader (it reads one `--source`); the review
    items and `merge-report.html` are written today.
25b. `done 2026-11-19` **HTML text layer for HTML sources.** `concord.html.read_html(path) ->
    list[Page]` turns an HTML spec into pages, one per `h1`/`h2` section, with the
    section heading as the page's `locator` (the `Citation.locator` field already
    exists). It keeps tables as layout text, so `extract_tables` (item 21) works
    on them. It is stdlib `html.parser` only, with no scripts, no network and
    bounded depth (the untrusted-input rule). The verifier and extractor must
    accept these pages. A citation's `page` is the section index and its
    `locator` the heading. Acceptance: tests on a synthetic HTML page with two
    sections and a field table: section count, table rows, and a verify pass
    and fail on a quote. The opt-in test reads the cached Saxo page
    (`saxo-algo-order-fix-tags`) and finds tag 847 in a table.
    Done (decision D24): `concord.html.read_html` (stdlib parser, depth 200, 20 MB cap) and a
    `locator` field on `pdf.Page`; `build_prompt` names the section; `concord verify` and
    `concord extract` pick the reader by `.html`/`.htm` suffix. Tests: `tests/test_html.py` (sections,
    table rows, verify pass/fail, prompt, determinism, depth, malformed, CLI). The opt-in test reads
    the cached Saxo page: 22 sections, 20 tables, tag 847 found. Follow-up: item 11 (check
    `Citation.locator` against `Page.locator`); 25c should use `read_html` for `kind: html` sources.
25c. `done 2026-11-20` **Corpus pipeline, part 2: `concord corpus convert ID`.** One command
    runs extract (PDF or HTML, `--replay DIR` or live), then verify, then lint
    (item 24). The review list gets lint errors as well as unverified facts. It
    writes `corpus/out/<id>/` with `spec.json`, `strategies.xml`
    (FIXatdl), `orchestra.xml`, `site/` and `review.json`. Exit 2 if the review
    list is not empty. Acceptance: a replay test end to end on a synthetic PDF
    with recorded responses writes all five outputs, a lint error lands in
    `review.json`, and the output is byte-identical across two runs. Add a
    second replay case on a synthetic HTML page, since 25b is done; its citations
    carry the section `locator`. Thread `--max-input-tokens` through from 26a,
    and copy `usage.json` into the output folder. Live use is blocked only until
    the key reaches a session (STATUS 8). Add `corpus/out/` to `.gitignore`, which does not
    cover it today (hard rule 2: the output is derived from third-party documents).
    Done (decision D25): `concord.pipeline.convert_source` and `concord corpus convert ID` (`--replay`,
    `--record`, `--max-input-tokens`, `--fix-version`, `--dict-dir`, `--out-dir`). Writes `spec.json`,
    `strategies.xml`, `orchestra.xml`, `site/`, `review.json`, `usage.json`; exit 2 if the review list is
    not empty (extraction items, failed citations, lint errors). Dictionaries load before any model call.
    `corpus/out/` is git-ignored. Tests: `tests/test_pipeline.py` (PDF and HTML replay, locators, lint
    error and unverified fact in `review.json`, byte-identical reruns, token cap, bad requests, CLI).
    Follow-up: 26b is the first live use (needs the key, STATUS 8).
27. `done 2026-11-30` `[safe]` **Ship the unmerged runs (D12).** PM check 2026-11-21: PR #22 (`dev` → `main`)
    has been open since 2026-11-19, and `main` is still at `d43b351` (2026-11-18). CI passed on
    `dev` head `8c56a3e` (run 44729408067). The 25b and 25c runs pushed but did not merge, and
    STATUS gives no reason. At the start of the firing, confirm the PR head SHA equals local
    `dev` and merge with a merge commit, per CLAUDE.md. If the merge is refused, record the exact
    refusal under *Needs owner* in STATUS, as CLAUDE.md asks, instead of leaving it silent.
    Then take the next item.
11. `done 2026-11-21` **Verifier follow-ups.** Flag quotes that match on several pages, and
    check `Citation.locator` when present.
    Moved up 2026-11-21: it tightens the D10 guard before the first live run (26b). HTML
    pages (25b) rely on `locator`, so check it against the section heading too.
    Acceptance: tests in `tests/test_verify.py` for each, with D10 strictness kept.
    Done (decision D26): a citation whose `locator` differs from the heading of the cited page (pages
    from `read_html`) fails as `locator_mismatch`; a PDF page or a heading-less page cannot check a
    free-form locator and ignores it. A quote that also appears on other pages still verifies but is
    listed as ambiguous (text and JSON `ambiguous`, `CitationResult.also_on`), never a failure (D10
    kept). Tests in `tests/test_verify.py`; the HTML test now cites real headings.
12. `done 2026-11-22` **Site: library index (`concord library OUT_DIR SPEC...`).** Made concrete 2026-11-22.
    This is the public library page for the Corpus phase (business plan §10.2), and the
    one the converted specs (25c → `corpus/out/<id>/spec.json`) will feed. It needs no
    API key.
    Do this:
    - `concord library OUT_DIR SPEC [SPEC ...]` takes FIXatdl or IR JSON files, and
      `--from-corpus corpus/out` takes every `*/spec.json` there. It writes
      `OUT_DIR/index.html` and calls the existing `render_site` for each spec into
      `OUT_DIR/<provider-slug>/`, reusing item 6's slugging. Two specs from the same
      provider get distinct slugs.
    - The index has one table: provider, strategies (count), strategy identifier tag,
      parameter count, *cited* facts as a share of all facts (the accuracy story,
      shown as e.g. `42 / 45 cited`), and the lint error and warning counts when a
      `review.json` sits next to the spec. Then comes a strategy finder: one row per
      strategy across all specs (provider, strategy, wire value, link), sorted by
      provider and then strategy name.
    - Use the existing shared `style.css` (item 23): stdlib only, no JS, works from
      `file://`, all text escaped.
    Acceptance: a test with two specs (the fixture, plus a second synthetic IR with
    citations built in the test) checks both rows, the cited counts, links that
    resolve to written files, and escaping. Output is byte-identical across two
    runs and independent of argument order. A `--from-corpus` test uses a temporary
    directory with two `spec.json` files and one `review.json`.
    Done (decision D27): `concord library OUT_DIR [SPEC ...] [--from-corpus DIR]` and
    `concord.library` (`render_library`, `write_library`, `entry_for`). `index.html` has a provider table
    (strategies, identifier tag, parameters, `N / M cited`, lint errors, lint warnings, review items; `-`
    when the sidecar file is absent) and a strategy finder sorted by provider then name; each spec's own
    site sits under `<provider-slug>/`. `concord corpus convert` now also writes `lint.json` (all
    findings) because `review.json` holds only lint errors. Tests: `tests/test_library.py` (counts,
    escaping, links resolve, sidecars, slug clash, order independence, CLI incl. `--from-corpus`).
17a. `done 2026-11-23` **MCP server, part 1: `concord mcp` (stdio) over what Concord already does.** Added
    2026-11-23. Phase A's key-free work is done except item 19, and live extraction waits on the
    owner (STATUS 8). The business plan's free tier (§6) is "better spec browser, parser, MCP
    server", and §8 says "publish, then converse". An MCP server lets an OMS engineer ask Claude
    "what is tag 849 in FIX 4.2?" or "what breaks if I move from v1 to v2 of this broker spec?"
    and get Concord's deterministic answers. It needs no API key on our side.
    Do this:
    - Dependency: the official Python MCP SDK, PyPI `mcp` (MIT; 2.3.0, released 2026-10-02, is
      old enough). Make it an **optional extra** `mcp`, the way `llm` is (D11), so the core has
      no new dependency. Rule 5: check the license of every transitive dependency it pulls in
      (httpx2, starlette, sse-starlette, pyjwt, opentelemetry-api, python-multipart and so on)
      and list them in the commit message. Stop and record under *Needs owner* if any is
      GPL/AGPL/LGPL.
    - `concord mcp` runs a stdio server with four read-only tools. Each returns JSON plus a short
      text summary:
      - `fix_field(tag, fix_version="latest")`: name, type, code set values and
        `unionDataType` from `concord.fixdict` (item 24). The dictionaries are fetched on demand
        as today; if they are absent, return a clear error that says how to fetch them.
      - `lint_spec(path, fix_version)`: `concord lint` findings.
      - `diff_specs(old_path, new_path)`: `concord diff` JSON (D9).
      - `describe_spec(path)`: strategies, parameters, tags and citations, as `concord inspect` but
        structured.
    - Untrusted input: paths are files the caller names. Read them with the existing readers
      (XXE-safe). Never write files, never fetch the network except the existing dictionary
      fetch, and return errors with locations, not stack traces.
    - README section: how to add it to Claude Code (`claude mcp add concord -- uv run concord mcp`)
      and to Claude Desktop config.
    Acceptance: unit tests call each tool's handler function directly, with no MCP transport, on
    the fixture and a synthetic v2 built in the test: field lookup through a tiny synthetic
    dictionary (as item 24's tests do), a lint finding, a breaking diff, and the
    `describe_spec` shape. One smoke test starts `concord mcp` over stdio with the SDK client
    and lists the four tools, skipped when the `mcp` extra is not installed. Plain `uv run pytest`
    passes without the extra.
    Done (decision D28): `concord mcp` (stdio) with `fix_field`, `lint_spec`, `diff_specs`,
    `describe_spec`; handlers in `concord.mcp_tools` (no SDK), server in `concord.mcp_server`. Optional
    extra `mcp` (`mcp>=1.2`, locked at 2.3.0). Tests: `tests/test_mcp.py` (each handler, error cases, an
    SDK stdio smoke test skipped without the extra); `uv run pytest` passes with and without it. README
    section added. Follow-up: 17b (public spec library lookups once `corpus convert` has real output).
19. `done 2026-11-24` **Diff: citation (provenance) drift.** Report a fact whose citation
    page or quote changed while its value did not, as *cosmetic* with a
    `provenance` note, so reviewers see when a re-extraction moved evidence
    (item 1 follow-up). Sharpened 2026-11-24:
    - Kind `provenance_changed`, severity *cosmetic*, with old and new `source:page`
      and quote. Compare only citations whose `source_id` matches on both sides. Between
      two different editions every page moves, so a changed source is not drift and is
      not reported.
    - **Opt-in** with `--provenance` (on `concord diff` and `diff_specs(...,
      provenance=False)`), because between broker versions the noise would bury the
      real changes. The use case is re-extracting the *same* PDF, e.g. after prompt
      tuning (26b onwards), to see where evidence moved.
    - Leave D9 classification unchanged. Without the flag the output is byte-identical
      to today's.
    Acceptance: tests for a moved page, a changed quote, a changed `source_id` (not
    reported), and flag off (no change from current output). Text and JSON both show
    it when on.
    Done (decision D29): `diff_specs(old, new, provenance=False)` and `concord diff --provenance`. A
    cosmetic `provenance_changed` change names the fact and shows old and new `source:page "quote"`,
    for citations to a source present on both sides; flag off leaves output byte-identical. Facts
    covered: strategies (including wire-value renames), parameters and enum values matched by name or
    wire value. Not covered: edits and renamed parameters. Tests in `tests/test_diff.py`.

## Phase A — research `[safe]`

13. `done 2026-11-07` `[safe]` **Corpus terms review.** Fetched the 25 non-repo sources into
    `corpus/cache/` and read their terms. 14 `ok`, 4 `restricted` (BofA: marked confidential;
    Cboe, LSEG, Proof: no copying) and their cached copies deleted, 7 `unreachable` (CQG
    technical parameters and Goldman: HTTP 403; FIXsim: proxy refusal; FIX Trading archive: 502;
    both Nasdaq Nordic PDFs and Integral: server errors). Follow-up: retry the unreachable ones
    in a later run; do not work around 403s. Wire tags (from keyword/number scan, not a read):
    carried by the three NYSE specs, `commanderfx-rules-of-engagement`, `saxo-algo-order-fix-tags`,
    both TT pages and `cqg-algo-engine-support`; prose-only: `saxotraderpro-algoguide`, WEX,
    Standard Chartered, Deltix. `proof-fix-spec` is now excluded, so the extraction item should
    start from `nyse-pillar-to-algo-fix`.
14. `done 2026-11-06` `[safe]` **Public algo spec catalogue** (25 of 25 catalogued: 10 on
    2026-11-04, 6 on 2026-11-05, 9 on 2026-11-06). Find more openly published broker/venue algo
    specs and record each in `corpus/sources.yaml`. Prefer documents that carry
    FIX wire tags; prose-only factsheets are weak test material.
    Acceptance: 25 entries and the YAML still parses.
    Done: 25 entries, all unique ids, all catalogued from search only (fetching is
    blocked, item 13). Follow-up: add sources only when they carry wire tags or form
    a version pair for diff tests.
15. `done 2026-11-05` `[safe]` **Competitive watch.** No PDF→FIXatdl/Orchestra
    converter found; see `docs/research/competitors.md`. Next check due 2026-12-05.

## Phase B — product surface (after Phase A)

16a. `done 2026-11-25` **Review screen, part 1: `concord review OUT_DIR` writes a read-only review page.** Added
    2026-11-25. Phase A's key-free work is done (item 19 was the last). Live extraction waits on the
    owner (STATUS 8), and every converted spec will then put items on a review list. The business
    plan says "uncertain output goes to review, never silently into the file", and accuracy is the
    product (§6). The review screen is how a human clears that list, so build it before the first
    live run produces one. It is also the most demoable thing left (the owner asked for a demo on
    2026-11-08).
    Do this:
    - Input: a `corpus convert` output folder, `corpus/out/<id>/` (25c), holding `spec.json`,
      `review.json` (the `ReviewItem` dicts plus lint entries) and `lint.json`, plus the
      source document. Add a `source_path` field to `review.json` or `spec.json` if it is not
      already recorded.
    - Output: `OUT_DIR/review/index.html`, a static page with no JS that works from `file://`
      and uses the shared `style.css` (item 23).
      - At the top: counts by kind (`unverified`, `conflict`, lint `error` / `warning`).
      - One card per item, side by side, stacking on narrow screens. On the left, the cited
        page's text (page N or the HTML section `locator`), read with the same
        `read_pdf`/`read_html` the verifier uses, with the quote highlighted (`<mark>`) where
        D10 folding finds it. If it is not found, say "quote not found on page N" and show
        the page. On the right, the fact (location `Strategy › Parameter`, the extracted
        value), the kind, and the reason message.
      - Escape every piece of document text, since it is untrusted.
    - It is read-only here. Accept and fix come in 16b. Each card gets a stable `id` (a hash of
      location, kind and page), so 16b can record decisions against it.
    Acceptance: an end-to-end test on the synthetic replay folder the 25c tests produce, with one
    unverified fact, one conflict and one lint error. Check the counts, one card each, the
    `<mark>` around a found quote, the "not found" text for a fabricated quote, the escaping of a
    `<script>` in page text, byte-identical output over two runs, and stable card ids.
    Done (decision D30): `concord review OUT_DIR [--source PATH]` and `concord.review`
    (`build_review`, `render_review`, `card_ids`) write `OUT_DIR/review/index.html` and `style.css`:
    counts by kind, one card per item (cited page left with `<mark>` on the quote, fact and reason
    right), lint warnings from `lint.json` as extra cards, stable card ids. `ReviewItem` gained
    `quotes` (the model's page and quote, written to `review.json` only when present) and `corpus
    convert` writes `source.json` (id, kind, path). Tests: `tests/test_review.py` (counts, `<mark>`,
    not-found text, `<script>` escaping, byte-identical reruns, stable ids, CLI and `--source`).
    Follow-up: 16b needs the card ids; quotes found only after hyphenation or typography folding are
    reported but not marked.
16b. `done 2026-11-26` (first half; server is 16c) **Review screen, part 2: accept / fix, recorded.** `concord review OUT_DIR --serve` runs a
    local stdlib `http.server` on 127.0.0.1 only. Each card gets **Accept** (keep the fact, recorded
    as human-verified, with reviewer and time) and **Reject** (drop it), with an optional corrected
    value. Decisions go to `OUT_DIR/decisions.json`, keyed by card id. `corpus convert --apply-
    decisions` rebuilds `spec.json`, FIXatdl, Orchestra and the site with them. A human-verified fact
    carries a `Citation`-like record of the reviewer's decision, so it is never "uncited". Record the
    model of human verification as a D-entry, which needs an IR field (additive, no version bump).
    Sharpened 2026-11-26:
    - IR: add a `review: Review | None` field to facts, with fields `decision` (accepted/
      rejected/corrected), `reviewer`, `at` (ISO date), `note` and `card_id`. A fact with
      an accepted review counts as cited on the site and in the library, with a visible
      "human-verified" label and no "uncited" marker.
    - Server safety: bind to 127.0.0.1 only. Create a random token at start-up, print it
      in the URL, and require it on every POST. Allow no path outside `OUT_DIR`. Decision
      writes are atomic (write a temp file, then rename). Stop with Ctrl-C.
    - The HTML is still no-JS-required: plain `<form method=post>` per card, so it also
      works in a phone browser over an SSH tunnel.
    Acceptance: the handler is tested directly (no sockets) for accept, reject and correct.
    Test that a bad token returns 403 and a path-traversal attempt returns 404, that
    `--apply-decisions` changes `spec.json` and drops a rejected fact, and that output is
    byte-identical over two applies. One smoke test runs the real server on an ephemeral
    port and makes one POST.
    Done (decision D31): IR `Review` on every fact (`decision`, `reviewer`, `at`, `note`, `card_id`;
    additive, no version bump); `concord.decisions` and `concord review OUT_DIR --apply-decisions`
    (exit 2 while cards are open or unapplied) apply `decisions.json` (accept, reject, correct with
    `corrections`) from `spec.extracted.json`, so reapplying is idempotent, and rewrite `spec.json`,
    `strategies.xml`, `orchestra.xml`, `site/` and `applied.json`. A reviewed fact shows
    "human-verified" on the site and counts as cited in the library. It is `review --apply-decisions`,
    not `corpus convert --apply-decisions` as first written: applying must not re-run extraction (a
    live model call that could change card ids). Tests: `tests/test_decisions.py`.
16c. `done 2026-11-27` **Review screen, part 3: Accept restores a dropped fact.** (Split 2026-11-27: restore
    first, because without it Accept on an `unverified` card does nothing, and that is the commonest
    card a live run will produce. The server is now 16d.)
    - `extract._filter_fragment` drops the fact in `reject()` and keeps only its quotes. Add an
      optional `fact` field to `ReviewItem` holding the dropped fact's IR JSON (the Strategy,
      Parameter or EnumPair dict as `ir` serialises it), written to `review.json` only when present
      so older files keep their shape (same pattern as `quotes`).
    - In `concord.decisions`, Accept or Correct on a card whose fact is absent restores it from
      `fact`: insert at its location (Parameter under its Strategy, EnumPair under its Parameter;
      a whole Strategy appended), record the `Review`, and keep the order deterministic (append at
      the end of the parent's list). If the parent is itself absent, leave the card unapplied with
      a reason naming the missing parent. Reject keeps the fact dropped. Cards with no `fact`
      (older review files) stay unapplied with today's message.
    - The restored fact's failed citations stay stripped; it counts as cited only through its
      `Review` (D31), so the site shows "human-verified", not a quote it could not find.
    Acceptance: synthetic fixture with one dropped Parameter and one dropped EnumPair. Accept
    restores each at the right place in `spec.json`, `strategies.xml` and `orchestra.xml`; Reject
    leaves them out; Correct restores with the corrected value; a dropped Parameter whose Strategy is
    also dropped stays unapplied with a clear reason; two applies give byte-identical output; an old
    `review.json` without `fact` still loads. No new dependency.
    Done (decision D32): `ReviewItem.fact` holds a dropped Strategy, Parameter, EnumValue or
    StrategyEdit as IR JSON with every `citations` list removed (written to `review.json` only when
    present). In `concord.decisions`, Accept or Correct on a card whose fact is absent restores it at
    the end of its parent's list and records the `Review`; Reject keeps it dropped; a missing parent
    is named in the unapplied reason; an older `review.json` without `fact` keeps the old message.
    Decisions apply parents before children (stable by review order). Tests in
    `tests/test_decisions.py`: extraction stores the fact, Accept and Correct restore in place, Reject,
    missing parent, an invalid correction, and restored facts in `spec.json`, `strategies.xml`,
    `orchestra.xml` and the site, byte-identical over two applies.
16d. `done 2026-11-28` **Review screen, part 4: the local server.** (Sharpened 2026-11-28.) The last piece
    of the review screen: today a reviewer must hand-edit `decisions.json`. After this, `concord
    review OUT_DIR --serve` opens the side-by-side page with buttons, and one click rebuilds the
    outputs. It is the first thing a design partner can use without a terminal editor.
    Do this:
    - Put the logic in a pure function, e.g. `review_server.handle(method, path, headers, body,
      *, root, token) -> (status, headers, body)`, and keep the `http.server` subclass a thin
      wrapper around it. Stdlib only, no new dependency.
    - Routes: `GET /?t=TOKEN` renders the page through `review.render_review` with a form per card
      (Accept, Reject, Correct with a value box, a reviewer field, and an optional note).
      `POST /decide` records one decision. `POST /apply` runs `decisions.apply_to_folder`. Both
      POSTs answer 303 to `/?t=TOKEN`, so a reload never re-submits. `GET /site/...` serves the
      rebuilt site read-only. Anything else is 404.
    - Writes reuse `decisions._atomic_write`. Stamp `at` in UTC ISO-8601 and keep the existing
      keys of `decisions.json` untouched, apart from the card being decided. The page shows the
      exit state of the last apply: how many applied, and which cards are still open.
    - Safety:
      - Bind 127.0.0.1 only, with port 0 by default, and print the URL with the token.
      - The token comes from `secrets.token_urlsafe(16)` and is compared with
        `hmac.compare_digest`. It must be on every request, the GETs included.
      - Return 400 unless the Host header is `127.0.0.1:PORT` or `localhost:PORT` (this guards
        against DNS rebinding).
      - Cap request bodies at 64 KiB (413 above that).
      - Resolve every served path and refuse it unless it sits inside `OUT_DIR` (404).
      - Return 400 for an unknown card id or decision, naming the field.
      - Ctrl-C stops the server cleanly.
    - The page needs no JavaScript: plain `<form method=post>`. Escape every value taken from the
      spec or the PDF.
    Acceptance:
    - `handle` is tested directly, with no sockets: accept, reject and correct each write the
      expected `decisions.json`; a missing or wrong token gives 403; a bad Host gives 400; a
      `../` path or a symlink out of `OUT_DIR` gives 404; an oversize body gives 413; an unknown
      card gives 400.
    - `POST /apply` changes `spec.json`, and a second apply is byte-identical.
    - One smoke test starts the real server on an ephemeral port in a thread, makes one GET and
      one POST with `urllib`, then shuts it down.
    Done (decision D33): `concord review OUT_DIR --serve [--port N]` and `concord.review_server`
    (`handle`, `make_server`, `serve`). `handle(method, target, headers, body, *, root, token, port,
    now)` is a pure function; the `http.server` class only reads the request and writes the answer.
    Routes `GET /`, `/style.css`, `/site/...`; `POST /decide`, `/apply`. Host check (400), token on
    every request (403), 64 KiB body cap (413), unknown card, decision, reviewer or field (400, names
    the field), 404 otherwise. Tests: `tests/test_review_server.py` (all of it through `handle`, plus
    one real-socket GET and POST). Follow-up: none required; a "restore dropped fact" hint on cards.
17b. `done 2026-11-29` **MCP server, part 2: ask across the spec library.** (Added 2026-11-29.) The review
    screen (16a–16d) is done. Until the key reaches the Worker (STATUS 8), the most valuable
    key-free work is the "publish, then converse" half of the free tier (business plan §6, §8).
    17a answers questions about one spec. An OMS engineer's real question spans brokers: "which
    of my brokers' VWAP strategies take a MaxPctVolume, and on which tag?" or "who uses custom
    tag 7xxx?". `concord library` folders already hold the specs (D27); this exposes them.
    Do this:
    - `concord mcp --library DIR` (optional, may repeat). Read every `spec.json` under DIR with
      its `lint.json` and `review.json` sidecars, reusing `library.entry_for`/`_read_list`. Load
      once at start-up; a malformed file is skipped and reported by `list_specs`, never fatal.
    - Four new read-only tools in `mcp_tools.py`, each a plain function tested without transport:
      - `list_specs()`: provider, title/version, strategy count, cited/total (`fact_counts`), open
        review count, and the spec's library-relative path, sorted as D27.
      - `find_parameter(query, strategy=None)`: case-insensitive match on parameter name or exact
        FIX tag (an int query means a tag). Return each hit with provider, strategy, wire value,
        tag, type, required, enum values, and its first citation (page and quote) or "human-verified".
        Cap at 200 hits with a `truncated` flag.
      - `compare_strategies(names)`: for a list of strategy names (case-insensitive, across
        providers), a parameter-by-provider matrix: which providers have the parameter, the
        tag each uses, and where tags or types disagree. Deterministic order.
      - `get_strategy(provider, name)`: the full strategy as IR JSON plus its citations.
    - Paths in results stay relative to the library root, and no tool accepts a path outside a
      `--library` root. With no `--library`, the new tools return a clear error saying how to
      start the server with one. No new dependency (the `mcp` extra already exists, D28).
    - README: one paragraph with an example question and the `claude mcp add` line with `--library`.
    Acceptance: a synthetic library of three providers written by the test, each with two
    strategies, including one shared parameter on different tags and one custom tag. Test that
    `find_parameter` by name and by tag finds the right hits; `compare_strategies` flags the
    tag disagreement; a malformed `spec.json` is skipped and listed; a `../` provider or path is
    refused; output is byte-identical over two calls; and one test goes through the MCP stdio
    transport, as 17a's does, for `list_specs`.
    Done (decision D34): `concord mcp --library DIR` (repeatable) loads every `spec.json` under DIR
    once, with `lint.json` and `review.json` beside it; unreadable files are skipped and listed.
    New module `concord.mcp_library` with `list_specs`, `find_parameter`, `compare_strategies`,
    `get_strategy` (plain functions, tested without transport). README section added. Tests:
    `tests/test_mcp_library.py` (three synthetic providers: name and tag search, tag disagreement,
    skipped file, `../` provider refused, no library, determinism, a symlink out skipped, stdio smoke
    test) and the 17a smoke test now expects eight tools. No new dependency.
39. `done 2026-12-16` **Suggest label-to-tag matches in a merge, and a person confirms them on the review screen.**
    (Added 2026-12-16.) D50: merging the Saxo guide into the Saxo table spec matched all 11 strategies
    but only 4 of 49 parameters. The guide uses screen labels ("Duration", "Limit Price", "Would
    Price"), and the table uses FIX field names (12103 AlgoStartTime, 12104 AlgoEndTime, 12100
    IWouldPrice). Today those 45 rows are `merge_unmatched` items a reviewer must pair by hand,
    with no help. Pairing UI labels with FIX fields is the step a trader-facing spec needs, and it
    is where Concord saves an FIX engineer the most time.
    Do this:
    - `concord merge ... --suggest` makes one model call per matched strategy (the existing
      `AnthropicBackend`, `CONCORD_ANTHROPIC_API_KEY`, capped through `--max-input-tokens`). Send
      the strategy's unmatched EXTRA parameters (label, description, quote) and its BASE
      parameters (tag, name, description). Ask for pairs with a one-line reason and a
      confidence, and allow "no match".
    - Never auto-apply. Each suggestion becomes a `merge_suggested` review card that shows both
      quotes, the reason and the confidence. **Accept** applies it as a normal D50 fill, with
      EXTRA's citation, through the existing `decisions.json` and `--apply-decisions` (D31).
      **Reject** leaves the row unmatched.
    - **Deterministic guards:** drop a suggestion that names a tag not in BASE's strategy, that
      pairs two EXTRA rows to one tag, or that pairs incompatible types (a Price label to an
      Int field). Record each dropped suggestion in `merge-report.html`.
    - Record the model responses (`--record`) so tests replay them. Without `--suggest`, behaviour
      is unchanged.
    Acceptance:
    - Replay test on synthetic BASE and EXTRA specs, written by the test, with recorded responses:
      a good pair becomes a card, accepting it fills the parameter with both citations, rejecting
      it keeps the row unmatched, and the three guard cases are dropped and reported.
    - No network in tests. Output is byte-identical over two runs.
    - Local check (not a test): run it live once on Saxo. Record in DECISIONS how many suggestions,
      how many the PM accepts in spot-check, the tokens and the cost.
    No new dependency.
    Done (D52): `concord merge --suggest`. Live on Saxo: 29 suggestions kept, 6 dropped, about $0.13.
    Follow-up: the review page shows no source text for a merged folder (it has two sources), so a
    reviewer sees both quotes on the card only; a two-source page loader would help.
40. `done 2026-12-17` **Saxo demo bundle: `concord demo saxo --out DIR` rebuilds the whole story offline in one
    command.** (Sharpened 2026-12-17.) Items 32, 36–37, 26b–26d and 39 each work on Saxo, but
    showing them means 6–8 commands and knowing where the cache and the recorded responses live. A
    first design-partner conversation needs one folder to open, plus a page that says what to look
    at. Saxo's two public documents carry no restrictive terms (`sources.yaml`), so the output can be
    shown (D47). The documents themselves are still never committed (hard rule 2).
    Do this:
    - `concord demo saxo --out DIR [--fetch]` runs, from `corpus/cache` and the recorded responses:
      1. tag page → table spec (items 32, 36, 37);
      2. prose guide → spec by **replay** of the D48/D49 recorded responses;
      3. merge with `--suggest` by **replay** of the D52 recorded responses;
      4. `--apply-decisions` with a small committed demo `decisions.json`, written by us and
         holding card ids only, that accepts 3 suggestions, so the "human-verified" state shows;
      5. FIXatdl, Orchestra, site, review page, merge report and a lint summary.
      Then write `DIR/index.html` as a landing page that links each step and names its numbers
      (strategies, parameters, cited share, suggestions, accepted, tokens and cost of the original
      live runs).
    - **No network and no key at demo time:** run it inside the D43 no-network guard. If the cache
      or the recordings are missing, print the exact commands to make them (`corpus fetch`, and
      the live runs with `--record`) and exit 2. `--fetch` may fetch only the two public pages,
      never the model.
    - `docs/demo.md`: a one-page walkthrough in plain words. Cover what the buyer sees at each
      link, what is cited and verified, what a person decided, and what Concord refused to guess
      (wire values not in the guide, unmatched labels). End with 3 questions to ask a prospect.
    Acceptance:
    - A test runs `concord demo` on a synthetic Saxo-shaped pair (written by the test) with
      synthetic recordings. All links on `index.html` resolve to written files, the numbers on
      the landing page match the step outputs, the no-network guard holds, and missing
      recordings give exit 2 with the commands.
    - Output is byte-identical over two runs.
    - Local check (not a test): run it on the real cache and record the landing-page numbers in
      DECISIONS.
    No new dependency.
    Done (D53): `concord demo saxo`. Follow-ups: 41 (table spec takes a standard tag's type from the FIX
    dictionary when the table states none: it would clear the 19 lint findings the demo shows) and a
    `--fetch` check on a clean machine.
42. `done 2026-12-18` **Windows works: UTF-8 everywhere, and CI on Windows with Python 3.14 (do before 41).**
    (Added 2026-12-18.) The owner runs Concord on Windows (PowerShell 5.1, CPython 3.14.3, via
    `uv`), and CI runs only Ubuntu with 3.11. The PM grep found **15** `read_text()`/`write_text()`
    calls with no `encoding=`. For example: `cli.py:102` loads `spec.json`, `extract.py:136` and
    `:220` read and write recorded responses, `review.py:254` and `review_server.py:60`. On Windows
    these default to cp1252, so any spec with a curly quote (`Req’d`, which D38 sees in real PDFs)
    mis-reads or raises `UnicodeDecodeError`.
    Do this:
    - Pass `encoding="utf-8"` to every text read and write in `src/` (also `open()` in text mode
      and `Path.open`).
    - Add a ruff rule or a tiny test that fails on a new call without it: ruff's `PLW1514`
      (`unspecified-encoding`) if available in the pinned ruff, else a test that greps `src/`.
    - CI: make `ci.yml` a matrix of `ubuntu-latest` with 3.11 and `windows-latest` with 3.14,
      same steps. Fix whatever breaks: path separators in expected output, `\r\n` in
      byte-identical checks (write with `newline="\n"` where outputs must be byte-identical),
      and `os.replace` versus open files in the atomic writes.
    - `docs/quickstart-roe.md`: add a short PowerShell block (clone or `git pull`, `uv run concord
      roe "<path>" --out out`, `start out\site\index.html`) and the tip "Shift + right-click,
      Copy as path".
    Acceptance:
    - CI is green on both legs.
    - A test writes a spec whose descriptions hold `’` and `é`, round-trips it through `load`,
      FIXatdl, Orchestra and site with `PYTHONUTF8=0`, and gets identical bytes.
    - The lint guard is in place. No new dependency (ruff is already a dev dependency).
    Done (D54): see DECISIONS. CI is green on `ubuntu-latest` 3.11 and `windows-latest` 3.14. Follow-up:
    none known; the owner should try the PowerShell block in `docs/quickstart-roe.md` on their machine.
56. `todo` **`concord app`: "Try a sample": every job on built-in synthetic files, one click each.**
    (Added 2027-01-02.) `concord app` now does six jobs:
    - convert an algo PDF or HTML;
    - convert rules of engagement;
    - combine one broker's several files;
    - table plus prose guide;
    - check a FIXatdl against its PDF;
    - doctor or diff of FIXatdl files.
    The owner has not yet run any of them. The honest first try at a desk must not need a broker
    document at all: hard rule 1 means nothing from a real spec comes back to us, and item 2 is still
    open. A sample button per job lets the owner (or a prospect in a demo) see every result page in a
    minute, offline, on files that we wrote. It is also the demo the owner asked for (2026-11-08), now
    inside the product.
    Do this:
    - Add `concord.samples`, a module of **synthetic** inputs built in code, with no third-party text.
      Move the builders the tests already use into it, and have the tests import from there (one
      fixture, many uses):
      - `tests/test_app_server.py:algo_pdf`;
      - `tests/test_diagnose.py:many_fields_pdf` and `prose_pdf`;
      - the item 50 one-strategy HTML builder;
      - the item 53 outline PDF builder;
      - `tests/fixtures/fixatdl/example_broker.xml` (ours), read via `importlib.resources`. Move it
        under `src/concord/samples/` and make sure the wheel includes it.
      Add what is missing:
      - a FIXatdl with 3 planted doctor findings;
      - a v1/v2 FIXatdl pair with one breaking and one non-breaking change;
      - a FIXatdl that mismatches `algo_pdf` in one enum value, for `check`.
      Every sample says in its own text "Synthetic sample written by Concord. Not a real broker
      specification."
    - In the app, add a **Samples** section under the two forms, with one button per job. Each is a
      POST to `/sample?t=...` with form field `job`, and runs the same code path as a real upload on the
      sample bytes.
      - The results are stored like any conversion, with `meta.json` `"sample": true`.
      - The index marks sample runs (for example "sample" after the name).
      - An unknown `job` gives 400.
    - `concord demo samples --out DIR` (beside `demo saxo`) writes every sample's result folder and one
      `index.html` linking them. The output is byte-identical over two runs. This gives the owner a
      folder to zip and show.
    - `docs/demo.md`: add a short "On your own PC, no documents needed" section. It says `uv run
      concord app`, then click any sample.
    Acceptance:
    - Via `handle`, each `job` gives a 303 to a result page, and the page shows the expected headline:
      - algo: 2 strategies;
      - RoE: fields and audit;
      - combine: per-file rows;
      - guide merge: a merge report with matched parameters;
      - check: 1 finding `enum_missing_in_atdl` (or whichever kind the planted change is);
      - doctor: 3 findings;
      - diff: 1 breaking and 1 other.
    - Every test that used the moved builders still passes unchanged in what it asserts.
    - `concord demo samples` is deterministic (two runs, same bytes), and no sample text contains a
      real broker's name. Add a test with a small deny-list of the corpus publishers' names.
    - Runs inside `no_network()`. No new dependency. Green on both CI legs.
55. `done 2027-01-01` **Prose outline, part 3: enum labels (done as a separate `enum_labels` list, no IR bump: D68).**
    (Added 2026-12-31 by the Worker, split from 54; D67 has the numbers.) Make `EnumValue.wire_value` optional (as D49
    did for strategies; bump `IR_VERSION` and add a DECISIONS entry, since it changes a field's meaning). Writers and
    lint skip a value with none. Then `read_outline` keeps the `Low:`/`Medium:` sub-lists as labelled values (today
    they stay in the parameter's description), and merge matches them, case-insensitively, to the table's enum values
    (Saxo's `848` has LOW, MEDIUM, HIGH in its description). Acceptance: the synthetic guide's enum sub-list gives
    labelled values with no wire value; merged, the table's values get the labels; a spec with a value lacking a wire
    value still writes FIXatdl and Orchestra without it; no new dependency; green on both CI legs.
    Done (D68): see DECISIONS. Follow-up: none known. `concord diff` does not compare `enum_labels` yet.
54. `done 2026-12-31` (rules and app upload; enum labels are 55) **Prose outline, part 2: enum labels, table-plus-prose upload in the app, and a better parameter match.**
    (Added 2026-12-30 by the Worker, split from 53; D66 has the numbers.)
    - Make `EnumValue.wire_value` optional (as D49 did for strategies). That changes a field's meaning, so bump
      `IR_VERSION` and add a DECISIONS entry (CLAUDE.md conventions). Writers and lint skip a value with none; then
      `read_outline` keeps `Low:`/`Medium:` sub-lists as labelled values, and merge matches them to the table's enum
      descriptions.
    - Parameter matching on the Saxo pair is 4 of 41. **PM analysis 2026-12-31** (outline vs
      `saxo-algo-order-fix-tags` table spec, per matched strategy) found four kinds of miss, and three
      have a safe deterministic rule. Apply the rules in this order, only within one matched strategy,
      and only when the match is unique. Record `matched_by` on each match in the merge report:
      1. **Normalized equal:** lowercase, letters only. `I Would Price` = `IWouldPrice`. (Probably
         already one of the 4.)
      2. **Composite name:** split the outline name on ` / `, ` and/or `, ` or `, then share the
         trailing words, so `Start / End Time` gives `Start Time` + `End Time`, and `In Open / In Close
         Auction` gives `In Open Auction` + `In Close Auction`. Match each part by rule 3. One outline
         parameter then fills two table parameters (`AlgoStartTime` 12103 + `AlgoEndTime` 12104;
         `AlgoInOpen` 12106 + `AlgoInClose` 12107). Both get the required flag and the citation.
      3. **Token subset:** split the table name on camel case, drop a leading `Algo`, and match when
         those tokens are a subset of the outline's tokens. So `ParticipationRate` matches `Max
         Participation Rate`. If two table parameters would match, match neither.
      4. **Description names it:** the table parameter's description contains the outline name as
         whole words. So `Urgency` matches `848 TargetStrategyParameters` ("Expresses urgency with
         which order is to be executed 'LOW', 'MEDIUM', 'HIGH'"). The urgency sub-list (Low, Medium,
         High) then labels 848's enum values LOW, MEDIUM and HIGH, case-insensitively.
      Leave to `--suggest` (not deterministic): `Display Quantity` vs `MaxFloor` 111, whose
      description says "quantity ... to be shown". `Limit Price` and `Duration` have no table
      parameter in any Saxo strategy (they are Price 44 and TimeInForce 59, which the table lists
      only as order fields), so they stay review items. That is correct, not a miss.
      Expected on Saxo: about 18 of the 41 outline parameters match (Implementation Shortfall 5 names
      covering 7 table params, TWAP/VWAP/With Volume 4 each, Liquidity Seeking 1). Record the real
      number. The D52 suggestion tests must not change.
    - App: algo mode with a table file plus a prose PDF runs tables on the table, outline on the prose, then merge,
      and shows the merge report.
    Acceptance: as 53's remaining bullets; no new dependency; green on both CI legs.
53. `done 2026-12-30` (part 1; rest is 54) **Prose guides, offline: read a strategy outline ("Parameters:" lists) and merge it onto a table spec.**
    (Added 2026-12-30.) The PM re-checked the remaining public algo sources:
    - `wex-dynamic-algorithms`: the cached page is a JS shell whose FIX tables load later (0 tag
      numbers in the text), so it is not fixable offline. Leave it.
    - `cqg-algo-engine-support`: an index page.
    The real gap left is **prose guides**. Today they need live extraction, which sends text to
    Anthropic, so a desk under NDA cannot use it. But the public SaxoTraderPRO guide
    (`saxotraderpro-algoguide`, 12 pages) is regular. The PM's probe with `pypdf`:
    - pages 2-12 hold one strategy each;
    - the strategy name is the first line after the running header ("Dark", "Iceberg", "TWAP (time
      weighted average price)", and so on);
    - each page has exactly one `Parameters:` block of `- Name (mandatory|optional ...)` bullets;
    - enum values follow as `o Low:` / `o Medium:` sub-bullets;
    - and 11 of the 20 strategies in Saxo's table spec carry the same names.
    That is the half of a spec that the tables lack: which parameters are mandatory, labels, and
    descriptions. It needs no model.
    Do this:
    - Add `concord.outline.read_outline(pages, source_id) -> AlgoSpec`:
      - **Strategy:** a heading line followed (on the same page) by a `Parameters:` line. The name is
        the heading text.
      - **Parameter:** a bullet (`-`, `•`, `–`) under `Parameters:` matching `Name (mandatory|required|
        optional[, note])`. `required` is true for mandatory/required. A bullet with no marker gets
        `required=False` plus a review item.
      - **Enum labels:** sub-bullets (`o`, `◦`, indented `-`) of the form `Label:` or `Label -` under a
        parameter. Set label only, with `wire_value=None` (26c: no invented wire values).
      - Every strategy, parameter and enum gets a `Citation` (page plus the verbatim line).
      - Parameters have no `fix_tag` and type `String`, and each gets one review item, "tag and type
        come from a table spec": the outline is meant to be merged.
    - Diagnosis (item 44): when the verdict would be `looks_like_prose` and `read_outline` finds 2 or
      more strategies, the verdict is `outline`. The message says "Found N strategies and their
      parameters in prose. Tags and wire values need the broker's tag table: merge with it (`concord
      merge`) or add it to the same upload."
    - Merge: `concord merge TABLE_SPEC OUTLINE_SPEC` (existing, offline name matching, D52 without
      `--suggest`) must carry `required`, descriptions and enum labels onto matched parameters. Enum
      labels match by the label text against the table's enum descriptions. Fix whatever the existing
      matcher misses for names like "TWAP (time weighted average price)" versus `TWAP`: strip
      parentheticals and compare normalized forms. Do not weaken the matcher.
    - App: an algo-mode upload of a table file plus a prose PDF runs tables on the table file, outline
      on the prose, then merge, and shows the merge report. A single prose PDF shows the outline result
      with the `outline` message.
    Acceptance:
    - A synthetic prose PDF (built like `tests/test_diagnose.py:prose_pdf`) with 3 strategies,
      mandatory and optional bullets, a bullet with no marker, and one enum sub-list gives exactly
      those facts, each cited to the right page and line, with no wire values and no tags.
    - Merged onto a matching synthetic table spec: required flags and labels land, tags and types come
      from the table, and unmatched outline facts become review items.
    - Existing tests and the Saxo demo bytes are unchanged, unless the demo opts in.
    - Local check (not a test): on `saxotraderpro-algoguide`, record in the DECISIONS entry:
      - strategy and parameter counts (the PM expects 11 strategies);
      - how many merge onto the Saxo table spec (`saxo-algo-order-fix-tags`) with no model call;
      - and the D52 count for comparison (27 of 29 good with the model).
    - No new dependency. Green on both CI legs.
52. `done 2026-12-29` **Polish from 51: a tag removed in later FIX versions is a warning, not an error; single HTML upload; broker name.**
    (Added 2026-12-29.) Three follow-ups from D64, all of which a desk would hit on its first real use.
    (a) **A false error.** `concord doctor` (and `lint`) gives an *error* on the combined Deltix FIXatdl
    because tag 76 is unknown. The PM checked the pinned dictionaries:
    - `OrchestraFIX42.xml` defines `76 ExecBroker` (String, added FIX.2.7).
    - `OrchestraFIX44.xml` and `OrchestraFIXLatest.xml` do not define it at all: it was removed.
    - Separately, FIX.Latest marks 264 fields with a `deprecated="FIX.x"` attribute, which we do not
      read today.
    A desk told "error" about a legal tag in a broker's file stops trusting the tool. Do this:
    - In `fixdict`, read `deprecated` onto `DictField` (new optional field).
    - In `lint_spec`, when a standard tag (under 5000) is not in the chosen dictionary:
      - look it up in the other bundled dictionaries (4.4, then 4.2) when their files are present;
      - if found, emit a **warning** of kind `removed_in_later_version`, for example "tag 76
        ExecBroker is defined in FIX 4.2 but not in FIX Latest";
      - if it is in none of them, it is an error, as today.
    - When the chosen dictionary marks a field `deprecated`, emit a warning of kind `deprecated`.
    - `doctor` passes these warnings through, so the combined Deltix FIXatdl gives 0 errors.
    (b) **Single HTML upload.** The app's algo-mode input accepts `.html`, but one HTML file is refused as
    "not a PDF", while several HTML files work. Route a single file by its sniffed type:
    - `%PDF-` goes to the PDF path;
    - `<!doctype html` or `<html` (case-insensitive, after BOM/whitespace) goes to the HTML table path,
      the same as `tables` on an `.html` file;
    - anything else is a 400 that names both accepted types. RoE mode stays PDF only.
    (c) **Broker name.** The combined spec is named "combined". Add an optional "Broker or spec name"
    text field to the algo form. Use it for the spec name and the folder slug (D56 slug rules), and
    fall back to the first file's stem.
    Acceptance:
    - Lint: with all three dictionaries present (test fixtures: a tiny synthetic Orchestra XML per
      version, as the existing fixdict tests build them), a tag present only in "4.2" gives the
      warning, not an error. A tag in none gives an error. A `deprecated` field gives the warning.
      With only the Latest file present, the behaviour is unchanged.
    - App via `handle`:
      - a single synthetic HTML table page in algo mode converts, the same as `tables` on it, byte
        for byte;
      - a `.txt` upload gives 400;
      - a three-file upload with name "Acme Algos" lands in `acme-algos-1` with spec name "Acme
        Algos".
    - Local check (not a test): re-run the D64 Deltix combine and `doctor`. Expected: 0 errors, and a
      warning for tag 76. Record it in the DECISIONS entry.
    - No new dependency. Green on both CI legs.
    Done (D65): see DECISIONS. Follow-up: none known; `concord diff` and the site could show the new finding
    kinds, but nothing needs them yet.
51. `done 2026-12-28` **One broker, many files: combine one-strategy documents into one spec (`concord combine`, app multi-upload).**
    (Added 2026-12-28.) Item 50 reads a one-strategy page. A broker that publishes that way publishes
    a *suite*, and the desk wants one spec (one FIXatdl) for the broker. The PM ran item 50's path over
    all 12 public Deltix Ember algo pages (`https://ember.deltixlab.com/docs/algos/<name>/`). 5 convert,
    each with identifier tag 76:
    - ICEBERG: 6 params
    - PVOL: 8 params
    - SOR: 2 params
    - TWAP: 12 params
    - VWAP: 11 params
    The other 7 (`mmsim`, `nor`, `rfq`, `rfqr`, `sim`, `simulator`, `xor`) have no strategy tables
    (simulators, RFQ) and correctly give 0. Today each converted page is a separate spec, so there is no
    way to get one Deltix FIXatdl.
    Do this:
    - PM side (done in this commit): `corpus/sources.yaml` entry `deltix-ember-algos` now lists the
      suite's page URLs.
    - Add `concord.combine.combine_specs(specs: list[AlgoSpec], *, name: str) -> CombineResult`. It is
      pure and deterministic:
      - Output order: strategies sorted by wire value, then name. Input order must not change the
        bytes.
      - `sources` is the union of the inputs' `SourceDocument`s, by id. Every citation keeps its own
        `source_id`, so each fact still points at its own page.
      - All inputs must share one `strategy_identifier_tag`. If they do not, stop with an error that
        names each file and its tag.
      - An empty input spec (0 strategies) is skipped with a note, not an error.
      - Two inputs giving the same wire value form a conflict. If the strategies are identical apart
        from citations, merge them and keep both citations. Otherwise keep the first by sorted source
        id, and add a review item at `Strategy[@name='X']` naming both sources and the differing fields.
        Never pick silently.
    - CLI: `concord combine SPEC_OR_FOLDER... --name NAME --out DIR`.
      - Each input is a `spec.json` or a conversion folder (`<dir>/spec.json`).
      - Write the combined folder with the same writer as `tables --to spec` (`spec_folder`): spec,
        FIXatdl, Orchestra, site and review.
      - Also allow `concord tables A B C --to spec --out DIR`, with `--source-id` a prefix
        (`<prefix>-<n>`, or the slug of each file name). It converts each file, then combines.
    - In `concord app`, the algo mode accepts several PDF/HTML files in one upload (`multiple` on the
      input). With more than one file:
      - each is stored as `source-<n>.<ext>`;
      - the combined spec is the result;
      - the result page lists each file with its strategy count and verdict (item 44), so a file that
        gave 0 is visible.
      - The cap applies to the total.
    Acceptance:
    - Three synthetic one-strategy fixtures (item 50's builder): A, B, and C, where C has the same
      wire value as A but a different parameter. Combining gives 2 strategies plus one review item
      naming both sources and the parameter.
    - The output is byte-identical for any input order.
    - Mixed identifier tags give an error naming each file and its tag.
    - An empty input is skipped with a note.
    - Every citation in the output resolves to one of the listed `sources`.
    - App test via `handle`: a three-file upload gives the combined result page with per-file rows.
      A single-file upload behaves exactly as before.
    - Local check (not a test): combine the 12 Deltix pages and record the result in the DECISIONS
      entry. Expected: 5 strategies with identifier tag 76, and 7 inputs skipped as empty. `concord
      doctor` on the combined FIXatdl gives no errors.
    - No new dependency. Green on both CI legs.
    Done (D64): see DECISIONS. Check on the 12 public pages: 5 strategies, 39 parameters, tag 76, 7 empty inputs
    skipped, same bytes in any order. Follow-ups: (a) `concord doctor` gives 1 error on the combined FIXatdl,
    because tag 76 is retired in FIX.Latest but defined in 4.4; the lint of the identifier tag should check older
    dictionaries and warn, not error, for a retired tag. (b) The app's file input now accepts HTML, but a single
    HTML upload is still refused as "not a PDF"; a single HTML page needs the same path as several files.
    (c) The app names the combined spec "combined"; ask for a broker name on the form.
50. `done 2026-12-27` **Table spec: read a one-strategy document (one page or PDF per algo), offline.**
    (Added 2026-12-27.) The PM ran the offline path (`tables --to spec`, which the app's algo mode calls)
    over every reachable public algo source in the corpus. **Only 1 of 4 converts:**
    - `saxo-algo-order-fix-tags`: 20 strategies, 124 parameters.
    - `deltix-ember-algos`: 0. The diagnosis wrongly says "looks like rules of engagement".
    - `wex-dynamic-algorithms`: 0. Prose, correctly diagnosed.
    - `cqg-algo-engine-support`: 0. An 8 KB index page with no tables.
    Deltix shows a common broker layout that we miss: **one document per strategy**.
    - The page title is the strategy ("VWAP Algorithm").
    - A "standard order parameters" table pins the identifier as a fixed value in a row's comment:
      `76 | BrokerID | String | Y | N | "VWAP" (Deployment key of algo strategy)`.
    - A second table lists the strategy's own custom tags (6002-7002, with type, Req'd and
      Modifiable).
    `_identifier()` (`tables_spec.py:93`) only accepts an identifier table with codes (tag 847, or a
    `*Strategy*` custom tag with values), so this layout gives nothing. Many brokers publish one PDF per
    algo, so the owner's own specs likely look like this too.
    Do this:
    - In `build_algo_spec`, when `_identifier()` finds nothing, try `_single_strategy(facts)`:
      - **Identifier row:** a row with tag 847, or a standard tag whose description names the
        algo/strategy ("strategy", "algo", "deployment key"). Its description must hold exactly one
        quoted literal (`"VWAP"` or `'VWAP'`). If there are zero or several literals, do not guess.
        - Set `strategy_identifier_tag` to that row's tag.
        - The strategy's `wire_value` and `name` are the literal.
        - Its citation is that row's own quote.
      - **Parameters:** every custom-tag row (tag 5000 or above) in the document, built with the
        existing `_parameter` (types from the table, else the dictionary, item 41). Standard-tag rows
        are not strategy parameters: list them in one review item, so nothing is dropped silently.
      - **No identifier literal but custom tags present:** still build one strategy, named from the
        document title (`<title>`/first `h1`, or the PDF's first line of large text if `pdf.py` exposes
        it; otherwise the source id).
        - Set `wire_value=None` and add a review item "no wire value stated" (D41 / 26c: no invented
          wire values).
        - Cite the title.
    - The diagnosis (item 44) then says `ok` for these. Check that `looks_like_roe` still fires for the
      NYSE algo-routing PDF (it has no custom-tag strategy table). If both rules could fire, the
      one-strategy rule wins only when it found an identifier literal.
    Acceptance:
    - A synthetic one-strategy fixture (HTML is fine, built the way the existing table fixtures are)
      in the Deltix layout gives 1 strategy, identifier tag 76, `wire_value` "VWAP", its custom params
      with types and required flags, and a review item listing the standard rows.
    - The same fixture with the literal removed gives `wire_value` None plus the review item.
    - A row with two literals does not set the identifier.
    - Every existing table-spec test, and the Saxo demo output, is byte-identical (the new path runs
      only when `_identifier()` finds nothing).
    - Local check (not a test): `deltix-ember-algos` gives 1 strategy (VWAP, tag 76, 11 custom
      params), and the NYSE algo-routing PDF still says `looks_like_roe`. Record both in the DECISIONS
      entry.
    - No new dependency. Green on both CI legs.
    Done (D63).
49. `done 2026-12-26` **Fix: `no_network()` is not thread-safe, and `concord app` runs one thread per request.**
    (Added 2026-12-26, PM code read.) `roe_kit.no_network()` saves the current socket functions on
    entry and puts them back on exit. `app_server.make_server` returns a `ThreadingHTTPServer`, and
    each conversion (`app_server.py:192` and `:310`) runs inside `no_network()` on its own thread,
    with no lock. Two overlapping conversions are enough to trigger it (a double-click on Convert, or
    two tabs):
    - A enters and saves the real functions.
    - B enters and saves A's `_blocked` as "the original".
    - A exits and restores the real functions, **so B now converts with no network block** (the D43
      promise is silently broken).
    - B exits and restores `_blocked`, so the network is blocked for the rest of the process.
    Do this:
    - Make `no_network()` safe across threads and nesting:
      - a module-level `threading.Lock` and an entry count;
      - the first entry saves the real functions and installs the block;
      - the last exit restores them;
      - nested or overlapping entries only change the count.
    - In `app_server`, run conversions one at a time behind a lock. A request that arrives while one is
      running waits for it (simplest, and the browser shows it loading). Do not reject it.
    - While there: add a "Back to all conversions" link on the app's result pages (the D56 follow-up).
    Acceptance:
    - Two threads enter `no_network()` with overlapping lifetimes (use `threading.Barrier` or Events to
      force the A-enter, B-enter, A-exit, B-exit order):
      - `socket.create_connection` raises `NetworkBlockedError` inside B after A has exited;
      - after both exit, every patched function `is` the original.
    - Nested use in one thread restores the originals once, at the outer exit.
    - Two concurrent POSTs to the real server (as in `test_the_real_server_accepts_one_upload`) both
      succeed, into `-1` and `-2`. Afterwards `socket.socket.connect is` the original.
    - No new dependency. Green on both CI legs.
    Done (D62).
48. `done 2026-12-25` **`concord app`: FIXatdl files with no PDF. Health-check one, or compare two versions.**
    (Added 2026-12-25.) Items 46 and 47 gave the desk two FIXatdl jobs, and one of them (`doctor`) is
    command-line only. The third common desk job is "the broker sent v2 of their FIXatdl: what changed,
    and does anything break our tickets?" `concord diff` already does this on two FIXatdl files (`cli._load`
    reads FIXatdl; `diff_specs` labels each change breaking or not). It prints text or JSON, and has no
    page and no app entry. The owner reaches Concord through `concord app` (D56), so these belong there.
    Do this:
    - Add a page writer, `concord.diff_html.render_diff(report, old_name, new_name) -> str`:
      - shared `style.css`, no JS;
      - a summary count by severity at the top, breaking first;
      - one row per change: location, kind, old value, new value.
      `--provenance` rows are not needed here, because FIXatdl has no citations.
    - `concord diff OLD NEW --out DIR` also writes `diff.json` and `diff.html`. The text output is
      unchanged.
    - In `concord app`, add a second form below the PDF form, headed **FIXatdl files (no PDF)**, with
      two choices:
      - **Health-check a FIXatdl**: one `.xml` file. Run `doctor_file`; the result page is
        `doctor.html`.
      - **Compare two versions**: two `.xml` files, old and new. The result page is `diff.html`.
    - Uploads follow the D56 rules:
      - size cap and token-in-URL for POST;
      - the raw name is checked;
      - the content must start with `<?xml` or `<` after an optional BOM and whitespace (otherwise
        400);
      - parse with the hardened reader inside `no_network()`;
      - store under `root/<slug>-<n>/` with `meta.json` (`kind`: `doctor` or `diff`).
    - A parse failure is a doctor finding (D60) or, for diff, a 500 page naming the file and the
      reader's location, and the server keeps serving.
    - The app index lists these runs with their kind and a one-line summary: "3 errors, 5 warnings" or
      "2 breaking, 4 other".
    Acceptance (tests via `handle`, with no sockets):
    - Doctor on a faulty synthetic FIXatdl gives a page listing its planted finding.
    - Diff of the synthetic FIXatdl against a copy changed in code (one enum value removed, one
      optional parameter added) gives one breaking and one non-breaking row.
    - A non-XML upload gives 400. An XXE attempt is refused with no fetch.
    - `concord diff --out` writes both files, and two runs give the same bytes.
    - Index entries show the summaries.
    - No new dependency. Green on both CI legs.
    Done (D61).
47. `done 2026-12-24` **`concord doctor`: health-check a folder of broker FIXatdl files, offline, with no PDF needed.**
    (Added 2026-12-24.) Item 46 checks a FIXatdl against its PDF. The PM searched on 2026-12-24 and found
    no public broker FIXatdl/PDF pair; brokers hand their files to clients directly. A desk, though,
    already holds a folder of broker FIXatdl files, often with no current PDF next to them. The first
    question it has is "will these load and behave in my OMS?" That can be answered from the files alone.
    Concord already has the pieces:
    - the hardened reader, which collects `warnings` (for example a control bound to an unknown
      parameter);
    - `lint_spec` against the FIX dictionary (now found by default, item 45);
    - optional XSD validation (`CONCORD_FIXATDL_XSD_DIR`, D7: fetched, never committed).
    Do this:
    - `concord.doctor.doctor_file(path) -> DoctorReport`. Each finding has a `severity` (error or
      warning), a `kind`, a location (`Strategy[@name='X']/Parameter[@name='Y']`) and a message saying
      what was expected. Report every check below as a finding, never as an exception:
      - parse failure (with the reader's location);
      - XSD errors when `CONCORD_FIXATDL_XSD_DIR` is set (otherwise one note: "schema not checked");
      - the reader's warnings;
      - two parameters in one strategy on the same `fixTag`;
      - two strategies with the same wire value;
      - duplicate `wireValue` or `enumID` in one parameter's enum;
      - `minValue` greater than `maxValue`;
      - a default (or `constValue`) outside the enum, outside min/max, or not parseable as the type;
      - a required parameter with no control in the layout and no `constValue` (the trader cannot
        set it);
      - a StrategyEdit or StateRule that refers to a parameter or control that does not exist;
      - a custom tag under 5000 (lint already flags standard tags, so reuse it, do not duplicate);
      - and `lint_spec` findings, passed through with their own kinds.
    - CLI: `concord doctor PATH... [--out DIR] [--format text|json]`.
      - A path may be a file or a folder (`*.xml`, not recursive).
      - Exit 0 when there are no errors, 1 when there are errors, 2 when a path is unreadable.
      - Text output is one line per finding, grouped by file, with a count per file at the end.
      - `--out` writes `doctor.json` and `doctor.html` (shared `style.css`, no JS). The page has one
        table per file and a summary at the top: files, errors, warnings, strategies, parameters.
    - Runs inside `no_network()`. Leave the `concord app` hook for a follow-up.
    Acceptance:
    - One small synthetic FIXatdl fixture per check above (or one fixture mutated in code, preferred).
      Each gives exactly its finding at the right location.
    - A clean file (the writer's output for the existing synthetic spec) gives no errors.
    - Malformed XML and an XXE attempt each give a parse-failure finding, not a crash and not a fetch.
    - A folder run over a clean file, a faulty file and a non-XML file gives the right counts and exit 1.
    - Local check (not a test): run it on the public FIXatdl fixtures already in `corpus/sources.yaml`
      (`atdl4j-test-examples`, `fixportal-fixatdl-fixtures`, fetched into `corpus/cache`) and record the
      counts and any real defects in the DECISIONS entry. The deliberate negatives must be flagged.
    - No new dependency. Green on both CI legs.
    Done (D60). Follow-up: a `concord app` hook (upload a FIXatdl, see the findings); run the XSD check in CI
    when the XSD license is confirmed (STATUS 6).
46. `done 2026-12-23` **`concord check`: does a broker's FIXatdl match its own PDF? Offline, with page citations.**
    (Added 2026-12-23.) Items 43-45 made the offline converter easy to run on a desk PC. The next desk job
    it can do is the one the business plan sells: "verified". When a broker ships an algo FIXatdl file
    and a PDF, the desk loads the FIXatdl into its OMS and trusts that it matches the PDF. Often it
    doesn't (a missing enum value, a different tag, a parameter the PDF calls required). Concord already
    reads FIXatdl (`convert`), converts the PDF (`tables --to spec`), and diffs two specs (`diff_specs`).
    What is missing is the framing and the report: `diff` speaks of "old/new" and "breaking", while a
    check says "the FIXatdl says X; the PDF says Y (page N, quote)".
    Do this:
    - `concord.check.check_specs(atdl: AlgoSpec, doc: AlgoSpec) -> CheckReport`:
      - Reuse `diff_specs`'s matching (strategies by wire value, then name; parameters by tag, then
        name), refactored into a shared helper if needed. Do not copy it.
      - Each finding has a `kind`, one of:
        - `missing_in_atdl`: the PDF has a strategy or parameter the FIXatdl lacks;
        - `extra_in_atdl`: the reverse;
        - `tag_differs`, `type_differs`, `required_differs`;
        - `enum_missing_in_atdl`, `enum_extra_in_atdl`: a value present on one side only;
        - `wire_value_differs`.
      - Each finding also carries the `Strategy[@name='X']/Parameter[@name='Y']` location, the FIXatdl
        value, the PDF value, and the PDF side's `Citation` (page and quote) when it has one.
      - A PDF-side fact with no citation is never reported as a mismatch. It goes to `unverified`.
    - CLI: `concord check FIXATDL PDF [--out DIR] [--format text|json]`.
      - The PDF side runs the same code as `tables --to spec` inside `no_network()`.
      - Exit 0 when there are no findings, 1 when there are findings, 2 on an error.
      - `--out` writes `check.json` and a small `check.html` page (shared `style.css`, no JS). It has
        one row per finding, its PDF page and quote, and a summary count by kind at the top.
      - When the PDF diagnosis (item 44) is not `ok`, say so and stop with exit 2. Do not report
        "everything is missing".
    - `concord app`: add a third choice, **Check a FIXatdl against this PDF**, with a second file input
      (`.xml`).
      - The FIXatdl is parsed by the existing hardened reader (no entities, no network).
      - The cap and name checks are as for the PDF.
      - The result page is `check.html`.
    Acceptance:
    - Build a FIXatdl from the existing synthetic table fixture's spec (the writer), then change it in
      code with one case per `kind`. Each case gives exactly that finding, with the right location and
      PDF page.
    - The unmodified round trip gives no findings (exit 0).
    - An uncited PDF fact goes to `unverified`, not to findings.
    - App test via `handle`: two-file upload gives a page listing the planted finding; a non-XML second
      file gives 400.
    - Local check (not a test): the Saxo table spec (`concord demo saxo`) against its own FIXatdl output
      gives no findings. Record that and one planted change in the DECISIONS entry.
    - No new dependency. Green on both CI legs.
    Done (D59). Follow-up: compare a FIXatdl with a prose guide's live-extracted spec (same check, the
    document side comes from `extract`); and optionally compare labels and defaults.
44. `done 2026-12-21` **`concord app`: explain an empty result, and offer the other mode with one click.**
    (Added 2026-12-21.) The PM ran the offline algo path (`tables --to spec`, which the app's **Broker
    algo spec** mode calls) on two public algo PDFs in the corpus. Both gave **0 strategies, 0
    parameters**, and the only explanation is one review item, `no_identifier`:
    - `nyse-pillar-to-algo-fix`: 102 fields from 22 tables. It is really a rules-of-engagement
      document (TargetStrategy 20046 is passed through, there is no strategy catalogue), so
      **Rules of engagement** mode is the right one.
    - `saxotraderpro-algoguide`: a prose guide with no field tables. The offline path cannot read
      it, and only live extraction (item 26b) can.
    The owner is about to try `concord app` on real broker specs, and those will often look like one
    of these two. An empty page with no reason reads as "it doesn't work". Nothing from those runs
    may come back to us (hard rule 1), so the page itself has to explain the result.
    Do this:
    - Add a small pure function, `diagnose(...)`, that returns a `Diagnosis` and writes it to
      `diagnosis.json` in the conversion folder. It records:
      - `pages`, `tables` and `fields` (counts the table extractor already has);
      - `strategy_table`: whether a strategy identifier table was found;
      - `strategies` and `parameters`;
      - `verdict`, one of `ok`, `looks_like_roe`, `looks_like_prose` or `nothing_found`.
      Rules, as constants with a comment saying they are first guesses:
      - `ok`: at least one strategy.
      - `looks_like_roe`: algo mode, 0 strategies, at least 20 fields.
      - `looks_like_prose`: under 3 tables and at least 2 pages with over 1,500 characters of text.
      - `nothing_found`: everything else. For an image-only PDF the text is empty, so the page says
        the PDF has no text layer and Concord does not do OCR.
    - The result: the app shows the diagnosis at the top of the converted site's index (or on an app
      page that wraps it, whichever is simpler), in plain words, for example:
      - "No strategy table found. This PDF has 102 FIX fields in 22 tables, so it looks like a rules
        of engagement document. [Convert again as rules of engagement]"
      - "This looks like a prose guide. The offline converter reads field tables. Prose needs live
        extraction, which sends the text to Anthropic under your own API key. Check your firm's
        policy before you use it on any document you received under NDA."
    - Add `POST /reconvert?t=...` with a form field `folder` and the other `kind`. It converts the
      saved `source.pdf` again into a new `<slug>-<n>` folder (no re-upload). Name checks are the same
      as for upload, and the folder must be an existing conversion folder under `root`.
    - The app index lists each conversion with its verdict.
    - CLI parity: `concord tables --to spec` and `concord roe` print the same one-line verdict to
      stderr when it is not `ok`.
    Acceptance:
    - Unit tests give `diagnose` one case per verdict.
    - App tests via `handle`, with synthetic fixtures built with the helpers the existing tests use:
      - the RoE fixture in algo mode gives `looks_like_roe`;
      - a text-only synthetic PDF gives `looks_like_prose`;
      - `/reconvert` from that folder to `roe` gives a new folder whose `spec`/`roe` output equals
        `concord roe` on the same file, byte for byte;
      - a bad `folder` (traversal, unknown) gives 400.
    - Local check (not a test): run both public PDFs above and record the verdicts in the DECISIONS
      entry. Expected: `looks_like_roe` and `looks_like_prose`.
    - No new dependency. Green on both CI legs.
    Done (D57). Follow-up: the verdict rules are first guesses on two documents; tune them with more
    real PDFs the owner reports back (counts only, never content).
45. `done 2026-12-22` **`concord dict fetch`: get the FIX dictionary once, so the app and `roe` use it by default.**
    (Added 2026-12-21.) Without the FIX Orchestra dictionary, the table spec leaves types as String
    and the audit skips the name and type checks. Today the fix is a five-step `git` command (see the
    note `tables` prints). On the owner's Windows work PC that is enough friction that it will be
    skipped.
    Do this:
    - `concord dict fetch [--dir DIR]` downloads only the three files the code reads
      (`OrchestraFIXLatest.xml`, `OrchestraFIX44.xml`, `OrchestraFIX42.xml`). It uses
      raw.githubusercontent.com at the commit pinned in `corpus/sources.yaml`
      (`fix-orchestra-dictionaries`).
      - Check each file's SHA-256 against constants in code. Record the hashes when you build it.
      - Write atomically.
      - This is the only command here that uses the network, and it says so in its help.
    - Default dir: `%LOCALAPPDATA%\concord\fix-dict` on Windows, else
      `$XDG_CACHE_HOME/concord/fix-dict` or `~/.cache/concord/fix-dict`.
    - The lookup order for every command that takes `--dict-dir` becomes: `--dict-dir`, then
      `CONCORD_FIX_DICT_DIR`, then the repo `corpus/cache` path (as today), then the default dir.
    - `concord app` shows "FIX dictionary: found / not found (run `uv run concord dict fetch`)" on
      its index.
    - The dictionary files stay outside the repo (D7 still applies).
    PM check 2026-12-22: all three files download from this session (HTTP 200) at
    `https://raw.githubusercontent.com/FIXTradingCommunity/orchestrations/cd24169a2abd8daba7c360987c7a46ca11873a12/FIX%20Standard/<file>`.
    Use these SHA-256 hashes and byte counts as the constants:
    - `OrchestraFIXLatest.xml`: 8,622,579 bytes,
      `1bf82a22423d6504fbb77c4c8c522a4efefb32aec19b630c138860ccddf8228d`
    - `OrchestraFIX44.xml`: 1,517,010 bytes,
      `a36262895e90bbcad2948e0c98072173a571a253ba63107a89617441c67a9f86`
    - `OrchestraFIX42.xml`: 672,357 bytes,
      `a64db207c0510eb98b7e4950a055abeb9acb372ce0e847695428bfee2e499091`
    Code notes:
    - Write the files flat into the default dir, with the same names as `fixdict.DICTIONARY_FILES`.
    - `fixdict.DEFAULT_DIR` is relative to the working directory, so it only works from the repo
      root. Keep it as the third step of the lookup, and add the user dir as the fourth.
    - Replace the five-step `git` text in `fixdict.FETCH_HELP` with "run `concord dict fetch`".
    - `--version 4.2|4.4|latest|all` (default `all`) fetches fewer files.
    Acceptance:
    - Tests with a fake fetcher (no network): hash mismatch fails and leaves no file; the lookup order
      is followed; the app index shows found and not found.
    - `docs/quickstart-roe.md`: add the one PowerShell line.
    - No new dependency (use `urllib.request`). Green on both CI legs.
    Done (D58). Live check: all three files downloaded and matched their hashes.
43. `done 2026-12-20` **`concord app`: a local page where you pick a PDF and get the converted spec, offline.**
    (Added 2026-12-20.) The owner asked on 2026-12-19 for "an interface that I can use to upload a
    PDF". Every feature is a command today. D47 says lead with the local converter, and the owner
    already runs it on Windows (D54). A browser page on their own machine is the shortest path from
    "I have a PDF" to "here is the cited spec". Nothing leaves the machine, so the D43 promise holds.
    Do this:
    - New module `concord.app_server`, built like `review_server` (D33): a pure
      `handle(method, target, headers, body, *, root, token, port)` plus a thin `make_server`.
    - Same safety rules as D33:
      - bind 127.0.0.1 only;
      - Host check;
      - `?t=TOKEN` on every request;
      - no request logging.
    - The body cap is its own constant, `MAX_UPLOAD = 50 MiB` (413 above it). D33's 64 KiB stays for
      the review server.
    - `GET /` shows a plain form with no JS:
      - a file input (`.pdf`);
      - a choice of **Broker algo spec** (the `tables --to spec` path, item 32) or **Rules of
        engagement** (the `roe` kit, item 34);
      - a Convert button;
      - below the form, a list of earlier conversions in `root`, each linking to its site.
    - `POST /convert` (multipart/form-data):
      - Parse with stdlib `email.parser.BytesParser(policy=email.policy.default)`. The `cgi` module
        is gone in 3.13, and there is no new dependency.
      - Reject a file that does not start with `%PDF-` (400).
      - Write the bytes to `root/<slug>-<n>/source.pdf`, slugged from the uploaded name. Never use
        the client's path, and refuse `..` and separators.
      - Run the conversion inside `roe_kit.no_network()`, with the same functions the CLI calls. Do
        not shell out.
      - Then 303 to `/out/<slug>-<n>/site/index.html?t=...`.
    - `GET /out/...` serves files under `root` only (resolved-path check, as `_serve_file` does).
    - A conversion error returns a 500 page with the error text and the location, and no traceback.
    - CLI: `concord app [--root DIR] [--port N]`.
      - Default root is `./concord-app`.
      - Print the full URL with the token and open the browser (`webbrowser.open`; `--no-open`
        skips it).
      - Ctrl+C stops it.
    - `docs/quickstart-roe.md`: a short PowerShell block (`uv run concord app`). Add one line saying
      it is the same offline converter, and that uploads stay in the root folder.
    Acceptance (tests call `handle` directly, with no sockets):
    - Each of these is refused with the right status: bad token 403, bad Host 400, oversize 413,
      non-PDF 400, traversal name 400.
    - A synthetic algo-table PDF (the existing tables fixture) converts:
      - the redirect target exists;
      - `spec.json` matches `concord tables --to spec` on the same file, byte for byte.
    - The same holds for the RoE fixture against `concord roe`.
    - A conversion that attempts a socket connect fails with `NetworkBlockedError`, shown as a 500
      page, and the server keeps serving.
    - Two uploads of the same name land in `-1` and `-2`, and the index lists both.
    - Checks are green on both CI legs.
    No new dependency.
    Done (D56). Follow-ups: a conversion can take minutes on a large PDF and the page waits (no progress
    bar); the converted folder has no link back to the index (use the browser's Back).
41. `done 2026-12-19` **Table spec: a standard tag with no stated type takes its type from the FIX dictionary.**
    (Added 2026-12-17.) The demo's lint shows 19 findings, all tag 775 BookingType: Saxo's table gives no
    type, `build_algo_spec` defaults to String, the dictionary says int. For a tag the FIX dictionary
    defines, use its type (cited to the dictionary version) when the table states none, and keep String for
    custom tags. Acceptance: a test with a synthetic dictionary and table; the demo's lint count drops to 0
    for 775; a stated type still wins; output is byte-identical. No new dependency.
    Done (D55): demo lint went from 19 errors to 0. No dictionary citation (see D55); the CLI names each
    tag typed this way.
17. `blocked: needs hosting (item 18)` MCP server, later parts: write-side tools (convert, review decisions) once hosted (18).
18a. `done 2026-11-30` **Change-watch, part 1: `concord corpus watch` finds which public specs changed.**
    (Added 2026-11-30.) 17b is done and `main` is current: D35 lets the Worker merge. The rest of
    the product surface (17 write tools, a hosted portal) needs hosting and the owner's go-ahead
    after STATUS 2. Change-watch is the paid hook in the business plan ("broker changed their spec,
    here is what breaks"), and its detection half needs no API key and no hosting.
    Do this:
    - `concord corpus watch [ID ...]`: for each `use: ok` pdf/html source with a cached copy,
      make one GET via `corpus.http_get` (same user agent, one request per source per run, no
      retry; D22's blocked checks apply unchanged). Conditional headers (`If-None-Match`,
      `If-Modified-Since` from the stored `ETag`/`Last-Modified`) are allowed; add them to
      `http_get` as an optional argument and store both headers in `meta.json` on every fetch.
      A 304 means unchanged.
    - "Changed" means the **text** changed, not the bytes: PDFs are often re-generated with new
      timestamps. Compute `text_sha256` over the normalised text (pypdf plain text for PDF,
      the existing `_Text` parser for HTML, whitespace collapsed) and keep it in `meta.json`.
      Bytes changed but text the same: record `restamped`, keep the new bytes, and do not alert.
    - On a real change, move the old document to `corpus/cache/<id>/history/<old sha256>.<ext>`
      with its meta, write the new one, and append an event to `corpus/cache/watch.json`
      (`id`, `at`, `old_sha256`, `new_sha256`, `old_pages`, `new_pages`, `status`: one of
      changed / restamped / unchanged / blocked / gone). Keep the file sorted and deterministic.
    - Print a short report, and write `corpus/cache/watch.html`: one row per source with its
      last check, last change and status. No JavaScript.
    - If `corpus/out/<id>/spec.json` exists from before the change, mark it `stale` in the report.
      Re-extraction needs the key (26b) and is item 18b.
    Acceptance: tests stub `http_get` with no network, using synthetic PDF bytes made by the test
    (or the existing fixture writer):
    - unchanged text with new bytes is `restamped`, with no history entry;
    - changed text is `changed`, the old copy lands in `history/` and the event is written;
    - a 304 is `unchanged`;
    - a 403 or a challenge page is `blocked` and the cache is untouched;
    - a 404 is `gone`;
    - running twice with the same stub gives byte-identical `watch.json` and `watch.html`, apart
      from the `at` stamps, which the test injects;
    - the conditional headers are sent when stored.
    No new dependency.
    Done (decision D36): `concord corpus watch [ID ...]` and `concord.watch` (`watch_sources`). One
    conditional GET per eligible cached source; `http_get` now takes request headers and returns the
    response's `etag`/`last-modified`, which `corpus fetch` stores in `meta.json` together with
    `text_sha256` and `pages`. Statuses: changed, restamped, unchanged, blocked, gone (and skipped).
    A change moves the old copy and meta to `history/<old sha256>.*`, appends an event to
    `corpus/cache/watch.json`, and rewrites `corpus/cache/watch.html`. A converted spec is "stale" when
    `source.json` (now carrying `text_sha256`) differs from the current text. Tests:
    `tests/test_watch.py` (all five outcomes, history, conditional headers, stale, identical reruns,
    CLI). Existing `test_corpus.py` stub updated for the new `http_get` shape. No new dependency.
28. `done 2026-12-01` **Orchestra reader: read an Orchestra 1.0 repository back into the IR.** (Added
    2026-12-01.) Change-watch detection (18a) is done. What remains of change-watch (18b) and live
    extraction (26b) needs the API key (STATUS 8), and the portal (18) needs hosting. The reader is the
    missing input in the architecture diagram: Concord writes Orchestra but cannot read it, so it
    cannot check its own output, and it cannot lint, diff or render Orchestra files that other
    tools produce (Orchestra Server, Log2Orchestra; see `docs/research/competitors.md`). It needs
    no API key.
    Do this:
    - `concord.orchestra_read.read_orchestra(data: bytes) -> ReadResult(spec, warnings)`, built
      the same way as `fixatdl/read.py`: an lxml parser with `resolve_entities=False`,
      `no_network=True` and `load_dtd=False`, plus bounded depth and size.
    - Read the subset the writer emits (D17–D19):
      - each `NewOrderSingle` scenario becomes a Strategy, with its wire value taken from the
        identifier `fieldRef presence="constant"`;
      - fields, data types and code sets become Parameters with their tags, types and enum
        values;
      - `presence="required"` becomes required;
      - the two D19 `when` rule shapes become StrategyEdits again;
      - writer annotations come back as the documentation they came from.
    - Anything else (other messages, components, groups, rules outside D19) is kept as a warning
      that names its location, for example `message[@name='NewOrderSingle'][@scenario='X']/
      fieldRef[@id='9999']: unsupported rule kept as warning`. Never drop it silently.
    - Accept both the 1.0 namespace and the 1.1 release-candidate namespace (`2026`) on input,
      and say which one in a warning. The writer stays on 1.0 (D17).
    - CLI: `_load` picks a reader by sniffing the root element and namespace, not the file
      extension, so `inspect`, `lint`, `diff`, `convert --to fixatdl|json|site` and `library`
      all take an Orchestra file. Reject unknown roots with a clear error.
    Acceptance:
    - Round trip on the existing synthetic fixture(s): `write_orchestra(read(write_orchestra(spec)))`
      is byte-identical to `write_orchestra(spec)`, and the IR matches field for field
      (citations aside, which Orchestra does not carry; say so in the DECISIONS entry).
    - FIXatdl → Orchestra → IR → FIXatdl keeps strategies, tags, types, enums and the D19 edits.
    - A hand-written synthetic Orchestra file with an unsupported component and an unknown rule
      reads with warnings and does not crash.
    - An XXE payload and a billion-laughs payload are refused or inert.
    - `concord diff old.xml new.xml` works on two Orchestra files.
    - Add a DECISIONS entry. No new dependency (lxml is already in use).
    Done (decision D37): `concord.orchestra_read.read_orchestra(bytes) -> ReadResult` (hardened
    parser, 50 MB cap, depth 100, 1.0 and 2026 namespaces) and `_load` now sniffs the root element, so
    `inspect`, `lint`, `diff`, `convert`, `site` and `library` take an Orchestra file; an unknown root
    is a clear error. The fixture round-trips byte-identically
    (`write(read(write(spec))) == write(spec)`). Rules and "Not enforceable" annotations come back as
    StrategyEdits through a small Score parser. Warnings name the location of anything unsupported.
    Tests: `tests/test_orchestra_read.py`. Not carried by Orchestra, so not recovered: citations,
    labels (other than code names), defaults, descriptions, layout, and which strategy owns a
    957-group parameter. No new dependency.
29. `done 2026-12-02` **Key-free table extraction: `concord tables PDF` turns FIX field tables into cited facts
    and checks them against the FIX dictionary.** (Added 2026-12-02.) Item 28 is done, and every
    other open item needs the API key (STATUS 8) or hosting.
    PM probe (2026-12-02) on the cached public PDFs with `pdf.read_pdf`: 5 of 7 have tables whose
    header row names a `Tag` column. There are 213 such tables with about 945 data rows:
    | PDF | tag-header tables | rows |
    |---|---|---|
    | CommanderFX | 32 | 242 |
    | NYSE Pillar Floor Broker | 48 | 185 |
    | NYSE Pillar Gateway | 66 | 290 |
    | NYSE Pillar to Algo | 8 | 28 |
    | Quod QuantReplay | 59 | 200 |

    The two left (Saxo and Standard Chartered algo guides) are prose and need the model. Headers
    look like `Tag | Field Name | Data Type | Req'd | Values` or `Name | Tag | Required |
    Description`. These rows can become facts with a verbatim quote and no model call, so they pass
    D10 the same way. That gives a usable product today (an RoE field audit) and later cuts the
    tokens live extraction needs.
    Do this:
    - **First, fix a bug the probe hit:** `concord corpus fetch` with no IDs aborts the whole run
      with `urlopen error Tunnel connection failed: 403` when one host is refused by a proxy (the
      bare `nyse.com` host of `nyse-pillar-to-algo-fix`). D22 promises that a refused source is
      reported as `blocked` and skipped. Catch `urllib.error.URLError` and `OSError` in
      `http_get` (it is shared with `corpus watch`, 18a), return status 0, report it as `blocked`
      and carry on. Add a test.
    - New `concord.tables`:
      - Find the header row by matching a `Tag` column, plus at least one of name, type,
        required or values/description (case- and punctuation-insensitive, so `Req'd` and
        `Req’d` count).
      - Map the columns and turn each data row whose tag cell is an integer into a
        `FieldFact(tag, name, type, required, values, description, citation)`.
      - The citation is the source id, the page, the row's cells joined as they appear in the
        page text (check with `verify`, D10), and a locator `table N row M`.
      - Parse enum values from `X = Meaning` and `X: Meaning` patterns in the values or
        description cell, each with its own quote.
      - Rows of a repeating group (`depths` = 1) keep their parent's tag.
      - Skip rows whose tag is not an integer, and report the count.
    - `concord tables PDF --source-id ID [--fix-version 4.4|4.2|latest] [--out fields.json]`
      prints a summary. When a dictionary is present (item 24, fetched on demand), it also runs a
      dictionary audit:
      - a standard tag whose name differs from the dictionary;
      - a type mismatch;
      - an enum value that is not in the code set (shown as an extension, not an error);
      - a user-defined tag (5000–9999 or 20000 and up);
      - the same tag documented two different ways within the document.
      Each finding carries the citation. Write `fields.json` and `audit.html` in the house style,
      with no JavaScript.
    - Stay generic: no per-broker code paths. Synthetic fixtures only in tests (hard rule 2); the
      real PDFs are for a local check whose numbers go in the DECISIONS entry.
    Acceptance:
    - A synthetic PDF (made by the test, as the existing PDF tests do) with two field tables in
      different header orders, a wrapped description, a repeating group, enum values in both
      patterns, a non-integer tag row and one row whose tag name disagrees with the dictionary.
    - Every FieldFact's quote passes `verify`.
    - The audit finds the name mismatch, the extension enum value and the custom tag.
    - Output is byte-identical over two runs.
    - The fetch bug test: one refused host gives `blocked` and the run continues.
    - DECISIONS entry with the local numbers from the five real PDFs (rows extracted, and the
      share whose quote verifies). No new dependency.
    Done (decision D38): `http_get` now turns a refused tunnel, a DNS failure or a timeout into a
    `blocked` source ("network error (...)") and the run continues (the bug the PM found; tests in
    `tests/test_corpus.py`). New `concord.tables` and `concord tables SOURCE --source-id ID
    [--fix-version] [--dict-dir] [--out fields.json]` (writes `audit.html` beside it). Local numbers
    on the five cached PDFs are in D38. Tests: `tests/test_tables.py` (two header orders, wrapped
    description, a repeating group, both enum patterns, a non-integer row, name mismatch, extension
    value, custom tag, inconsistency, byte-identical output, every quote passes `verify`). No new
    dependency.
30. `done 2026-12-03` **Table extraction, part 2: recall and context.** Make `concord tables` find the rows
    it misses today, and say which message each row belongs to. (Added 2026-12-03.)
    The 710/836 figure in D38 counts only rows inside tables whose header the extractor saw. The PM
    probe on `nyse-pillar-to-algo-fix` (2026-12-03) shows the real loss is larger.
    `pdf.extract_tables` splits one printed table into many small blocks: on page 12 the New Order
    Single table comes out as 6 blocks of 2–3 rows each. Only the block holding the header row is
    mapped, so every headerless continuation block is dropped. That loses most of New Order Single
    (38, 40, 44, 54, 55, 58 and more) and all of Logon on page 8, where the header row sits on page 7.
    The result is 26 facts from a 20-page spec. Other defects seen on the same file:
    - Names cut where a cell wraps: `SessionRejectR` (eason), `MinParticpationRat` (e).
    - `SenderCompID` gets the enum values `Pillar` and `Algo` from prose.
    - A fact has no message context, so tag 109 on pages 13 and 18 cannot be told apart.
    - `--out` into a directory that does not exist fails with `Errno 2`.
    Do this:
    - **Header carry-over:** on each page, remember the last header's column map (the cell x
      positions from the layout text) and apply it to headerless blocks whose first cell parses
      as a tag and whose columns line up within a small tolerance. Carry the map onto the next
      page as well, for tables that run over a page break. Stop carrying at a new section
      heading or a new header.
    - **Wrapped cells:** when a name cell ends mid-word and the next layout line has a single
      fragment in the same column, join the fragment, but only if the joined text is in the page
      plain text after `verify.fold`, so the quote still verifies. Recheck all quotes.
    - **Context:** give each fact `section` (the nearest heading above it, such as `7.1 New Order
      - Single` or `6.1 Logon`) and, where the heading or nearby text gives one, `msg_type` (from
      `[35=X]` or a dictionary message-name match). `fields.json` and `audit.html` group by
      section. Same-tag conflicts in the audit are judged per message, not across the whole
      document.
    - **Enums:** only take `X = Meaning` and `X: Meaning` where X is a short code (at most 4
      characters, or an integer). Leave bare words in the values column as description.
    - `--out` creates the parent directories.
    Acceptance:
    - A synthetic PDF (test-generated) with a table split over a page break and across blocks,
      a wrapped name cell and two messages sharing a tag. Every row comes back, with the right
      section and `msg_type`; the joined name is whole and its quote verifies; the shared tag is
      not reported as a conflict.
    - The previous fixtures still pass.
    - A local check on the five cached PDFs (not a test, per hard rule 2), recorded in the
      DECISIONS entry: rows in tag tables, facts, unverifiable quotes (still 0), and the
      `nyse-pillar-to-algo-fix` count, before and after (26 today).
    - Output is byte-identical over two runs. No new dependency.
    Done (decision D39): `concord.tables` now reads layout lines itself instead of `Page.tables`:
    the header's columns carry to headerless rows, over split blocks and page breaks, until a new
    heading or header. Each fact has `section` and `msg_type`; the audit judges same-tag
    conflicts per message and `audit.html` groups by section; enums need a short code; wrapped and
    "FIX-" split cells are joined when the page text confirms it; `--out` makes parent folders.
    Local numbers are in D39 (1,238 facts from the five PDFs, up from 710; `nyse-pillar-to-algo-fix`
    26 to 101; unverifiable quotes 13, about 1%, not 0). Tests added to `tests/test_tables.py`.
31. `done 2026-12-04` **Rules of engagement to Orchestra: `concord tables --to orchestra` writes a cited FIX
    Orchestra repository from a PDF's field tables, with no model call.** (Rewritten 2026-12-04.)
    Item 30 is done: 1,238 cited fields across five public PDFs, with section and message type.
    The old plan for 31 (tables to an algo spec) does not fit this corpus. The PM probe on
    `nyse-pillar-to-algo-fix` (2026-12-04) found that its strategy tag (TargetStrategy 20046) is
    "Customer defined up to 20 characters", so there are no wire values to cite. Building strategies
    would mean guessing, and the algo menus with real values (Saxo, Standard Chartered) are prose that
    needs the model. That idea moves to item 32.
    The facts we do have, messages and their fields, are what Orchestra was made for: machine-readable
    rules of engagement. It is the "FIX Orchestra next" half of the plan, and it needs no key today.
    Do this:
    - **Clean-ups first**, seen in today's NYSE output (`fields.json`):
      - A joined name keeps a space at the join (`MinParticpationRat e`, `IntroducingBadgeI D`).
        Drop it when the fragment continues the word and the joined text without the space still
        verifies.
      - `ExpireTime` and `EffectiveTime` get the enum value `MM` from a date format. Only accept
        enum codes from a values cell, never from `YYYYMMDD`-style patterns.
      - `RoutingInst` repeats values (`3` and `9` twice). Keep the first, and warn about
        conflicting meanings.
      - A body line became a section (`112 Test Request. Must be the same value as in the Test`).
        A heading needs a number followed by a short title, not a sentence.
    - New `concord.roe` builds an `RoeSpec` from the facts:
      - messages, keyed by `msg_type` (skip sections with none; count them as `unplaced`), each
        with ordered field refs (`presence` required or optional from Req'd, conditional kept as
        an annotation);
      - fields, by tag: name, type mapped to the Orchestra data types, and a code set when there
        are enum values;
      - a citation for every element.
      This is a second model next to `AlgoSpec`. Readers and writers still go through a model
      (CLAUDE.md), but this one is not the algo IR, so record why in DECISIONS.
    - `write_roe_orchestra(spec)` writes Orchestra 1.0 (D17 namespace): `fixr:messages`,
      `fixr:fields`, `fixr:codeSets` and `fixr:datatypes`. Each element's citation goes into
      `fixr:annotation/fixr:documentation purpose="SYNOPSIS"` as `source p.N: "quote"`.
      Header and trailer sections become `fixr:components` named `StandardHeader` and
      `StandardTrailer`, referenced from each message. The output is deterministic.
    - When the dictionary is present, a standard tag takes its standard name and type for the
      field id/name, and the document's own wording stays in the annotation. Disagreements are
      already in the audit (item 29).
    - CLI: `concord tables PDF --source-id ID --to orchestra --out roe.xml`.
    Acceptance:
    - The item-30 synthetic PDF gives a repository that the item-28 reader loads without
      errors, with the expected messages, field refs, presence and code sets.
    - Every element has a citation annotation whose quote passes `verify`.
    - Output is byte-identical over two runs.
    - Each clean-up has a test.
    - A local check (not a test, hard rule 2) on the five cached PDFs: messages and fields per
      document go in the DECISIONS entry, and the NYSE Pillar to Algo `roe.xml` loads with
      `concord inspect`.
    No new dependency.
    Done (decision D40): the four clean-ups (a name keeps no space at a cut, date formats are not
    enum codes, repeated codes keep the first and warn, a heading is a number plus a short title),
    `concord.roe` (`RoeSpec`, `build_roe`, `write_roe_orchestra`) and `concord tables PDF --source-id
    ID --to orchestra --roe-out roe.xml`. Tests: `tests/test_roe.py` and more in
    `tests/test_tables.py`. Follow-ups: a message type from the dictionary's message names (many NYSE
    Gateway sections have no `MsgType = X` line, so 103 facts are unplaced); repeating groups are
    flat field refs with a note, not Orchestra groups.
33. `done 2026-12-05` **Rules-of-engagement diff: what changed between two versions of a public spec, no model
    call.** (Added 2026-12-05.) Change-watch (18a) already detects a real text change and keeps the
    old copy under `corpus/cache/<id>/history/`. Item 31 turns a PDF into an `RoeSpec`. Joining
    them gives the paid hook of the business plan ("the venue changed its spec; here is what
    breaks") today, for the five tabular public specs, without waiting for the key (18b stays
    for the prose algo specs). The 2026-12-05 competitive check found no tool that does this: FIX's
    own tooling goes Orchestra → PDF, not back.
    Do this:
    - `concord.roe_diff.diff_roe(old: RoeSpec, new: RoeSpec) -> DiffReport`, reusing the `Change`
      and `DiffReport` shapes from `diff.py` so the text, JSON and HTML renderers work unchanged.
      Match messages by `msg_type` and fields by tag. Classify the changes:
      - **Breaking:** a message removed; a field ref removed from a message; optional becoming
        required; a field's type changed; a code removed from a code set; a field added as
        required.
      - **Additive:** a message added; an optional field ref added; required becoming optional;
        a code added.
      - **Cosmetic:** a name or description changed for the same tag; citation drift (page or
        quote) only, and only with `--provenance`, as D29.
      Every change carries the old and new citations.
    - CLI:
      - `concord diff OLD NEW` already sniffs the input format (item 28). When both sides are RoE
        Orchestra files from item 31, dispatch to `diff_roe`.
      - `concord tables-diff OLD.pdf NEW.pdf --source-id ID [--html out.html]` runs the
        extraction on both PDFs and diffs them in one step.
    - `corpus watch`: when a source is `changed` and both the history copy and the new copy are
      PDFs with tag tables, write `corpus/cache/<id>/changes-<old8>-<new8>.html` and link it from
      `watch.html`. The breaking count goes in `watch.json`.
    Acceptance:
    - Two synthetic PDFs (test-generated) that differ by one removed field, one optional field
      becoming required, one added code and one renamed field: exactly those four changes, with
      the right classes and citations on both sides.
    - The same PDF twice gives no changes.
    - The watch test from 18a with tabular PDFs writes the changes page and the breaking count.
    - Output is byte-identical over two runs.
    - DECISIONS entry for the RoE classification rules. No new dependency.
    Done (decision D41): `concord.roe_diff.diff_roe` (classification in D41, both citations on every
    change, `--provenance` as D29), `concord.roe_read.read_roe_orchestra` (reads Concord's own RoE files
    back; real outputs round-trip byte for byte), `concord diff OLD NEW` dispatching on RoE files,
    `concord tables-diff OLD NEW --source-id ID [--html] [--format] [--provenance]
    [--fail-on-breaking]`, and `corpus watch` writing `changes-<old8>-<new8>.html` and the breaking
    count (`watch.json`, linked from `watch.html`) when a PDF's text changes. `Change` gained optional
    `old_citation`/`new_citation` (omitted from JSON when absent, so algo diffs are unchanged). Tests:
    `tests/test_roe_diff.py`. No new dependency.
34. `done 2026-12-06` **RoE pages: browsable pages for a rules-of-engagement repository, plus RoE specs in
    the library.** (Sharpened 2026-12-06.) Items 29–33 turn public RoE PDFs into cited
    Orchestra files and diffs, but a person can only look at XML or JSON today. This item makes
    them showable: the owner can open one page and see, for example, NYSE Pillar to Algo's New
    Order Single, field by field, each with the PDF quote.
    Do this:
    - `concord.roe_site.render_roe_site(spec: RoeSpec) -> dict[str, str]`, reusing `site.py`'s
      house style, `slugify` and `_page` helpers (move shared helpers into `html.py` if needed):
      - `index.html` has the title, source id, a count of messages, fields and code sets, and
        one row per message: name, MsgType, and the number of required and optional refs.
      - `messages/<slug>.html` lists the refs in document order: tag, name, type, presence,
        a code-set link, and the quote with its page. Header and trailer components appear
        once, linked.
      - `fields.html` is every field by tag, the messages that use it, its user-defined flag
        (5000–9999 and 20000 and up), and the dictionary-name mismatch from the item-29 audit
        when present.
      - `codesets.html` lists each code with its meaning and quote.
      Every quote is HTML-escaped. No JavaScript. Output is deterministic.
    - `concord site FILE --out DIR` sniffs the input (D37): an RoE Orchestra file renders with
      `render_roe_site`, an algo spec as today.
    - `concord library` accepts RoE files next to algo specs. The index gets a "Rules of
      engagement" section with source, messages, fields, user-defined fields and cited/total
      (every RoE element has a citation, so this should read 100%), sorted as D27.
    - `concord tables PDF --to orchestra --site DIR` writes the pages in the same step.
    Acceptance:
    - The item-31 synthetic PDF gives a site with the expected messages, fields and code sets.
      Every element's quote appears on its page.
    - A synthetic library with one algo spec and one RoE file lists both sections.
    - An RoE file whose quote holds `<script>` renders it escaped.
    - Output is byte-identical over two runs.
    - Local check (not a test, hard rule 2): build a library from the five cached RoE PDFs and
      record the counts in the DECISIONS entry.
    No new dependency.
    Done (decision D42): `concord.roe_site.render_roe_site(RoeSpec)` (index, a page per message,
    `components.html` for header and trailer, `fields.html`, `codesets.html`); `concord site FILE OUT`
    sniffs an RoE Orchestra file; `concord library` takes RoE files next to algo specs and lists them
    under "Rules of engagement"; `concord tables PDF --to orchestra --roe-out F --site DIR` writes the
    pages in one step. Tests: `tests/test_roe_site.py`. The command is `concord site FILE OUT_DIR`
    (the existing positional form), not `--out`. No new dependency.
35. `done 2026-12-07` **Local kit: `concord roe PDF --out DIR` for a customer's own documents, proven
    offline.** (Added 2026-12-07.) The PM corpus search found that big venues' specs (Cboe, and
    probably Nasdaq) forbid derivative works except for "internal business purposes" (see
    `docs/research/competitors.md` 2026-12-07 and STATUS Needs owner 10). So the product a desk can
    use is a converter it runs **in-house** on documents it is licensed for, and the first
    design-partner conversation needs that kit to be one command with a provable no-network
    promise. Every piece exists (items 29–34); this item packages them.
    Do this:
    - `concord roe PDF --out DIR [--source-id ID] [--fix-version ...] [--old OLD.pdf]` writes in one
      step:
      - `fields.json`;
      - `audit.html`;
      - `roe.xml` (item 31);
      - `site/` (item 34);
      - with `--old`, `changes.html` (item 33);
      - `summary.txt`: counts, unverifiable rows, audit findings and the breaking count.
      Default `--source-id` is the file stem, slugified.
    - **No network, enforced:** the command runs inside a guard that makes any socket connect raise
      (patch `socket.socket.connect` and `socket.create_connection` for the duration). The FIX
      dictionary is read only from `--dict-dir` or `CONCORD_FIX_DICT_DIR`. If neither is set, skip
      the dictionary audit with a note, and never fetch. The summary states "No network access was
      made."
    - `docs/quickstart-roe.md`: install with `uv`, run on your own PDF, open `site/index.html`, what
      each output means, and the privacy statement (local only; nothing leaves the machine; no API
      key needed). Keep it to one page and link it from the README.
    Acceptance:
    - On the synthetic PDF from item 31, all outputs are written and the summary counts match.
    - A test proves the guard: a stub that tries `socket.create_connection` inside the command fails
      with a clear error, and the normal run makes no connection.
    - With `--old`, `changes.html` lists the expected changes.
    - Output is byte-identical over two runs, apart from nothing time-stamped. No new dependency.
    Done (decision D43): `concord roe PDF --out DIR [--source-id] [--fix-version] [--dict-dir]
    [--old]` (`concord.roe_kit.run_kit`) writes `fields.json`, `audit.html`, `roe.xml`, `site/`,
    `summary.txt` and, with `--old`, `changes.html`, inside a guard that makes any connect, connection or
    name lookup raise. `docs/quickstart-roe.md` and a README paragraph. Tests: `tests/test_roe_kit.py`.
    No new dependency.
32. `done 2026-12-08` **Tables to an algo spec, first real target: Saxo's public algo tag page (no model
    call).** (Rewritten 2026-12-08.) The PM ran `concord roe` on the cached HTML sources.
    `saxo-algo-order-fix-tags` (`use: ok`) is a *tabular algo spec*:
    - a "General" table lists 847 TargetStrategy with cited values (`'1' = VWAP`,
      `'1002' = With Volume`, `'1003' = Implementation Shortfall`, ...) plus shared tags 848,
      849, 111, 12103 and so on;
    - then one `<h2>` per strategy ("TWAP (Time Weighted Average Price)", "Market On Close (MOC)",
      "Liquidity Seeking", "Dark", "VWAP FUT", "Iceberg FUT", "Peg", 14 in all), each with
      "Tag No. | Tag Name | Supported values" tables.
    That is exactly what live extraction was waiting for, and here it needs no key. Today's output
    has 144 fields but is unusable as an algo spec, because of these defects:
    - every `name` is `None` (the header is `Tag No.`, and the `Tag Name` column is not mapped);
    - every `section` is `None` (HTML headings are not used);
    - quoted codes such as `'1' = VWAP` and `'Y'= Participation` are not parsed;
    - times such as `09:25:00` become the enum values `25` and `00`.
    Coinbase Prime has the same section problem: 64 of 115 rows have no message.
    Do this:
    - **HTML table fixes (tables.py):**
      - Accept `Tag No.`, `Tag #`, `Tag Number` and `FIX Tag` as the tag column, and `Tag Name` and
        `Field` as the name column.
      - Take `section` from the nearest preceding `h1`–`h4` (the `locator` of HTML pages already
        holds a heading, D25).
      - Parse codes in single or double quotes (`'1' = VWAP`, `"Y" = Yes`, `'Y'= Participation`).
      - Never take codes from `HH:MM:SS`- or `YYYYMMDD-`-shaped text.
      - Re-run the five PDFs and confirm their counts do not drop (D39/D40 numbers).
    - **New `concord.tables_spec.build_algo_spec(facts, source_id) -> (AlgoSpec, review)`:**
      - Identifier: the fact for tag 847 (or a user-defined tag named like `*Strategy*` with
        codes). Its cited codes are the only source of strategies and wire values.
      - Match each section heading to a code label: normalise case and punctuation, compare the
        heading with and without its parenthesised part, and accept an exact or alias match
        ("TWAP (Time Weighted Average Price)" ↔ `TWAP`). A matched section becomes a `Strategy`
        with that wire value; its rows become `Parameter`s (type from the column or description
        hints such as `(Integer)` and `(Decimal)`, required from Required, enum values from
        Supported values), every one cited.
      - The "General" (unmatched, before the first strategy) section's tags are shared
        parameters: attach them to every strategy, and note this in DECISIONS.
      - A code with no matching section becomes a strategy with no parameters plus a review
        item. A section with no matching code becomes a review item only, never a strategy
        with an invented wire value.
    - **CLI:** `concord tables FILE --to spec --out DIR` writes `spec.json`, `strategies.xml`
      (FIXatdl), `orchestra.xml`, `site/` and `review.json` through the existing pipeline writers,
      so `concord review DIR --serve` works on it.
    Acceptance:
    - A synthetic HTML fixture shaped like the Saxo page (written by the test, hard rule 2), with a
      General table holding a quoted 847 code list, three strategy sections (one with a
      parenthesised name), one code with no section and one section with no code. It gives three
      matched strategies with the right wire values and parameters, one parameter-less strategy
      plus a review item, one review item for the orphan section, and every fact cited and
      verified.
    - Times are not parsed as codes.
    - The PDF regression counts are unchanged or better.
    - Output is byte-identical over two runs.
    - Local check (not a test): run on the cached Saxo page and record strategies, parameters and
      review items in the DECISIONS entry.
    No new dependency.
    Done (decision D44): HTML table fixes in `concord.tables` (a `Tag Name` and `Supported values`
    header, the h1/h2 heading as the section and the citation locator, quoted codes, times never
    codes, a trailing `(D)` in a heading as the message type), `concord.tables_spec.build_algo_spec`
    and `concord tables FILE --to spec --out DIR` (writes `spec.json`, `strategies.xml`,
    `orchestra.xml` where Orchestra allows it, `site/`, `review.json`, `source.json`, so `concord
    review DIR --serve` works). Local numbers on the Saxo page and the five PDFs are in D44. Tests:
    `tests/test_tables_spec.py`. No new dependency.
36. `done 2026-12-09` **Saxo spec correctness, part 1: read every value pattern on the page, and write
    Orchestra when strategies differ.** (Added 2026-12-09.) The PM probe of item 32's output on
    Saxo (`concord tables ... --to spec`) found:
    - **Values missing.** Every strategy's 848, 167, 40 and 59 have no enum values, but the page
      lists them:
      - `'1' for Market | '2' for Limit` (OrdType), `'0' for Day | '1' for GTC | '6' for GTD`
        (TimeInForce) and `'CS'  for Stocks` (SecurityType) use the pattern `X for Meaning`;
      - 848 is a bare quoted list, `'LOW', 'MEDIUM', 'HIGH'`.
    - **Range missing.** 849 says "Valid values between 1 and 100. (Integer)". That should be
      `min_value=1`, `max_value=100`, cited.
    - **No Orchestra.** `orchestra.xml` is not written (`orchestra_conflict`) because 775
      BookingType has codes {0,1} in 18 strategies and {0} in one. With the 40/59 values
      above, almost every order tag will differ by strategy, so Orchestra output for real algo
      specs depends on fixing this.
    Do this:
    - `tables.py` value parsing, each with its own quote:
      - `'X' for Meaning`, with or without quotes and with any spacing;
      - a bare quoted list (`'A', 'B', 'C'` and `"A" / "B"`), where the meaning is the code;
      - `Valid values between N and M`, `N-M` and `from N to M` become min and max on the
        parameter.
      Keep D44's rule that times never yield codes.
    - **Orchestra writer (D17/D18):** when strategies give one tag different codes or bounds, write
      the field once with the union code set. Add a scenario-specific code set per strategy
      (`fixr:codeSet name=... scenario=<strategy>`, Orchestra 1.0 allows one per scenario), and
      point the strategy's `fieldRef` at its own scenario. Report `orchestra_conflict` only when
      a tag's *name or base type* differs. Add a DECISIONS entry, extending D17 and D44 without
      reversing them.
    Acceptance:
    - The item-32 synthetic Saxo-shaped fixture, extended with a `for` list, a bare quoted list,
      a "between 1 and 100" row, and one tag with different codes in two strategies: values and
      bounds come out cited and verified, and `orchestra.xml` is written with the union code set
      and two scenario code sets. The item-28 reader loads it, and FIXatdl keeps each strategy's
      own enum list.
    - The local check on cached Saxo (not a test) writes `orchestra.xml`, and the DECISIONS entry
      records how many parameters gained values.
    - Output is byte-identical over two runs. No new dependency.
    Done: see D45 (also: a section's own row now overrides the General row for the same tag).
    Follow-up: bounds from other phrasings and values that sit in prose are still unread.
38. `done 2026-12-10` **Read the API key from `CONCORD_ANTHROPIC_API_KEY` too (small; do it first).** (Added
    2026-12-10.) The fresh Worker session (created 2026-12-10) still does not see
    `ANTHROPIC_API_KEY`, although the Default environment lists it. The likely cause is that cloud
    sessions hold back that exact name, because Claude Code uses it for its own login. The owner
    is adding the same key under `CONCORD_ANTHROPIC_API_KEY`.
    Do this:
    - In `extract.py` (around line 140), read `CONCORD_ANTHROPIC_API_KEY` first, then
      `ANTHROPIC_API_KEY`. Pass the key explicitly to the `anthropic` client, so the SDK's own
      env lookup is not relied on.
    - The error names both variables. Never print, log or commit the value.
    - Update the README or quickstart line on where the key goes, and the module docstring.
    - Then check by name only (`test -n "$CONCORD_ANTHROPIC_API_KEY" && echo present`). If it is
      present, mark 26b `todo` and say so in STATUS Needs owner 8. If it is missing, leave 26b
      blocked and say the owner's variable has not reached the session yet.
    Acceptance:
    - Tests with monkeypatched env: the CONCORD_ name wins; the fallback works; with neither set,
      the error names both; and the key never appears in exception text or logs.
    - No new dependency.
    Done: `extract.api_key_from_env` reads `CONCORD_ANTHROPIC_API_KEY`, then `ANTHROPIC_API_KEY`, and the
    key is passed to the client explicitly; the error names both variables. README section added.
    Tests in `tests/test_extract.py` (precedence, fallback, error text). The variable is present in
    this session, so 26b is `todo`.
37. `done 2026-12-11` **Saxo spec correctness, part 2 (D46, owner decision 2026-12-10):
    a strategy's parameters come from its own section.** On the live page, TWAP's own table lists
    847 (= 1014), 849, 12103, 12104, 12106, 12107 and 12100. It does not list 848 or 111, yet D44
    adds every General tag to every strategy, so TWAP's FIXatdl offers parameters Saxo does not
    support for it. Proposed rule: General defines tags (name, type, description), and a strategy
    gets a General tag only when its own section lists it, or when it has no section (After-Market
    Limit keeps today's behaviour, flagged for review).
    Do this (D46):
    - In `build_algo_spec`, General and pre-strategy rows build a definitions map by tag. A
      matched section's rows become its parameters. A General definition fills in only a missing
      name, type or description, and never adds a tag the section does not list.
    - A code with no section keeps the General tags. Its `code_without_section` review item now
      reads "General parameters assumed; confirm against the source".
    - Update D44's wording only by pointing to D46. Do not delete D44.
    Acceptance:
    - The Saxo-shaped fixture: a strategy whose section omits a General tag does not have it;
      a General description fills a section row that lacks one; the no-section code has the
      General tags plus the review item.
    - FIXatdl and Orchestra reflect the per-strategy lists.
    - Local check on cached Saxo (not a test): record in D46 how many parameters TWAP and the
      others have now, against 12 each before.
    - Output is byte-identical over two runs. No new dependency.
    Done (D46): a matched section's own rows are the strategy's parameters; General rows define a tag's
    missing name, type or description only (and a bare restatement still keeps General's values or range,
    D45); a code with no section keeps the General tags plus the reworded review item. `Parameter.description`
    is now filled from the row. Cached Saxo: 20 strategies, 124 parameters (was 236), TWAP 10 (was 12),
    byte-identical over two runs. Tests in `tests/test_tables_spec.py`.
18b. `done 2026-12-15` **Change-watch, part 2: when a prose spec changes, re-extract and report what breaks.**
    (Sharpened 2026-12-15.) Item 18a detects a real text change, and item 33 diffs tabular RoE specs
    with no model call. For a prose algo spec (`corpus/out/<id>/spec.json` from `corpus convert`,
    now honest about wire values after 26c), `watch.py` only marks it `stale` today.
    Do this:
    - `concord corpus watch --reconvert`, opt-in because it spends money. For each source that is
      `changed` and has a prior `corpus/out/<id>/spec.json`:
      - move that folder to `corpus/out/<id>/history/<old sha8>/`;
      - run `convert_source` on the new copy (live, under `--max-input-tokens`, default 150k, as
        item 26a);
      - run `diff_specs(old, new)` (D9) and write `corpus/out/<id>/changes-<old8>-<new8>.html`
        and `.json`.
      Then link the page from `watch.html`, and record `breaking` and `additive` counts plus the
      `usage.json` cost in `watch.json`.
    - **Cost guard:** without `--reconvert`, behaviour is exactly today's (stale only). With it,
      skip and report any source whose `corpus plan` estimate exceeds the cap. Never retry.
    - **Noise guard:** two live runs on the same unchanged text can differ. Before trusting a diff,
      replay the old run's recorded responses through the new code (`--replay` exists, item
      25c), then diff old-replayed against new-live. Label any change whose only source is a
      citation drift as `provenance` (D29), not breaking.
    Acceptance:
    - With `ReplayBackend` (no network or key in tests), a synthetic prose PDF v1 and v2, where v2
      removes one strategy and adds a required parameter, gives `changed`, a reconvert, and a
      changes page listing one breaking removal and one breaking new required parameter, with
      counts in `watch.json`.
    - Without `--reconvert`, nothing is converted.
    - The cap skip is reported.
    - Output is byte-identical over two runs. No new dependency.
    Done (D51): `concord corpus watch --reconvert`. Follow-up: a live run on a source that really changed
    (none has yet), and an alert text that quotes the breaking items.
18. `blocked: hosting decision, after STATUS 2` Hosted spec portal with change-watch alerts (scope per D47: only sources whose terms allow publishing, plus customer-private workspaces) (needs hosting decision; after STATUS 2).

## Owner items

Tracked under *Needs owner* in `docs/STATUS.md`.
