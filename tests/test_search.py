from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.thelawala_search.engine import ThelawalaSearchEngine
from src.thelawala_search.batch import run_batch


@pytest.fixture(scope="module")
def engine():
    return ThelawalaSearchEngine(
        catalog_path="data/catalog.csv",
        inventory_path="data/inventory.csv",
        log_path="data/search_log.jsonl",
    )


def test_blank_query_returns_empty(engine):
    assert engine.search("") == []
    assert engine.search("   ") == []


def test_result_limit_never_exceeds_ten(engine):
    assert len(engine.search("milk", limit=50)) <= 10


def test_generic_milk_prioritizes_plain_dairy(engine):
    results = engine.search_with_details("milk", limit=10)
    assert results
    for item in results[:5]:
        assert item["category"] == "Dairy & Eggs"
        assert not any(word in item["name"].lower() for word in ("chocolate", "flavoured"))


def test_explicit_brand_beats_private_label(engine):
    results = engine.search_with_details("godavari milk", limit=10)
    assert results
    assert results[0]["brand"].lower() == "godavari dairy"


def test_budget_is_a_hard_upper_bound(engine):
    results = engine.search_with_details("oil under 200", limit=10)
    assert results
    assert all(item["price"] <= 200 for item in results)


@pytest.mark.parametrize(("query", "expected"), [
    ("paalu", "milk"),
    ("दूध", "milk"),
    ("పెరుగు", "curd"),
    ("kandi pappu", "toor dal"),
    ("munagakaya", "drumstick"),
    ("panner", "paneer"),
    ("MILK CHOCOLAATE", "chocolate"),
    ("venna", "butter"),
    ("neyyi", "ghee"),
    ("biyyam pindi", "rice flour"),
])
def test_configured_multilingual_and_typo_queries(engine, query, expected):
    results = engine.search_with_details(query, limit=5)
    assert results, f"No results for {query!r}"
    assert any(expected in item["name"].lower() for item in results[:3])


def test_discontinued_and_unknown_inventory_are_not_returned(engine):
    known = set(engine.df.loc[engine.df["inventory_known"], "sku_id"].astype(str))
    discontinued = set(engine.df.loc[engine.df["status"].eq("discontinued"), "sku_id"].astype(str))
    # Discontinued rows are removed at load time; unknown inventory rows remain
    # in the dataframe for diagnostics but must never be returned to customers.
    assert not discontinued.intersection(known)
    for query in ("milk", "rice", "dal", "oil", "atta", "soap"):
        returned = set(engine.search(query, limit=10))
        assert returned.issubset(known)
        assert returned.isdisjoint(discontinued)


def test_batch_output_is_valid_jsonl_and_capped(tmp_path: Path):
    queries = tmp_path / "queries.txt"
    output = tmp_path / "results.jsonl"
    queries.write_text("milk\n\noil under 200\npaalu\n  \n", encoding="utf-8")
    run_batch(queries, output, limit=100)
    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 5
    parsed = [json.loads(line) for line in lines]
    assert [item["query"] for item in parsed] == ["milk", "", "oil under 200", "paalu", "  "]
    assert parsed[1]["results"] == []
    assert parsed[4]["results"] == []
    for item in parsed:
        assert set(item) == {"query", "results"}
        assert isinstance(item["results"], list)
        assert len(item["results"]) <= 10
        assert all(isinstance(sku, str) for sku in item["results"])


def test_cheap_rice_returns_rice_sorted_by_price(engine):
    results = engine.search_with_details("cheap rice", limit=10)
    assert results
    prices = [item["price"] for item in results]
    assert prices == sorted(prices)
    for item in results:
        name = item["name"].lower()
        assert "rice" in name
        assert "flour" not in name
        assert "bran" not in name


def test_red_lentils_returns_masoor_dal(engine):
    results = engine.search_with_details("red lentils", limit=5)
    assert results
    assert any("masoor" in item["name"].lower() for item in results[:3])
    assert not any("chilli" in item["name"].lower() or "chili" in item["name"].lower() for item in results)


def test_eggplant_maps_to_brinjal(engine):
    results = engine.search_with_details("eggplant", limit=5)
    assert results
    assert any("brinjal" in item["name"].lower() for item in results[:3])


def test_unknown_or_irrelevant_queries_return_empty(engine):
    for query in ("fish", "phone recharge", "xyz123random"):
        assert engine.search(query) == []


def test_stock_order_in_stock_before_out_of_stock(engine):
    results = engine.search_with_details("milk", limit=10)
    assert results
    seen_out = False
    for item in results:
        if not item["in_stock"]:
            seen_out = True
        if seen_out:
            assert not item["in_stock"]


def test_derived_product_penalty_keeps_spice_powder(engine):
    # "turmeric" should still find turmeric powder (powder is the product form)
    # even though "rice" must not return "rice flour".
    results = engine.search_with_details("turmeric", limit=5)
    assert results
    assert any("powder" in item["name"].lower() for item in results)
    rice = engine.search_with_details("rice", limit=10)
    assert all("flour" not in item["name"].lower() for item in rice)


def test_singular_egg_and_pack_size(engine):
    assert engine.search("egg")
    results = engine.search_with_details("soap pack of 4", limit=5)
    assert results
    assert any("4" in item["size"] for item in results[:3])


def test_generic_oil_returns_cooking_oil_not_hair_oil(engine):
    results = engine.search_with_details("lowest price oil", limit=10)
    assert results
    assert all(item["category"].lower() == "oils & ghee" for item in results)
    hair = engine.search_with_details("hair oil", limit=5)
    assert hair
    assert any("hair" in item["name"].lower() for item in hair)


def test_single_produce_search_does_not_return_flavoured_snacks(engine):
    for query in ("onion", "ullipaya"):
        results = engine.search_with_details(query, limit=10)
        assert results
        assert all(item["category"] == "Fruits & Vegetables" for item in results)
        assert all("onion" in item["name"].lower() for item in results)


def test_price_intent_is_not_fuzzy_corrected_to_another_product(engine):
    parsed = engine.parser.parse("lowest price oil")
    assert parsed.expanded_query == "oil"
    assert parsed.sort_by_price_asc
    results = engine.search_with_details("lowest price oil", limit=10)
    assert results
    assert all(item["category"] == "Oils & Ghee" for item in results)
    assert [item["price"] for item in results] == sorted(item["price"] for item in results)


def test_data_care_price_normalization():
    import pandas as pd
    from src.thelawala_search.data_loader import normalize_price_rupees

    metro = pd.Series({"sku_id": "M1", "price": 8600, "supplier": "metro_feed", "category": "Dairy & Eggs", "size": "200G"})
    assert normalize_price_rupees(metro) == 86.0

    fruit = pd.Series({"sku_id": "F1", "price": 23068, "supplier": "local_vendor", "category": "Fruits & Vegetables", "size": "1 kg"})
    assert normalize_price_rupees(fruit) == 230.68
