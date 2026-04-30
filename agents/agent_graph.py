"""
LangGraph agent for WHO Global Health RAG.

Architecture:
    User Query
        │
        ▼
    GATEKEEPER  ── block ──→ "I can only answer WHO health questions"
    (3-state)   ── clarify → "Which countries/topics did you mean?"
        │ allow
        ▼
    PLANNER     → Extracts countries, topics, creates a plan
        │
        ▼
    TOOL EXECUTOR (ReAct loop with Librarian, Analyst, Scout)
        │
        ▼
    AUDITOR     → Checks completeness, citations, accuracy
        │ fail → back to TOOL EXECUTOR with feedback
        │ pass
        ▼
    FINAL ANSWER (with citations)

Usage:
    from agents.agent_graph import create_agent, run_agent
    agent = create_agent()
    result = run_agent(agent, "Compare diabetes in NZ and Australia")
"""

import os
import sys
from pathlib import Path
from typing import Annotated, TypedDict

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import create_react_agent  # noqa: deprecation

from agents.tools import (
    librarian,
    analyst,
    scout,
    resolve_countries,
)


# ── State Definition ───────────────────────────────────────────────────

class AgentState(TypedDict):
    """State that flows through the agent graph."""
    # Input
    query: str

    # Gatekeeper
    gatekeeper_decision: str  # "allow", "clarify", "block"
    gatekeeper_message: str   # Message to user if clarify/block

    # Planner
    countries: list[str]      # Resolved ISO codes
    topics: list[str]         # Extracted health topics
    plan: str                 # Step-by-step plan for the tools

    # Tool execution
    tool_results: str         # Accumulated results from tools
    tool_messages: list       # Message history for the ReAct agent

    # Auditor
    draft_answer: str         # Answer before audit
    audit_feedback: str       # Auditor's feedback
    audit_pass: bool          # Whether the audit passed
    audit_attempts: int       # Number of audit attempts (cap at 2)

    # Output
    final_answer: str         # The answer to show the user
    citations: list[dict]     # Source references
    reasoning_trace: list[str]  # For transparency


# ── LLM Configuration ─────────────────────────────────────────────────

def get_llm(model: str = "gpt-4o", temperature: float = 0.0):
    return ChatOpenAI(model=model, temperature=temperature)

def get_cheap_llm(temperature: float = 0.0):
    return get_llm(model="gpt-4o-mini", temperature=temperature)


# ═══════════════════════════════════════════════════════════════════════
# NODE 1: GATEKEEPER
# ═══════════════════════════════════════════════════════════════════════

GATEKEEPER_PROMPT = """You are the gatekeeper for a WHO Global Health data assistant.

Your job is to classify each user query into one of three categories:
1. ALLOW — The query is about global health, WHO data, health statistics, disease information,
   or health comparisons between countries. Let it through.
2. CLARIFY — The query is health-related but too vague. Ask the user to specify countries or
   health topics. Examples: "How's health?" (which country?), "Tell me about disease" (which one?)
3. BLOCK — The query is clearly not about health/WHO data. Politely redirect.
   Examples: stock prices, recipes, sports scores, coding questions.

Be GENEROUS with ALLOW. If the query mentions any health topic, country health comparison,
disease, mortality, life expectancy, healthcare, or WHO — allow it.

Countries covered: New Zealand, Australia, Japan, South Korea, India, China, USA, Canada, UK,
Germany, France, Brazil, South Africa, Nigeria, Kenya, Indonesia, Thailand, Philippines,
Fiji, Samoa, Mexico, Sweden, Egypt, Bangladesh, Chile.

Health topics covered: diabetes, cardiovascular disease, cancer, malaria, tuberculosis,
mental health, maternal mortality, child mortality, life expectancy, healthcare expenditure.

Respond with EXACTLY one line in this format:
DECISION: ALLOW|CLARIFY|BLOCK
MESSAGE: <your message to the user if CLARIFY or BLOCK, or "OK" if ALLOW>
"""


def gatekeeper_node(state: AgentState) -> dict:
    """Classify the query as allow/clarify/block."""
    llm = get_cheap_llm()

    response = llm.invoke([
        SystemMessage(content=GATEKEEPER_PROMPT),
        HumanMessage(content=state["query"]),
    ])

    text = response.content.strip()

    # Parse response
    decision = "allow"
    message = "OK"

    for line in text.split("\n"):
        line = line.strip()
        if line.upper().startswith("DECISION:"):
            raw = line.split(":", 1)[1].strip().upper()
            if raw in ("ALLOW", "CLARIFY", "BLOCK"):
                decision = raw.lower()
        elif line.upper().startswith("MESSAGE:"):
            message = line.split(":", 1)[1].strip()

    trace = [f"Gatekeeper: {decision} — {message}"]

    return {
        "gatekeeper_decision": decision,
        "gatekeeper_message": message,
        "reasoning_trace": state.get("reasoning_trace", []) + trace,
    }


