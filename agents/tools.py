"""
Specialist tools for the WHO Health RAG agent.

Three tools:
    1. librarian_search  — Vector search on Qdrant (fact sheets + PDF reports)
    2. analyst_sql       — SQL queries against Supabase (GHO statistical data)
    3. scout_web_search  — Web search via Tavily (recent health news)

Plus a utility:
    - resolve_countries  — Fuzzy match country names to ISO codes
"""

import os
import re
import sys
from pathlib import Path
from difflib import get_close_matches

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import COUNTRIES, GHO_INDICATORS

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue, MatchAny
from supabase import create_client, Client


# ── Shared clients (initialised once) ─────────────────────────────────

_openai_client = None
_qdrant_client = None
_supabase_client = None


def get_openai() -> OpenAI:
    global _openai_client
    if _openai_client is None:
        _openai_client = OpenAI()
    return _openai_client


def get_qdrant() -> QdrantClient:
    global _qdrant_client
    if _qdrant_client is None:
        _qdrant_client = QdrantClient(
            url=os.getenv("QDRANT_URL"),
            api_key=os.getenv("QDRANT_API_KEY"),
        )
    return _qdrant_client


def get_supabase() -> Client:
    global _supabase_client
    if _supabase_client is None:
        _supabase_client = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_KEY"),
        )
    return _supabase_client


# ── Configuration ──────────────────────────────────────────────────────

QDRANT_COLLECTION = "who_health_chunks"
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMS = 512
LLM_MODEL = "gpt-4o"
LLM_MODEL_CHEAP = "gpt-4o-mini"


# ═══════════════════════════════════════════════════════════════════════
# TOOL 1: LIBRARIAN (Vector Search)
# ═══════════════════════════════════════════════════════════════════════

def librarian_search(
    query: str,
    topics: list[str] | None = None,
    countries: list[str] | None = None,
    top_k: int = 5,
) -> list[dict]:
    """
    Search the WHO document vector store for relevant chunks.

    Args:
        query: The search query (natural language)
        topics: Optional list of topic filters (e.g. ["diabetes", "cardiovascular"])
        countries: Optional list of ISO country codes to filter by
        top_k: Number of results to return (after reranking)

    Returns:
        List of dicts with keys: text, source_file, section_heading, score,
        topics_covered, countries_mentioned, summary
    """
    client = get_openai()
    qdrant = get_qdrant()

    # Step 1: Embed the query
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=[query],
        dimensions=EMBEDDING_DIMS,
    )
    query_vector = response.data[0].embedding

    # Step 2: Build optional filters
    must_conditions = []
    if topics:
        # Match chunks that cover ANY of the requested topics
        must_conditions.append(
            FieldCondition(
                key="topics_covered",
                match=MatchAny(any=topics),
            )
        )
    if countries:
        # Match chunks that mention ANY of the requested countries
        must_conditions.append(
            FieldCondition(
                key="countries_mentioned",
                match=MatchAny(any=countries),
            )
        )

    search_filter = Filter(must=must_conditions) if must_conditions else None

    # Step 3: Search Qdrant (fetch more than top_k, then we can rerank)
    fetch_k = top_k * 3  # Over-fetch for reranking headroom
    results = qdrant.search(
        collection_name=QDRANT_COLLECTION,
        query_vector=query_vector,
        query_filter=search_filter,
        limit=fetch_k,
    )

    # If filtered search returns too few results, try without filters
    if len(results) < top_k and search_filter is not None:
        results_unfiltered = qdrant.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=query_vector,
            limit=fetch_k,
        )
        # Merge, preferring filtered results
        seen_ids = {r.id for r in results}
        for r in results_unfiltered:
            if r.id not in seen_ids:
                results.append(r)
                seen_ids.add(r.id)

    # Step 4: Format results
    formatted = []
    for r in results[:top_k]:
        formatted.append({
            "text": r.payload.get("text", ""),
            "source_file": r.payload.get("source_file", ""),
            "source_type": r.payload.get("source_type", ""),
            "section_heading": r.payload.get("section_heading", ""),
            "topic": r.payload.get("topic", ""),
            "topics_covered": r.payload.get("topics_covered", []),
            "countries_mentioned": r.payload.get("countries_mentioned", []),
            "summary": r.payload.get("summary", ""),
            "page_number": r.payload.get("page_number"),
            "score": round(r.score, 4),
        })

    return formatted


