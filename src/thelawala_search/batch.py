from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import ThelawalaSearchEngine


def run_batch(
    queries_file: str | Path,
    output_file: str | Path = "results.jsonl",
    catalog_path: str | Path = "data/catalog.csv",
    inventory_path: str | Path = "data/inventory.csv",
    log_path: str | Path = "data/search_log.jsonl",
    limit: int = 10,
) -> Path:
    engine = ThelawalaSearchEngine(catalog_path, inventory_path, log_path)
    input_path, output_path = Path(queries_file), Path(output_file)
    safe_limit = max(0, min(int(limit), 10))
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with input_path.open("r", encoding="utf-8") as source, output_path.open("w", encoding="utf-8") as target:
        for line in source:
            query = line.rstrip("\r\n")
            results = engine.search(query, limit=safe_limit) if query.strip() else []
            target.write(json.dumps(
                {"query": query, "results": results},
                ensure_ascii=False,
            ) + "\n")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Thelawala Search Batch Runner")
    parser.add_argument("queries_file")
    parser.add_argument("-o", "--output", default="results.jsonl")
    parser.add_argument("--catalog", default="data/catalog.csv")
    parser.add_argument("--inventory", default="data/inventory.csv")
    parser.add_argument("--logs", default="data/search_log.jsonl")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    result = run_batch(args.queries_file, args.output, args.catalog, args.inventory, args.logs, args.limit)
    print(f"Wrote batch search results to {result}")


if __name__ == "__main__":
    main()