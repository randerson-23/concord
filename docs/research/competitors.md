# Competitive watch

Updated monthly by the PM agent. Question each time: has anyone shipped
PDF → FIXatdl or PDF → Orchestra conversion, or a hosted algo-spec portal?

## 2026-11-05

**No one is shipping PDF-to-FIXatdl or PDF-to-Orchestra conversion that we can find.**
Web searches for AI or PDF-based FIXatdl/Orchestra generation came back empty.
Here is what does exist:

- **Hand authoring of FIXatdl.** Rapid Addition's Algo Editor is a WYSIWYG tool for
  broker-dealers to publish algo parameters as FIXatdl. It takes no PDF input and has
  no AI. <https://www.finextra.com/pressarticle/25621/rapid-addition-upgrades-algorithm-editor>
  Rapid Addition also once announced a FIXatdl portal, and Ullink built a FIXatdl
  publishing system. These are old announcements and the closest precedent for our
  portal idea. <https://www.waterstechnology.com/node/1636456> ·
  <https://waterstechnology.com/node/1636414>
- **FIXatdl consumers.** FIXSIM's Algo Tickets feature (guide updated 2026-08-13) turns
  an uploaded broker FIXatdl file into a live ticket. It reads FIXatdl and does not
  produce it, so it is a channel or partner for us rather than a competitor.
  <https://www.fixsim.com/userguide/algotickets>
  Trading Technologies asks algo providers for a hand-written definition file.
  <https://library.tradingtechnologies.com/tt-core-sdk/cs-creating-an-algo-definition.html>
- **Orchestra Server** (FIX Trading Community, a member benefit, built on Esprow ETP
  S-Box, launched February 2023). It is a browser editor that imports QuickFIX
  dictionaries and exports Orchestra XML plus a PDF RoE. It is the reverse direction
  (structured → PDF), it takes no PDF input and it has no AI. The risk to watch is
  "FIX Trading Community ships a free equivalent". We found no 2025–26 update.
  <https://archive.fixtrading.org/?p=101574> ·
  <https://cdnws.fixtrading.org/wp-content/uploads/2024/11/France-Conference-2024-RoE-with-Orchestra.pdf>
- **Community Orchestra tooling.** Log2Orchestra (logs → Orchestra) and Playlist
  (subset/export) are still the only converters. The 2025 Nordic deck promotes RoE
  with Orchestra using FIXimate and Playlist v1.2.
  <https://cdnws.fixtrading.org/wp-content/uploads/2025/06/Nordic-2025-RoE-with-Orchestra.pdf>
- **Standards activity to track.** There is a public-comment draft of *FIX Recommended
  Practices: Onboarding with FIX Orchestra*. Our Orchestra writer should follow it.
  <https://forum.fixtrading.org/t/public-comment-period-fix-recommended-practices-onboarding-with-fix-orchestra/17170>

**Implication:** the conversion gap is still open. The nearest threat is a
member-only, manual tool aimed at publishers. Our free public spec browser
(backlog item 6) has no direct equivalent.

## 2026-11-07 (interim note)

- **FixPortal FIXatdl library (.NET, MIT) is actively developed again.** Its last
  commit was 2026-11-03, and it has conformance and "RealWorld" fixtures plus AI
  review tooling. It parses and renders FIXatdl. It does not turn PDFs into
  FIXatdl, so it consumes our output and is a possible partner. Watch it for
  any authoring or conversion features.
  <https://github.com/FixPortal/fixportal-fixatdl>

## 2026-11-09 (interim note)

- **The FIX Trading Community moved FIX Standard development onto Orchestra DSL
  tooling from Atomic Wire Technology (announced 7 July 2026).** Changes are now
  written in a machine-readable DSL, validated in a build, and published as derived
  artefacts. This tooling is for maintaining the FIX standard, not broker algo
  specs, and nothing found takes PDF input. It does make Atomic Wire the closest
  Orchestra-tooling vendor to watch: as a competitor if it moves into firm-level
  specs, or as a partner.
  <https://a-teaminsight.com/briefs/fix-trading-community-adopts-automated-development-workflow-for-the-fix-standard/>
  *Implication:* Orchestra output from Concord should use the Score DSL for
  conditional rules (backlog 9b), so it fits the tooling the community now uses.

## 2026-12-05 (scheduled competitive check)

- No new PDF → FIXatdl or PDF → Orchestra tool found (searches: "FIX Orchestra rules of engagement PDF
  conversion tool 2026", "FIXatdl AI generation broker algo spec November 2026").
- FIX's own route is still the reverse direction: Orchestra Server (member-only) and the open-source
  Tablature + Pandoc produce a PDF RoE *from* Orchestra. Concord's `tables --to orchestra` (D40) goes
  PDF → Orchestra, which neither does. EMEA 2026 "Protocol Interoperability" deck covers protocol
  conversion, not documents.
  <https://cdnws.fixtrading.org/wp-content/uploads/2025/06/Nordic-2025-RoE-with-Orchestra.pdf>
  <https://cdnws.fixtrading.org/wp-content/uploads/2026/03/EMEA-2026-Protocol-Interoperability.pdf>
- FIXatdl: v1.2 schema (six XSDs) is listed on fixtrading.org; FIXSIM's user guide (updated
  2026-08-13) still accepts only 1.0/1.1. Our writer targets 1.1, which remains the safe default.
  <https://www.fixtrading.org/?p=62020> <https://www.fixsim.com/userguide/algotickets>
