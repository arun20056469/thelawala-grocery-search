# Search accuracy plan

## Goal and constraints

Raise the relevance of grocery results using the current search architecture. Keep
the existing BM25 retrieval, fuzzy fallback, business-rule ranking, and result
pipeline. Make evidence-backed changes to catalogue quality, query parsing,
existing rule priorities, and evaluation labels. Do not claim that search is
"maximally accurate" from automated scores alone; the available labels and query
history are incomplete.

## Starting evidence

The current 64-query, term-labelled evaluation reports Precision@10 **0.815**,
Recall@10 **0.468**, NDCG@10 **0.845**, MRR@10 **0.906**, and Success@1 **0.906**.
Budget, stock-label, and SKU checks pass. The term labels are a useful regression
signal, but matching a word in a product name does not prove that the product is
the customer's intended item.

The catalogue audit finds 1,102 catalogue rows and 979 searchable products. It
reports 10 duplicate-name groups, 360 missing descriptions, 41 catalogue SKUs
without inventory, and 9 orphan inventory rows. Names and prices should not be
changed without source validation.

Two concrete intent failures were reproduced before tuning:

- `onion` and `ullipaya` ranked onion-flavoured potato chips ahead of actual
  onions because those chips were in stock while the produce was out of stock.
- `lowest price oil` was parsed as `ice oil` because fuzzy spelling correction
  changed the intent word `price` to a catalogue token.

After the targeted fixes, all 7 manually reviewed behavior cases pass and all
28 regression tests pass. The original term-labelled evaluation changes from
Precision@10 **0.815** / Recall@10 **0.468** / NDCG@10 **0.845** before the fix
to **0.818** / **0.460** / **0.837** after it; MRR@10 and Success@1 remain
**0.906**. The small term-metric decrease is expected for onion: the old
name-overlap measure counted onion-flavoured chips as relevant, while the new
category guard excludes them. This is why the manually reviewed behavior cases
are reported separately and why the broad term metrics cannot establish the
global effect of the change.

## Work completed in this iteration

1. Treat `price` as an existing price-sort intent token so it is not fuzzy
   corrected and `lowest price oil` normalizes to `oil`.
2. Use the existing category rule to keep a single-word produce search within
   the catalogue's Fruits & Vegetables category when that produce term occurs
   in the catalogue. Multiword queries such as `coconut oil` keep their current
   matching path.
3. Add behavior-labelled cases for produce intent, typo recovery, oil price
   ordering, hard budgets, and nonsense queries. Keep these separate from the
   term-overlap benchmark so semantically wrong name overlaps cannot look like
   relevance wins.
4. Add permanent regression tests for the two reproduced failures and retain
   all existing business-rule tests.
5. Record and verify a 14-scenario Playwright demo, including the two corrected
   failures and a tomato typo query; provide the recording in MP4 and WebM.

## Next phases

| Priority | Work | Evidence and acceptance |
|---|---|---|
| Critical | Human-review 100–200 anonymized real queries, including zero-result and low-click cases | Each query has graded relevant SKUs, an intent class, and reviewer/source notes; remove private identifiers before use |
| Critical | Review top-10 false positives and false negatives by intent group | Add a regression case for every confirmed failure; retain exact brand, inventory, and budget constraints |
| Critical | Validate regional aliases with a fluent speaker and validate brand aliases against the catalogue | Keep only supported mappings; ensure nonsense terms do not fuzzy-match products |
| High | Resolve data defects with the supplier/source of truth | Deduplicate only confirmed duplicate records; repair inventory links and missing descriptions without guessing |
| High | Tune existing scoring weights only against a fixed judged set | Compare per-category NDCG@10, MRR@10, Success@1, precision, and constraint checks; reject changes that improve one group by breaking another |
| Medium | Add latency and catalogue-size monitoring | Preserve the current one-time index and search performance while relevance changes are checked |

## Release gate

- Existing unit and batch regression tests pass.
- All manually reviewed behavior cases pass.
- All returned SKUs are known and searchable; hard price constraints remain
  absolute; discontinued and unknown-inventory items stay excluded.
- Compare the same frozen judged set before and after each rule group. Report
  per-category metrics and investigated regressions, not a single headline score.
- Review real-user logs only after removing session identifiers and other
  unnecessary fields. Search recovery rate alone is not a relevance metric.

## Current limits

No complete human-judged relevance dataset or supplier source-of-truth feed is
available in this repository. Those inputs are needed to make further accuracy
claims responsibly. The current iteration fixes two reproducible failures and
adds focused checks; it is a measured step, not proof of a global accuracy
maximum.
