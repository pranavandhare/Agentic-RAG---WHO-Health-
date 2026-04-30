"""
Load processed GHO data into Supabase PostgreSQL.

Steps:
1. Create tables (countries, health_indicators, ingested_documents)
2. Load countries reference data
3. Load health indicator data (full time series)
4. Verify with test queries

Usage:
    python -m ingestion.load_sql_data                   # load all data
    python -m ingestion.load_sql_data --recreate        # drop and recreate tables
    python -m ingestion.load_sql_data --verify-only     # just run verification queries

Requires: SUPABASE_URL, SUPABASE_KEY in .env
"""

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import DATA_DIR

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    from supabase import create_client, Client
except ImportError:
    print("ERROR: supabase not installed. Run: pip install supabase")
    sys.exit(1)


def get_supabase_client() -> Client:
    """Create a Supabase client from environment variables."""
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")

    if not url or not key:
        print("ERROR: SUPABASE_URL and SUPABASE_KEY must be set in .env")
        sys.exit(1)

    return create_client(url, key)


# ── Table creation SQL ─────────────────────────────────────────────────
# Note: These are run via Supabase SQL editor or the REST API.
# Supabase's Python client uses the REST API (PostgREST), not raw SQL.
# We'll create tables via the dashboard and load data via the API.

CREATE_TABLES_SQL = """
-- Run this in the Supabase SQL Editor (Dashboard → SQL Editor → New Query)

-- 1. Countries reference table
CREATE TABLE IF NOT EXISTS countries (
    country_code TEXT PRIMARY KEY,
    country_name TEXT NOT NULL,
    who_region TEXT,
    income_group TEXT
);

-- 2. Health indicators (full time series)
CREATE TABLE IF NOT EXISTS health_indicators (
    id SERIAL PRIMARY KEY,
    country_code TEXT REFERENCES countries(country_code),
    indicator_name TEXT NOT NULL,
    year INTEGER,
    value NUMERIC,
    value_low NUMERIC,
    value_high NUMERIC,
    unit TEXT,
    sex TEXT DEFAULT 'Both sexes',
    UNIQUE(country_code, indicator_name, year, sex)
);

-- 3. Document tracking
CREATE TABLE IF NOT EXISTS ingested_documents (
    id SERIAL PRIMARY KEY,
    doc_type TEXT NOT NULL,
    source_file TEXT,
    source_url TEXT,
    chunk_count INTEGER,
    ingested_at TIMESTAMP DEFAULT NOW()
);

-- Create indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_indicators_country ON health_indicators(country_code);
CREATE INDEX IF NOT EXISTS idx_indicators_name ON health_indicators(indicator_name);
CREATE INDEX IF NOT EXISTS idx_indicators_year ON health_indicators(year);
CREATE INDEX IF NOT EXISTS idx_indicators_country_name ON health_indicators(country_code, indicator_name);

-- Enable Row Level Security (RLS) but allow public read
ALTER TABLE countries ENABLE ROW LEVEL SECURITY;
ALTER TABLE health_indicators ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingested_documents ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'Allow public read on countries') THEN
        CREATE POLICY "Allow public read on countries" ON countries FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'Allow public read on health_indicators') THEN
        CREATE POLICY "Allow public read on health_indicators" ON health_indicators FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'Allow public read on ingested_documents') THEN
        CREATE POLICY "Allow public read on ingested_documents" ON ingested_documents FOR SELECT USING (true);
    END IF;
END $$;
"""


def load_countries(supabase: Client) -> int:
    """Load countries reference data."""
    csv_path = DATA_DIR / "processed" / "countries.csv"
    if not csv_path.exists():
        print("  ERROR: countries.csv not found. Run the ingestion pipeline first.")
        return 0

    df = pd.read_csv(csv_path)
    records = df.to_dict("records")

    print(f"  Loading {len(records)} countries...")

    # Upsert (insert or update on conflict)
    result = supabase.table("countries").upsert(records).execute()
    loaded = len(result.data)
    print(f"  → {loaded} countries loaded")
    return loaded


def load_health_indicators(supabase: Client) -> int:
    """Load the full health indicators time series."""
    csv_path = DATA_DIR / "processed" / "health_indicators_full.csv"
    if not csv_path.exists():
        print("  ERROR: health_indicators_full.csv not found.")
        return 0

    df = pd.read_csv(csv_path)

    # Select and rename columns to match the SQL schema
    load_df = df[[
        "country_code", "indicator_name", "year", "value",
        "value_low", "value_high", "unit", "sex"
    ]].copy()

    # Drop rows with no value
    load_df = load_df.dropna(subset=["value"])

    # Replace inf/-inf with None (these break JSON serialisation)
    import numpy as np
    load_df = load_df.replace([np.inf, -np.inf], np.nan)

    # Convert NaN to None for JSON serialisation
    load_df = load_df.where(pd.notna(load_df), None)

    # Convert year to int (some might be float after NaN handling)
    load_df["year"] = load_df["year"].apply(lambda x: int(x) if x is not None else None)

    # Remove duplicate rows (same country + indicator + year + sex)
    # Keep the first occurrence
    before = len(load_df)
    load_df = load_df.drop_duplicates(
        subset=["country_code", "indicator_name", "year", "sex"],
        keep="first"
    )
    after = len(load_df)
    if before != after:
        print(f"  Removed {before - after} duplicate rows")

    # Convert to records and sanitise NaN → None properly
    # (pandas .to_dict() can reintroduce float nan for float columns)
    import math
    records = load_df.to_dict("records")
    for rec in records:
        for key, val in rec.items():
            if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                rec[key] = None

    total = len(records)
    print(f"  Loading {total} indicator records...")

    # Batch insert (Supabase has a limit on request size)
    batch_size = 500
    loaded = 0

    for i in range(0, total, batch_size):
        batch = records[i : i + batch_size]
        try:
            result = supabase.table("health_indicators").upsert(
                batch,
                on_conflict="country_code,indicator_name,year,sex"
            ).execute()
            loaded += len(result.data)
        except Exception as e:
            print(f"  WARNING: Batch {i//batch_size + 1} failed: {e}")
            # Try inserting one by one to find the problem row
            for record in batch:
                try:
                    supabase.table("health_indicators").upsert(
                        [record],
                        on_conflict="country_code,indicator_name,year,sex"
                    ).execute()
                    loaded += 1
                except Exception as e2:
                    print(f"    Skipped: {record.get('country_code')} {record.get('indicator_name')} {record.get('year')}: {e2}")

        if (i + batch_size) % 2000 == 0:
            print(f"    Progress: {min(i + batch_size, total)}/{total}")

    print(f"  → {loaded} indicator records loaded")
    return loaded


