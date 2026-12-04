# Thelawala Grocery Search — Explained Simply

This document explains the whole project in plain language. It is written so a 10th-grade student can understand what we built, why we built it that way, and what the results mean.

---

## 1. The story in one paragraph

Thelawala is an online grocery store. Customers type short searches like `milk`, `paalu`, `oil under 200` or `atta 5kg`. The old search was bad: about **43 out of every 100 searches returned nothing**. We built a new local search engine that understands English, Telugu and Hindi words, common spelling mistakes, brand names, budgets and pack sizes. It then ranks products using relevance, stock availability and business rules, and returns the best 10 products. It runs on a normal computer without calling any external search service or AI at search time.

---

## 2. What was wrong before?

The old search only matched exact product names. But customers do not search like a catalogue. They search like people:

| What the customer types | What they actually mean |
|---|---|
| `paalu` | milk (Telugu) |
| `kandi pappu` | toor dal (Telugu) |
| `panner` | paneer (spelling mistake) |
| `godavari milk` | milk from the Godavari brand |
| `oil under 200` | oil costing ₹200 or less |
| `atta 5kg` | atta in a 5 kg pack |
| `cheap rice` | rice, lowest price first |
| `fish` | something we do not sell |

If the old search did not find the exact word, it showed nothing. That is why 43% of searches failed.

---

## 3. The three data files

Think of the project as three notebooks:

| File | What it holds | Simple example |
|---|---|---|
| `catalog.csv` | The products | Name, brand, category, size, price, supplier |
| `inventory.csv` | The stock | How many are left, active or discontinued, restock date |
| `search_log.jsonl` | Past customer behaviour | What people searched and what they clicked |

The catalogue has **1,102 products**. The inventory has **1,070 rows**. The logs have **6,578 searches**.

---

## 4. Problems we found in the data

Real data is messy. We checked it before building the search.

| Problem | What we found | What we did |
|---|---|---|
| Different price units | `metro_feed` prices are in paise, so `8600` means ₹86 | Divided those prices by 100 |
| 100× price mistakes | Some apples were listed at `23068` | Divided fruit/vegetable prices above 2000 by 100 |
| Discontinued products | 82 products are discontinued | Removed them; never show them |
| Products with no stock row | 41 catalogue products have no inventory row | Hide them; we cannot assume they are available |
| Extra inventory rows | 9 inventory rows do not match any product | Ignore them |
| Zero stock | 163 products have zero units | Show them after in-stock products, with a restock date if known |
| Duplicate names | 38 name groups, mostly different pack sizes | Allow at most 2 results with the same base name |
| Sponsored clicks | 108 log events are paid placements | Do not trust them as relevance |
| Old search failure | 42.3% of logged searches returned zero results | Use these as a real test set |

This is an important part of the assignment: finding and handling dirty data is part of the job.

---

## 5. How a search works, step by step

Imagine a librarian who knows every product.

### Step 1: Understand the query

The **query parser** cleans the sentence and pulls out the important parts.

Example: `atta 5kg under 200`

- Product word: `atta`
- Pack size: 5 kg
- Maximum price: ₹200
- Brand: none

It also translates known local words:

- `paalu` / `పాలు` → milk
- `kandi pappu` → toor dal
- `दूध` → milk
- `panner` → paneer
- `eggplant` → brinjal

This is done with a hand-written dictionary. It is not a general translator; it only contains words we checked against the catalogue or real searches.

### Step 2: Find candidate products (BM25)

The engine gives every product a score. The scoring method is called **BM25**.

A simple way to think about BM25: it is like a library index. Words that appear in many products (like "and") are less useful. Words that appear in only a few products (like "paneer") are very useful. BM25 also stops very long product names from winning just because they contain more words.

We give different parts of a product different importance:

| Product part | Weight | Why |
|---|---|---|
| Name | 3× | The name is the strongest clue |
| Brand | 2× | Important when someone searches a brand |
| Category | 1× | A small hint, but never enough alone |
| Description | 1× | Extra context |

### Step 3: Help with spelling mistakes (fuzzy matching)

Sometimes the customer types `panner` instead of `paneer`. The parser corrects known typos.

If a whole query has no exact matches, the engine uses **fuzzy matching**: it measures how similar two words are. A score of 86 or more is treated as a possible match.

Fuzzy matching is only a fallback. If we used it on every product for every search, search would become slow and approximate matches could beat exact ones.

### Step 4: Apply the business rules

Once products are found, we adjust their scores:

- A matching brand gets a boost.
- Other brands get a small penalty.
- Thelawala's own brands get a small boost only when the customer did not name a brand.
- A matching pack size gets a boost.
- `milk` favours plain dairy milk and penalises chocolate or bakery items.
- Derived products like `rice flour` are pushed down when the customer asked for plain `rice`.
- Products with no stock are placed after in-stock products.

### Step 5: Put products in order

The final order has two levels:

