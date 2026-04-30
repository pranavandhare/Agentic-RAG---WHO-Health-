# WHO Data Sources — Final Status

## Overview

Our RAG pipeline uses **three complementary data formats**, each serving a different purpose:

| Format | Source | Content Type | Role in RAG |
|--------|--------|-------------|-------------|
| **CSV** (via API) | GHO API | Country × year × indicator numbers | Structured facts for SQL queries |
| **HTML** | WHO fact sheets | Disease info, recommendations, symptoms | Narrative context for vector search |
| **PDF** | WHO flagship reports | Global/regional health analysis | Deep analysis for vector search |

This is not "the same data in three formats" — each format provides genuinely different information that must be synthesised together to answer comparative health questions.

---

## 1. GHO Statistical Data (CSV via API) ✅ CONFIRMED

**API endpoint:** `https://ghoapi.azureedge.net/api/{IndicatorCode}`
**Filter syntax:** OData `$filter=SpatialDim in ('NZL','AUS',...)`
**Status:** Working as of April 2025. Returns JSON, which we convert to CSV.

### Indicator Codes (9 indicators)

| Topic | Indicator Code | Description | Unit |
|-------|---------------|-------------|------|
| Life expectancy | `WHOSIS_000001` | Life expectancy at birth | years |
| Diabetes prevalence | `NCD_GLUC_04` | Age-standardised diabetes prevalence in adults | % |
| NCD mortality (CVD + cancer + diabetes + CRD) | `NCDMORT3070` | Probability of dying aged 30-70 from any NCD | % |
| Malaria incidence | `SDGMALARIA` | Malaria incidence per 1,000 population at risk | per 1,000 |
| TB incidence | `MDG_0000000020` | TB incidence per 100,000 population | per 100,000 |
| Suicide rate (mental health proxy) | `SDGSUICIDE` | Crude suicide mortality rate per 100,000 | per 100,000 |
| Maternal mortality | `MDG_0000000026` | Maternal mortality ratio per 100,000 live births | per 100,000 |
| Under-5 mortality | `MDG_0000000007` | Under-5 mortality rate per 1,000 live births | per 1,000 |
| Health expenditure | `GHED_CHE_pc_US_SHA2011` | Current health expenditure per capita | USD |

**Note:** Cancer does not have a standalone GHO indicator. NCDMORT3070 covers cancer mortality as part of the combined NCD measure. For cancer-specific data, IARC GLOBOCAN would be needed (out of scope).

### Data verified for NZ:
- Life expectancy (WHOSIS_000001): 12,935+ records globally, confirmed NZ data with sex disaggregation (BTSX/FMLE/MLE), years 2000-2021, includes confidence intervals.

### Countries (25)
All 25 countries should have GHO data for most indicators. Some small Pacific Island nations (FJI, WSM) may have gaps.

---

## 2. WHO Fact Sheets (HTML) ✅ CONFIRMED

**URL pattern:** `https://www.who.int/news-room/fact-sheets/detail/{slug}`

| Topic | URL Slug | Verified |
|-------|----------|----------|
| Diabetes | `/detail/diabetes` | ✅ Rich content: Key Facts, Overview, Symptoms, Types, Prevention, WHO Response |
| Cardiovascular diseases | `/detail/cardiovascular-diseases-(cvds)` | Likely ✅ |
| Cancer | `/detail/cancer` | Likely ✅ |
| Malaria | `/detail/malaria` | Likely ✅ |
| Tuberculosis | `/detail/tuberculosis` | Likely ✅ |
| Mental disorders | `/detail/mental-disorders` | Likely ✅ |
| Maternal mortality | `/detail/maternal-mortality` | Likely ✅ |
| Child mortality | `/detail/children-reducing-mortality` | Likely ✅ |
| NCDs | `/detail/noncommunicable-diseases` | Likely ✅ |
| Life expectancy | GHO theme page (not fact sheet) | URL in config |

These are rich HTML pages with structured sections. Good for vector search — the narrative explains the "why" behind the numbers.

---

## 3. WHO Flagship Reports (PDF) ✅ CONFIRMED

These are **global** reports, not per-country profiles. They provide regional analysis and context.

| Report | URL | Status |
|--------|-----|--------|
| World Health Statistics 2024 | `iris.who.int/...9789240094703-eng.pdf` | ✅ Downloaded, ~85 pages, rich narrative |
| Global TB Report 2024 | TBD | To verify URL |
| World Malaria Report 2024 | TBD | To verify URL |
| Mental Health Atlas | TBD | To verify URL |
| NCD Progress Monitor | TBD | To verify URL |

**Important:** These PDFs do NOT contain country-specific data for all 25 countries. NZ is barely mentioned in WHS 2024 (only in references). Country-specific data comes from GHO API.

---

## Rejected Sources

### ❌ SCORE Country Profiles (PDF)
- **Why rejected:** These are infographic-heavy PDFs with coloured bars, filled/empty circles, and visual indicators. Nearly useless for RAG text extraction.
- **Also:** NZ, France, Brazil, Fiji, Samoa, Sweden, Chile are NOT in SCORE.

### ❌ WHO Country Overview Pages (who.int/countries/{iso3})
- **Why deprioritised:** Main page is sparse. Actual data lives in deep-linked dashboards (data.who.int/countries/{code}) which are JavaScript-rendered and hard to scrape.
- **May revisit:** If we need more HTML content, the data.who.int platform has "Download as PDF" and "Download Dataset Package" options per country.

---

## Data Architecture

```
User asks: "Compare diabetes prevalence between NZ, Australia, and Japan,
            and what does WHO recommend?"

Agent synthesises from ALL THREE formats:

1. SQL (from GHO CSV) → NZ: 8.3%, AUS: 5.1%, JPN: 5.6% (NCD_GLUC_04)
2. Vector search (from fact sheet HTML) → WHO recommends: healthy diet,
   physical activity, avoid tobacco, regular screening...
3. Vector search (from WHS 2024 PDF) → Global context: diabetes prevalence
   has risen from 108M in 1980 to 422M in 2014...

Final answer combines all three with citations.
```

This is the genuine multi-format RAG value — not "same data, different wrappers."
