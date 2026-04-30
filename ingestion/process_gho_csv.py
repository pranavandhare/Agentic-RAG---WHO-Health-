"""
Process downloaded GHO CSV files into clean tables ready for Supabase.

The raw CSVs from the GHO API have dimension codes like SEX_BTSX, SEX_FMLE, etc.
This script:
1. Maps codes to readable values
2. Filters to most recent "both sexes" values per country (for the main table)
3. Keeps the full disaggregated data as well (for detailed queries)
4. Creates the countries reference table
5. Outputs clean CSVs ready for SQL INSERT

Usage:
    python -m ingestion.process_gho_csv
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import COUNTRIES, GHO_DIR, GHO_INDICATORS, DATA_DIR


# ── Dimension code mappings ────────────────────────────────────────────
SEX_MAP = {
    "SEX_BTSX": "Both sexes",
    "BTSX": "Both sexes",
    "SEX_FMLE": "Female",
    "FMLE": "Female",
    "SEX_MLE": "Male",
    "MLE": "Male",
    "": "Not specified",
}

# WHO regions (approximate — for the countries reference table)
COUNTRY_REGIONS = {
    "NZL": ("Western Pacific", "High income"),
    "AUS": ("Western Pacific", "High income"),
    "JPN": ("Western Pacific", "High income"),
    "KOR": ("Western Pacific", "High income"),
    "IND": ("South-East Asia", "Lower middle income"),
    "CHN": ("Western Pacific", "Upper middle income"),
    "USA": ("Americas", "High income"),
    "CAN": ("Americas", "High income"),
    "GBR": ("Europe", "High income"),
    "DEU": ("Europe", "High income"),
    "FRA": ("Europe", "High income"),
    "BRA": ("Americas", "Upper middle income"),
    "ZAF": ("Africa", "Upper middle income"),
    "NGA": ("Africa", "Lower middle income"),
    "KEN": ("Africa", "Lower middle income"),
    "IDN": ("South-East Asia", "Lower middle income"),
    "THA": ("South-East Asia", "Upper middle income"),
    "PHL": ("Western Pacific", "Lower middle income"),
    "FJI": ("Western Pacific", "Upper middle income"),
    "WSM": ("Western Pacific", "Lower middle income"),
    "MEX": ("Americas", "Upper middle income"),
    "SWE": ("Europe", "High income"),
    "EGY": ("Eastern Mediterranean", "Lower middle income"),
    "BGD": ("South-East Asia", "Lower middle income"),
    "CHL": ("Americas", "High income"),
}


def create_countries_table() -> pd.DataFrame:
    """Create the countries reference table."""
    rows = []
    for code, name in COUNTRIES.items():
        region, income = COUNTRY_REGIONS.get(code, ("Unknown", "Unknown"))
        rows.append({
            "country_code": code,
            "country_name": name,
            "who_region": region,
            "income_group": income,
        })
    return pd.DataFrame(rows)


def load_and_clean_indicator(topic_slug: str) -> pd.DataFrame | None:
    """Load a single indicator CSV and clean it."""
    csv_path = GHO_DIR / f"{topic_slug}.csv"
    if not csv_path.exists():
        print(f"  WARNING: {csv_path.name} not found — skipping")
        return None

    df = pd.read_csv(csv_path)
    if df.empty:
        print(f"  WARNING: {csv_path.name} is empty — skipping")
        return None

    # Map sex dimension codes to readable values
    mapped = df["dimension"].map(SEX_MAP)
    df["sex"] = mapped.where(mapped.notna(), df["dimension"])

    # Fill any remaining NaN sex values (e.g. health_expenditure has no dimension)
    df["sex"] = df["sex"].fillna("Not specified")

    # Some indicators (e.g. suicide_rate) return multiple rows per
    # country/year/sex because of age-group breakdowns we don't capture.
    # Keep only the row with confidence intervals (value_low/value_high),
    # or if none have them, keep the first row.
    before = len(df)
    has_ci = df["value_low"].notna()
    with_ci = df[has_ci]
    without_ci = df[~has_ci]

    # From the rows WITH confidence intervals, deduplicate
    with_ci_dedup = with_ci.drop_duplicates(
        subset=["country_code", "year", "sex"], keep="first"
    )

    # From the rows WITHOUT confidence intervals, only keep those
    # that don't already have a CI version
    ci_keys = set(
        zip(with_ci_dedup["country_code"], with_ci_dedup["year"], with_ci_dedup["sex"])
    )
    without_ci_filtered = without_ci[
        ~without_ci.apply(
            lambda r: (r["country_code"], r["year"], r["sex"]) in ci_keys, axis=1
        )
    ].drop_duplicates(subset=["country_code", "year", "sex"], keep="first")

    df = pd.concat([with_ci_dedup, without_ci_filtered], ignore_index=True)
    after = len(df)
    if before != after:
        print(f"    Deduped: {before} → {after} rows (kept rows with confidence intervals)")

    # Add indicator metadata
    indicator_info = GHO_INDICATORS[topic_slug]
    df["indicator_name"] = topic_slug
    df["indicator_label"] = indicator_info["name"]
    df["unit"] = indicator_info["unit"]

    # Add country names
    df["country_name"] = df["country_code"].map(COUNTRIES)

    return df


def create_health_indicators_table(all_data: pd.DataFrame) -> pd.DataFrame:
    """
    Create the main health_indicators table.

    Uses "Both sexes" aggregates where available, which is what most
    comparative queries will need. The full disaggregated data is kept
    separately for detailed analysis.
    """
    # Filter to "Both sexes" only
    both = all_data[all_data["sex"] == "Both sexes"].copy()

    # For indicators without sex disaggregation, keep all records
    no_sex = all_data[all_data["sex"] == "Not specified"].copy()
    combined = pd.concat([both, no_sex], ignore_index=True)

    # Keep the most recent year per country per indicator
    latest = (
        combined
        .sort_values("year", ascending=False)
        .drop_duplicates(subset=["country_code", "indicator_name"], keep="first")
        .sort_values(["indicator_name", "country_code"])
        .reset_index(drop=True)
    )

    # Select columns for the SQL table
    result = latest[[
        "country_code", "indicator_name", "year", "value",
        "value_low", "value_high", "unit",
    ]].copy()

    return result


def process_all() -> dict[str, pd.DataFrame]:
    """Process all GHO CSVs and return clean DataFrames."""
    print("Loading and cleaning indicator CSVs...")

    all_dfs = []
    for topic_slug in GHO_INDICATORS:
        print(f"  Processing: {topic_slug}")
        df = load_and_clean_indicator(topic_slug)
        if df is not None:
            print(f"    → {len(df)} rows, {df['country_code'].nunique()} countries")
            all_dfs.append(df)

    if not all_dfs:
        print("ERROR: No indicator data loaded.")
        return {}

    all_data = pd.concat(all_dfs, ignore_index=True)

    # Create output tables
    countries_df = create_countries_table()
    indicators_latest = create_health_indicators_table(all_data)

    # Save processed outputs
    output_dir = DATA_DIR / "processed"
    output_dir.mkdir(exist_ok=True)

    countries_path = output_dir / "countries.csv"
    countries_df.to_csv(countries_path, index=False)
    print(f"\nCountries table: {len(countries_df)} rows → {countries_path.name}")

    indicators_path = output_dir / "health_indicators_latest.csv"
    indicators_latest.to_csv(indicators_path, index=False)
    print(f"Health indicators (latest): {len(indicators_latest)} rows → {indicators_path.name}")

    full_path = output_dir / "health_indicators_full.csv"
    all_data.to_csv(full_path, index=False)
    print(f"Health indicators (full): {len(all_data)} rows → {full_path.name}")

    return {
        "countries": countries_df,
        "indicators_latest": indicators_latest,
        "indicators_full": all_data,
    }


# ── CLI ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("GHO CSV Processor")
    print("=" * 60)

    results = process_all()

    if results:
        print("\n--- Latest indicators sample (NZL) ---")
        latest = results["indicators_latest"]
        nz = latest[latest["country_code"] == "NZL"]
        if not nz.empty:
            for _, row in nz.iterrows():
                print(f"  {row['indicator_name']}: {row['value']} {row['unit']} ({int(row['year'])})")
        else:
            print("  No NZL data found")

        print(f"\nOutput saved to: {DATA_DIR / 'processed'}")