- Next check: 2026-12-19.

## 2026-12-07: venue spec terms limit a public library

Corpus search for more tabular FIX rules-of-engagement PDFs. Cboe Titanium U.S. Equities FIX spec
(v2.9.63) says: "Other than for internal business purposes, you may not copy, reproduce, distribute,
publish, display, perform, modify, create derivative works ...". Our Orchestra/site output of it would
be a derivative work, so it is `restricted`. A search snippet suggests Nasdaq's specs carry similar
terms (unread, since the host is blocked). NYSE's PDFs carry a copyright notice only.

The implication for the plan: a **public** library of converted venue specs works only where the terms
allow it (NYSE, Quod, CommanderFX so far). For the rest, the product is the **tool run by the customer
on documents it is licensed to use** (internal business purposes): a local, no-network converter.
This favours selling the tool and the review screen over hosting third-party content. See STATUS
Needs owner 10.

## 2026-12-19 (scheduled competitive check)

- Still no AI or PDF → FIXatdl/Orchestra converter found ("AI convert broker algo specification PDF to
  FIXatdl OR Orchestra December 2026"). Trade press still frames the problem as vendors hand-translating
  Word/PDF specs into FIXatdl. <https://globaltrading.net/fixatdl-changing-the-landscape-of-strategy-trading/2>
- **Orchestra 1.1:** the EMEA 2026 deck lists RC1 and RC2 published and RC3 due for public comment. It is
  not final, so D17 (write 1.0) stands; re-check at the next pass.
  <https://cdnws.fixtrading.org/wp-content/uploads/2026/03/EMEA-2026-Orchestra-Update.pdf>
- FIX's own RoE tools are unchanged: Orchestra Server (member-only, builds Orchestra XML plus a PDF), Playlist
  and Orchimate. They all start from Orchestra, not from an existing PDF.
- **Channel idea:** FIXSIM's "Algo Tickets" (user guide updated 2026-08-13) renders an uploaded broker
  FIXatdl 1.0/1.1 file as a live ticket and flags what it cannot act on. It is a free-standing third-party
  check that Concord's FIXatdl output renders, and a possible partner. Not acted on; no outreach without the
  owner. <https://www.fixsim.com/userguide/algotickets>
- Next check: 2027-01-02.

## 2026-12-24 (PM note: public broker FIXatdl files)

- Searched for broker FIXatdl files published openly. None found: brokers send them to clients
  directly, and the only public ones are the FIX Trading Community sample and the open-source test
  fixtures already in `corpus/sources.yaml`. A distribution portal was announced years ago (Rapid
  Addition); nothing public is listed there. FIXSIM renders uploaded broker files, a paid feature.
- So `concord check` (46) has no public real-world pair. A desk-side health check of files it already
  holds (`concord doctor`, item 47) needs none. Sources: https://en.wikipedia.org/wiki/FIXatdl,
  https://forum.fixtrading.org/t/broker-dealers-actively-supporting-fixatdl/1477,
  https://www.fixsim.com/userguide/algotickets
- Next check: 2027-01-02 (unchanged).

## 2027-01-01 (scheduled competitive check, a day early)

- **Orchestra 1.1:** still not final. The RC3 public comment period ran to 2026-08-21, and the forum says issues
  raised go into a future RC4. No RC4, beta or final found. Concord keeps writing Orchestra 1.0
  (namespace `.../2020/...`) and reads both. Nothing to do until a beta appears.
  (https://forum.fixtrading.org/t/public-comment-period-orchestra-version-1-1-rc3/18113,
  https://www.fixtrading.org/standards/fix-orchestra-standard)
- **Still no PDF-to-FIXatdl converter found.** Existing tools render or validate FIXatdl:
  - atdl4j, open source;
  - AtdlTools, a free validator;
  - Ullink UL AMS, which brokers use to publish.
  None turns a PDF into FIXatdl.
- **New to this file: Imandra Connectivity.** This is the closest adjacent competitor on the rules-of-engagement
  side.
  - They encode RoE documents in their own formal language (Imandra Protocol Language, IPL).
  - They generate onboarding and certification test packs from it.
  - They sell "FIX Wizard", an LLM assistant over a "digital twin" of a FIX gateway (launched 2024-04).
  - Itiviti partnered with them in 2020.
  - Their model is proprietary and hosted, and made by them as a service. Concord's differences:
    - its output is the open standards (FIXatdl and Orchestra);
    - every fact is cited to a page;
    - it runs on the desk's own machine, offline.
  - Worth one line in any pitch: "Orchestra, not a proprietary model". Their site does not say whether they
    import Orchestra.
  (https://www.imandra.ai/connectivity,
  https://www.thetradenews.com/imandra-launches-new-ai-assistant-for-fix-connectivity-suite/,
  https://prnewswire.com/news-releases/itiviti-partners-with-ai-innovator-imandra-to-integrate-machine-learning-into-client-onboarding-and-testing-tools-300995990.html)
- Next check: 2027-01-16.