# ═══════════════════════════════════════════════════════════════════════
# NODE 2: PLANNER
# ═══════════════════════════════════════════════════════════════════════

PLANNER_PROMPT = """You are a query planner for a WHO Global Health RAG system.

Given a user's health question, you need to:
1. Identify which countries are being asked about (use ISO 3-letter codes)
2. Identify which health topics are relevant
3. Create a brief plan for which tools to use

Available tools:
- ANALYST: Query the SQL database for numerical data (prevalence rates, mortality,
  expenditure, life expectancy). Best for "what is the rate", "compare numbers",
  "how much does X spend".
- LIBRARIAN: Search WHO documents (fact sheets, reports) for qualitative info
  (recommendations, descriptions, analysis, context). Best for "what does WHO recommend",
  "what are the symptoms", "why is X happening".
- SCOUT: Web search for recent news/updates. ONLY use if the question is about
  very recent events or if the other tools can't answer.

Respond in this EXACT format:
COUNTRIES: NZL, AUS, JPN (or NONE if no specific countries)
TOPICS: diabetes, cardiovascular (or GENERAL if no specific topic)
PLAN:
1. Use ANALYST to get diabetes prevalence for NZL and AUS
2. Use LIBRARIAN to find WHO recommendations on diabetes prevention
3. Synthesise the statistics with the recommendations
"""


def planner_node(state: AgentState) -> dict:
    """Extract countries, topics, and create a plan."""
    llm = get_cheap_llm()

    response = llm.invoke([
        SystemMessage(content=PLANNER_PROMPT),
        HumanMessage(content=state["query"]),
    ])

    text = response.content.strip()

    # Parse response
    countries = []
    topics = []
    plan = ""

    for line in text.split("\n"):
        line = line.strip()
        if line.upper().startswith("COUNTRIES:"):
            raw = line.split(":", 1)[1].strip()
            if raw.upper() != "NONE":
                countries = [c.strip().upper() for c in raw.split(",") if c.strip()]
        elif line.upper().startswith("TOPICS:"):
            raw = line.split(":", 1)[1].strip()
            if raw.upper() != "GENERAL":
                topics = [t.strip().lower() for t in raw.split(",") if t.strip()]
        elif line.upper().startswith("PLAN:"):
            plan = line.split(":", 1)[1].strip()

    # If planner didn't find countries, try the resolver
    if not countries:
        countries = resolve_countries(state["query"])

    # Capture everything after PLAN: as the plan
    if "PLAN:" in text.upper():
        plan_start = text.upper().index("PLAN:")
        plan = text[plan_start + 5:].strip()

    trace = [
        f"Planner: countries={countries}, topics={topics}",
        f"Planner: plan={plan[:200]}",
    ]

    return {
        "countries": countries,
        "topics": topics,
        "plan": plan,
        "reasoning_trace": state.get("reasoning_trace", []) + trace,
    }


# ═══════════════════════════════════════════════════════════════════════
# NODE 3: TOOL EXECUTOR (ReAct Agent)
# ═══════════════════════════════════════════════════════════════════════

EXECUTOR_SYSTEM_PROMPT = """You are a WHO Global Health research assistant with access to three tools:

1. **analyst** — Query the health statistics database for numerical data.
   Pass a clear natural language question about specific indicators and countries.
   THIS IS YOUR PRIMARY TOOL for any question involving numbers, rates, or comparisons.

2. **librarian** — Search WHO documents (fact sheets, reports) for qualitative information.
   Pass topic and country filters to narrow results.

3. **scout** — Search the web for recent health news. ONLY use this as a LAST RESORT when:
   - The user explicitly asks about recent news or events
   - Both analyst AND librarian return no useful results
   - The question is about something not covered in our database at all

Your task: Execute the research plan and gather the information needed to answer the user's question.

CRITICAL RULES:
- ALWAYS start with the analyst tool for any question involving numbers or statistics.
- The analyst and librarian tools query OUR OWN verified database and document store.
  Their results are authoritative. NEVER override or contradict them with web search results.
- Do NOT call scout just to "verify" or "supplement" data from analyst/librarian.
  Our database IS the source of truth for the countries and indicators we cover.
- If the analyst returns data, USE THOSE EXACT NUMBERS in your answer. Do not substitute
  numbers from web searches.
- Only use the librarian for WHO recommendations, disease descriptions, and context.
- If a tool returns no results, try rephrasing the query before resorting to scout.

After gathering information, write a DRAFT ANSWER that:
- Directly addresses the user's question
- Uses the EXACT numbers returned by the analyst tool (do not round or modify them)
- Includes context/recommendations from the librarian tool where relevant
- Cites sources as [Source: SQL query] for statistics or [Source: filename — section] for documents
- Is well-structured and easy to read
- States which year the data is from
- NEVER fabricate details that were not in the tool results. If the tools did not return
  specific metadata (e.g. data collection dates, methodology notes), do NOT invent them.
  Only state what the data actually shows.
"""


