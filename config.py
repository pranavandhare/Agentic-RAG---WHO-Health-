"""
Shared configuration for the WHO Global Health Agentic RAG pipeline.
"""

from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
GHO_DIR = RAW_DIR / "gho"
FACTSHEET_DIR = RAW_DIR / "factsheets"
REPORT_DIR = RAW_DIR / "reports"

# ── Countries (25) ─────────────────────────────────────────────────────
# ISO 3166-1 alpha-3 codes → display names
COUNTRIES = {
    "NZL": "New Zealand",
    "AUS": "Australia",
    "JPN": "Japan",
    "KOR": "South Korea",
    "IND": "India",
    "CHN": "China",
    "USA": "United States",
    "CAN": "Canada",
    "GBR": "United Kingdom",
    "DEU": "Germany",
    "FRA": "France",
    "BRA": "Brazil",
    "ZAF": "South Africa",
    "NGA": "Nigeria",
    "KEN": "Kenya",
    "IDN": "Indonesia",
    "THA": "Thailand",
    "PHL": "Philippines",
    "FJI": "Fiji",
    "WSM": "Samoa",
    "MEX": "Mexico",
    "SWE": "Sweden",
    "EGY": "Egypt",
    "BGD": "Bangladesh",
    "CHL": "Chile",
}

COUNTRY_CODES = list(COUNTRIES.keys())

# ── GHO Indicator Codes ───────────────────────────────────────────────
# Maps our topic slug → (GHO indicator code, human-readable description, unit)
GHO_INDICATORS = {
    "life_expectancy": {
        "code": "WHOSIS_000001",
        "name": "Life expectancy at birth",
        "unit": "years",
    },
    "diabetes_prevalence": {
        "code": "NCD_GLUC_04",
        "name": "Age-standardised diabetes prevalence in adults",
        "unit": "%",
    },
    "ncd_mortality": {
        "code": "NCDMORT3070",
        "name": "Probability of dying aged 30-70 from CVD, cancer, diabetes, or chronic respiratory disease",
        "unit": "%",
    },
    "malaria_incidence": {
        "code": "MALARIA_EST_INCIDENCE",
        "name": "Malaria incidence per 1,000 population at risk (estimate)",
        "unit": "per 1,000",
    },
    "tb_incidence": {
        "code": "MDG_0000000020",
        "name": "Tuberculosis incidence per 100,000 population",
        "unit": "per 100,000",
    },
    "suicide_rate": {
        "code": "SDGSUICIDE",
        "name": "Crude suicide mortality rate per 100,000 population",
        "unit": "per 100,000",
    },
    "maternal_mortality": {
        "code": "MDG_0000000026",
        "name": "Maternal mortality ratio per 100,000 live births",
        "unit": "per 100,000 live births",
    },
    "under5_mortality": {
        "code": "MDG_0000000007",
        "name": "Under-five mortality rate per 1,000 live births",
        "unit": "per 1,000 live births",
    },
    "health_expenditure": {
        "code": "GHED_CHE_pc_US_SHA2011",
        "name": "Current health expenditure per capita (USD)",
        "unit": "USD",
    },
}

# Note: Cancer doesn't have a standalone GHO indicator.
# NCDMORT3070 covers cancer as part of combined NCD mortality.
# For cancer-specific data, IARC GLOBOCAN is the better source
# but is outside our scope for this project.

# ── GHO API ────────────────────────────────────────────────────────────
GHO_API_BASE = "https://ghoapi.azureedge.net/api"

# ── WHO Fact Sheet URLs ────────────────────────────────────────────────
# slug → (URL path, display name)
FACTSHEET_URLS = {
    "diabetes": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/diabetes",
        "name": "Diabetes",
    },
    "cardiovascular": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/cardiovascular-diseases-(cvds)",
        "name": "Cardiovascular diseases",
    },
    "cancer": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/cancer",
        "name": "Cancer",
    },
    "malaria": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/malaria",
        "name": "Malaria",
    },
    "tuberculosis": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/tuberculosis",
        "name": "Tuberculosis",
    },
    "mental_health": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/mental-disorders",
        "name": "Mental disorders",
    },
    "maternal_health": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/maternal-mortality",
        "name": "Maternal mortality",
    },
    "child_health": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/children-reducing-mortality",
        "name": "Children: improving survival and well-being",
    },
    "noncommunicable_diseases": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/noncommunicable-diseases",
        "name": "Noncommunicable diseases",
    },
    "universal_health_coverage": {
        "url": "https://www.who.int/news-room/fact-sheets/detail/universal-health-coverage-(uhc)",
        "name": "Universal health coverage (UHC)",
    },
}

# ── WHO Flagship Report PDFs ──────────────────────────────────────────
# These are global reports (not per-country). Rich narrative text.
REPORT_PDFS = {
    "whs_2024": {
        "url": "https://iris.who.int/bitstream/handle/10665/376869/9789240094703-eng.pdf",
        "name": "World Health Statistics 2024",
        "pages": "~100",
    },
    # Additional reports to be verified and added:
    # "global_tb_report_2024": {...},
    # "world_malaria_report_2024": {...},
    # "mental_health_atlas_2024": {...},
}
