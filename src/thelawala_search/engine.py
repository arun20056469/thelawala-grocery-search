from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from rapidfuzz import fuzz

from .data_loader import load_catalog_and_inventory
from .log_signals import extract_log_signals, normalize_query_key
from .query_parser import ParsedQuery, QueryParser


class ThelawalaSearchEngine:
    """Local hybrid grocery search: BM25 + query parsing + fuzzy/log signals."""

    # Colour/flavour/form words that usually identify a genuinely different
    # product. If the customer asks for one and no candidate carries it, the
    # catalogue does not sell that variant; returning a plain product would be
    # misleading. "rice" should not become "brown rice" just because both are rice.
    VARIANT_WORDS = {
        "brown", "orange", "apple", "idli", "strawberry", "blueberry",
        "pineapple", "pomegranate", "grape", "lemon", "guava", "mango",
        "chocolate", "vanilla", "badam", "butterscotch", "diet",
        "crunchy", "creamy", "instant", "filter", "double", "toned",
        "full", "salted", "unsalted", "sweet", "plain", "classic",
    }

    # Broad category searches are allowed to match on category alone. These
    # phrases are chosen so they cannot collide with a real product word
    # ("rice", "dal", "oil" are deliberately absent).
    CATEGORY_QUERY_PHRASES = {
        "snacks", "beverages", "frozen", "household", "personal care",
        "baby care", "fruits", "vegetables", "bakery", "dairy",
    }

    def __init__(
        self,
        catalog_path: str | Path = "data/catalog.csv",
        inventory_path: str | Path = "data/inventory.csv",
        log_path: str | Path = "data/search_log.jsonl",
    ) -> None:
        self.catalog_path = Path(catalog_path)
        self.inventory_path = Path(inventory_path)
        self.log_path = Path(log_path)
        self.reload()

    def reload(self) -> None:
        self.df = load_catalog_and_inventory(self.catalog_path, self.inventory_path)
        valid_skus = set(self.df["sku_id"].astype(str))
        self.global_pop, self.query_affinity, self.learned_expansions = extract_log_signals(
            self.log_path, valid_skus
        )
        self._build_bm25_index()

        vocabulary: set[str] = set()
        for column in ("clean_name", "clean_brand", "clean_category", "clean_desc"):
            for value in self.df[column].tolist():
                vocabulary.update(token for token in value.split() if len(token) >= 3 and not token.isdigit())
        brands = set(self.df["clean_brand"].unique())
        self.parser = QueryParser(known_brands=brands, vocabulary=vocabulary)

        # Plain Python tuples are much faster than pandas row iteration at
        # query time, especially on Arrow-backed string columns.
        row_columns = [
            "inventory_known", "effective_price", "clean_name", "clean_brand",
            "clean_category", "clean_desc", "sku_id", "size_val", "size_unit",
            "name", "brand", "category", "size", "price", "supplier", "in_stock",
            "stock_qty", "restock_eta", "is_private_label", "base_name",
        ]
        self._rows = []
        for row in self.df[row_columns].itertuples(index=False, name=None):
            name, brand, description = row[2], row[3], row[5]
            primary = set((name + " " + brand + " " + description).split())
            self._rows.append(row + (primary, set(name.split())))

        # A single produce name (onion, apple, ginger, etc.) should resolve to
        # the produce item when the same word also appears in a snack or sauce
        # name. This uses the catalogue's existing category assignments.
        produce_rows = self.df[self.df["clean_category"].eq("fruits & vegetables")]
        produce_token_counts: Counter[str] = Counter()
        for name in produce_rows["clean_name"].tolist():
            produce_token_counts.update(set(name.split()))
        self._produce_query_tokens = {
            token for token, count in produce_token_counts.items()
            if count >= 2 and token not in {"fresh", "local", "farm", "thela"}
        }

    def _build_bm25_index(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.n_docs = len(self.df)
        if not self.n_docs:
            self.avgdl = 1.0
            self.doc_lengths = np.array([], dtype=float)
            self.idf = {}
            self.postings = defaultdict(list)
            return

        doc_tokens = []
        document_frequency: Counter[str] = Counter()
        for row in self.df.itertuples(index=False):
            tokens = (
                row.clean_name.split() * 3
                + row.clean_brand.split() * 2
                + row.clean_category.split()
                + row.clean_desc.split()
            )
            doc_tokens.append(tokens)
            document_frequency.update(set(tokens))

        self.doc_lengths = np.asarray([len(tokens) for tokens in doc_tokens], dtype=float)
        self.avgdl = float(self.doc_lengths.mean()) or 1.0
        self.idf = {
            token: math.log(1.0 + (self.n_docs - frequency + 0.5) / (frequency + 0.5))
            for token, frequency in document_frequency.items()
        }
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for index, tokens in enumerate(doc_tokens):
            for token, frequency in Counter(tokens).items():
                self.postings[token].append((index, frequency))

    def _score_bm25(self, tokens: list[str]) -> np.ndarray:
        scores = np.zeros(self.n_docs, dtype=float)
        for token in set(tokens):
            for doc_index, frequency in self.postings.get(token, []):
                length = self.doc_lengths[doc_index]
                denominator = frequency + self.k1 * (1 - self.b + self.b * length / self.avgdl)
                scores[doc_index] += self.idf[token] * frequency * (self.k1 + 1) / denominator
        return scores

    @staticmethod
    def _unit_price(price: float, size_val: object, size_unit: object) -> float:
        """Comparable price per kg/litre/piece for 'cheapest' queries."""
        if not size_val or not size_unit:
            return price
        try:
            quantity = float(size_val)
        except (TypeError, ValueError):
            return price
        if quantity <= 0:
            return price
        return price / quantity

    @staticmethod
    def _is_searchable_token(token: str) -> bool:
        stop = {
            "the", "and", "for", "with", "of", "pack", "packet", "piece",
            "pieces", "nos", "new",
        }
        return bool(token) and not token.isdigit() and len(token) >= 3 and token not in stop

    def _head_token(self, parsed: ParsedQuery) -> str | None:
        """The last meaningful word is usually the product type: 'red lentils' -> 'dal'."""
        candidates = [token for token in reversed(parsed.tokens) if self._is_searchable_token(token)]
        return candidates[0] if candidates else None

    def search_with_details(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        if not str(query or "").strip():
            return []
        limit = max(0, min(int(limit), 10))
        if limit == 0:
            return []

        parsed: ParsedQuery = self.parser.parse(query)
        original_key = normalize_query_key(query)
        expanded_key = normalize_query_key(parsed.expanded_query)

        content_tokens = [token for token in parsed.tokens if self._is_searchable_token(token)]
        if parsed.explicit_brand:
            brand_tokens = set(parsed.explicit_brand.split())
            stripped = [token for token in content_tokens if token not in brand_tokens]
            if stripped:
                content_tokens = stripped

        # If the query has no meaningful tokens and no explicit brand, we cannot
        # make a reliable product match (e.g. "xyz123random").
        if not content_tokens and not parsed.explicit_brand:
            return []

        head_token = self._head_token(parsed)
        if head_token and head_token in set(parsed.explicit_brand.split() if parsed.explicit_brand else []):
            head_token = next(
                (token for token in reversed(content_tokens) if token not in parsed.explicit_brand.split()),
                None,
            )

        scores = self._score_bm25(content_tokens)
        if content_tokens != parsed.tokens:
            scores = np.maximum(scores, 0.75 * self._score_bm25(parsed.tokens))
        has_exact_matches = bool(scores.any())

        learned = self.learned_expansions.get(original_key, set()) | self.learned_expansions.get(expanded_key, set())
        affinity = self.query_affinity.get(original_key, self.query_affinity.get(expanded_key, {}))
        candidates = []

        non_brand_tokens = [
            token for token in content_tokens
            if not (parsed.explicit_brand and token in parsed.explicit_brand.split())
        ]
        query_token_set = set(parsed.tokens)
        # Broad category search ("snacks", "beverages", "frozen") is a valid
        # customer intent, but category text must not rescue normal product
        # queries ("rice" must not return salt). Only an exact broad-category
        # phrase gets this path.
        category_query = " ".join(non_brand_tokens) in self.CATEGORY_QUERY_PHRASES
        produce_query = (
            len(non_brand_tokens) == 1
            and non_brand_tokens[0] in self._produce_query_tokens
        )
        # Modifiers that usually mean a genuinely different product from the
        # base ingredient. "powder" and "oil" are deliberately excluded because
        # for spices and oilseeds they are the normal product form.
        modifier_nouns = {
            "flour", "bran", "paste", "sauce", "ketchup", "soap",
            "shampoo", "cream", "lotion", "wash", "cleaner", "noodles",
            "water", "juice", "drink", "soda", "chips",
        }

        for index, (
            inventory_known, effective_price, name, brand, category, description,
            sku_id, size_val, size_unit, display_name, display_brand,
            display_category, display_size, raw_price, supplier, in_stock,
            stock_qty, restock_eta, is_private_label, base_name,
            searchable_primary, name_tokens,
        ) in enumerate(self._rows):
            # Unknown inventory is excluded: availability cannot be assumed.
            if not inventory_known:
                continue

            if produce_query and category != "fruits & vegetables":
                continue

            price = float(effective_price)
            if parsed.max_price is not None and price > parsed.max_price:
                continue
            if parsed.min_price is not None and price < parsed.min_price:
                continue

            base = float(scores[index])
            if category_query:
                # Category membership is the relevance signal; do not let a
                # brand that happens to contain the category word ("Godavari
                # Dairy") dominate a broad "dairy" search.
                base = 1.0
            fuzzy_bonus = 0.0
            # Fuzzy is a fallback: only run it when exact matching found nothing.
            # Running it on every product for every query is the main cost at 20k.
            if base == 0 and not has_exact_matches and parsed.expanded_query:
                similarity = fuzz.token_set_ratio(parsed.expanded_query, f"{name} {brand}")
                if similarity >= 86:
                    fuzzy_bonus = (similarity - 80) * 0.08

            recovered = sku_id in learned
            if base <= 0 and fuzzy_bonus <= 0 and not recovered:
                continue

            # Category text is useful for a small relevance boost, but it must
            # never be the only reason a product is returned. Otherwise every
            # product in "Atta, Rice & Dal" matches "rice" (even salt).
            searchable_all = searchable_primary | set(category.split())
            if category_query:
                category_tokens = set(category.split())
                if not all(token in category_tokens for token in non_brand_tokens):
                    continue
                primary_hits = hits = len(non_brand_tokens)
                coverage = 1.0
            elif non_brand_tokens:
                primary_hits = sum(token in searchable_primary for token in non_brand_tokens)
                hits = sum(token in searchable_all for token in non_brand_tokens)
                if primary_hits == 0 and not recovered and fuzzy_bonus == 0:
                    continue
                # The head word is usually the product type. Requiring it in
                # name/brand/description stops "red lentils" matching chilli.
                if head_token and head_token not in searchable_primary and not recovered and fuzzy_bonus == 0:
                    continue
                # If the customer asked for a colour/flavour/form variant that
                # no candidate has, do not substitute a different variant.
                missing_variant = [
                    token for token in non_brand_tokens
                    if token in self.VARIANT_WORDS and token not in searchable_primary
                ]
                if missing_variant and not recovered and fuzzy_bonus == 0:
                    continue
                coverage = hits / len(non_brand_tokens)
            else:
                primary_hits, hits, coverage = len(parsed.tokens), len(parsed.tokens), 1.0

            # A generic "oil" search means cooking oil, not hair oil or an
            # "oil control" face wash. If the customer says hair/face/skin, the
            # filter is skipped so those searches still work.
            if "oil" in non_brand_tokens and not (query_token_set & {"hair", "face", "skin", "body", "massage"}):
                if category != "oils & ghee":
                    continue

            # Generic "cream" means dairy/culinary cream, not shaving cream.
            # "fresh cream" is a specific product the catalogue does not sell,
            # so an ice cream or full-cream-milk substitute would be wrong.
            if "cream" in non_brand_tokens and "shaving" not in query_token_set:
                if category == "personal care":
                    continue
                if "fresh" in non_brand_tokens and "fresh cream" not in name:
                    continue
                if not any(token.startswith("biscu") for token in query_token_set) and (
                    "biscuit" in name or "biscuits" in name
                ):
                    continue

            score = base + fuzzy_bonus + (1.5 if recovered else 0.0)
            if non_brand_tokens:
                score *= 0.65 + 0.55 * coverage
                phrase = " ".join(non_brand_tokens)
                if len(phrase) >= 3 and phrase in name:
                    score += 1.2

            # Penalize compound products when the query asks for a plain base
            # product. "rice" should not return "rice flour"; "milk" should not
            # return "milk powder" unless the query asked for those modifiers.
            name_tokens_list = name.split()
            for token in non_brand_tokens:
                if token in name_tokens and token not in modifier_nouns:
                    conflicting = (name_tokens & modifier_nouns) - query_token_set
                    if conflicting:
                        # Stronger penalty when modifier appears after the query
                        # token in the product name ("rice flour" vs "flour rice").
                        try:
                            token_pos = name_tokens_list.index(token)
                        except ValueError:
                            token_pos = -1
                        after = set(name_tokens_list[token_pos + 1:]) if token_pos >= 0 else set()
                        if after & conflicting:
                            score -= 20.0
                        else:
                            score -= 2.5

            # Keep generic "milk" focused on plain dairy milk.
            if "milk" in non_brand_tokens and not parsed.is_flavor_or_sweet_milk:
                if category == "dairy & eggs" and not any(
                    term in name for term in ("chocolate", "flavoured", "flavored", "powder", "buttermilk")
                ):
                    score += 2.5
                elif any(term in name for term in ("chocolate", "flavoured", "flavored")) or category == "bakery & snacks":
                    score -= 3.0
                elif "powder" in name or "buttermilk" in name:
                    score -= 1.0

            if parsed.explicit_brand:
                score += 4.0 if brand == parsed.explicit_brand else -1.5
            elif is_private_label:
                score += 0.35

            if parsed.target_size_val is not None and parsed.target_size_unit == size_unit and size_val is not None:
                relative_difference = abs(float(size_val) - parsed.target_size_val) / max(parsed.target_size_val, 1.0)
                if relative_difference <= 0.05:
                    score += 2.0
                elif relative_difference <= 0.25:
                    score += 0.7

            score += 1.0 * affinity.get(sku_id, 0.0)
            score += 0.25 * self.global_pop.get(sku_id, 0.0)

            if parsed.sort_by_price_asc:
                score += max(0.0, 1.5 - price / 200.0)
            if score <= 0:
                continue

            unit_price = self._unit_price(price, size_val, size_unit)
            metadata = {
                "sku_id": str(sku_id),
                "name": display_name,
                "brand": display_brand,
                "category": display_category,
                "size": display_size,
                "price": price,
                "raw_price": float(raw_price),
                "unit_price": round(unit_price, 2),
                "supplier": supplier,
                "in_stock": bool(in_stock),
                "stock_qty": int(stock_qty),
                "restock_eta": restock_eta or None,
                "score": round(score, 4),
                "base_name": base_name,
            }
            # Stock is a hard first-level sort; relevance determines order within each tier.
            stock_tier = 1 if in_stock else 0
            candidates.append((stock_tier, score, price, metadata))

        if parsed.sort_by_price_asc:
            # "cheapest/cheap" means lowest pack price first, as the assignment states.
            candidates.sort(key=lambda item: (-item[0], item[2], -item[1]))
        else:
            candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))

        # Near-duplicate products (e.g. "(New)" variants) should not crowd out
        # other relevant products in the top 10.
        selected: list[dict[str, Any]] = []
        name_counts: dict[str, int] = {}
        for candidate in candidates:
            base_name = candidate[3]["base_name"]
            if name_counts.get(base_name, 0) >= 2:
                continue
            name_counts[base_name] = name_counts.get(base_name, 0) + 1
            selected.append(candidate[3])
            if len(selected) >= limit:
                break
        return selected

    def search(self, query: str, limit: int = 10) -> list[str]:
        return [item["sku_id"] for item in self.search_with_details(query, limit=limit)]

