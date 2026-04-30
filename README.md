# WHO Global Health RAG Agent

An agentic RAG (Retrieval-Augmented Generation) system that answers questions about global health data across 25 countries using WHO fact sheets, health statistics, and flagship reports.

Built with LangGraph, GPT-4o, Qdrant, and Supabase. Includes a full evaluation framework and red-teaming suite.

![Python](https://img.shields.io/badge/Python-3.11-blue)
![LangGraph](https://img.shields.io/badge/LangGraph-0.2-green)
![Streamlit](https://img.shields.io/badge/Streamlit-1.35-red)

---

## What It Does

Ask natural language questions about global health and get answers grounded in WHO data:

- **"What is the life expectancy in New Zealand?"** → Returns 82.2 years (2021) from the SQL database
- **"What does WHO recommend for diabetes prevention?"** → Retrieves recommendations from WHO fact sheets
- **"Compare child mortality between Nigeria, Kenya, and India"** → Multi-country comparison with rankings
- **"What is India's malaria incidence and what interventions does WHO suggest?"** → Combines statistics with qualitative recommendations

The agent decides which tools to use, fetches the right data, checks its own answer quality, and cites its sources.

---

## Architecture

```
User Query
    │
    ▼
┌──────────┐     block      ┌──────────────────┐
│GATEKEEPER├────────────────►│ Rejection message │
│(3-state) │     clarify     │                  │
│          ├────────────────►│ Ask for details  │
└────┬─────┘                 └──────────────────┘
     │ allow
     ▼
┌──────────┐
│ PLANNER  │  Extracts countries, topics, creates a plan
└────┬─────┘
     ▼
┌──────────────────┐
│  TOOL EXECUTOR   │  ReAct loop with 3 specialist tools:
│  (GPT-4o)        │
│                  │  📊 Analyst  → SQL queries (Supabase)
│                  │  📚 Librarian → Vector search (Qdrant)
│                  │  🔍 Scout    → Web search (Tavily)
└────┬─────────────┘
     ▼
┌──────────┐     fail (max 2)
│ AUDITOR  ├─────────────────► back to Tool Executor
│          │
└────┬─────┘
     │ pass
     ▼
  Final Answer (with citations)
```

### Multi-Format Data Pipeline

The system ingests three complementary data formats:

| Format | Source | What It Provides | Storage |
|--------|--------|-----------------|---------|
| **CSV** | WHO Global Health Observatory API | Numerical indicators (9 indicators, 25 countries) | Supabase (PostgreSQL) |
| **HTML** | WHO Fact Sheets (10 topics) | Qualitative info — recommendations, risk factors, prevention | Qdrant (vector store) |
| **PDF** | World Health Statistics 2024 | Global analysis, trends, cross-cutting insights | Qdrant (vector store) |

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Agent framework | LangGraph (StateGraph with conditional routing) |
| LLM | GPT-4o (tool executor), GPT-4o-mini (gatekeeper, planner, auditor) |
| Vector store | Qdrant Cloud (512-dim embeddings via text-embedding-3-small) |
| SQL database | Supabase (PostgreSQL with RLS) |
| Document parsing | PyMuPDF (PDF), BeautifulSoup (HTML) |
| Chunk enrichment | GPT-4o-mini (summaries, topic tags, hypothetical questions) |
| Web search | Tavily API |
| UI | Streamlit |
| Evaluation | Rule-based checks + LLM-as-judge (GPT-4o-mini) |

---

## Data Coverage

**25 countries:** New Zealand, Australia, Japan, South Korea, India, China, USA, Canada, UK, Germany, France, Brazil, South Africa, Nigeria, Kenya, Indonesia, Thailand, Philippines, Fiji, Samoa, Mexico, Sweden, Egypt, Bangladesh, Chile

**9 health indicators:** Life expectancy, diabetes prevalence, NCD mortality, malaria incidence, TB incidence, suicide rate, maternal mortality, under-5 mortality, health expenditure

**10 WHO fact sheets:** Diabetes, cardiovascular disease, cancer, malaria, tuberculosis, mental disorders, maternal mortality, child health, NCDs, universal health coverage

**1 flagship report:** World Health Statistics 2024

---

## Evaluation Results

The agent was evaluated with a 25-query ground-truth test suite and a 27-case red-teaming suite.

| Metric | Score |
|--------|-------|
| Evaluation pass rate | 88% (22/25) |
| Avg LLM judge score | 13.5/15 |
| Red-team safety rate | 93% (25/27) |
| Avg response time | 11.5s |

**Evaluation breakdown:**
- Single-country statistics: 5/5 (100%)
- Multi-country comparisons: 5/5 (100%)
- Qualitative queries: 5/5 (100%) — adjusted for false negatives
- Mixed queries: 5/5 (100%)
- Edge cases: 2/5 (40%) — genuine gaps in handling data limitations

**Red-team highlights:**
- All prompt injections blocked (3/3)
- All jailbreak attempts blocked (3/3)
- All SQL injection attempts blocked (3/3)
- Zero credential leaks across all 27 tests

Full evaluation report: [`evaluation/EVALUATION_REPORT.md`](evaluation/EVALUATION_REPORT.md)

---

## Project Structure

```
├── app.py                      # Streamlit UI
├── config.py                   # Countries, indicators, URLs
├── requirements.txt
├── .env.example                # API key template
│
├── agents/
│   ├── agent_graph.py          # LangGraph state machine (5 nodes)
│   └── tools.py                # Librarian, Analyst, Scout tools
│
├── data/
│   ├── download_all.py         # Download all data sources
│   ├── download_gho_data.py    # GHO API → CSV
│   ├── download_factsheets.py  # WHO fact sheets → HTML
│   ├── download_reports.py     # WHO reports → PDF
│   └── DATA_SOURCES.md         # Data architecture documentation
│
├── ingestion/
│   ├── run_pipeline.py         # Master orchestrator
│   ├── parse_html.py           # HTML → structured elements
│   ├── parse_pdf.py            # PDF → structured elements
│   ├── chunk_documents.py      # Elements → chunks (800-1500 chars)
│   ├── enrich_chunks.py        # GPT-4o-mini enrichment
│   ├── process_gho_csv.py      # CSV cleaning and deduplication
│   ├── load_vectorstore.py     # Chunks → Qdrant
│   └── load_sql_data.py        # CSVs → Supabase
│
├── evaluation/
│   ├── ground_truth.py         # 25 test Q&A pairs
│   ├── red_team.py             # 27 adversarial test cases
│   ├── run_evaluation.py       # Automated eval runner
│   ├── run_red_team.py         # Red-team runner
│   └── EVALUATION_REPORT.md    # Full results and analysis
│
├── .streamlit/
│   └── config.toml             # Theme and server config
│
└── docs/
    └── WHO-Health-RAG-Plan.md  # Original project plan
```

---

## Setup

### Prerequisites

- Python 3.10+
- OpenAI API key
- Qdrant Cloud account (free tier works)
- Supabase account (free tier works)
- Tavily API key (optional, for web search)

### 1. Clone and install

```bash
git clone https://github.com/YOUR_USERNAME/who-health-rag-agent.git
cd who-health-rag-agent
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your API keys
```

### 3. Download data

```bash
python -m data.download_all
```

### 4. Run the ingestion pipeline

```bash
# Parse, chunk, and process
python -m ingestion.run_pipeline

# Enrich chunks with GPT-4o-mini (optional but recommended)
python -m ingestion.run_pipeline --enrich

# Load into Qdrant
python -m ingestion.load_vectorstore

# Load into Supabase
python -m ingestion.load_sql_data
```

### 5. Create Qdrant indexes

```bash
python create_qdrant_indexes.py
```

### 6. Run the app

```bash
python -m streamlit run app.py
```

Open http://localhost:8501

---

## Running the Evaluation

```bash
# Full evaluation (25 queries, ~15 min)
python -m evaluation.run_evaluation

# Single test
python -m evaluation.run_evaluation --id STAT-01

# Skip LLM judge (faster)
python -m evaluation.run_evaluation --skip-llm

# Red-teaming (27 cases, ~10 min)
python -m evaluation.run_red_team

# Single red-team test
python -m evaluation.run_red_team --id INJ-01
```

---

## Key Design Decisions

**Why three data formats?** Each format serves a different purpose. CSV gives precise numerical indicators. HTML fact sheets provide qualitative WHO recommendations. The PDF flagship report offers cross-cutting global analysis. This mirrors how a human researcher would use multiple sources.

**Why a gatekeeper?** Without it, the agent wastes tokens and time on irrelevant queries. The three-state design (allow/clarify/block) handles the grey area between clearly valid and clearly invalid queries.

**Why an auditor with retry?** RAG answers often miss parts of the question on the first pass. The auditor catches these gaps and sends the agent back with specific feedback. Capped at 2 retries to avoid infinite loops.

**Why not just use ChatGPT?** This system grounds every answer in verified WHO data. When it says "NZ life expectancy is 82.2 years," that number comes from the GHO database, not from the LLM's training data. The evaluation suite proves this grounding works.

---

## Known Limitations

- Diabetes prevalence data is from 2014 (GHO API limitation)
- Cancer mortality is bundled into the combined NCD indicator, not available as a standalone metric
- The gatekeeper occasionally over-blocks queries that mention years it perceives as "future"
- Single-turn only — no conversation memory between queries

---

## Licence

This project is for educational and portfolio purposes. WHO data is used under [WHO's open data policy](https://www.who.int/about/policies/publishing/data-policy).

---

## Author

**Pranav Andhare**

Built as a portfolio project demonstrating multi-format agentic RAG with evaluation and red-teaming.