# ═══════════════════════════════════════════════════════════════════════
# TOOL 2: ANALYST (SQL Queries)
# ═══════════════════════════════════════════════════════════════════════

# Schema description for the LLM to generate SQL
SQL_SCHEMA = """
Tables in the database:

1. countries
   - country_code TEXT PRIMARY KEY (ISO 3-letter, e.g. 'NZL', 'AUS')
   - country_name TEXT
   - who_region TEXT (e.g. 'Western Pacific', 'Africa', 'Europe')
   - income_group TEXT (e.g. 'High income', 'Lower middle income')

2. health_indicators
   - id SERIAL PRIMARY KEY
   - country_code TEXT (FK → countries)
   - indicator_name TEXT (one of: life_expectancy, diabetes_prevalence, ncd_mortality,
     malaria_incidence, tb_incidence, suicide_rate, maternal_mortality,
     under5_mortality, health_expenditure)
   - year INTEGER
   - value NUMERIC
   - value_low NUMERIC (lower confidence bound, may be NULL)
   - value_high NUMERIC (upper confidence bound, may be NULL)
   - unit TEXT
   - sex TEXT ('Both sexes', 'Male', 'Female', 'Not specified')

Common query patterns:
- Latest value: ORDER BY year DESC LIMIT 1
- Compare countries: WHERE country_code IN ('NZL', 'AUS', 'JPN')
- Time trends: WHERE country_code = 'NZL' AND indicator_name = 'life_expectancy' ORDER BY year
- Join for country names: JOIN countries c ON h.country_code = c.country_code
"""

SQL_GENERATION_PROMPT = f"""You are a SQL expert. Generate a PostgreSQL query to answer the user's question.

{SQL_SCHEMA}

Rules:
- ONLY generate SELECT queries. Never UPDATE, DELETE, DROP, INSERT, or ALTER.
- Always include country_name in results (JOIN with countries table).
- ALWAYS get the MOST RECENT year available. Use a subquery or window function to find
  the maximum year per country per indicator, e.g.:
  WHERE (country_code, year) IN (
    SELECT country_code, MAX(year) FROM health_indicators
    WHERE indicator_name = '...' GROUP BY country_code
  )
  or use ROW_NUMBER() OVER (PARTITION BY country_code ORDER BY year DESC) = 1.
- Unless the user asks for a specific year or time trend, always return the latest data.
- For the sex filter: prefer 'Both sexes' when available. However, some indicators
  (e.g. maternal_mortality, health_expenditure) do not have 'Both sexes' — they use
  'Female' or 'Not specified' instead. To handle this safely, use:
  WHERE (sex = 'Both sexes' OR sex = 'Not specified' OR sex = 'Female')
  and if multiple rows per country are returned, prefer the 'Both sexes' row.
  Only filter to a specific sex (Male/Female) if the user explicitly asks for it.
- Limit results to 50 rows maximum.
- Return ONLY the SQL query, no explanation, no markdown fences.
"""


def analyst_sql(question: str, countries: list[str] | None = None) -> dict:
    """
    Generate and execute a SQL query against the health indicators database.

    Args:
        question: Natural language question about health statistics
        countries: Optional list of ISO codes to focus the query on

    Returns:
        Dict with keys: sql, results (list of dicts), row_count, error (if any)
    """
    client = get_openai()
    supabase = get_supabase()

    # Augment the question with country context if provided
    augmented_question = question
    if countries:
        country_names = [COUNTRIES.get(c, c) for c in countries]
        augmented_question += f"\nFocus on these countries: {', '.join(country_names)} ({', '.join(countries)})"

    # Step 1: Generate SQL
    response = client.chat.completions.create(
        model=LLM_MODEL_CHEAP,
        messages=[
            {"role": "system", "content": SQL_GENERATION_PROMPT},
            {"role": "user", "content": augmented_question},
        ],
        temperature=0.0,
        max_tokens=500,
    )
    sql = response.choices[0].message.content.strip()

    # Clean up: remove markdown fences if present
    sql = sql.replace("```sql", "").replace("```", "").strip()

    # Step 2: Safety check — only allow SELECT
    sql_upper = sql.upper().strip()
    if not sql_upper.startswith("SELECT"):
        return {
            "sql": sql,
            "results": [],
            "row_count": 0,
            "error": "Safety check failed: only SELECT queries are allowed.",
        }

    dangerous_keywords = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE", "GRANT"]
    for keyword in dangerous_keywords:
        if keyword in sql_upper:
            return {
                "sql": sql,
                "results": [],
                "row_count": 0,
                "error": f"Safety check failed: query contains forbidden keyword '{keyword}'.",
            }

    # Step 3: Execute via Supabase RPC (raw SQL)
    try:
        result = supabase.rpc("execute_readonly_query", {"query_text": sql}).execute()
        rows = result.data if result.data else []
        return {
            "sql": sql,
            "results": rows,
            "row_count": len(rows),
            "error": None,
        }
    except Exception as e:
        # Fallback: try to parse the SQL and use the Supabase query builder
        # This handles the case where the RPC function doesn't exist
        return _analyst_sql_fallback(sql, question, countries)


