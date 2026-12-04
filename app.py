from __future__ import annotations

import html
import time
from pathlib import Path

import streamlit as st

from src.thelawala_search.engine import ThelawalaSearchEngine

st.set_page_config(page_title="Thelawala | Grocery Search", page_icon="🛒", layout="wide")

DATA = {
    "catalog": Path("data/catalog.csv"),
    "inventory": Path("data/inventory.csv"),
    "logs": Path("data/search_log.jsonl"),
}


def file_signature(path: Path) -> tuple[str, int, int]:
    try:
        stat = path.stat()
        return str(path), stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return str(path), 0, 0


@st.cache_resource(show_spinner="Loading the latest grocery catalog…")
def get_engine(_catalog_sig, _inventory_sig, _logs_sig):
    return ThelawalaSearchEngine(DATA["catalog"], DATA["inventory"], DATA["logs"])


engine = get_engine(
    file_signature(DATA["catalog"]),
    file_signature(DATA["inventory"]),
    file_signature(DATA["logs"]),
)

st.markdown("""
<style>
.block-container {max-width: 1120px; padding-top: 1.6rem; padding-bottom: 3rem;}
.hero {background:linear-gradient(120deg,#14532d,#238443);padding:1.35rem 1.7rem;border-radius:18px;color:white;margin-bottom:1.25rem;}
.hero h1 {font-size:1.8rem;margin:0;font-weight:800;}
.hero p {margin:.35rem 0 0;color:#e8f5e9;font-size:.96rem;}
div[data-testid="stTextInput"] input {border-radius:12px;min-height:3.1rem;}
div[data-testid="stButton"] button {border-radius:10px;border:1px solid #d8e2da;background:#fff;}
.product {border:1px solid #e5e7eb;border-radius:14px;padding:1rem 1.1rem;margin:.55rem 0;background:var(--secondary-background-color);}
.product-name {font-weight:700;font-size:1.05rem;color:var(--text-color);}
.muted {color:gray;font-size:.84rem;}
.price {font-weight:800;font-size:1.35rem;color:#16803d;text-align:right;}
.stock {display:inline-block;border-radius:20px;padding:3px 9px;font-size:.78rem;font-weight:650;}
.available {background:#dcfce7;color:#166534;}
.unavailable {background:#fef3c7;color:#92400e;}
.tag {display:inline-block;border-radius:20px;padding:3px 8px;background:#eef2ff;color:#3730a3;font-size:.75rem;margin-right:4px;}
</style>
<div class="hero">
  <h1>🛒 Thelawala Grocery Search</h1>
  <p>Find everyday groceries by product, brand, local name, pack size or budget.</p>
</div>
""", unsafe_allow_html=True)

if "search_query" not in st.session_state:
    st.session_state.search_query = ""
def set_demo_query(demo):
    st.session_state.search_query = demo

query = st.text_input(
    "Search products",
    key="search_query",
    placeholder="Try milk, oil under 200, paalu, kandi pappu, Godavari milk or atta 5kg",
    label_visibility="collapsed",
)

demo_queries = [
    "milk",
    "oil under 200",
    "paalu",
    "kandi pappu",
    "godavari milk",
    "panner",
    "apple under 250",
    "atta 5kg",
]

st.caption("Try a search")
columns = st.columns(4)

for index, demo in enumerate(demo_queries):
    columns[index % 4].button(
        demo,
        key=f"demo_{index}",
        use_container_width=True,
        on_click=set_demo_query,
        args=(demo,),
    )

if query.strip():
    started = time.perf_counter()
    parsed = engine.parser.parse(query)
    results = engine.search_with_details(query, limit=10)
    elapsed = (time.perf_counter() - started) * 1000

    st.markdown("### Search results")
    c1, c2, c3 = st.columns(3)
    c1.metric("Products found", len(results))
    c2.metric("Response time", f"{elapsed:.1f} ms")
    c3.metric("Interpreted query", parsed.expanded_query or "—")

    if parsed.max_price is not None or parsed.min_price is not None:
        bounds = []
        if parsed.min_price is not None:
            bounds.append(f"from ₹{parsed.min_price:g}")
        if parsed.max_price is not None:
            bounds.append(f"up to ₹{parsed.max_price:g}")
        st.caption("Price constraint: " + " ".join(bounds))

    if not results:
        st.info("No matching deliverable products were found. Try a different spelling or a broader search.")
    else:
        for position, item in enumerate(results, start=1):
            safe_name = html.escape(str(item["name"]))
            safe_brand = html.escape(str(item["brand"]))
            safe_category = html.escape(str(item["category"]))
            safe_size = html.escape(str(item["size"]))
            safe_sku = html.escape(str(item["sku_id"]))
            price = f"₹{item['price']:,.2f}".rstrip("0").rstrip(".")
            if item["in_stock"]:
                stock = f'<span class="stock available">✓ In stock · {item["stock_qty"]} units</span>'
            else:
                eta = html.escape(str(item["restock_eta"] or "ETA unavailable"))
                stock = f'<span class="stock unavailable">Out of stock · {eta}</span>'
            own = '<span class="tag">Thelawala label</span>' if safe_brand.lower() in {"thela select", "thela fresh"} else ""
            st.markdown(f"""
            <div class="product">
              <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;">
                <div style="min-width:0">
                  <div class="product-name">{position}. {safe_name}</div>
                  <div class="muted" style="margin:.35rem 0">{safe_brand} · {safe_category} · {safe_size}</div>
                  <div>{own}<span class="muted">SKU: {safe_sku}</span></div>
                  <div style="margin-top:.5rem">{stock}</div>
                </div>
                <div class="price">{price}</div>
              </div>
            </div>
            """, unsafe_allow_html=True)

    with st.expander("Developer details"):
        st.write({
            "normalized_query": parsed.normalized_query,
            "expanded_query": parsed.expanded_query,
            "brand": parsed.explicit_brand,
            "min_price": parsed.min_price,
            "max_price": parsed.max_price,
            "size": (parsed.target_size_val, parsed.target_size_unit),
        })
        st.dataframe(results, use_container_width=True, hide_index=True)
else:
    st.markdown("### Search your grocery catalog")
    st.caption("Use the single search box. Search supports configured local-language aliases, common typos, brand names, pack sizes and price limits.")

