"""
Download GHO (Global Health Observatory) indicator data for 25 countries.

Uses the OData-based GHO API: https://ghoapi.azureedge.net/api/{IndicatorCode}
Saves each indicator as a CSV file in data/raw/gho/.

Usage:
    python -m data.download_gho_data          # download all indicators
    python -m data.download_gho_data --test   # download 1 indicator for 2 countries (quick test)
"""

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

# Add project root to path so we can import config
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import COUNTRY_CODES, GHO_API_BASE, GHO_DIR, GHO_INDICATORS


def fetch_indicator(indicator_code: str, country_codes: list[str]) -> list[dict]:
    """
    Fetch data for one indicator across multiple countries from the GHO API.

    The API supports OData $filter syntax. We filter by SpatialDim (country code).
    Returns the raw 'value' list from the API response.
    """
    # Build OData filter: SpatialDim in ('NZL','AUS','JPN',...)
    codes_str = ",".join(f"'{c}'" for c in country_codes)
    filter_expr = f"SpatialDim in ({codes_str})"

    url = f"{GHO_API_BASE}/{indicator_code}"
    params = {"$filter": filter_expr}

    print(f"  Fetching {indicator_code} for {len(country_codes)} countries...")

    try:
        resp = requests.get(url, params=params, timeout=60)
        resp.raise_for_status()
    except requests.exceptions.HTTPError as e:
        print(f"  ERROR: HTTP {resp.status_code} for {indicator_code}: {e}")
        return []
    except requests.exceptions.RequestException as e:
        print(f"  ERROR: Request failed for {indicator_code}: {e}")
        return []

    data = resp.json()
    records = data.get("value", [])
    print(f"  Got {len(records)} records")
    return records


def records_to_dataframe(records: list[dict], topic_slug: str) -> pd.DataFrame:
    """
    Convert raw GHO API records to a clean DataFrame.

    GHO records have many fields. We keep the most useful ones:
    - SpatialDim (country code)
    - TimeDim (year)
    - Dim1 (usually sex: BTSX, FMLE, MLE)
    - NumericValue (the actual value)
    - Low, High (confidence interval, if available)
    """
    if not records:
        return pd.DataFrame()

    # Extract relevant fields
    rows = []
    for r in records:
        rows.append({
            "country_code": r.get("SpatialDim", ""),
            "year": r.get("TimeDim", ""),
            "dimension": r.get("Dim1", ""),  # e.g. SEX_BTSX, SEX_FMLE, SEX_MLE
            "value": r.get("NumericValue"),
            "value_low": r.get("Low"),
            "value_high": r.get("High"),
            "indicator_code": r.get("IndicatorCode", ""),
            "topic": topic_slug,
        })

    df = pd.DataFrame(rows)

    # Convert year to int where possible
    df["year"] = pd.to_numeric(df["year"], errors="coerce")

    # Sort for readability
    df = df.sort_values(["country_code", "year", "dimension"]).reset_index(drop=True)

    return df


def download_all(country_codes: list[str], indicators: dict) -> dict[str, pd.DataFrame]:
    """Download all indicators and return a dict of DataFrames."""
    GHO_DIR.mkdir(parents=True, exist_ok=True)

    results = {}
    total = len(indicators)

    for i, (topic_slug, info) in enumerate(indicators.items(), 1):
        code = info["code"]
        name = info["name"]
        print(f"\n[{i}/{total}] {name} ({code})")

        records = fetch_indicator(code, country_codes)
        df = records_to_dataframe(records, topic_slug)

        if df.empty:
            print(f"  WARNING: No data returned for {topic_slug}")
            continue

        # Save to CSV
        csv_path = GHO_DIR / f"{topic_slug}.csv"
        df.to_csv(csv_path, index=False)
        print(f"  Saved {len(df)} rows → {csv_path.name}")

        # Summary: unique countries and year range
        countries_found = df["country_code"].nunique()
        year_min = df["year"].min()
        year_max = df["year"].max()
        print(f"  Countries: {countries_found}/{len(country_codes)}, Years: {year_min}-{year_max}")

        results[topic_slug] = df

        # Be polite to the API
        time.sleep(1)

    return results


def download_test():
    """Quick test: 1 indicator, 2 countries."""
    test_countries = ["NZL", "AUS"]
    test_indicators = {
        "life_expectancy": GHO_INDICATORS["life_expectancy"],
    }
    print("=== TEST MODE: life_expectancy for NZL + AUS ===")
    results = download_all(test_countries, test_indicators)
    return results


def main():
    parser = argparse.ArgumentParser(description="Download GHO health indicator data")
    parser.add_argument("--test", action="store_true", help="Quick test with 1 indicator, 2 countries")
    args = parser.parse_args()

    print("=" * 60)
    print("WHO Global Health Observatory — Data Download")
    print("=" * 60)

    if args.test:
        results = download_test()
    else:
        results = download_all(COUNTRY_CODES, GHO_INDICATORS)

    # Print summary
    print("\n" + "=" * 60)
    print("DOWNLOAD SUMMARY")
    print("=" * 60)
    for topic, df in results.items():
        countries = df["country_code"].nunique()
        rows = len(df)
        print(f"  {topic}: {rows} rows, {countries} countries")

    total_rows = sum(len(df) for df in results.values())
    print(f"\nTotal: {total_rows} rows across {len(results)} indicators")
    print(f"Saved to: {GHO_DIR}")


if __name__ == "__main__":
    main()
