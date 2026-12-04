# Thelawala Grocery Search

## 1. Project Overview

Thelawala Grocery Search is a local, relevance-based grocery product search system developed as part of the Two Theta take-home assignment.

The objective is to improve grocery product discovery by understanding how customers naturally search for products rather than relying only on exact product-name matching.

Customers may search using:
- Product names: `milk`, `rice`, `shampoo`
- Brand names: `Godavari milk`
- Local-language terms: `paalu`, `kandi pappu`
- Pack sizes: `atta 5kg`
- Budget constraints: `oil under 200`
- Common spelling variations and typos.

The system processes these queries, identifies relevant products, applies business rules, and returns ranked results.

The solution includes:
1. An interactive grocery search application built with Streamlit.
2. A Python-based search engine for product retrieval and ranking.
3. A batch-search module for processing multiple queries.
4. An automated test suite for validating search functionality.

---

## 2. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application and search logic |
| Streamlit | Interactive search interface |
| Pandas | Catalogue and inventory processing |
| NumPy | Numerical scoring operations |
| RapidFuzz | Fuzzy string matching |
| BM25 | Relevance-based product ranking |
| CSV | Catalogue and inventory storage |
| JSONL | Historical search logs and batch output |
| Pytest | Automated testing |
| Git | Version control |

---

## 3. Project Structure

```text
thelawala-search/
│
├── data/
│   ├── catalog.csv
│   ├── inventory.csv
│   └── search_log.jsonl
│
├── src/
│   └── thelawala_search/
│       ├── __init__.py
│       ├── batch.py
│       ├── data_loader.py
│       ├── engine.py
│       ├── log_signals.py
│       └── query_parser.py
│
├── tests/
│   └── test_search.py
│
├── eval/
│   ├── queries.csv
│   └── evaluate.py
├── bench/
│   └── scale_test.py
│
├── AI_USAGE.md
├── EXPLANATION.md
├── app.py
├── queries.txt
├── results.jsonl
├── README.md
└── requirements.txt
```

### Module responsibilities

| File | Responsibility |
|---|---|
| `app.py` | Streamlit application and product result presentation |
| `batch.py` | Processes multiple search queries and generates batch results |
| `engine.py` | Core retrieval, relevance scoring, filtering and ranking |
| `data_loader.py` | Loads, cleans and combines catalogue and inventory data |
| `query_parser.py` | Query normalization and extraction of search intent |
| `log_signals.py` | Extracts historical query-product relevance signals |
| `test_search.py` | Automated tests for search functionality |
| `eval/evaluate.py` | Precision@10, Recall@10, NDCG@10 and constraint checks |
| `bench/scale_test.py` | Synthetic 20,000-product index and latency benchmark |
| `AI_USAGE.md` | Documents AI assistance and verification |
| `EXPLANATION.md` | Simple, school-level explanation of the whole project |

---

## 4. Dataset Understanding

The implementation uses three datasets supplied with the assignment.

### 4.1 catalog.csv

Contains the grocery product catalogue.

It provides the product information required for search and ranking, including product names, brands, categories, descriptions, SKU identifiers, prices and pack sizes.

**Why it is used:**

The catalogue is the primary source for identifying products and matching customer queries against product attributes.

### 4.2 inventory.csv

Contains product inventory information.

It provides stock availability, stock quantities and restock information.

**Why it is used:**

A product can be relevant to a customer but unavailable for delivery. Inventory information is therefore incorporated into the ranking process so customers see available products first.

### 4.3 search_log.jsonl

Contains historical search activity and customer interactions.

**Why it is used:**

Search logs provide additional information about customer behaviour, product popularity and query-product relationships.

Historical interactions are used as supporting relevance signals rather than relying entirely on keyword matching.

### 4.4 Data problems found and how they are handled

I checked the data before building the ranking logic. The important findings:

| Finding | Evidence | Handling |
|---|---|---|
| Prices use different units | `metro_feed` prices are stored in paise (e.g. `8600` means ₹86) | Divided by 100 in `data_loader.normalize_price_rupees` |
| Some fruit/vegetable prices have a 100× entry error | Apples at `23068` and `22264` | Divided by 100 when category is `Fruits & Vegetables` and value > 2000 |
| Discontinued products | 82 rows with `status = discontinued` | Removed at load time; never returned |
| Missing stock rows | 41 catalogue SKUs have no inventory row | Kept in the dataframe for diagnostics, but excluded from results; availability is never assumed |
| Orphan inventory rows | 9 inventory SKUs are not in the catalogue | Ignored because they cannot be shown |
| Zero stock | 163 inventory rows have `stock_qty = 0` | Returned after in-stock products, with restock ETA when known |
| Duplicate product names | 38 normalised-name groups / 79 rows; mostly different pack sizes, some "(New)" duplicates | Results cap each base product name at 2 entries so duplicates cannot fill the top 10 |
| Sponsored and browse log events | 108 sponsored events; 2,787 browse events | Sponsored events excluded from relevance; browse events only used for zero-result recovery |
| Old search failed often | 42.3% of 6,578 logged searches returned zero results | Used to discover queries; recovery alone is not a relevance judgement |

These findings are also why the app shows an explicit **In stock / Out of stock** label and a restock date instead of hiding unavailable products completely.

---

## 5. Search Architecture

The system uses a local hybrid search approach combining lexical retrieval, query understanding, fuzzy matching and business-specific ranking signals.

### Search pipeline

```text
       Customer Query
              |
              v
        Query Parser
              |
              v
    Query Normalization
              |
              v
       Candidate Retrieval
              |
              v
       BM25 Scoring
              |
              v
       Fuzzy Matching
              |
              v
     Business Rule Scoring
              |
              v
      Inventory Tiering
              |
              v
       Final Ranking
              |
              v
      Top 10 Products
```

### 5.1 Data preparation

The catalogue and inventory datasets are loaded and combined through the product identifiers.

Product names, brands, categories and descriptions are normalized to create consistent searchable text.

An inverted index is constructed during engine initialization to support efficient retrieval.

**Decision:** I chose to preprocess the product data and build the search index once rather than repeatedly processing the entire catalogue for every query.

This reduces unnecessary work during search execution.

### 5.2 Query understanding

The query parser identifies the customer's search intent.

It handles:
- Text normalization.
- Supported synonyms and local-language aliases.
- Known brand identification.
- Minimum and maximum price extraction.
- Pack-size extraction.
- Query token identification.

For example:

| Input | Interpreted intent |
|---|---|
| `paalu` | Milk |
| `oil under 200` | Oil with maximum price ₹200 |
| `godavari milk` | Milk with Godavari brand preference |
| `atta 5kg` | Atta with a 5 kg size preference |

**Decision:** I separated query parsing from product retrieval because understanding customer intent and retrieving matching products are two different responsibilities.

This also makes it easier to extend query understanding without rewriting the ranking engine.

### 5.3 BM25-based retrieval

I selected BM25 as the primary ranking algorithm because grocery search is largely based on matching product names, brands, categories and descriptions.

BM25 considers term frequency, inverse document frequency and document length.

I implemented field-weighted token scoring with the following weights:

| Product field | Weight | Reason |
|---|---:|---|
| Product name | 3x | Most important indicator of product relevance |
| Brand | 2x | Important for brand-specific searches |
| Category | 1x | Helps identify the product type |
| Description | 1x | Provides additional matching information |

**Why these weights?**

A customer searching for milk should primarily receive milk products rather than products that only mention milk in their descriptions.

Product names therefore receive the highest weight, while brand information receives additional importance for branded searches.

### 5.4 Fuzzy matching

Exact keyword matching is insufficient when customers make spelling mistakes or use compound words.

I integrated RapidFuzz as a fallback matching mechanism.

The current implementation uses token-set similarity only when the whole query produced no exact BM25 match. A similarity threshold of 86 is used.

The query parser also corrects unknown single tokens with RapidFuzz (`WRatio`, cutoff 88), but it never corrects to generic stop words such as `and`. That mistake was turning `xyz123random` into `and` and producing false results.

