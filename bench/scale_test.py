"""Synthetic 20k-product scale benchmark for the Thelawala search engine.

Run from the repository root:
    python bench/scale_test.py
"""
from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.thelawala_search.engine import ThelawalaSearchEngine  # noqa: E402


def make_synthetic_catalog(catalog_path: Path, target_rows: int) -> pd.DataFrame:
    base = pd.read_csv(catalog_path, dtype={"sku_id": str})
    if len(base) >= target_rows:
        return base.head(target_rows).copy()
    copies = (target_rows // len(base)) + 1
    frames = []
    for copy_index in range(copies):
        clone = base.copy()
        clone["sku_id"] = clone["sku_id"] + f"_{copy_index}"
        clone["price"] = clone["price"] * (1 + (copy_index % 7) * 0.01)
        frames.append(clone)
    return pd.concat(frames, ignore_index=True).head(target_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Thelawala 20k scale benchmark")
    parser.add_argument("--rows", type=int, default=20000)
    parser.add_argument("--queries", type=int, default=100)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        catalog_path = tmp_path / "catalog.csv"
        inventory_path = tmp_path / "inventory.csv"

        catalog = make_synthetic_catalog(ROOT / "data" / "catalog.csv", args.rows)
        catalog.to_csv(catalog_path, index=False)
        inventory = pd.DataFrame({
            "sku_id": catalog["sku_id"],
            "stock_qty": [50] * len(catalog),
            "status": ["active"] * len(catalog),
            "restock_eta": [""] * len(catalog),
            "updated_at": ["2026-10-11T01:00:00+05:30"] * len(catalog),
        })
        inventory.to_csv(inventory_path, index=False)

        start = time.perf_counter()
        engine = ThelawalaSearchEngine(
            catalog_path=catalog_path,
            inventory_path=inventory_path,
            log_path=ROOT / "data" / "search_log.jsonl",
        )
        index_seconds = time.perf_counter() - start

        queries = ["milk", "rice", "oil under 200", "atta 5kg", "paalu", "shampoo"] * (args.queries // 6 + 1)
        queries = queries[: args.queries]
        timings = []
        for query in queries:
            started = time.perf_counter()
            engine.search(query, limit=10)
            timings.append((time.perf_counter() - started) * 1000)

        timings.sort()
        print(f"rows={len(catalog)} index_build_s={index_seconds:.3f}")
        print(f"queries={len(timings)} p50_ms={statistics.median(timings):.2f}")
        print(f"p95_ms={timings[int(len(timings) * 0.95) - 1]:.2f} max_ms={max(timings):.2f}")


if __name__ == "__main__":
    main()
