"""
Download all WHO data sources in one go.

Usage:
    python -m data.download_all          # download everything
    python -m data.download_all --test   # quick test (1 indicator, 1 fact sheet)
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.download_gho_data import download_all as download_gho, download_test as download_gho_test
from data.download_factsheets import main as download_factsheets_main
from data.download_reports import main as download_reports_main
from config import COUNTRY_CODES, GHO_INDICATORS


def main():
    parser = argparse.ArgumentParser(description="Download all WHO data sources")
    parser.add_argument("--test", action="store_true", help="Quick test mode")
    args = parser.parse_args()

    print("╔" + "═" * 58 + "╗")
    print("║   WHO Global Health RAG — Data Acquisition Pipeline      ║")
    print("╚" + "═" * 58 + "╝")

    # Step 1: GHO API data (CSV)
    print("\n\n" + "=" * 60)
    print("STEP 1/3: GHO Statistical Data (API → CSV)")
    print("=" * 60)
    if args.test:
        download_gho_test()
    else:
        download_gho(COUNTRY_CODES, GHO_INDICATORS)

    # Step 2: Fact sheet HTML pages
    print("\n\n" + "=" * 60)
    print("STEP 2/3: WHO Fact Sheets (HTML)")
    print("=" * 60)
    # Simulate args for the factsheet downloader
    if args.test:
        sys.argv = ["download_factsheets", "--test"]
    else:
        sys.argv = ["download_factsheets"]
    download_factsheets_main()

    # Step 3: Flagship report PDFs
    print("\n\n" + "=" * 60)
    print("STEP 3/3: WHO Flagship Reports (PDF)")
    print("=" * 60)
    download_reports_main()

    print("\n\n" + "╔" + "═" * 58 + "╗")
    print("║   All downloads complete!                                 ║")
    print("╚" + "═" * 58 + "╝")


if __name__ == "__main__":
    main()
