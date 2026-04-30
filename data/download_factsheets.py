"""
Download WHO disease/topic fact sheet HTML pages.

Saves the raw HTML for each fact sheet to data/raw/factsheets/.
These will later be parsed with `unstructured` to extract structured text.

Usage:
    python -m data.download_factsheets          # download all fact sheets
    python -m data.download_factsheets --test   # download just 1 (diabetes)
"""

import argparse
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import FACTSHEET_DIR, FACTSHEET_URLS


# Mimic a real browser to avoid being blocked
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


def download_factsheet(slug: str, url: str, name: str) -> bool:
    """Download a single fact sheet HTML page."""
    print(f"  Fetching: {name}")
    print(f"    URL: {url}")

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.exceptions.HTTPError as e:
        print(f"    ERROR: HTTP {resp.status_code}: {e}")
        return False
    except requests.exceptions.RequestException as e:
        print(f"    ERROR: {e}")
        return False

    # Check we got HTML, not a redirect to an error page
    content_type = resp.headers.get("Content-Type", "")
    if "text/html" not in content_type:
        print(f"    WARNING: Unexpected content type: {content_type}")

    # Save raw HTML
    html_path = FACTSHEET_DIR / f"{slug}.html"
    html_path.write_text(resp.text, encoding="utf-8")

    size_kb = len(resp.text) / 1024
    print(f"    Saved: {html_path.name} ({size_kb:.1f} KB)")
    return True


def main():
    parser = argparse.ArgumentParser(description="Download WHO fact sheet HTML pages")
    parser.add_argument("--test", action="store_true", help="Download only the diabetes fact sheet")
    args = parser.parse_args()

    FACTSHEET_DIR.mkdir(parents=True, exist_ok=True)

    if args.test:
        urls = {"diabetes": FACTSHEET_URLS["diabetes"]}
    else:
        urls = FACTSHEET_URLS

    print("=" * 60)
    print("WHO Fact Sheets — HTML Download")
    print("=" * 60)

    success = 0
    failed = 0

    for slug, info in urls.items():
        print(f"\n[{success + failed + 1}/{len(urls)}] {info['name']}")
        if download_factsheet(slug, info["url"], info["name"]):
            success += 1
        else:
            failed += 1
        time.sleep(2)  # Be polite

    print(f"\n{'=' * 60}")
    print(f"SUMMARY: {success} downloaded, {failed} failed")
    print(f"Saved to: {FACTSHEET_DIR}")


if __name__ == "__main__":
    main()
