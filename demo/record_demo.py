"""Record and verify the customer-facing grocery search demo.

Usage: python demo/record_demo.py [base_url]
The resulting browser recording is saved to demo/video/.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VIDEO_DIR = ROOT / "demo" / "video"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8501"

SCENARIOS = [
    ("milk", "GOMATHA TONED MILK"),
    ("oil under 200", "oil"),
    ("paalu", "milk"),
    ("kandi pappu", "dal"),
    ("godavari milk", "Godavari"),
    ("panner", "PANEER"),
    ("apple under 250", "Apple"),
    ("atta 5kg", "Atta"),
    ("onion", "Onion"),
    ("ullipaya", "Onion"),
    ("lowest price oil", "OIL"),
    ("tomatos", "Tomato"),
    ("fish", "No matching deliverable products"),
    ("xyz123random", "No matching deliverable products"),
]


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            record_video_dir=str(VIDEO_DIR),
            record_video_size={"width": 1440, "height": 1000},
        )
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")
        page.get_by_text("Thelawala Grocery Search", exact=False).first.wait_for()
        # Wait for Streamlit's custom input widget to hydrate before typing.
        search = page.locator('input[placeholder*="Try milk"]')
        search.wait_for(timeout=60000)
        for query, expected in SCENARIOS:
            example = page.get_by_role("button", name=query, exact=True)
            if example.count():
                example.click()
            else:
                search.fill(query)
                page.wait_for_timeout(350)
                search.press("Enter")
            if expected.startswith("No matching"):
                page.get_by_text(expected, exact=False).wait_for()
                page.wait_for_function(
                    "expected => document.body.innerText.includes(expected)", arg=expected
                )
            else:
                page.wait_for_function(
                    "expected => { const card = document.querySelector('.product'); "
                    "return card && card.innerText.toLowerCase().includes(expected.toLowerCase()); }",
                    arg=expected,
                )
                first_card = page.locator(".product").first
                actual = first_card.inner_text().lower()
                assert expected.lower() in actual, (
                    f"{query!r}: expected {expected!r} in first result, got {actual!r}"
                )
            if "under" in query:
                prices = page.locator(".product .price").all_inner_texts()
                amounts = [float(re.sub(r"[^0-9.]", "", price)) for price in prices]
                ceiling = 200 if "under 200" in query else 250
                assert amounts and all(price <= ceiling for price in amounts), (
                    f"{query!r}: displayed price exceeds ₹{ceiling}: {amounts}"
                )
            page.wait_for_timeout(900)
        page.get_by_text("Search results", exact=True).wait_for()
        page.wait_for_timeout(1800)
        context.close()
        browser.close()
    videos = sorted(VIDEO_DIR.glob("*.webm"), key=lambda item: item.stat().st_mtime)
    if not videos:
        raise RuntimeError("Playwright completed without producing a video")
    newest = videos[-1]
    final_path = VIDEO_DIR / "thelawala-search-demo.webm"
    if newest != final_path:
        newest.replace(final_path)
    print(f"Verified {len(SCENARIOS)} scenarios. Video: {final_path}")


if __name__ == "__main__":
    main()
