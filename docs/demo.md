# The Saxo demo: from two public documents to a verified spec

One command rebuilds it, offline, in about a minute:

```sh
uv run concord demo saxo --out demo-saxo      # then open demo-saxo/index.html
```

It reads Saxo's two public pages from `corpus/cache` and the recorded model answers, makes no network
call and needs no API key. (If the cache is empty it prints the exact commands to fill it and stops.)
Numbers below are from the real run on 2026-12-17.

## What you see, link by link

1. **Tag page to a table spec** (`tables/spec.json`). Saxo's FIX tag page lists 20 strategies and 124
   parameters in tables. Concord reads them with no model. Every strategy and parameter carries the table
   row it came from, word for word.
2. **User guide to a spec** (`guide/spec.json`). The SaxoTraderPRO guide is prose. A model read it page by
   page and found 11 strategies. All 97 quotes it gave are checked against the page text, and a fact whose
   quote is not on the page is dropped before it reaches the spec.
3. **Merge report** (`merge/merge-report.html`). The tag page is the authority on wire values and FIX tags;
   the guide fills labels and descriptions, and each filled fact keeps both citations. Where the two
   disagree, the tag page is kept and the disagreement is listed with both quotes.
4. **Review page** (`merge/review/index.html`). The guide calls a setting "Start Time" and the tag page
   calls it `AlgoStartTime` (tag 12103). A model suggested 29 such pairs; 6 were dropped by rules (wrong
   tag, two labels for one tag, a price label on an integer field). A person decides each remaining one. In
   this demo a recorded reviewer accepted 3; the other cards are open.
5. **Browsable spec** (`merge/site/index.html`). A page per strategy and parameter, with the citations
   and a "human-verified" mark where a person decided.
6. **FIXatdl and FIX Orchestra** (`merge/strategies.xml`, `merge/orchestra.xml`). The machine-readable
   files a trading system loads.
7. **Lint** (`lint.txt`). Standard tags are checked against the FIX dictionary: 0 errors and 17 warnings, all of them deprecation notices (the
   dictionary marks tags 111 `MaxFloor`, 848 and 849 deprecated since FIX 5.0). Where
   Saxo's table states no type for a standard tag (for example 775 `BookingType`), Concord takes the type
   from the FIX dictionary; custom tags stay text.

## What Concord refused to guess

- **Wire values the guide does not state.** The guide never says which value goes in the strategy tag, so
  those strategies carry none from the guide; the tag page supplies them. A display name is never used as a
  wire value.
- **Labels it could not pair.** 16 guide parameters are still unmatched. They are listed, not forced.
- **Anything a person has not confirmed.** A model's pairing never changes the spec until someone accepts it.
- **Disagreements.** Four descriptions differ between the documents. Both are shown, the tag page is kept.

## What it cost

The two live model runs behind the recordings (reading the guide, suggesting pairs) used 89,059 input and
17,528 output tokens: about $0.71 at list price. Re-running the demo costs nothing.

## Three questions to ask a prospect

1. Which of your brokers publish their algo rules only as a PDF or a web page, and who turns that into
   FIXatdl or Orchestra today?
2. When a broker changes a document, how do you find out what broke, and how long does that take?
3. Who would sign off a suggested field pairing like the ones on the review page, and what evidence would they
   want next to it?
