"""
WHO Global Health RAG Agent — Streamlit UI

Run locally:
    streamlit run app.py

Features:
    - Chat-style interface for health queries
    - Expandable reasoning trace (shows which tools were called)
    - Example queries for quick start
    - Disclaimer footer
"""

import streamlit as st
import time

# ── Page config (must be first Streamlit call) ─────────────────────────
st.set_page_config(
    page_title="WHO Health RAG Agent",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS for a cleaner look ──────────────────────────────────────
st.markdown("""
<style>
    /* Tighter spacing */
    .block-container { padding-top: 2rem; max-width: 900px; }

    /* Citation styling */
    .citation {
        background-color: #f0f2f6;
        border-left: 3px solid #4CAF50;
        padding: 8px 12px;
        margin: 4px 0;
        font-size: 0.85rem;
        border-radius: 0 4px 4px 0;
    }

    /* Reasoning trace styling */
    .trace-step {
        font-size: 0.8rem;
        color: #555;
        padding: 2px 0;
    }

    /* Disclaimer */
    .disclaimer {
        font-size: 0.75rem;
        color: #999;
        text-align: center;
        padding: 1rem 0;
        border-top: 1px solid #eee;
        margin-top: 2rem;
    }
</style>
""", unsafe_allow_html=True)


# ── Sidebar ────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### About")
    st.markdown(
        "This agent answers questions about global health by combining "
        "**WHO fact sheets** (HTML), **health statistics** (SQL), and "
        "**flagship reports** (PDF)."
    )

    st.markdown("### Coverage")
    st.markdown("**25 countries** including NZ, Australia, Japan, India, USA, UK, and more.")
    st.markdown(
        "**9 health indicators:** life expectancy, diabetes, NCD mortality, "
        "malaria, TB, suicide rate, maternal mortality, child mortality, "
        "health expenditure."
    )

    st.markdown("---")
    st.markdown("### How it works")
    st.markdown(
        "1. **Gatekeeper** checks if your question is health-related\n"
        "2. **Planner** identifies countries and topics\n"
        "3. **Tools** fetch data from the vector store and SQL database\n"
        "4. **Auditor** checks the answer for completeness\n"
    )

    st.markdown("---")
    st.markdown("### Example queries")

    example_queries = [
        "Compare diabetes prevalence between NZ, Australia, and Japan",
        "What is the life expectancy in New Zealand?",
        "How does India's health expenditure compare to the UK?",
        "What does WHO recommend for tuberculosis prevention?",
        "Compare child mortality rates across African countries in our data",
        "What are the main risk factors for cardiovascular disease?",
    ]

    for eq in example_queries:
        if st.button(eq, key=f"ex_{eq[:20]}", use_container_width=True):
            st.session_state["pending_query"] = eq


# ── Header ─────────────────────────────────────────────────────────────
st.title("WHO Global Health RAG Agent")
st.caption(
    "Ask questions about global health data across 25 countries. "
    "Powered by WHO fact sheets, GHO statistics, and flagship reports."
)


# ── Session state ──────────────────────────────────────────────────────
if "messages" not in st.session_state:
    st.session_state.messages = []
if "agent" not in st.session_state:
    st.session_state.agent = None


# ── Load agent (cached) ───────────────────────────────────────────────
@st.cache_resource(show_spinner="Loading agent...")
def load_agent():
    """Load the agent graph once and cache it."""
    from agents.agent_graph import create_agent
    return create_agent()


# ── Display chat history ───────────────────────────────────────────────
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

        # Show reasoning trace if available (for assistant messages)
        if msg["role"] == "assistant" and msg.get("trace"):
            with st.expander("🔍 Reasoning trace", expanded=False):
                for step in msg["trace"]:
                    st.markdown(f"- {step}")


# ── Chat input ─────────────────────────────────────────────────────────
# Check for pending query from example buttons
pending = st.session_state.pop("pending_query", None)
user_input = st.chat_input("Ask a health question...") or pending

if user_input:
    # Display user message
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    # Load agent
    agent = load_agent()

    # Run agent with progress indicator
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                from agents.agent_graph import run_agent
                start_time = time.time()
                result = run_agent(agent, user_input)
                elapsed = time.time() - start_time

                answer = result.get("final_answer", "Sorry, I couldn't generate an answer.")
                trace = result.get("reasoning_trace", [])
                countries = result.get("countries", [])
                topics = result.get("topics", [])

                # Display the answer
                st.markdown(answer)

                # Show metadata
                col1, col2, col3 = st.columns(3)
                if countries:
                    col1.caption(f"🌐 Countries: {', '.join(countries)}")
                if topics:
                    col2.caption(f"📋 Topics: {', '.join(topics)}")
                col3.caption(f"⏱️ {elapsed:.1f}s")

                # Show reasoning trace
                if trace:
                    with st.expander("🔍 Reasoning trace", expanded=False):
                        for step in trace:
                            st.markdown(f"- {step}")

                # Save to history
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": answer,
                    "trace": trace,
                })

            except Exception as e:
                error_msg = f"An error occurred: {str(e)}"
                st.error(error_msg)
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": error_msg,
                })


# ── Disclaimer ─────────────────────────────────────────────────────────
st.markdown(
    '<p class="disclaimer">'
    '⚠️ This tool is for informational and educational purposes only. '
    'It is not a substitute for professional medical advice. '
    'For official data, visit <a href="https://www.who.int" target="_blank">who.int</a>. '
    'Data sources: WHO Global Health Observatory, WHO Fact Sheets, World Health Statistics 2024.'
    '</p>',
    unsafe_allow_html=True,
)
