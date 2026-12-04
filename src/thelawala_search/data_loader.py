from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import pandas as pd


CATALOG_TYPO_FIXES = {
    "tonned": "toned",
    "ltremon": "lemon",
    "ltrotion": "lotion",
    "turmaric": "turmeric",
    "choclate": "chocolate",
    "pwdr": "powder",
}


def normalize_price_rupees(row: pd.Series) -> float:
    """Normalize known supplier price-unit errors; leave other prices unchanged."""
    raw = pd.to_numeric(row.get("price"), errors="coerce")
    if pd.isna(raw) or raw < 0:
        raise ValueError(f"Invalid product price for SKU {row.get('sku_id')!r}: {row.get('price')!r}")

    supplier = str(row.get("supplier", "")).strip().lower()
    category = str(row.get("category", "")).strip()
    size_str = str(row.get("size", "")).strip().lower()

    # Confirmed supplier convention: metro_feed stores paise rather than rupees.
    if supplier == "metro_feed":
        return round(float(raw) / 100.0, 2)

    # Known 100x entry errors in fruit/vegetable feed.
    if category == "Fruits & Vegetables":
        if raw > 2000:
            return round(float(raw) / 100.0, 2)
        if raw > 500 and any(unit in size_str for unit in ("250", "100", "50", "pcs", "pack")):
            return round(float(raw) / 100.0, 2)

    return round(float(raw), 2)


def parse_size_to_base_units(size_str: str) -> tuple[Optional[float], Optional[str]]:
    """Return (base-unit quantity, canonical unit: g, ml or pcs)."""
    if not isinstance(size_str, str) or not size_str.strip():
        return None, None

    value = size_str.strip().lower()
    pack = re.search(r"\bpack\s+of\s+(\d+(?:\.\d+)?)\b", value)
    if pack:
        return float(pack.group(1)), "pcs"

    match = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|gms|gram|grams|l|ltr|ltrs|litre|litres|liter|liters|ml|pcs|pieces|nos)\b",
        value,
    )
    if not match:
        return None, None

    amount = float(match.group(1))
    unit = match.group(2)
    if unit in {"kg", "kgs"}:
        return amount * 1000.0, "g"
    if unit in {"g", "gm", "gms", "gram", "grams"}:
        return amount, "g"
    if unit in {"l", "ltr", "ltrs", "litre", "litres", "liter", "liters"}:
        return amount * 1000.0, "ml"
    if unit == "ml":
        return amount, "ml"
    return amount, "pcs"


def clean_text_for_index(text: object) -> str:
    if not isinstance(text, str):
        return ""
    result = text.strip().lower()
    for wrong, right in CATALOG_TYPO_FIXES.items():
        result = re.sub(rf"\b{re.escape(wrong)}\b", right, result)
    result = re.sub(r"[^\w\s&.-]", " ", result, flags=re.UNICODE)
    return re.sub(r"\s+", " ", result).strip()


def load_catalog_and_inventory(
    catalog_path: str | Path,
    inventory_path: str | Path,
) -> pd.DataFrame:
    """Load catalog + latest inventory. Unknown inventory is never assumed in stock."""
    catalog_path, inventory_path = Path(catalog_path), Path(inventory_path)
    cat = pd.read_csv(catalog_path, dtype={"sku_id": str})
    inv = pd.read_csv(inventory_path, dtype={"sku_id": str})

    required_catalog = {"sku_id", "name", "brand", "category", "size", "price"}
    required_inventory = {"sku_id", "stock_qty", "status"}
    missing_cat = required_catalog - set(cat.columns)
    missing_inv = required_inventory - set(inv.columns)
    if missing_cat:
        raise ValueError(f"catalog.csv is missing columns: {sorted(missing_cat)}")
    if missing_inv:
        raise ValueError(f"inventory.csv is missing columns: {sorted(missing_inv)}")

    for col in ["sku_id", "name", "brand", "category", "size", "supplier", "description"]:
        if col not in cat.columns:
            cat[col] = ""
        cat[col] = cat[col].fillna("").astype(str).str.strip()

    inv["sku_id"] = inv["sku_id"].fillna("").astype(str).str.strip()
    inv["status"] = inv["status"].fillna("unknown").astype(str).str.strip().str.lower()
    inv["stock_qty"] = pd.to_numeric(inv["stock_qty"], errors="coerce").fillna(0).clip(lower=0)
    inv["stock_qty"] = inv["stock_qty"].astype(int)
    inv["restock_eta"] = inv.get("restock_eta", pd.Series("", index=inv.index)).fillna("").astype(str).str.strip()

    if "updated_at" in inv.columns:
        inv = inv.sort_values("updated_at")
    inv = inv.drop_duplicates("sku_id", keep="last")

    merged = cat.merge(
        inv[["sku_id", "stock_qty", "status", "restock_eta"]],
        on="sku_id",
        how="left",
        indicator=True,
    )
    merged["inventory_known"] = merged["_merge"].eq("both")
    merged.drop(columns=["_merge"], inplace=True)

    # Unknown stock is not deliverability evidence. Keep the row for diagnostics,
    # but the search engine excludes it from customer-facing results.
    merged["status"] = merged["status"].fillna("unknown")
    merged["stock_qty"] = merged["stock_qty"].fillna(0).astype(int)
    merged["restock_eta"] = merged["restock_eta"].fillna("").astype(str)
    merged = merged[merged["status"].ne("discontinued")].copy()

    merged["effective_price"] = merged.apply(normalize_price_rupees, axis=1)
    parsed_sizes = merged["size"].apply(parse_size_to_base_units)
    merged["size_val"] = [item[0] for item in parsed_sizes]
    merged["size_unit"] = [item[1] for item in parsed_sizes]

    merged["clean_name"] = merged["name"].apply(clean_text_for_index)
    merged["clean_brand"] = merged["brand"].apply(clean_text_for_index)
    merged["clean_category"] = merged["category"].apply(clean_text_for_index)
    merged["clean_desc"] = merged["description"].apply(clean_text_for_index)
    merged["in_stock"] = merged["inventory_known"] & merged["stock_qty"].gt(0)
    merged["is_private_label"] = merged["brand"].str.lower().isin({"thela select", "thela fresh"})
    # Precomputed so the search loop never runs a regex per product per query.
    merged["base_name"] = (
        merged["name"].astype(str).str.strip().str.lower().str.replace(r"\s*\(new\)\s*$", "", regex=True)
    )

    return merged.reset_index(drop=True)