1. **Availability:** in-stock first, out-of-stock after.
2. **Relevance:** best score first inside each group.

For `cheap` queries, price comes before relevance inside the availability group.

### Step 6: Return the top 10

The engine returns at most 10 SKU IDs, best first. If nothing matches, it returns an empty list. It does not crash.

---

## 6. What the search understands

| Customer types | What happens | Example result |
|---|---|---|
| `milk` | Plain milk first | Gomatha Toned Milk |
| `paalu`, `दूध` | Same as milk | Milk products |
| `kandi pappu` | Same as toor dal | Toor dal products |
| `panner` | Corrected to paneer | Paneer products |
| `godavari milk` | Godavari brand first | Godavari Dairy Milk |
| `oil under 200` | Nothing above ₹200 | Cheap oils only |
| `atta 5kg` | 5 kg packs first | 5 kg atta |
| `cheap rice` | Rice, cheapest first | Lowest-price rice |
| `fish`, `phone recharge` | Not sold | Empty list |
| `xyz123random` | Nonsense | Empty list |
| empty or spaces | No query | Empty list |

---

## 7. The seven business rules, and what we chose

Different teams wanted different things. Some wishes conflict. We had to choose and explain.

### B1. Own brand vs the customer's brand

**Conflict:** The business wants to promote Thela Select and Thela Fresh. A customer may ask for Godavari.

**Our choice:** The customer's brand wins.

**Why:** If someone types `godavari milk`, showing Thela Select first feels like the shop is ignoring them. We still give Thela products a small boost when the customer does not name a brand.

### B2. Out-of-stock products

**Conflict:** Operations wants them hidden. Category management wants them shown with a restock date.

**Our choice:** Show them after in-stock products, with the restock date.

**Why:** Hiding them loses useful information. Showing them first would mislead customers about delivery. Showing them later is a fair compromise.

### B3. Budget

**Example:** `oil under 200`.

**Our choice:** The budget is a hard rule.

**Why:** A budget is a requirement, not a hint. A ₹250 oil should not appear just because its name matches well.

### B4. Pack size

**Example:** `atta 5kg`.

**Our choice:** Exact size gets a strong boost. Sizes within 25% get a small boost. Different units get no boost.

**Why:** Customers usually want the exact pack, but if it is unavailable, a close size can still be useful.

### B5. Generic searches

**Example:** `milk` can match chocolate milk, milk powder, bakery items and plain milk.

**Our choice:** Plain dairy milk gets a boost. Chocolate and bakery matches are pushed down. Flavour words such as `chocolate` cancel this rule.

**Why:** Most people typing `milk` want drinking milk, not a chocolate bar. But if they type `chocolate milk`, they clearly want chocolate.

### B6. Discontinued and unknown stock

**Our choice:** Discontinued products are removed. Products with no stock row are hidden.

**Why:** We cannot promise delivery for a product we cannot confirm exists in stock. It is better to show fewer products than to break a promise.

### B7. Search history

**What the logs contain:** Clicks, add-to-cart events, sponsored events and browse events.

**Our choice:**

- Trust search clicks and add-to-cart.
- Ignore sponsored events; paying for a placement does not make a product relevant.
- Use browse events only to recover products for searches that previously failed.
- Do not simply reward position 1. Position 1 is often clicked because it is at position 1.

**Why:** A paid click is not a real signal, and position bias can make the old ranking repeat itself forever. Add-to-cart is weighted 3× a click because it is a stronger sign of intent.

---

## 8. A real bug we fixed: why `cheap rice` returned salt

This is a good example of why data care matters.

The category `Atta, Rice & Dal` contains the word "rice". Salt is also in that category. The old engine gave salt a score just because the category contained "rice". Then `cheap` sorted by price, and ₹22 salt became the first result.

We fixed it in three ways:

1. A product must match the query in its **name, brand or description** — not just its category.
2. The **head word** of the query (usually the product type) must match. For `red lentils`, `lentils` maps to `dal` and must appear in the name. Matching only `red` is not enough.
3. Derived products such as `rice flour` are pushed down when the customer asked for plain `rice`.

Now `cheap rice` returns rice, cheapest first. `red lentils` returns masoor dal. `eggplant` returns brinjal.

The same idea applies to oil. A generic `oil` search means cooking oil, so hair oil and “oil control” face wash are filtered out. If the customer says `hair oil` or `face wash`, the filter turns off and those products appear.

---

## 9. The app

The app is built with **Streamlit**. It has:

- One search box.
- Example search buttons.
- Product name, brand, category, size and price.
- An **In stock** or **Out of stock** label.
- The restock date when known.
- Response time, so you can see how fast it is.
- Developer details showing how the query was understood.

Run it with:

```bash
python -m streamlit run app.py
```

If PowerShell says `streamlit` is not recognised, the command above still works because it runs Streamlit through Python directly.

---

## 10. Batch search

The batch script reads a text file, one query per line, and writes a JSONL file, one JSON object per line.