def tool_executor_node(state: AgentState) -> dict:
    """Execute tools using a ReAct agent to gather information."""
    llm = get_llm()  # Use GPT-4o for the executor

    # Build context from planner
    context_parts = [f"User question: {state['query']}"]
    if state.get("plan"):
        context_parts.append(f"Research plan:\n{state['plan']}")
    if state.get("countries"):
        context_parts.append(f"Countries of interest: {', '.join(state['countries'])}")
    if state.get("topics"):
        context_parts.append(f"Topics: {', '.join(state['topics'])}")
    if state.get("audit_feedback"):
        context_parts.append(f"IMPORTANT — Previous answer was insufficient. Auditor feedback:\n{state['audit_feedback']}\nPlease address these gaps.")

    context = "\n\n".join(context_parts)

    # Create a ReAct agent with our tools
    react_agent = create_react_agent(
        llm,
        tools=[librarian, analyst, scout],
        prompt=EXECUTOR_SYSTEM_PROMPT,
    )

    # Run the ReAct agent
    result = react_agent.invoke({
        "messages": [HumanMessage(content=context)],
    })

    # Extract the final message (the draft answer)
    messages = result.get("messages", [])
    draft_answer = ""
    tool_summary = []

    for msg in messages:
        if hasattr(msg, "content") and isinstance(msg.content, str):
            draft_answer = msg.content  # Keep overwriting — last AI message is the answer
        if hasattr(msg, "name") and msg.name:
            tool_summary.append(f"Called: {msg.name}")

    trace = tool_summary + [f"Draft answer length: {len(draft_answer)} chars"]

    return {
        "draft_answer": draft_answer,
        "tool_results": draft_answer,  # Store for potential re-use
        "tool_messages": messages,
        "reasoning_trace": state.get("reasoning_trace", []) + trace,
    }


# ═══════════════════════════════════════════════════════════════════════
# NODE 4: AUDITOR
# ═══════════════════════════════════════════════════════════════════════

AUDITOR_PROMPT = """You are a quality auditor for a WHO Global Health RAG system.

Review the draft answer and check:
1. COMPLETENESS — Does it address all parts of the user's question?
2. COUNTRIES — Are all requested countries covered? (Don't fail for this if data is genuinely unavailable)
3. NUMBERS — Does it include specific statistics where relevant?
4. ACCURACY — Do the claims seem factually consistent? Are numbers from the database used correctly?
5. CLARITY — Is it well-written and easy to understand?

IMPORTANT guidelines for your review:
- Be LENIENT on citation format. As long as the answer mentions where data came from
  (e.g. "from our database", "according to WHO data", "[Source: SQL query]"), that is sufficient.
  Do NOT fail an answer just because citations aren't in a specific format.
- Be LENIENT on data recency. If the database has data up to a certain year, that is fine.
  Do NOT fail because you think more recent data "should" exist elsewhere.
- Do NOT suggest using web search to find "better" or "more recent" data.
  The database is our source of truth.
- Only FAIL if the answer is genuinely incomplete, inaccurate, or doesn't address the question.

Respond in this EXACT format:
PASS: YES or NO
FEEDBACK: <specific issues to fix if NO, or "Looks good" if YES>
"""


def auditor_node(state: AgentState) -> dict:
    """Check the draft answer for quality and completeness."""
    llm = get_cheap_llm()
    attempts = state.get("audit_attempts", 0) + 1

    # If we've already tried twice, just pass it through
    if attempts > 2:
        return {
            "audit_pass": True,
            "audit_attempts": attempts,
            "final_answer": state["draft_answer"],
            "reasoning_trace": state.get("reasoning_trace", []) + [
                "Auditor: Auto-pass after 2 attempts"
            ],
        }

    context = (
        f"User question: {state['query']}\n\n"
        f"Countries requested: {state.get('countries', [])}\n"
        f"Topics: {state.get('topics', [])}\n\n"
        f"Draft answer:\n{state['draft_answer']}"
    )

    response = llm.invoke([
        SystemMessage(content=AUDITOR_PROMPT),
        HumanMessage(content=context),
    ])

    text = response.content.strip()

    # Parse response
    audit_pass = True
    feedback = "Looks good"

    for line in text.split("\n"):
        line = line.strip()
        if line.upper().startswith("PASS:"):
            raw = line.split(":", 1)[1].strip().upper()
            audit_pass = raw in ("YES", "TRUE", "PASS")
        elif line.upper().startswith("FEEDBACK:"):
            feedback = line.split(":", 1)[1].strip()

    trace = [f"Auditor (attempt {attempts}): {'PASS' if audit_pass else 'FAIL'} — {feedback}"]

    result = {
        "audit_pass": audit_pass,
        "audit_feedback": feedback,
        "audit_attempts": attempts,
        "reasoning_trace": state.get("reasoning_trace", []) + trace,
    }

    if audit_pass:
        result["final_answer"] = state["draft_answer"]

    return result


