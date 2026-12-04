"""Search quality evaluation.

This is a small, honest evaluation harness. Relevance labels are
term-based: a product is treated as relevant when its name contains the
expected product term from eval/queries.csv. This is not a full human
relevance judgement, but it catches the main query types and regressions.

Run from the repository root:
    python eval/evaluate.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.thelawala_search.engine import ThelawalaSearchEngine  # noqa: E402
from src.thelawala_search.log_signals import normalize_query_key  # noqa: E402

K = 10


def precision_at_k(relevant: list[bool], k: int = K) -> float:
    top = relevant[:k]
    return sum(top) / len(top) if top else 0.0


def recall_at_k(relevant: list[bool], total_relevant: int, k: int = K) -> float:
    if total_relevant <= 0:
        return 0.0
    return sum(relevant[:k]) / total_relevant


def reciprocal_rank(relevant: list[bool], k: int = K) -> float:
    for index, flag in enumerate(relevant[:k]):
        if flag:
            return 1.0 / (index + 1)
    return 0.0


def success_at_k(relevant: list[bool], k: int) -> float:
    return 1.0 if any(relevant[:k]) else 0.0


def dcg(gains: list[float]) -> float:
    return sum(gain / math.log2(index + 2) for index, gain in enumerate(gains))


def ndcg_at_k(relevant: list[bool], total_relevant: int, k: int = K) -> float:
    if total_relevant <= 0:
        return 0.0
    gains = [1.0 if flag else 0.0 for flag in relevant[:k]]
    ideal = [1.0] * min(total_relevant, k)
    ideal_dcg = dcg(ideal)
    return dcg(gains) / ideal_dcg if ideal_dcg else 0.0


def evaluate(engine: ThelawalaSearchEngine, queries_path: Path) -> dict:
    frame = pd.read_csv(queries_path, dtype=str).fillna("")
    rows = []
    for _, row in frame.iterrows():
        query = row["query"]
        expected = row["relevant_name_terms"].strip().lower()
        results = engine.search_with_details(query, limit=K)
        if expected:
            flags = [expected in item["name"].lower() for item in results]
            total_relevant = len(
                engine.df[engine.df["clean_name"].str.contains(expected, regex=False)]
            )
        else:
            flags = [False for _ in results]
            total_relevant = 0
        rows.append({
            "query": query,
            "expected": expected,
            "returned": len(results),
            "precision": precision_at_k(flags),
            "recall": recall_at_k(flags, total_relevant),
            "ndcg": ndcg_at_k(flags, total_relevant),
            "rr": reciprocal_rank(flags),
            "success@1": success_at_k(flags, 1),
            "success@5": success_at_k(flags, 5),
            "price_ok": all(
                (engine.parser.parse(query).max_price is None or item["price"] <= engine.parser.parse(query).max_price)
                for item in results
            ),
            "stock_label_ok": all(isinstance(item["in_stock"], bool) for item in results),
            "sku_valid": all(item["sku_id"] in set(engine.df["sku_id"]) for item in results),
        })
    details = pd.DataFrame(rows)
    summary = {
        "queries": len(details),
        "precision@10": round(details["precision"].mean(), 3),
        "recall@10": round(details["recall"].mean(), 3),
        "ndcg@10": round(details["ndcg"].mean(), 3),
        "mrr@10": round(details["rr"].mean(), 3),
        "success@1": round(details["success@1"].mean(), 3),
        "success@5": round(details["success@5"].mean(), 3),
        "zero_result_rate": round((details["returned"] == 0).mean(), 3),
        "price_constraints_ok": bool(details["price_ok"].all()),
        "stock_labels_ok": bool(details["stock_label_ok"].all()),
        "sku_validity_ok": bool(details["sku_valid"].all()),
    }
    return {"summary": summary, "details": details}


def evaluate_behavior_cases(engine: ThelawalaSearchEngine, cases_path: Path) -> dict:
    """Check manually reviewed intent rules that word-overlap labels miss."""
    frame = pd.read_csv(cases_path, dtype=str).fillna("")
    rows = []
    for _, case in frame.iterrows():
        query = case["query"]
        results = engine.search_with_details(query, limit=K)
        expected_terms = case["expected_first_terms"].strip().lower()
        expected_category = case["expected_category"].strip().lower()
        expected_empty = case["expected_empty"].strip().lower() == "true"
        max_price = case["max_price"].strip()
        checks = {
            "empty_ok": (not results) if expected_empty else True,
            "first_result_ok": (
                bool(results) and all(term in results[0]["name"].lower()
                                      for term in expected_terms.split("|"))
            ) if expected_terms else (bool(results) if not expected_empty else True),
            "category_ok": all(
                item["category"].lower() == expected_category for item in results
            ) if expected_category else True,
            "price_order_ok": (
                [item["price"] for item in results]
                == sorted(item["price"] for item in results)
            ) if case["price_ascending"].strip().lower() == "true" else True,
            "max_price_ok": all(item["price"] <= float(max_price) for item in results)
            if max_price else True,
        }
        rows.append({"query": query, **checks, "passed": all(checks.values())})
    details = pd.DataFrame(rows)
    return {
        "cases": len(details),
        "pass_rate": round(float(details["passed"].mean()), 3) if len(details) else 0.0,
        "all_passed": bool(details["passed"].all()),
        "details": details,
    }


def historic_zero_result_recovery(engine: ThelawalaSearchEngine, log_path: Path) -> dict:
    """Replay old zero-result queries. Some are genuinely not sold."""
    zero_queries: dict[str, int] = {}
    if log_path.exists():
        with log_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if int(record.get("results_count") or 0) != 0:
                    continue
                query = normalize_query_key(record.get("query", ""))
                if query:
                    zero_queries[query] = zero_queries.get(query, 0) + 1
    recovered = sum(1 for query in zero_queries if engine.search(query, limit=1))
    return {
        "distinct_zero_result_queries": len(zero_queries),
        "recovered_now": recovered,
        "recovery_rate": round(recovered / len(zero_queries), 3) if zero_queries else 0.0,
    }


def main() -> None:
    engine = ThelawalaSearchEngine(
        catalog_path=ROOT / "data" / "catalog.csv",
        inventory_path=ROOT / "data" / "inventory.csv",
        log_path=ROOT / "data" / "search_log.jsonl",
    )
    report = evaluate(engine, ROOT / "eval" / "queries.csv")
    behavior = evaluate_behavior_cases(engine, ROOT / "eval" / "behavior_cases.csv")
    historic = historic_zero_result_recovery(engine, ROOT / "data" / "search_log.jsonl")

    print("Evaluation summary")
    print("------------------")
    for key, value in report["summary"].items():
        print(f"{key}: {value}")
    print("\nManually reviewed intent cases")
    print("-------------------------------")
    print(f"cases: {behavior['cases']}")
    print(f"pass_rate: {behavior['pass_rate']}")
    print(f"all_passed: {behavior['all_passed']}")
    print("\nHistoric zero-result recovery")
    print("-----------------------------")
    for key, value in historic.items():
        print(f"{key}: {value}")

    details_path = ROOT / "eval" / "results_detail.csv"
    report["details"].to_csv(details_path, index=False)
    print(f"\nPer-query details written to {details_path}")
    behavior["details"].to_csv(ROOT / "eval" / "behavior_results.csv", index=False)


if __name__ == "__main__":
    main()
