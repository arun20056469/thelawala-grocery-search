from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Set


def normalize_query_key(query: str) -> str:
    return " ".join(str(query or "").strip().lower().split())


def extract_log_signals(
    log_path: str | Path,
    valid_sku_ids: Set[str],
) -> tuple[Dict[str, float], Dict[str, Dict[str, float]], Dict[str, Set[str]]]:
    """
    Extract organic product popularity, search-query affinity and zero-result
    browse-recovery associations.

    Search affinity uses search-source events only. Browse events are only used
    for zero-result recovery. Sponsored events are excluded from all signals.
    Position is not used as a positive multiplier: raw position is exposure-biased.
    """
    global_raw: Counter[str] = Counter()
    query_raw: dict[str, Counter[str]] = defaultdict(Counter)
    recovery_raw: dict[str, Counter[str]] = defaultdict(Counter)

    path = Path(log_path)
    if not path.exists():
        return {}, {}, {}

    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue

            query = normalize_query_key(record.get("query", ""))
            if not query:
                continue

            try:
                result_count = int(record.get("results_count", 0) or 0)
            except (TypeError, ValueError):
                result_count = 0

            for event in record.get("events") or []:
                sku = str(event.get("sku_id", "")).strip()
                if sku not in valid_sku_ids or bool(event.get("sponsored", False)):
                    continue

                action = event.get("action")
                weight = {"click": 1.0, "add_to_cart": 3.0}.get(action, 0.0)
                if weight <= 0:
                    continue

                source = str(event.get("source", "")).lower()
                if source == "search":
                    global_raw[sku] += weight
                    query_raw[query][sku] += weight
                elif source == "browse" and result_count == 0:
                    recovery_raw[query][sku] += weight

    global_max = max(global_raw.values(), default=1.0)
    global_popularity = {sku: score / global_max for sku, score in global_raw.items()}

    query_affinity: Dict[str, Dict[str, float]] = {}
    for query, scores in query_raw.items():
        maximum = max(scores.values(), default=1.0)
        query_affinity[query] = {sku: value / maximum for sku, value in scores.items()}

    learned_expansions = {
        query: {sku for sku, value in scores.items() if value >= 2.0}
        for query, scores in recovery_raw.items()
        if any(value >= 2.0 for value in scores.values())
    }
    return global_popularity, query_affinity, learned_expansions