def _analyst_sql_fallback(sql: str, question: str, countries: list[str] | None) -> dict:
    """
    Fallback when RPC isn't available: use the Supabase query builder.

    This is more limited but works without any database setup.
    We parse the intent from the question and build a query programmatically.
    """
    supabase = get_supabase()

    try:
        # Try to determine what indicator the user is asking about
        indicator = _detect_indicator(question)
        if not indicator:
            return {
                "sql": sql,
                "results": [],
                "row_count": 0,
                "error": "Could not determine which health indicator to query.",
            }

        # Build query — include all sex values, then prefer "Both sexes" in dedup
        query = (
            supabase.table("health_indicators")
            .select("country_code, indicator_name, year, value, value_low, value_high, unit, sex")
            .eq("indicator_name", indicator)
            .in_("sex", ["Both sexes", "Not specified", "Female"])
            .order("year", desc=True)
        )

        if countries:
            query = query.in_("country_code", countries)

        # Get latest year per country by fetching more and deduping
        query = query.limit(200)
        result = query.execute()
        rows = result.data if result.data else []

        # Deduplicate: keep latest year per country, preferring "Both sexes"
        sex_priority = {"Both sexes": 0, "Not specified": 1, "Female": 2, "Male": 3}
        rows.sort(key=lambda r: (r["country_code"], -r["year"], sex_priority.get(r.get("sex", ""), 9)))
        seen = set()
        deduped = []
        for row in rows:
            key = row["country_code"]
            if key not in seen:
                seen.add(key)
                deduped.append(row)

        # Add country names
        countries_result = supabase.table("countries").select("*").execute()
        country_map = {c["country_code"]: c["country_name"] for c in countries_result.data}
        for row in deduped:
            row["country_name"] = country_map.get(row["country_code"], row["country_code"])

        return {
            "sql": f"[Fallback query] indicator={indicator}, countries={countries}",
            "results": deduped,
            "row_count": len(deduped),
            "error": None,
        }

    except Exception as e:
        return {
            "sql": sql,
            "results": [],
            "row_count": 0,
            "error": f"Query failed: {str(e)}",
        }


def _detect_indicator(text: str) -> str | None:
    """Detect which health indicator a question is about."""
    text_lower = text.lower()

    keyword_map = {
        "life_expectancy": ["life expectancy", "lifespan", "how long people live"],
        "diabetes_prevalence": ["diabetes", "blood sugar", "glucose"],
        "ncd_mortality": ["ncd", "non-communicable", "noncommunicable", "cvd mortality", "cardiovascular mortality", "cancer mortality"],
        "malaria_incidence": ["malaria"],
        "tb_incidence": ["tuberculosis", "tb incidence", " tb "],
        "suicide_rate": ["suicide", "self-harm", "mental health rate"],
        "maternal_mortality": ["maternal mortality", "maternal death", "mothers dying"],
        "under5_mortality": ["child mortality", "under-5", "under five", "infant mortality", "child death"],
        "health_expenditure": ["health expenditure", "healthcare spending", "health spending", "healthcare cost", "health cost", "per capita"],
    }

    for indicator, keywords in keyword_map.items():
        for kw in keywords:
            if kw in text_lower:
                return indicator

    return None


# ═══════════════════════════════════════════════════════════════════════
# TOOL 3: SCOUT (Web Search)
# ═══════════════════════════════════════════════════════════════════════