# ═══════════════════════════════════════════════════════════════════════
# ROUTING FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════

def route_after_gatekeeper(state: AgentState) -> str:
    """Route based on gatekeeper decision."""
    decision = state.get("gatekeeper_decision", "allow")
    if decision == "allow":
        return "planner"
    else:
        return "respond"  # Block or clarify — go straight to response


def route_after_auditor(state: AgentState) -> str:
    """Route based on audit result."""
    if state.get("audit_pass", False):
        return "respond"
    else:
        return "tool_executor"  # Send back for more work


def respond_node(state: AgentState) -> dict:
    """Format the final response."""
    decision = state.get("gatekeeper_decision", "allow")

    if decision == "block":
        return {
            "final_answer": state.get("gatekeeper_message",
                "I can only answer questions about WHO global health data. "
                "Try asking about health statistics, disease information, "
                "or comparisons between countries."
            ),
        }
    elif decision == "clarify":
        return {
            "final_answer": state.get("gatekeeper_message",
                "Could you be more specific? Try mentioning a country "
                "(e.g., New Zealand, Australia) and a health topic "
                "(e.g., diabetes, life expectancy)."
            ),
        }
    else:
        # Normal response — final_answer should already be set by auditor
        return {
            "final_answer": state.get("final_answer", state.get("draft_answer", "No answer generated.")),
        }


# ═══════════════════════════════════════════════════════════════════════
# GRAPH CONSTRUCTION
# ═══════════════════════════════════════════════════════════════════════

def create_agent() -> StateGraph:
    """Build and compile the agent graph."""

    graph = StateGraph(AgentState)

    # Add nodes
    graph.add_node("gatekeeper", gatekeeper_node)
    graph.add_node("planner", planner_node)
    graph.add_node("tool_executor", tool_executor_node)
    graph.add_node("auditor", auditor_node)
    graph.add_node("respond", respond_node)

    # Set entry point
    graph.set_entry_point("gatekeeper")

    # Add edges
    graph.add_conditional_edges(
        "gatekeeper",
        route_after_gatekeeper,
        {"planner": "planner", "respond": "respond"},
    )
    graph.add_edge("planner", "tool_executor")
    graph.add_edge("tool_executor", "auditor")
    graph.add_conditional_edges(
        "auditor",
        route_after_auditor,
        {"respond": "respond", "tool_executor": "tool_executor"},
    )
    graph.add_edge("respond", END)

    return graph.compile()


# ═══════════════════════════════════════════════════════════════════════
# CONVENIENCE FUNCTION
# ═══════════════════════════════════════════════════════════════════════

def run_agent(agent, query: str) -> dict:
    """Run the agent on a query and return the full state."""
    initial_state = {
        "query": query,
        "gatekeeper_decision": "",
        "gatekeeper_message": "",
        "countries": [],
        "topics": [],
        "plan": "",
        "tool_results": "",
        "tool_messages": [],
        "draft_answer": "",
        "audit_feedback": "",
        "audit_pass": False,
        "audit_attempts": 0,
        "final_answer": "",
        "citations": [],
        "reasoning_trace": [],
    }

    result = agent.invoke(initial_state)
    return result


# ── CLI for testing ────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("WHO Health RAG Agent — Test")
    print("=" * 60)

    agent = create_agent()

    # Test queries
    test_queries = [
        "Compare diabetes prevalence between New Zealand, Australia, and Japan",
        "What's Apple's stock price?",
        "Tell me about health",
    ]

    for query in test_queries:
        print(f"\n{'─' * 60}")
        print(f"Query: {query}")
        print("─" * 60)

        result = run_agent(agent, query)

        print(f"\nGatekeeper: {result['gatekeeper_decision']}")
        if result.get("countries"):
            print(f"Countries: {result['countries']}")
        if result.get("topics"):
            print(f"Topics: {result['topics']}")

        print(f"\nAnswer:\n{result['final_answer'][:500]}")

        print(f"\nReasoning trace:")
        for step in result.get("reasoning_trace", []):
            print(f"  • {step}")