**Decision:** I chose fuzzy matching as a fallback rather than applying it to every candidate because it provides typo tolerance without making approximate matches the primary retrieval mechanism. It also keeps 20,000-product searches fast: normal queries never run fuzzy scoring at all.

### 5.5 Search-log intelligence

The search engine extracts historical query-product relationships and global product popularity.

The ranking process uses:
- Query-specific product affinity.
- Global product popularity.
- Historical product relationships for recovering relevant candidates.

**Decision:** I included historical search behaviour because product relevance should not depend only on textual similarity.

If customers repeatedly interact with a particular product for a particular query, that behaviour can provide an additional relevance signal.

However, historical popularity is kept as a supporting factor so it does not completely override the current search intent.

---

## 6. Business Decisions and Ranking Strategy

This section documents the important decisions made while implementing the search engine.

### 6.1 Customer brand preference versus private-label promotion

**Business problem:**

The business wants to promote its own-label products, but customers may explicitly search for another brand.

**My decision:**

Customer brand preference takes priority.

The current implementation:
- Adds a relevance boost of 4.0 when the explicitly requested brand matches.
- Applies a penalty of 1.5 to products from other brands.
- Adds a smaller boost of 0.35 to private-label products only when no explicit brand is requested.

**Why I chose this approach:**

I believe customer search intent should come before promotional objectives.

For example, when someone searches for `Godavari milk`, Godavari products should receive priority instead of automatically promoting Thela Select or Thela Fresh.

When the customer searches only for `milk`, a small private-label boost is reasonable because the customer has not expressed a brand preference.

### 6.2 Inventory and out-of-stock products

**Business problem:**

There are two competing requirements:

- Operations prefers hiding products that cannot currently be delivered.
- Category management prefers displaying unavailable products with their expected restock dates.

**My decision:**

I implemented a compromise:

1. In-stock products are ranked first.
2. Active out-of-stock products can still appear after available products.
3. Restock ETA is displayed when available.
4. Discontinued products are excluded through the data-loading logic.
5. Products with no inventory row (41 catalogue SKUs) are excluded because availability cannot be assumed.
6. Inventory rows that do not match a catalogue SKU (9 rows) are ignored.

**Why I chose this approach:**

Completely hiding out-of-stock products removes useful information from customers.

Displaying them after available products maintains product discoverability without misleading customers about immediate availability.

The final interface clearly distinguishes available and unavailable products.

### 6.3 Price constraints

**Business problem:**

Customers frequently search using budget-oriented queries.

For example, `oil under 200` should not return an oil product costing ₹250.

**My decision:**

I implemented hard price filtering when the query parser identifies an explicit price constraint.

- Maximum price excludes products above the requested budget.
- Minimum price excludes products below the requested minimum.
- Price-oriented queries receive additional price-based ranking.

**Why I chose this approach:**

A stated budget is a customer requirement, not merely a ranking preference.

A product outside the requested price range should not appear simply because it has a high text relevance score.

### 6.4 Pack-size matching

**Business problem:**

A customer searching for `atta 5kg` should see 5 kg products before unrelated pack sizes.

**My decision:**

I implemented pack-size relevance boosts:

- A relative size difference of up to 5% receives a stronger boost of 2.0.
- A relative size difference of up to 25% receives a smaller boost of 0.7.
- Products with incompatible size units do not receive this boost.

**Why I chose this approach:**

Exact size matching is important, but allowing a smaller preference boost for close sizes provides some flexibility when an exact pack size is unavailable.

The size boost does not replace the other relevance signals.

### 6.5 Milk and dairy relevance

**Business problem:**

A search for regular milk should not return chocolate products, milk powder or unrelated bakery products at the top.

**My decision:**

I added specific scoring adjustments for milk searches:

- Regular dairy milk receives an additional boost.
- Chocolate and bakery-related matches receive a penalty.
- Flavoured milk and milk powder receive a smaller penalty.
- These adjustments are skipped when the parser identifies a flavour or sweet-milk intent.

**Why I chose this approach:**

General keyword matching can create false positives when multiple products contain similar words.

