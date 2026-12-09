# Status

**Phase:** A — building the engine · **Wedge:** broker algo specs → FIXatdl
**Build:** green (see CI; schema-validated against FIXatdl 1.1)
**Repo:** <https://github.com/randerson-23/concord>

## Last run

**2026-12-08 (daily firing) — tables to an algo spec (backlog 32, D44).** Worker built
`concord tables FILE --to spec --out DIR`, which turns a tabular algo document into an algo spec with no
model call: the strategy codes in the identifier table become strategies and wire values, each section's
rows become parameters, everything cited. On Saxo's public algo-tag page it produces 20 strategies and
236 parameters, with 2 items for review. That is what live extraction was waiting for, and it needs no
key. HTML table fixes came with it. The API key is still not visible here (Needs owner 8). No new
dependency.

## Needs owner

9. ~~Merge PR #22.~~ *Resolved 2026-11-30:* the owner said **Merge** in the Worker session; PR #22
   was merged with a merge commit (`2aa8afa`) after CI passed on its head (run #30). Until the owner
   says otherwise, the Worker merges only when told directly in its session.
   *Update 2026-11-30:* the owner then said "merge on your own going forward" (D35), so the Worker
   merges the `dev` → `main` PR itself each run, as D12 and CLAUDE.md describe.

Each item: the question, the recommended answer, what it blocks. Reply in the
PR or edit this file.

2. **Check your employment agreement before Concord goes public.** Look for
   an IP-assignment clause (especially one covering work "related to the
   business" or done "using company knowledge"), a moonlighting or
   outside-business clause, and non-compete terms. *Recommended:* read it this
   month; if anything is ambiguous, an hour with an employment lawyer is cheap
   insurance. *Blocks:* public launch, first customer conversations.
4. ~~Add `ANTHROPIC_API_KEY`.~~ *Resolved 2026-11-17:* the owner said **Go** and added it as an
   environment variable on Default (confirmed by name; sessions never see the value). The first live
   run is backlog item 26, capped at 150k input tokens.
8. **`ANTHROPIC_API_KEY` is not visible in the Worker session (2026-11-18).** The Default
   environment variable reaches a session only when it starts or resumes, and this long-lived Worker
   session predates it, so the first live extraction (backlog 26b) cannot run. *Recommended
   one-word answer:* **Restart**: resume or restart the "Concord Worker" session (a fresh container
   picks the variable up), and the next firing runs 26b. Nothing else is blocked. If you would
   rather not restart, say **Skip** and the Worker moves on to items 25b and 25c.
   *PM 2026-11-19:* the scheduled wake-up does not count as a resume. The PM session also woke
   today without the variable, so only a **fresh session** (a new container) gets it. Options:
   (a) in the Claude app, start a new "Concord Worker" session and point the Worker scheduled task
   at it (D14 stays intact); or (b) let the PM do the one live run from a fresh one-off session
   it creates, with your OK. *Recommended:* **(a)**. The Worker works on 25b (HTML text layer) and 25c
   until then, so nothing is idle.
6. **FIXatdl XSD license.** The official XSDs say use is "subject to the
   disclaimer" in the written spec. *Recommended:* keep them out of the repo
   (current approach — tests fetch them on demand) until you or a lawyer has
   read that disclaimer. *Blocks:* nothing today.
7. **FIX dictionary files license (new 2026-11-16).** `FIXTradingCommunity/orchestrations` is
   Apache-2.0, but `OrchestraFIXLatest.xml` itself says "Copyright (c) FIX Protocol Ltd. All Rights
   Reserved." *Recommended:* **Fetch**, meaning we keep fetching it on demand and never commit or
   ship it until a hosted product needs it, and decide then. *Blocks:* nothing today (backlog item 24
   fetches on demand).
11. **Change rule D44 so a strategy only gets the parameters its own section lists? (PM 2026-12-09)**
    In Concord's Saxo output, every strategy also gets the page's "General" tags (848 urgency, 111
    MaxFloor), although TWAP's own table leaves them out, so the FIXatdl offers traders parameters
    Saxo does not take for TWAP. D44 (written by the Worker from my backlog text) says General tags
    go to every strategy. *Recommended one-word answer:* **Fix**: a strategy gets a General tag only
    when its own section lists it. *Blocks:* backlog item 37.
10. **Publish converted venue specs, or only sell the tool? (PM 2026-12-07)** Cboe's FIX spec terms
    forbid derivative works except for "internal business purposes"; NYSE's carry a copyright notice
    only (`docs/research/competitors.md`, 2026-12-07). *Recommended one-word answer:* **Tool**. Lead
    with the local converter and review screen that a customer runs on documents it is licensed for,
    and publish a converted spec only where its terms allow (NYSE, Quod, CommanderFX today). The
    alternative, **Library**, means asking venues for permission first. *Blocks:* the scope of item 18
    (hosted portal); nothing the Worker does this week.