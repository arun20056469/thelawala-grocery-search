# AI Usage Documentation

## 1. Overview

AI tools were used as development assistants. They helped with requirement analysis, code review, debugging, data auditing, test writing and documentation. The final code, business decisions and verification were reviewed and run locally against the supplied data.

## 2. AI Tools Used

| AI Tool | Purpose |
|---|---|
| OpenCode coding agent (Big Pickle model) | Audited the repository and data, identified failing tests and relevance bugs, implemented fixes, added tests, evaluation harness, 20k benchmark and documentation. |
| ChatGPT (OpenAI) | Early requirement analysis, search-approach exploration and documentation structure. |
| Claude (Anthropic) | Early architecture discussion and edge-case review. |

## 3. What the AI helped with in this revision

### Data audit
- Counted catalogue, inventory and log rows.
- Found 41 catalogue SKUs with no inventory row, 9 orphan inventory rows, 82 discontinued products, 163 zero-stock products and 108 sponsored log events.
- Confirmed `metro_feed` prices are in paise and that some fruit/vegetable prices have a 100× entry error.

### Bug diagnosis and fixes
- Found the failing test and corrected its assertion.
- Found that `cheap rice` returned iodised salt because "rice" appears in the category `Atta, Rice & Dal`, not just in product names.
- Found that `red lentils` returned red chilli powder because only the adjective "red" matched.
- Found that `xyz123random` returned products because fuzzy correction turned it into `and`.
- Fixed the batch script to emit one line per input line, including blank lines.

### Search improvements
- Added a **head-word** rule so the product-type word must match the product name, brand or description.
- Added aliases derived from real zero-result log queries (`eggplant` → brinjal, `red lentils` → masoor dal, `kobbari nune` → coconut oil, and others).
- Added a small derived-product penalty so `rice` does not return `rice flour`.
- Capped near-duplicate product names at 2 results.
- Made fuzzy matching a true fallback so 20,000-product searches stay fast.

### Evaluation and performance
- Built `eval/queries.csv` and `eval/evaluate.py` for Precision@10, Recall@10 and NDCG@10.
- Replayed 600 distinct previously-zero-result log queries.
- Built `bench/scale_test.py` and measured ~38.6 ms p50 / ~50.4 ms p95 at 20,000 products.

### Documentation
- Updated `README.md` so its numbers match the code.
- Added `EXPLANATION.md` in simple language.

## 4. Example prompts used

- Explain the assignment and the expected deliverables in simple terms.
- Audit the repository, data files and tests for correctness problems.
- Why does `cheap rice` return salt, and how should the engine be fixed?
- How should fuzzy matching, head words and category text interact?
- Write pytest cases for data price normalisation, batch blank lines and relevance guards.
- Add a Precision@10 / Recall@10 / NDCG@10 evaluation script.
- Benchmark the engine with 20,000 products and explain the bottleneck.

## 5. Human review and validation

AI suggestions were treated as proposals, not automatically accepted. Every change was checked by:

- Running `python -m pytest tests/ -q` - **25 tests pass**.
- Running the example queries and inspecting the returned product names and prices.
- Running the batch script and reading the JSONL output.
- Running `python eval/evaluate.py` and checking the reported numbers.
- Running `python bench/scale_test.py` and checking p50/p95 latency.
- Reading the final diff and the source data.

## 6. Limitations

AI assistance does not guarantee correctness. The term-based evaluation labels are not full human relevance judgements, the 20,000-product benchmark is synthetic, and some local-language spellings still fail. These weak points are listed in `README.md`.

## 7. Conclusion

AI tools sped up auditing, debugging, testing and documentation. The project still depends on the supplied data, local execution and the decisions documented in `README.md`.
