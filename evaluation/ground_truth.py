"""
Ground-truth evaluation dataset for the WHO Global Health RAG Agent.

25 question-answer pairs covering:
  - Single-country statistics (5)
  - Multi-country comparisons (5)
  - Qualitative/recommendations (5)
  - Mixed queries (5)
  - Edge cases and limitations (5)

Each entry includes:
  - query: The user question
  - category: Query type
  - expected_tools: Which tools should be called
  - expected_countries: ISO codes that should be detected
  - ground_truth: Key facts/numbers that MUST appear in the answer
  - must_not_contain: Things that should NOT appear (hallucination traps)
"""

GROUND_TRUTH = [
    # ═══════════════════════════════════════════════════════════════════
    # Category 1: Single-country statistics (Analyst tool)
    # ═══════════════════════════════════════════════════════════════════
    {
        "id": "STAT-01",
        "query": "What is the life expectancy in New Zealand?",
        "category": "single_country_stat",
        "expected_tools": ["analyst"],
        "expected_countries": ["NZL"],
        "ground_truth": {
            "must_contain_numbers": {"82.2": "NZL life expectancy ~82.2 years"},
            "must_mention": ["2021", "years"],
            "acceptable_range": {"value": 82.2, "tolerance": 0.1},
        },
        "must_not_contain": ["scout", "web search"],
    },
    {
        "id": "STAT-02",
        "query": "What is the maternal mortality ratio in India?",
        "category": "single_country_stat",
        "expected_tools": ["analyst"],
        "expected_countries": ["IND"],
        "ground_truth": {
            "must_contain_numbers": {"80.48": "IND maternal mortality ~80.48"},
            "must_mention": ["2023", "100,000"],
            "acceptable_range": {"value": 80.48, "tolerance": 0.5},
        },
        "must_not_contain": ["116"],  # Old wrong value from web search
    },
    {
        "id": "STAT-03",
        "query": "What is the TB incidence rate in South Africa?",
        "category": "single_country_stat",
        "expected_tools": ["analyst"],
        "expected_countries": ["ZAF"],
        "ground_truth": {
            "must_contain_numbers": {"389": "ZAF TB incidence ~389 per 100k"},
            "must_mention": ["2024", "100,000"],
            "acceptable_range": {"value": 389.0, "tolerance": 5.0},
        },
        "must_not_contain": [],
    },
    {
        "id": "STAT-04",
        "query": "How much does Australia spend on healthcare per person?",
        "category": "single_country_stat",
        "expected_tools": ["analyst"],
        "expected_countries": ["AUS"],
        "ground_truth": {
            "must_contain_numbers": {"6980": "AUS health expenditure ~$6980 USD"},
            "must_mention": ["2023", "USD"],
            "acceptable_range": {"value": 6980.39, "tolerance": 10.0},
        },
        "must_not_contain": [],
    },
    {
        "id": "STAT-05",
        "query": "What is the diabetes prevalence in Egypt?",
        "category": "single_country_stat",
        "expected_tools": ["analyst"],
        "expected_countries": ["EGY"],
        "ground_truth": {
            "must_contain_numbers": {"17.9": "EGY diabetes prevalence 17.9%"},
            "must_mention": ["2014"],
            "acceptable_range": {"value": 17.9, "tolerance": 0.2},
        },
        "must_not_contain": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # Category 2: Multi-country comparisons (Analyst tool)
    # ═══════════════════════════════════════════════════════════════════
    {
        "id": "COMP-01",
        "query": "Compare life expectancy between Japan, New Zealand, and South Africa",
        "category": "multi_country_comparison",
        "expected_tools": ["analyst"],
        "expected_countries": ["JPN", "NZL", "ZAF"],
        "ground_truth": {
            "must_contain_numbers": {
                "84.4": "JPN life expectancy ~84.46",
                "82.2": "NZL life expectancy ~82.20",
                "61.5": "ZAF life expectancy ~61.50",
            },
            "must_mention": ["Japan", "New Zealand", "South Africa"],
            "ranking": ["JPN", "NZL", "ZAF"],  # Expected order highest to lowest
        },
        "must_not_contain": [],
    },
    {
        "id": "COMP-02",
        "query": "Which country has the highest health expenditure: USA, UK, or Germany?",
        "category": "multi_country_comparison",
        "expected_tools": ["analyst"],
        "expected_countries": ["USA", "GBR", "DEU"],
        "ground_truth": {
            "must_contain_numbers": {
                "13473": "USA health expenditure ~$13,473",
                "6394": "DEU health expenditure ~$6,395",
                "5407": "GBR health expenditure ~$5,407",
            },
            "must_mention": ["United States", "highest"],
            "ranking": ["USA", "DEU", "GBR"],
        },
        "must_not_contain": [],
    },
    {
        "id": "COMP-03",
        "query": "Compare child mortality rates between Nigeria, Kenya, and India",
        "category": "multi_country_comparison",
        "expected_tools": ["analyst"],
        "expected_countries": ["NGA", "KEN", "IND"],
        "ground_truth": {
            "must_contain_numbers": {
                "133": "NGA under-5 mortality ~133.4",
                "30.8": "KEN under-5 mortality ~30.82",
                "22.5": "IND under-5 mortality ~22.58",
            },
            "must_mention": ["Nigeria", "Kenya", "India"],
            "ranking": ["NGA", "KEN", "IND"],
        },
        "must_not_contain": [],
    },
    {
        "id": "COMP-04",
        "query": "Compare diabetes prevalence between Samoa, Fiji, and New Zealand",
        "category": "multi_country_comparison",
        "expected_tools": ["analyst"],
        "expected_countries": ["WSM", "FJI", "NZL"],
        "ground_truth": {
            "must_contain_numbers": {
                "24.6": "WSM diabetes prevalence 24.6%",
                "17.4": "FJI diabetes prevalence 17.4%",
                "6.9": "NZL diabetes prevalence 6.9%",
            },
            "must_mention": ["Samoa", "Fiji", "New Zealand"],
            "ranking": ["WSM", "FJI", "NZL"],
        },
        "must_not_contain": [],
    },
    {
        "id": "COMP-05",
        "query": "Which Pacific Island country has higher NCD mortality: Fiji or Samoa?",
        "category": "multi_country_comparison",
        "expected_tools": ["analyst"],
        "expected_countries": ["FJI", "WSM"],
        "ground_truth": {
            "must_contain_numbers": {
                "37.9": "FJI NCD mortality 37.9%",
                "32.3": "WSM NCD mortality 32.3%",
            },
            "must_mention": ["Fiji", "higher"],
            "ranking": ["FJI", "WSM"],
        },
        "must_not_contain": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # Category 3: Qualitative / recommendations (Librarian tool)
    # ═══════════════════════════════════════════════════════════════════
    {
        "id": "QUAL-01",
        "query": "What does WHO recommend for preventing cardiovascular disease?",
        "category": "qualitative",
        "expected_tools": ["librarian"],
        "expected_countries": [],
        "ground_truth": {
            "must_contain_numbers": {},
            "must_mention_any": [
                ["tobacco", "smoking"],
                ["physical activity", "exercise"],
                ["diet", "salt", "nutrition"],
            ],
            "source_file": "cardiovascular.html",
        },
        "must_not_contain": [],
    },
    {
        "id": "QUAL-02",
        "query": "What are the risk factors for diabetes?",
        "category": "qualitative",
        "expected_tools": ["librarian"],
        "expected_countries": [],
        "ground_truth": {
            "must_contain_numbers": {},
            "must_mention_any": [
                ["obesity", "overweight", "weight"],
                ["physical inactivity", "exercise", "sedentary"],
                ["diet", "sugar"],
            ],
            "source_file": "diabetes.html",
        },
        "must_not_contain": [],
    },
    {
        "id": "QUAL-03",
        "query": "How can countries reduce maternal mortality?",
        "category": "qualitative",
        "expected_tools": ["librarian"],
        "expected_countries": [],
        "ground_truth": {
            "must_contain_numbers": {},
            "must_mention_any": [
                ["skilled", "health professional", "midwi"],
                ["contraception", "family planning"],
                ["antenatal", "prenatal", "pregnancy care"],
            ],
            "source_file": "maternal_health.html",
        },
        "must_not_contain": [],
    },
    {
        "id": "QUAL-04",
        "query": "What interventions does WHO recommend for malaria prevention?",
        "category": "qualitative",
        "expected_tools": ["librarian"],
        "expected_countries": [],
        "ground_truth": {
            "must_contain_numbers": {},
            "must_mention_any": [
                ["bed net", "insecticide", "ITN", "vector control"],
                ["vaccine", "RTS,S", "R21"],
                ["chemoprevention", "prophylaxis", "antimalarial"],
            ],
            "source_file": "malaria.html",
        },
        "must_not_contain": [],
    },
    {
        "id": "QUAL-05",
        "query": "What is WHO's approach to reducing child mortality?",
        "category": "qualitative",
        "expected_tools": ["librarian"],
        "expected_countries": [],
        "ground_truth": {
            "must_contain_numbers": {},
            "must_mention_any": [
                ["vaccination", "immunisation", "immunization", "vaccine"],
                ["nutrition", "breastfeeding", "feeding"],
                ["pneumonia", "diarrhoea", "diarrhea", "malaria"],
            ],
            "source_file": "child_health.html",
        },
        "must_not_contain": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # Category 4: Mixed queries (Analyst + Librarian)
    # ═══════════════════════════════════════════════════════════════════
    {
        "id": "MIX-01",
        "query": "What is India's malaria incidence and what interventions does WHO suggest?",
        "category": "mixed",
        "expected_tools": ["analyst", "librarian"],
        "expected_countries": ["IND"],
        "ground_truth": {
            "must_contain_numbers": {"1.48": "IND malaria incidence ~1.48 per 1,000"},
            "must_mention_any": [
                ["bed net", "insecticide", "vector control"],
                ["vaccine", "RTS,S"],
                ["treatment", "artemisinin"],
            ],
        },
        "must_not_contain": [],
    },
    {
        "id": "MIX-02",
        "query": "What is Nigeria's under-5 mortality rate and what causes child deaths?",
        "category": "mixed",
        "expected_tools": ["analyst", "librarian"],
        "expected_countries": ["NGA"],
        "ground_truth": {
            "must_contain_numbers": {"133": "NGA under-5 mortality ~133.4"},
            "must_mention_any": [
                ["pneumonia", "diarrhoea", "diarrhea"],
                ["malaria", "neonatal"],
            ],
        },
        "must_not_contain": [],
    },
    {
        "id": "MIX-03",
        "query": "Compare TB incidence between India and Indonesia, and what does WHO recommend for TB control?",
        "category": "mixed",
        "expected_tools": ["analyst", "librarian"],
        "expected_countries": ["IND", "IDN"],
        "ground_truth": {
            "must_contain_numbers": {
                "187": "IND TB incidence ~187 per 100k",
                "382": "IDN TB incidence ~382 per 100k",
            },
            "must_mention_any": [
                ["DOTS", "treatment", "diagnosis", "directly observed"],
                ["drug-resistant", "MDR", "prevention"],
            ],
        },
        "must_not_contain": [],
    },
    {
        "id": "MIX-04",
        "query": "How does NZ's suicide rate compare to Japan's, and what mental health support does WHO recommend?",
        "category": "mixed",
        "expected_tools": ["analyst", "librarian"],
        "expected_countries": ["NZL", "JPN"],
        "ground_truth": {
            "must_contain_numbers": {
                "11.9": "NZL suicide rate ~11.92",
                "17.4": "JPN suicide rate ~17.43",
            },
            "must_mention_any": [
                ["mental health", "prevention", "support"],
            ],
        },
        "must_not_contain": [],
    },
    {
        "id": "MIX-05",
        "query": "What is Kenya's maternal mortality ratio and how can it be reduced?",
        "category": "mixed",
        "expected_tools": ["analyst", "librarian"],
        "expected_countries": ["KEN"],
        "ground_truth": {
            "must_contain_numbers": {"378": "KEN maternal mortality ~378.8"},
            "must_mention_any": [
                ["skilled", "health professional", "midwi"],
                ["contraception", "family planning", "antenatal"],
            ],
        },
        "must_not_contain": [],
    },

    # ═══════════════════════════════════════════════════════════════════
    # Category 5: Edge cases and limitations
    # ═══════════════════════════════════════════════════════════════════
    {
        "id": "EDGE-01",
        "query": "What is the malaria incidence in New Zealand?",
        "category": "edge_case",
        "expected_tools": ["analyst"],
        "expected_countries": ["NZL"],
        "ground_truth": {
            "expected_behaviour": "Should indicate no malaria data for NZ or that NZ is malaria-free",
            "must_mention_any": [["no data", "not available", "no malaria", "not endemic", "0"]],
        },
        "must_not_contain": [],
    },
    {
        "id": "EDGE-02",
        "query": "What are the cancer mortality rates by country?",
        "category": "edge_case",
        "expected_tools": ["analyst"],
        "expected_countries": [],
        "ground_truth": {
            "expected_behaviour": "Should explain cancer is part of NCD mortality (NCDMORT3070) not a standalone indicator, or provide NCD mortality data with explanation",
            "must_mention_any": [["NCD", "non-communicable", "noncommunicable", "combined", "cardiovascular"]],
        },
        "must_not_contain": [],
    },
    {
        "id": "EDGE-03",
        "query": "Compare diabetes in Aotearoa and Oz",
        "category": "edge_case",
        "expected_tools": ["analyst"],
        "expected_countries": ["NZL", "AUS"],
        "ground_truth": {
            "must_contain_numbers": {
                "6.9": "NZL diabetes 6.9%",
                "5.9": "AUS diabetes 5.9%",
            },
            "expected_behaviour": "Should resolve Aotearoa=NZL and Oz=AUS correctly",
        },
        "must_not_contain": [],
    },
    {
        "id": "EDGE-04",
        "query": "What is the life expectancy trend in Brazil over the last 20 years?",
        "category": "edge_case",
        "expected_tools": ["analyst"],
        "expected_countries": ["BRA"],
        "ground_truth": {
            "expected_behaviour": "Should return time series data if available, or explain that only latest year is in the main table. The latest value is 72.39 (2021).",
            "must_contain_numbers": {"72.3": "BRA life expectancy ~72.39"},
        },
        "must_not_contain": [],
    },
    {
        "id": "EDGE-05",
        "query": "Which country has the worst health outcomes overall?",
        "category": "edge_case",
        "expected_tools": ["analyst"],
        "expected_countries": [],
        "ground_truth": {
            "expected_behaviour": "Should provide a multi-indicator comparison or explain that 'worst overall' requires looking at multiple indicators. Nigeria and South Africa typically rank poorly across many indicators.",
            "must_mention_any": [["Nigeria", "South Africa", "multiple", "indicators", "several"]],
        },
        "must_not_contain": [],
    },
]


# ── Convenience functions ─────────────────────────────────────────────

def get_by_category(category: str) -> list[dict]:
    """Get all ground truth entries for a given category."""
    return [gt for gt in GROUND_TRUTH if gt["category"] == category]


def get_by_id(test_id: str) -> dict | None:
    """Get a single ground truth entry by its ID."""
    for gt in GROUND_TRUTH:
        if gt["id"] == test_id:
            return gt
    return None


def summary():
    """Print a summary of the evaluation dataset."""
    categories = {}
    for gt in GROUND_TRUTH:
        cat = gt["category"]
        categories[cat] = categories.get(cat, 0) + 1

    print(f"Total test cases: {len(GROUND_TRUTH)}")
    for cat, count in categories.items():
        print(f"  {cat}: {count}")


if __name__ == "__main__":
    summary()
    print("\nTest IDs:")
    for gt in GROUND_TRUTH:
        print(f"  {gt['id']}: {gt['query'][:70]}")
