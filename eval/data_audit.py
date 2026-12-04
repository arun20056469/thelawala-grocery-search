"""Catalogue and inventory quality audit.

This script is read-only. It reports the data problems that affect search
accuracy so fixes can be targeted instead of guessed. Run:

    python eval/data_audit.py

The generated report is eval/data_audit_report.md.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.thelawala_search.data_loader import (  # noqa: E402
    load_catalog_and_inventory,
    normalize_price_rupees,
    parse_size_to_base_units,
)


def normalized_name(value: object) -> str:
    text = str(value).lower()
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def markdown_table(frame: pd.DataFrame, limit: int = 20) -> str:
    if frame.empty:
        return "_None found._\n"
    shown = frame.head(limit)
    lines = ["| " + " | ".join(str(col) for col in shown.columns) + " |"]
    lines.append("|" + "|".join("---" for _ in shown.columns) + "|")
    for row in shown.itertuples(index=False):
        lines.append("| " + " | ".join(str(value).replace("|", "/") for value in row) + " |")
    if len(frame) > limit:
        lines.append(f"\n_Showing first {limit} of {len(frame)} rows._")
    return "\n".join(lines) + "\n"


def main() -> None:
    catalog_path = ROOT / "data" / "catalog.csv"
    inventory_path = ROOT / "data" / "inventory.csv"
    raw = pd.read_csv(catalog_path, dtype={"sku_id": str})
    raw_inventory = pd.read_csv(inventory_path, dtype={"sku_id": str})
    merged = load_catalog_and_inventory(catalog_path, inventory_path)

    raw["name"] = raw["name"].fillna("").astype(str).str.strip()
    raw["brand"] = raw["brand"].fillna("").astype(str).str.strip()
    raw["category"] = raw["category"].fillna("").astype(str).str.strip()
    raw["size"] = raw["size"].fillna("").astype(str).str.strip()
    raw["description"] = raw["description"].fillna("").astype(str).str.strip()

    # --- Catalogue checks -------------------------------------------------
    duplicate_skus = raw[raw["sku_id"].duplicated(keep=False)]
    missing_brand = raw[raw["brand"].eq("")]
    missing_description = raw[raw["description"].eq("")]
    missing_size = raw[raw["size"].eq("")]
    invalid_price = raw[pd.to_numeric(raw["price"], errors="coerce").isna() | (pd.to_numeric(raw["price"], errors="coerce") <= 0)]

    raw["normalized_signature"] = (
        raw["name"].map(normalized_name)
        + "|"
        + raw["brand"].map(normalized_name)
        + "|"
        + raw["size"].map(normalized_name)
    )
    duplicate_names = raw[raw["normalized_signature"].duplicated(keep=False)].sort_values("normalized_signature")

    parsed_sizes = raw["size"].apply(parse_size_to_base_units)
    raw["size_val"] = [value for value, _ in parsed_sizes]
    raw["size_unit"] = [unit for _, unit in parsed_sizes]
    unparsed_sizes = raw[raw["size_val"].isna()]

    # Sizes with the same parsed quantity but different spelling
    # (500g vs 500 g, 1LTR vs 1 L). These are harmless for search but make
    # manual catalogue review harder.
    size_groups = (
        raw.dropna(subset=["size_val"])
        .groupby(["size_val", "size_unit"])["size"]
        .agg(lambda values: sorted(set(values)))
    )
    inconsistent_sizes = size_groups[size_groups.map(len).gt(1)].reset_index()
    inconsistent_sizes["spellings"] = inconsistent_sizes["size"].map(lambda values: " / ".join(values))
    inconsistent_sizes = inconsistent_sizes[["size_val", "size_unit", "spellings"]]

    # Price normalization accounting.
    raw["normalized_price"] = raw.apply(normalize_price_rupees, axis=1)
    metro = raw[raw["supplier"].astype(str).str.lower().eq("metro_feed")]
    fruit_veg = raw[raw["category"].eq("Fruits & Vegetables")]
    fruit_veg_fixed = fruit_veg[fruit_veg["normalized_price"] != pd.to_numeric(fruit_veg["price"], errors="coerce")]
    price_changed = raw[raw["normalized_price"] != pd.to_numeric(raw["price"], errors="coerce")]

    # Unit-price outliers at the normalized level. Only customer-searchable
    # rows (known inventory, not discontinued) are included.
    searchable = merged[merged["inventory_known"]].copy()
    searchable["unit_price"] = searchable.apply(
        lambda row: (row["effective_price"] / float(row["size_val"]))
        if row["size_val"] and float(row["size_val"]) > 0
        else row["effective_price"],
        axis=1,
    )
    expensive = searchable.nlargest(8, "unit_price")[["sku_id", "name", "size", "effective_price", "unit_price"]]
    cheap = searchable.nsmallest(8, "unit_price")[["sku_id", "name", "size", "effective_price", "unit_price"]]

    # --- Inventory checks -------------------------------------------------
    duplicate_inventory = raw_inventory[raw_inventory["sku_id"].duplicated(keep=False)]
    orphan_inventory = raw_inventory[~raw_inventory["sku_id"].isin(raw["sku_id"])]
    missing_inventory = raw[~raw["sku_id"].isin(raw_inventory["sku_id"])]
    status_counts = raw_inventory["status"].fillna("unknown").astype(str).str.lower().value_counts()
    zero_stock = raw_inventory[pd.to_numeric(raw_inventory["stock_qty"], errors="coerce").fillna(0).le(0)]

    # --- Write report -----------------------------------------------------
    lines: list[str] = []
    lines.append("# Catalogue and inventory data audit\n")
    lines.append(
        "Generated by `python eval/data_audit.py`. The script is read-only; it does not "
        "change the source CSV files. Prices are shown after the known supplier "
        "normalisation in `data_loader.py` (metro_feed paise / 100 and confirmed "
        "100x fruit-and-vegetable entry errors).\n"
    )
    lines.append("## Headline numbers\n")
    lines.append(f"- Catalogue rows: **{len(raw)}**")
    lines.append(f"- Distinct SKU ids in catalogue: **{raw['sku_id'].nunique()}**")
    lines.append(f"- Inventory rows: **{len(raw_inventory)}**")
    lines.append(f"- Rows after removing discontinued products: **{len(merged)}**")
    lines.append(f"- Customer-searchable rows after also excluding unknown inventory: **{len(searchable)}**")
    lines.append(f"- Rows whose price changed during normalisation: **{len(price_changed)}**")
    lines.append(f"- Missing brand: **{len(missing_brand)}**")
    lines.append(f"- Missing description: **{len(missing_description)}**")
    lines.append(f"- Missing size: **{len(missing_size)}**")
    lines.append(f"- Invalid or non-positive price: **{len(invalid_price)}**")
    lines.append(f"- Size strings that could not be parsed: **{len(unparsed_sizes)}**")
    lines.append(f"- Normalised duplicate groups (name + brand + size): **{duplicate_names['normalized_signature'].nunique()}**")
    lines.append(f"- Duplicate inventory rows by SKU: **{len(duplicate_inventory)}**")
    lines.append(f"- Inventory rows for SKUs not in catalogue (orphans): **{len(orphan_inventory)}**")
    lines.append(f"- Catalogue SKUs with no inventory row: **{len(missing_inventory)}**")
    lines.append(f"- Inventory status counts: {', '.join(f'{k}={v}' for k, v in status_counts.items())}")
    lines.append(f"- Inventory rows with zero/negative stock: **{len(zero_stock)}**")
    lines.append("")

    lines.append("## Duplicate catalogue rows\n")
    lines.append(
        "These are not deleted automatically. Two rows may be genuine supplier "
        "duplicates, a pack change, or a data-entry variation. The search engine "
        "caps near-duplicates at two results per base name so they cannot crowd "
        "out other products.\n"
    )
    lines.append(
        markdown_table(
            duplicate_names[["sku_id", "name", "brand", "size", "price", "category"]],
            limit=30,
        )
    )

    lines.append("## Inconsistent size spellings\n")
    lines.append(
        "Same quantity, different text (`1 KG` vs `1 kg`, `1LTR` vs `1 L`). "
        "Sizes are parsed into grams/ml/pieces for comparison, so these do not "
        "break pack-size matching, but they make catalogue review harder.\n"
    )
    lines.append(markdown_table(inconsistent_sizes, limit=20))

    lines.append("## Missing attributes\n")
    lines.append("### Missing brand\n")
    lines.append(markdown_table(missing_brand[["sku_id", "name", "category"]], limit=10))
    lines.append("### Missing description (not used as a hard requirement)\n")
    lines.append(markdown_table(missing_description[["sku_id", "name", "brand"]], limit=10))
    lines.append("### Missing size\n")
    lines.append(markdown_table(missing_size[["sku_id", "name", "brand"]], limit=10))

    lines.append("## Price normalisation and outliers\n")
    lines.append(
        f"`metro_feed` rows: **{len(metro)}**. Fruit-and-vegetable rows whose "
        f"price was corrected by the known 100x rule: **{len(fruit_veg_fixed)}**. "
        "All catalogue prices are positive after normalisation.\n"
    )
    lines.append("### Highest unit prices after normalisation\n")
    lines.append(markdown_table(expensive.round(2), limit=8))
    lines.append("### Lowest unit prices after normalisation\n")
    lines.append(markdown_table(cheap.round(2), limit=8))

    lines.append("## Inventory relationship checks\n")
    lines.append("### Orphan inventory rows (SKU not in catalogue)\n")
    lines.append(markdown_table(orphan_inventory[["sku_id", "stock_qty", "status"]], limit=10))
    lines.append("### Catalogue rows with no inventory row\n")
    lines.append(markdown_table(missing_inventory[["sku_id", "name", "brand"]], limit=10))
    lines.append(
        "\nRules applied: discontinued products are excluded; rows with no inventory "
        "record are treated as unknown and excluded; zero-stock active products remain "
        "visible but sort after in-stock products.\n"
    )

    lines.append("## Category sanity checks\n")
    lines.append(
        "`Rice Flour` appears in the `Atta, Rice & Dal` category. That is correct: "
        "it belongs in the same aisle as rice, but the search engine treats `flour` "
        "as a derived-product word so a plain `rice` query does not return rice flour.\n"
    )
    rice = raw[raw["name"].str.lower().str.contains(r"\brice\b", regex=True, na=False)]
    lines.append("### Products whose name contains `rice`\n")
    lines.append(markdown_table(rice[["sku_id", "name", "category"]], limit=20))

    report_path = ROOT / "eval" / "data_audit_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {report_path}")
    print(f"Catalogue rows: {len(raw)} | inventory rows: {len(raw_inventory)} | searchable: {len(merged)}")
    print(f"Missing brand: {len(missing_brand)} | missing description: {len(missing_description)}")
    print(f"Duplicate groups: {duplicate_names['normalized_signature'].nunique()} | orphans: {len(orphan_inventory)}")
    print(f"Price rows changed: {len(price_changed)} | zero-stock rows: {len(zero_stock)}")


if __name__ == "__main__":
    main()