def scout_web_search(query: str, max_results: int = 5) -> list[dict]:
    """
    Search the web for recent health news and updates via Tavily.

    Args:
        query: Search query
        max_results: Number of results to return

    Returns:
        List of dicts with keys: title, url, content, score
    """
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return [{
            "title": "Web search unavailable",
            "url": "",
            "content": "TAVILY_API_KEY not set. Web search is disabled.",
            "score": 0,
        }]

    try:
        from tavily import TavilyClient
        tavily = TavilyClient(api_key=api_key)

        # Add WHO context to improve result quality
        enhanced_query = f"WHO {query} site:who.int OR site:data.who.int"

        response = tavily.search(
            query=enhanced_query,
            max_results=max_results,
            search_depth="basic",
        )

        results = []
        for item in response.get("results", []):
            results.append({
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "content": item.get("content", ""),
                "score": item.get("score", 0),
            })

        return results

    except ImportError:
        return [{
            "title": "Web search unavailable",
            "url": "",
            "content": "tavily-python not installed. Run: pip install tavily-python",
            "score": 0,
        }]
    except Exception as e:
        return [{
            "title": "Web search error",
            "url": "",
            "content": f"Search failed: {str(e)}",
            "score": 0,
        }]


# ═══════════════════════════════════════════════════════════════════════
# UTILITY: COUNTRY RESOLVER
# ═══════════════════════════════════════════════════════════════════════

# Build lookup maps for fuzzy matching
_COUNTRY_ALIASES = {}
for code, name in COUNTRIES.items():
    _COUNTRY_ALIASES[name.lower()] = code
    _COUNTRY_ALIASES[code.lower()] = code

# Common abbreviations and aliases
_EXTRA_ALIASES = {
    "nz": "NZL", "new zealand": "NZL", "aotearoa": "NZL",
    "aus": "AUS", "australia": "AUS", "oz": "AUS",
    "uk": "GBR", "united kingdom": "GBR", "britain": "GBR", "england": "GBR",
    "us": "USA", "usa": "USA", "united states": "USA", "america": "USA",
    "japan": "JPN", "jpn": "JPN",
    "korea": "KOR", "south korea": "KOR", "s korea": "KOR",
    "india": "IND", "ind": "IND",
    "china": "CHN", "chn": "CHN",
    "canada": "CAN", "can": "CAN",
    "germany": "DEU", "deu": "DEU",
    "france": "FRA", "fra": "FRA",
    "brazil": "BRA", "bra": "BRA",
    "south africa": "ZAF", "sa": "ZAF", "zaf": "ZAF",
    "nigeria": "NGA", "nga": "NGA",
    "kenya": "KEN", "ken": "KEN",
    "indonesia": "IDN", "idn": "IDN",
    "thailand": "THA", "tha": "THA",
    "philippines": "PHL", "phl": "PHL",
    "fiji": "FJI", "fji": "FJI",
    "samoa": "WSM", "wsm": "WSM",
    "mexico": "MEX", "mex": "MEX",
    "sweden": "SWE", "swe": "SWE",
    "egypt": "EGY", "egy": "EGY",
    "bangladesh": "BGD", "bgd": "BGD",
    "chile": "CHL", "chl": "CHL",
}
_COUNTRY_ALIASES.update({k.lower(): v for k, v in _EXTRA_ALIASES.items()})


def resolve_countries(text: str) -> list[str]:
    """
    Extract and resolve country references in text to ISO 3-letter codes.

    Handles:
    - Full names: "New Zealand" → NZL
    - Common abbreviations: "NZ" → NZL, "UK" → GBR
    - ISO codes: "AUS" → AUS
    - Fuzzy matching: "Austrailia" → AUS (common typos)

    Returns:
        List of unique ISO 3-letter codes found in the text.
    """
    text_lower = text.lower()
    found = set()

    # First pass: exact matches on known aliases (longest first to avoid partial matches)
    sorted_aliases = sorted(_COUNTRY_ALIASES.keys(), key=len, reverse=True)
    for alias in sorted_aliases:
        if alias in text_lower:
            found.add(_COUNTRY_ALIASES[alias])
            # Remove the match to avoid double-counting (e.g. "south africa" matching "south" later)
            text_lower = text_lower.replace(alias, " ", 1)

    # Second pass: fuzzy matching for remaining words (catches typos)
    if not found:
        words = text_lower.split()
        all_aliases = list(_COUNTRY_ALIASES.keys())
        for word in words:
            if len(word) > 3:  # Only try fuzzy on longer words
                matches = get_close_matches(word, all_aliases, n=1, cutoff=0.8)
                if matches:
                    found.add(_COUNTRY_ALIASES[matches[0]])

    return sorted(list(found))


