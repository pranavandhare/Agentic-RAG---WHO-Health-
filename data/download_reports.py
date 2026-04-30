"""
Download WHO flagship report PDFs.

These are global reports (not per-country) — things like the World Health Statistics,
Global TB Report, World Malaria Report, etc. They contain rich narrative analysis
that complements the structured GHO data.

Usage:
    python -m data.download_reports
"""

import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import REPORT_DIR, REPORT_PDFS

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
}


def download_report(slug: str, url: str, name: str) -> bool:
    """Download a single PDF report."""
    pdf_path = REPORT_DIR / f"{slug}.pdf"

    if pdf_path.exists():
        size_mb = pdf_path.stat().st_size / (1024 * 1024)
        print(f"  Already exists: {pdf_path.name} ({size_mb:.1f} MB) — skipping")
        return True

    print(f"  Downloading: {name}")
    print(f"    URL: {url}")

    try:
        resp = requests.get(url, headers=HEADERS, timeout=120, stream=True)
        resp.raise_for_status()
    except requests.exceptions.HTTPError as e:
        print(f"    ERROR: HTTP {resp.status_code}: {e}")
        return False
    except requests.exceptions.RequestException as e:
        print(f"    ERROR: {e}")
        return False

    # Check content type
    content_type = resp.headers.get("Content-Type", "")
    if "pdf" not in content_type.lower() and "octet-stream" not in content_type.lower():
        print(f"    WARNING: Content-Type is '{content_type}', expected PDF")

    # Stream download (some reports are large)
    total_bytes = 0
    with open(pdf_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
            total_bytes += len(chunk)

    size_mb = total_bytes / (1024 * 1024)
    print(f"    Saved: {pdf_path.name} ({size_mb:.1f} MB)")
    return True


def main():
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("WHO Flagship Reports — PDF Download")
    print("=" * 60)

    success = 0
    failed = 0

    for slug, info in REPORT_PDFS.items():
        print(f"\n[{success + failed + 1}/{len(REPORT_PDFS)}] {info['name']}")
        if download_report(slug, info["url"], info["name"]):
            success += 1
        else:
            failed += 1

    print(f"\n{'=' * 60}")
    print(f"SUMMARY: {success} downloaded, {failed} failed")
    print(f"Saved to: {REPORT_DIR}")

    if not REPORT_PDFS:
        print("\nNOTE: Only WHS 2024 is configured. To add more reports,")
        print("update REPORT_PDFS in config.py with verified URLs.")


if __name__ == "__main__":
    main()