The additional logic improves relevance for a common grocery search without treating every milk-related query identically.

### 6.6 Ranking and availability

The final ranking uses two levels:

1. Availability tier.
2. Relevance score within each tier.

In-stock products always appear before active out-of-stock products.

For normal queries, relevance score determines the ordering within a tier, with price as a tie-breaking consideration.

For price-oriented queries, price is considered before relevance within the availability tier.

**Decision:** I prioritized deliverability first because showing unavailable products above available alternatives creates a poor customer experience.

### 6.7 Search history: which signals I trust

**Business problem:**

The logs mix real relevance signals with noise: sponsored clicks, browse events, and position bias.

**My decision:**

- Use **search-source clicks and add-to-cart** as relevance signals.
- Exclude **sponsored** events entirely; a paid placement is not evidence of relevance.
- Use **browse** events only to recover products for queries where the old search returned zero results.
- Do **not** multiply scores by raw position. Position measures what was shown, not what was wanted; using it directly would amplify the old ranking.
- Keep history as a **supporting** signal: `1.0 × query affinity` and `0.25 × global popularity`, so a logged click can reorder close candidates but cannot override the current query.

**Why I chose this approach:**

A click on position 1 is partly caused by being at position 1. Trusting it as a strong signal would make the old ranking self-reinforcing. Add-to-cart is weighted 3× a click because it is a stronger purchase signal.

### 6.8 Relevance guards for generic words

**Business problem:**

A single generic word can match too much. Every product in the category `Atta, Rice & Dal` contains the word “rice”, including iodised salt. That made `cheap rice` return salt as the cheapest item.

**My decision:**

- Category text is **not** enough on its own. A product must match the query in its **name, brand or description**.
- The **head word** of the query must match the product. For `red lentils`, `lentils` maps to `dal` and must appear in the product name; `red` alone is not enough.
- A small set of derived-product words (`flour`, `bran`, `water`, `chips`, `sauce`, etc.) is penalised when the customer did not ask for it. This stops `rice` returning `rice flour`.
- A generic `oil` query returns **cooking oil** (`Oils & Ghee`), not hair oil or an “oil control” face wash. Saying `hair`, `face`, `skin`, `body` or `massage` disables this filter, so `hair oil` still works.
- `cheap` / `cheapest` sorts relevant matches by **pack price**, as the assignment states.
- Each base product name is capped at 2 results so near-duplicates cannot fill the top 10.

**Why I chose this approach:**

These are narrow, explainable rules that fixed real failures (`cheap rice` → salt, `red lentils` → chilli powder) without adding an external model or making the engine unpredictable.

---

## 7. Interactive Search Application

The Streamlit application provides a simple interface for customers to search the grocery catalogue.

### Features

- Single search input.
- Example search buttons.
- Product name, brand and category display.
- Pack-size information.
- Price display.
- Stock availability.
- Restock ETA.
- Search response-time metric.
- Parsed query details for development and debugging.

### Running the application

```bash
python -m streamlit run app.py
```

Open the local Streamlit URL shown in the terminal.

### Try the recorded browser demo

The Playwright walkthrough covers 14 scenarios: generic search, hard budgets,
local-language aliases, brands, typos, pack sizes, produce disambiguation, and
unsupported or invalid products. It checks visible results and verifies budget
limits.

```bash
python -m pip install -r requirements-demo.txt
python -m playwright install chromium
python -m streamlit run app.py
# In a second terminal:
python demo/record_demo.py
python demo/convert_video.py
```

The checked demo recording is available as [MP4](demo/video/thelawala-search-demo.mp4)
and [WebM](demo/video/thelawala-search-demo.webm). It includes grocery searches,
local aliases, typos, budget and pack-size queries, produce disambiguation, and
unsupported or nonsense queries. The accuracy work and next-step gates are in
[`ACCURACY_PLAN.md`](ACCURACY_PLAN.md).

### Free deployment