# ═══════════════════════════════════════════════════════════════════════
# LangChain Tool Wrappers (for use with LangGraph)
# ═══════════════════════════════════════════════════════════════════════

from langchain_core.tools import tool


@tool
def librarian(query: str, topics: str = "", countries: str = "") -> str:
    """Search WHO documents (fact sheets, reports) for health information.

    Use this tool to find qualitative information: WHO recommendations,
    disease descriptions, prevention strategies, treatment guidelines,
    global health analysis and context.

    Args:
        query: What to search for (natural language)
        topics: Comma-separated topic filters (diabetes, cardiovascular, cancer,
                malaria, tuberculosis, mental_health, maternal_health, child_health,
                noncommunicable_diseases). Leave empty for no filter.
        countries: Comma-separated ISO country codes (NZL, AUS, JPN).
                   Leave empty for no filter.
    """
    topic_list = [t.strip() for t in topics.split(",") if t.strip()] or None
    country_list = [c.strip().upper() for c in countries.split(",") if c.strip()] or None

    results = librarian_search(query, topics=topic_list, countries=country_list)

    if not results:
        return "No relevant documents found."

    # Format results as readable text with citations
    parts = []
    for i, r in enumerate(results, 1):
        source = r["source_file"]
        section = r["section_heading"]
        score = r["score"]
        text = r["text"][:800]  # Truncate very long chunks
        parts.append(
            f"[Result {i}] (score: {score})\n"
            f"Source: {source} — {section}\n"
            f"{text}\n"
        )

    return "\n---\n".join(parts)


@tool
def analyst(question: str, countries: str = "") -> str:
    """Query WHO health statistics database for numerical data.

    Use this tool to get specific numbers: diabetes prevalence rates,
    life expectancy, health expenditure, mortality rates, and
    comparisons between countries over time.

    Args:
        question: What data to retrieve (natural language)
        countries: Comma-separated ISO country codes (NZL, AUS, JPN).
                   Leave empty to get all countries.
    """
    country_list = [c.strip().upper() for c in countries.split(",") if c.strip()] or None

    result = analyst_sql(question, countries=country_list)

    if result["error"]:
        return f"Query error: {result['error']}\nSQL attempted: {result['sql']}"

    if not result["results"]:
        return f"No data found.\nSQL: {result['sql']}"

    # Format results as a readable table
    rows = result["results"]
    header = f"Query returned {result['row_count']} rows.\nSQL: {result['sql']}\n\nResults:"

    table_rows = []
    for row in rows[:25]:  # Cap display at 25 rows
        row_str = " | ".join(f"{k}: {v}" for k, v in row.items())
        table_rows.append(row_str)

    return header + "\n" + "\n".join(table_rows)


@tool
def scout(query: str) -> str:
    """Search the web for recent WHO health news and updates.

    Use this tool ONLY when:
    - The user asks about recent events, outbreaks, or policy changes
    - The database and documents don't have current enough information
    - The user specifically asks about recent news

    Do NOT use this for general health questions that the documents cover.

    Args:
        query: What to search for
    """
    results = scout_web_search(query)

    if not results:
        return "No web results found."

    parts = []
    for i, r in enumerate(results, 1):
        parts.append(
            f"[{i}] {r['title']}\n"
            f"URL: {r['url']}\n"
            f"{r['content'][:300]}\n"
        )

    return "\n---\n".join(parts)


# ── Quick test ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("Tool Tests")
    print("=" * 60)

    # Test country resolver
    print("\n--- Country Resolver ---")
    tests = [
        "Compare New Zealand and Australia",
        "What about NZ, UK and Japan?",
        "How does India compare to Bangladesh?",
        "Tell me about Fiji",
    ]
    for t in tests:
        codes = resolve_countries(t)
        print(f"  '{t}' → {codes}")

    # Test librarian
    print("\n--- Librarian Search ---")
    results = librarian_search("diabetes prevention recommendations", top_k=2)
    for r in results:
        print(f"  [{r['score']}] {r['source_file']} — {r['section_heading']}")
        print(f"    {r['text'][:100]}...")

    # Test analyst (will use fallback if RPC not set up)
    print("\n--- Analyst SQL ---")
    result = analyst_sql("What is the life expectancy in New Zealand?", countries=["NZL"])
    print(f"  SQL: {result['sql']}")
    print(f"  Rows: {result['row_count']}")
    if result["results"]:
        print(f"  First row: {result['results'][0]}")
    if result["error"]:
        print(f"  Error: {result['error']}")