def load_document_tracking(supabase: Client) -> int:
    """Record what documents we've ingested."""
    from config import FACTSHEET_URLS, REPORT_PDFS, GHO_INDICATORS

    docs = []

    # Fact sheets
    for slug, info in FACTSHEET_URLS.items():
        docs.append({
            "doc_type": "factsheet_html",
            "source_file": f"{slug}.html",
            "source_url": info["url"],
        })

    # Reports
    for slug, info in REPORT_PDFS.items():
        docs.append({
            "doc_type": "report_pdf",
            "source_file": f"{slug}.pdf",
            "source_url": info["url"],
        })

    # GHO indicators
    for slug, info in GHO_INDICATORS.items():
        docs.append({
            "doc_type": "gho_csv",
            "source_file": f"{slug}.csv",
            "source_url": f"https://ghoapi.azureedge.net/api/{info['code']}",
        })

    print(f"  Logging {len(docs)} ingested documents...")
    result = supabase.table("ingested_documents").insert(docs).execute()
    loaded = len(result.data)
    print(f"  → {loaded} document records logged")
    return loaded


def verify_data(supabase: Client):
    """Run verification queries to check the data looks right."""
    print("\n" + "─" * 50)
    print("VERIFICATION QUERIES")
    print("─" * 50)

    # 1. Count countries
    result = supabase.table("countries").select("*", count="exact").execute()
    print(f"\n  Countries: {result.count}")

    # 2. Count indicators
    result = supabase.table("health_indicators").select("*", count="exact").execute()
    print(f"  Total indicator records: {result.count}")

    # 3. NZ life expectancy (latest)
    result = (
        supabase.table("health_indicators")
        .select("*")
        .eq("country_code", "NZL")
        .eq("indicator_name", "life_expectancy")
        .eq("sex", "Both sexes")
        .order("year", desc=True)
        .limit(1)
        .execute()
    )
    if result.data:
        row = result.data[0]
        print(f"\n  NZ life expectancy: {row['value']} years ({row['year']})")
    else:
        print("\n  WARNING: No NZ life expectancy data found")

    # 4. Compare diabetes across NZ, AUS, JPN
    result = (
        supabase.table("health_indicators")
        .select("country_code, value, year")
        .eq("indicator_name", "diabetes_prevalence")
        .eq("sex", "Both sexes")
        .in_("country_code", ["NZL", "AUS", "JPN"])
        .order("year", desc=True)
        .limit(6)
        .execute()
    )
    if result.data:
        print("\n  Diabetes prevalence (latest 'Both sexes'):")
        for row in result.data:
            print(f"    {row['country_code']}: {row['value']}% ({row['year']})")

    # 5. Health expenditure comparison
    result = (
        supabase.table("health_indicators")
        .select("country_code, value, year")
        .eq("indicator_name", "health_expenditure")
        .in_("country_code", ["NZL", "AUS", "USA", "IND"])
        .order("year", desc=True)
        .limit(8)
        .execute()
    )
    if result.data:
        print("\n  Health expenditure per capita (USD):")
        seen = set()
        for row in result.data:
            cc = row["country_code"]
            if cc not in seen:
                print(f"    {cc}: ${row['value']:.0f} ({row['year']})")
                seen.add(cc)


# ── CLI ────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Load health data into Supabase")
    parser.add_argument("--recreate", action="store_true",
                        help="Show SQL to recreate tables (run in Supabase dashboard)")
    parser.add_argument("--verify-only", action="store_true",
                        help="Only run verification queries")
    args = parser.parse_args()

    print("=" * 60)
    print("Load Data → Supabase PostgreSQL")
    print("=" * 60)

    if args.recreate:
        print("\nRun this SQL in your Supabase Dashboard → SQL Editor:\n")
        print(CREATE_TABLES_SQL)
        print("\nAfter running the SQL, re-run this script without --recreate")
        return

    supabase = get_supabase_client()

    if args.verify_only:
        verify_data(supabase)
        return

    # Load data
    print("\n" + "─" * 50)
    print("LOADING DATA")
    print("─" * 50)

    countries_loaded = load_countries(supabase)
    indicators_loaded = load_health_indicators(supabase)
    docs_loaded = load_document_tracking(supabase)

    print(f"\n  Summary: {countries_loaded} countries, {indicators_loaded} indicators, {docs_loaded} documents")

    # Verify
    verify_data(supabase)


if __name__ == "__main__":
    main()