The app is live on [Streamlit Community Cloud](https://thelawala-grocery-search-udxck5zdygttboci5lujip.streamlit.app/).
It deploys from `app.py` on the public `master` branch and uses the catalogue
files in this repository; it needs no API secrets.

> **Windows note:** if `streamlit run app.py` says the command is not recognised, Streamlit is installed for Python but its `Scripts` folder is not on PATH. `python -m streamlit run app.py` avoids that problem. To use the short command, add `%APPDATA%\Python\Python314\Scripts` to PATH.

Example queries:

```text
milk
oil under 200
paalu
kandi pappu
godavari milk
atta 5kg
```

---

## 8. Batch Search

The project includes a separate batch-search module at:

`src/thelawala_search/batch.py`

Its purpose is to process multiple customer queries from a text file and generate structured JSONL results.

The expected batch input format is one query per line.

Example:

```text
milk
oil under 200
paalu
godavari milk
atta 5kg
```

The expected output format is one JSON object per line:

```json
{"query":"milk","results":["SKU001","SKU002"]}
{"query":"oil under 200","results":["SKU003","SKU004"]}
```

### Expected batch behaviour

- Process each input query independently.
- Preserve the original query exactly, including spacing.
- Emit exactly **one output line per input line**, in the same order.
- A blank line produces `{"query": "", "results": []}` rather than being skipped.
- Return up to 10 SKU IDs.
- Maintain best-first ranking.
- Include only valid catalogue SKU identifiers.
- Produce an empty results array when no products match.
- Write valid JSONL output.

Run it with:

```bash
python -m src.thelawala_search.batch queries.txt -o results.jsonl
```

A generated `queries.txt` and `results.jsonl` are included in the repository as the required sample batch output.

---

## 9. Installation and Execution

### Prerequisites

- Python 3.10 or newer.
- pip.
- Git.

### Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd thelawala-search
```

### Create a virtual environment

Windows:

```bash
python -m venv .venv
.venv\Scripts\activate
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Run the application

```bash
python -m streamlit run app.py
```

If PowerShell says `streamlit` is not recognised, use the command above. It calls Streamlit through the same Python interpreter and does not require the `Scripts` folder to be on PATH.

### Run automated tests

```bash
python -m pytest tests/ -v
```

### Run batch search

```bash
python -m src.thelawala_search.batch queries.txt -o results.jsonl
```

### Run quality evaluation

```bash
python eval/evaluate.py
```

### Run the 20k scale benchmark

```bash
python bench/scale_test.py --rows 20000 --queries 100
```

---

## 10. Testing Strategy

`tests/test_search.py` contains **26 passing tests** covering:

| Test category | Example |
|---|---|
| Basic search | milk |
| Local-language aliases | paalu, दूध, పెరుగు, kandi pappu, munagakaya |
| Brand prioritization | godavari milk |
| Price filtering | oil under 200 |
| Pack-size matching | atta 5kg |
| Typo tolerance | panner, MILK CHOCOLAATE |
| Empty query | Empty input |
| Invalid query | fish, phone recharge, xyz123random |
| Inventory ranking | In-stock before out-of-stock |
| Discontinued / unknown inventory | Returned SKUs are known and active |
| Data care | metro_feed paise, fruit/veg 100× price errors |
| Relevance guards | cheap rice returns rice, red lentils returns masoor dal, eggplant returns brinjal |
| Generic oil | lowest price oil returns cooking oil, not hair oil; hair oil still works |
| Batch processing | Blank lines, order, JSONL validity, 10-result cap |

### Search quality evaluation

A successful application run does not prove that results are relevant. I built a small evaluation harness:

```bash
python eval/evaluate.py
```

`eval/queries.csv` contains **64 hand-written queries**. The primary evaluation
is **term-based**, so it is a repeatable regression signal rather than a human
relevance judgement. Seven manually reviewed intent cases in
`eval/behavior_cases.csv` cover product disambiguation and hard business rules.

Current results:

| Metric | Result |
|---|---|
| Precision@10 (term labels) | **0.818** |
| Recall@10 (term labels) | **0.460** |
| NDCG@10 (term labels) | **0.837** |
| MRR@10 / Success@1 | **0.906 / 0.906** |
| Zero-result rate on the evaluation set | **0.094** |
| Manually reviewed behavior cases | **7 / 7 passed** |
| Price constraints respected | Yes |
| Stock labels valid | Yes |
| SKU validity | Yes |
| Historic zero-result query recovery | **552 / 600 distinct queries (92.0%)** |

The historic zero-result replay recovers 552 of 600 distinct queries (92%), but
recovery only means a result exists; it does not prove that the result is
relevant. See [`ACCURACY_PLAN.md`](ACCURACY_PLAN.md) for current limits and the
next accuracy phases.

Price correctness, stock accuracy and SKU validity are also checked directly against the source data.

---

## 11. Performance and Scalability

The search engine is designed to run locally without depending on external search APIs or LLM services during query execution.

Performance-related decisions include:

- Building the inverted index once during initialization.
- Using dictionary-based postings for token retrieval.
- Preprocessing product text and precomputing per-product token sets.
- Converting rows to plain Python tuples so pandas/Arrow row iteration is not repeated per query.
- Running fuzzy matching only when exact matching finds nothing.
- Caching the search engine in Streamlit.
- Reinitializing the cached engine when source-file signatures change.

### Measured 20,000-product benchmark

Run:

```bash
python bench/scale_test.py --rows 20000 --queries 100
```

Measured on this machine (Python 3.14, Windows):

| Metric | Result |
|---|---|
| Rows | 20,000 |
| Index build time | **~4.0 s** |
| Search p50 | **~41.0 ms** |
| Search p95 | **~54.1 ms** |
| Search max | **~92.4 ms** |

The first implementation took ~640 ms per query because it ran fuzzy matching on every product. The final version is roughly **16× faster** and stays under 100 ms at 20,000 products. Index build is a one-time cost; searches reuse it.

---

## 12. Limitations and Future Improvements

Although the current implementation provides a functional grocery search solution, there are opportunities for further improvement.

1. **Evaluation labels are term-based, not fully human-judged.** The metrics catch regressions but overstate relevance for broad terms. A proper next step is 50–100 queries with full graded relevance labels.
2. **Alias coverage is still hand-curated.** It is driven by real zero-result log queries, but new slang and broken Unicode spellings will still fail. A learned query-to-product association model would generalise better.
3. **Recall@10 is low for broad terms.** `oil` or `rice` can have many valid products; showing only 10 necessarily limits recall. This is a product decision, not a bug.
4. **Near-duplicate handling is a cap, not a merge.** Results are capped at 2 per base name; the catalogue is not physically deduplicated.
5. **Tie-breaking is simple.** Equal scores fall back to stock, score and price. No learned ranking model or personalisation is used.
6. **Inventory can be stale.** The engine uses the supplied snapshot; a production system needs frequent updates or an availability service.
7. **The 20k benchmark is synthetic.** It replicates the real catalogue with jittered SKUs and prices. It measures algorithmic scaling, not real-world query distribution.

## 13. Key Design Principles

The implementation follows these principles:

1. **Customer intent first:** Search results should reflect what customers actually request.
2. **Relevant products over promotional bias:** Private-label promotion should not override an explicit brand preference.
3. **Availability awareness:** Deliverable products should rank ahead of unavailable products.
4. **Accurate constraints:** Explicit budgets should be respected as hard filters.
5. **Practical search behaviour:** Local terms, typos and pack sizes should be considered.
6. **Data-driven relevance:** Historical customer interactions should support, not replace, textual relevance.
7. **Local-first architecture:** Search should work without external API dependencies at query time.
8. **Measurable improvements:** Search quality should be evaluated using relevance metrics and real test queries.

---

## 14. Conclusion

Thelawala Grocery Search combines BM25-based retrieval, query understanding, fuzzy matching, historical search signals and business-specific ranking rules to improve grocery product discovery.

The main architectural decision was to build a lightweight local search engine rather than depend on an external search service or an LLM for every customer query.

This approach provides control over ranking behaviour, predictable business rules, and a practical foundation for scaling and further optimization.

The solution aims to balance three important requirements: customer relevance, product availability and business objectives.
