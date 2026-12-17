# Status

**Phase:** A — building the engine · **Wedge:** broker algo specs → FIXatdl
**Build:** green (see CI; schema-validated against FIXatdl 1.1)
**Repo:** <https://github.com/randerson-23/concord>

## Last run

**2026-12-17 (daily firing) — Saxo demo bundle (backlog 40, D53).** Worker added `concord demo saxo --out DIR`: one
offline command (no key, no network) that rebuilds the whole story from the cache and the recorded model answers,
and writes `index.html` linking each step with its numbers, plus `docs/demo.md`, the walkthrough with three
questions for a prospect. Real numbers: 20 strategies and 124 parameters from the tag page, 11 from the guide
(97 of 97 quotes verified), 29 suggested pairs of which a recorded reviewer accepted 3, about $0.71 of live
model use behind it. The demo's lint found 19 findings on one tag (BookingType); item 41 fixes the cause.
No new dependency.

## Needs owner

12. ~~Merge PR #39.~~ *Resolved 2026-12-15:* GitHub's merge endpoint returned HTTP 500 three times on a clean
    PR; a later attempt on the next head succeeded (merge commit `9f82c88`). Nothing to do.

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
8. ~~`ANTHROPIC_API_KEY` is not visible in the Worker session.~~ *Resolved 2026-12-10:* `CONCORD_ANTHROPIC_API_KEY` is present in the Worker session; 26b is `todo`. History: *Update 2026-12-10:* the owner
   said to go ahead; the PM created a fresh "Concord Worker" session and pointed a new 05:37 CT scheduled
   task at it (the old task is paused, not deleted). Resolved once that session confirms the key, then
   unblock 26b.
   *Update 2026-12-10 (later):* the fresh session reported the key **missing** too, probably because cloud
   sessions hold back that exact name. The owner is adding it again as `CONCORD_ANTHROPIC_API_KEY`
   (environment settings → Edit → environment variable); backlog 38 makes Concord read that name.
   *Update 2026-12-10 (PM):* the newest "Concord Worker" session (created after the variable) reports
   `CONCORD_ANTHROPIC_API_KEY` **present** (checked by name). The two stale sessions are archived; the old
   scheduled tasks are paused. Once item 38 lands, 26b runs. This item closes then. The Default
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
11. ~~Change rule D44 shared-parameter rule.~~ *Resolved 2026-12-10:* the owner said **Fix**; a
    strategy gets only the parameters its own section lists, and one with no section keeps the General
    tags plus a review item (D46). Unblocks backlog 37.
10. ~~Publish converted venue specs, or only sell the tool?~~ *Resolved 2026-12-10:* the owner said
    **Tool** (D47): lead with the local converter; publish a converted spec only where its terms allow.