```bash
python -m src.thelawala_search.batch queries.txt -o results.jsonl
```

Example output:

```json
{"query": "milk", "results": ["MF40423", "MF24704"]}
{"query": "fish", "results": []}
```

Rules:

- Same order as the input.
- One line per input line, even if the line is blank.
- At most 10 SKU IDs.
- Only real catalogue SKUs.
- Empty list when nothing matches.
- Valid JSON on every line.

---

## 11. Tests

The project has **26 automated tests**. They check:

- Empty queries return an empty list.
- At most 10 results.
- Local-language words such as `paalu`, `दूध` and `kandi pappu`.
- Typos such as `panner` and `MILK CHOCOLAATE`.
- Brand search such as `godavari milk`.
- Budget search such as `oil under 200`.
- Pack-size search such as `atta 5kg`.
- `cheap rice` returns rice, not salt.
- `red lentils` returns masoor dal.
- `eggplant` returns brinjal.
- `lowest price oil` returns cooking oil, not hair oil.
- In-stock products come before out-of-stock products.
- Discontinued and unknown-stock products are never returned.
- Price-unit fixes are correct.
- Batch output is valid JSONL, keeps order, handles blank lines and is capped at 10.

Run them with:

```bash
python -m pytest tests/ -q
```

All 26 pass.

---

## 12. How we measured quality

It is not enough to say "the app runs". We need numbers.

The evaluation set has **57 hand-written queries** covering every query type. For each query we know what product word should appear in the results.

### What the metrics mean

- **Precision@10:** Of the 10 results shown, how many are relevant? Higher is better.
- **Recall@10:** Of all relevant products in the catalogue, how many did we show in the top 10? Higher is better.
- **NDCG@10:** Are the most relevant products near the top? Higher is better.

### Our results

| Metric | Result |
|---|---|
| Precision@10 | **0.814** |
| Recall@10 | **0.456** |
| NDCG@10 | **0.835** |
| Price constraints respected | Yes |
| Stock labels valid | Yes |
| SKU validity | Yes |
| Previously-failed log queries now returning results | **552 out of 600 (92%)** |

Recall is low for broad words like `oil` because there may be dozens of valid oils and we can show only 10. That is a deliberate product limit, not a bug.

The most useful number for the business is the last one: the old search failed 42.3% of the time, and 92% of the distinct queries that used to fail now return at least one product. Most of the remaining ones are things Thelawala does not sell, such as `fish`, `medicine`, `phone recharge` or `cake`.

Run the evaluation with:

```bash
python eval/evaluate.py
```

---

## 13. Speed at 20,000 products

The catalogue will grow from about 1,100 to 20,000 products. We tested that.

| Measurement | Result |
|---|---|
| Products | 20,000 |
| Index build time | ~4.0 seconds |
| Median search time | ~41.0 ms |
| 95th percentile search time | ~54.1 ms |
| Slowest search | ~92.4 ms |

The first version took about **640 ms per search** because it tried fuzzy matching on every product. We changed fuzzy matching to a fallback, precomputed product tokens, and stopped iterating through pandas rows on every query. The final version is about **16× faster** and stays under 100 ms.

The index is built **once**, not on every search.

Run the benchmark with:

```bash
python bench/scale_test.py --rows 20000 --queries 100
```

---

## 14. What is still weak

An honest project lists its weak points.

1. **The evaluation labels are simple word matches, not full human judgements.** They catch regressions but can overstate relevance for broad queries.
2. **The alias list is hand-made.** It is based on real failed searches, but new slang or badly typed Telugu will still fail.
3. **Recall@10 is low for broad products.** Showing only 10 results limits how many relevant products can appear.
4. **Near-duplicates are capped, not merged.** The catalogue is not physically cleaned.
5. **Inventory can be stale.** We use the supplied snapshot; a real shop needs live stock updates.
6. **The 20,000-product test is synthetic.** It copies the real catalogue with new SKU IDs. It measures speed, not real customer behaviour.

---

## 15. Small dictionary

| Word | Simple meaning |
|---|---|
| **SKU** | A unique ID for one product |
| **Query** | What the customer types in the search box |
| **Token** | One word after cleaning the query |
| **Index** | A pre-built map from words to products, like a book index |
| **BM25** | A scoring method that rewards rare, useful words and avoids long-name bias |
| **Fuzzy matching** | Finding words that are similar even if spelled differently |
| **Precision@10** | How many of the top 10 results are relevant |
| **Recall@10** | How many relevant products made it into the top 10 |
| **NDCG@10** | A ranking score that rewards putting the best results first |
| **Hard filter** | A rule that removes products completely, such as a budget limit |
| **Tier** | A group used for ordering, such as in-stock vs out-of-stock |

---

## 16. The one-sentence summary

We turned messy grocery data and messy human language into a fast local search that returns the right products, respects the business rules, and shows its quality with real numbers.
