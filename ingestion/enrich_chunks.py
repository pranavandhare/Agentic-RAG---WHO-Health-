"""
Enrich document chunks with LLM-generated metadata.

For each chunk, GPT-4o-mini generates:
- summary: 2-sentence summary
- topics_covered: list of health topic tags
- countries_mentioned: list of ISO country codes mentioned
- hypothetical_questions: 3 questions this chunk could answer

This metadata improves retrieval (topics/countries for filtering,
hypothetical questions for query matching) and helps the agent
understand what each chunk contains.

Usage:
    python -m ingestion.enrich_chunks                    # enrich all chunks
    python -m ingestion.enrich_chunks --limit 5          # enrich first 5 only (test)
    python -m ingestion.enrich_chunks --input chunks.json  # custom input file

Requires: OPENAI_API_KEY in .env
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import DATA_DIR

try:
    from openai import OpenAI
except ImportError:
    print("ERROR: openai not installed. Run: pip install openai")
    sys.exit(1)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv is optional — user can set env vars directly


# ── Enrichment prompt ──────────────────────────────────────────────────
ENRICHMENT_PROMPT = """You are a metadata extractor for a WHO global health RAG system.

Given a text chunk from a WHO document, extract the following metadata.
Respond ONLY with valid JSON — no markdown, no explanation.

{
  "summary": "<2-sentence summary of what this chunk says>",
  "topics_covered": ["<health topic tags from this list: diabetes, cardiovascular, cancer, malaria, tuberculosis, mental_health, maternal_health, child_health, life_expectancy, health_expenditure, noncommunicable_diseases, general_health>"],
  "countries_mentioned": ["<ISO 3-letter codes of any countries mentioned, e.g. NZL, AUS, IND. Empty list if none>"],
  "hypothetical_questions": [
    "<question 1 this chunk could answer>",
    "<question 2 this chunk could answer>",
    "<question 3 this chunk could answer>"
  ]
}

Rules:
- topics_covered: only use tags from the provided list. A chunk can have multiple tags.
- countries_mentioned: use ISO 3-letter codes. If the chunk says "New Zealand", output "NZL". If no specific country is mentioned, return [].
- hypothetical_questions: write questions a user might ask that this chunk would help answer. Be specific.
- summary: be factual and specific. Include key numbers if present.
"""


def enrich_chunk(client: OpenAI, chunk: dict, model: str = "gpt-4o-mini") -> dict:
    """
    Call GPT-4o-mini to generate metadata for a single chunk.
    Returns the enrichment dict, or a fallback if the call fails.
    """
    text = chunk["text"]
    # Truncate very long chunks to save tokens
    if len(text) > 3000:
        text = text[:3000] + "..."

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": ENRICHMENT_PROMPT},
                {"role": "user", "content": text},
            ],
            temperature=0.0,
            max_tokens=500,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        metadata = json.loads(content)

        # Validate expected fields exist
        expected = ["summary", "topics_covered", "countries_mentioned", "hypothetical_questions"]
        for field in expected:
            if field not in metadata:
                metadata[field] = [] if field != "summary" else "No summary generated."

        return metadata

    except json.JSONDecodeError:
        print(f"    WARNING: Invalid JSON response for chunk {chunk.get('chunk_id', '?')}")
        return _fallback_metadata()
    except Exception as e:
        print(f"    ERROR enriching chunk {chunk.get('chunk_id', '?')}: {e}")
        return _fallback_metadata()


def _fallback_metadata() -> dict:
    """Return default metadata when enrichment fails."""
    return {
        "summary": "Enrichment failed — chunk not summarised.",
        "topics_covered": [],
        "countries_mentioned": [],
        "hypothetical_questions": [],
    }


def enrich_all_chunks(
    chunks: list[dict],
    model: str = "gpt-4o-mini",
    batch_pause: float = 0.5,
) -> list[dict]:
    """
    Enrich all chunks with LLM-generated metadata.

    Adds metadata fields directly to each chunk dict.
    Includes rate limiting to avoid hitting API limits.
    """
    client = OpenAI()  # Uses OPENAI_API_KEY from environment

    total = len(chunks)
    print(f"\nEnriching {total} chunks with {model}...")

    for i, chunk in enumerate(chunks):
        if i % 10 == 0:
            print(f"  Progress: {i}/{total} ({i/total*100:.0f}%)")

        metadata = enrich_chunk(client, chunk, model=model)

        # Merge metadata into the chunk
        chunk["summary"] = metadata["summary"]
        chunk["topics_covered"] = metadata["topics_covered"]
        chunk["countries_mentioned"] = metadata["countries_mentioned"]
        chunk["hypothetical_questions"] = metadata["hypothetical_questions"]

        # Rate limit
        time.sleep(batch_pause)

    print(f"  Progress: {total}/{total} (100%)")
    return chunks


# ── CLI ────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Enrich document chunks with LLM metadata")
    parser.add_argument("--input", type=str, default=None, help="Input chunks JSON file")
    parser.add_argument("--limit", type=int, default=None, help="Only enrich first N chunks (for testing)")
    parser.add_argument("--model", type=str, default="gpt-4o-mini", help="OpenAI model to use")
    args = parser.parse_args()

    # Find input file
    if args.input:
        input_path = Path(args.input)
    else:
        input_path = DATA_DIR / "chunks.json"

    if not input_path.exists():
        print(f"ERROR: Input file not found: {input_path}")
        print("Run the parser and chunker first.")
        sys.exit(1)

    print("=" * 60)
    print("Chunk Enrichment (GPT-4o-mini)")
    print("=" * 60)

    # Load chunks
    with open(input_path, encoding="utf-8") as f:
        chunks = json.load(f)
    print(f"Loaded {len(chunks)} chunks from {input_path.name}")

    # Optionally limit
    if args.limit:
        chunks = chunks[:args.limit]
        print(f"Limited to first {args.limit} chunks (test mode)")

    # Enrich
    enriched = enrich_all_chunks(chunks, model=args.model)

    # Save
    output_path = DATA_DIR / "chunks_enriched.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2, ensure_ascii=False)
    print(f"\nEnriched chunks saved to: {output_path}")

    # Show sample
    if enriched:
        sample = enriched[0]
        print("\n--- Sample enriched chunk ---")
        print(f"  Chunk ID: {sample['chunk_id']}")
        print(f"  Summary: {sample.get('summary', 'N/A')}")
        print(f"  Topics: {sample.get('topics_covered', [])}")
        print(f"  Countries: {sample.get('countries_mentioned', [])}")
        print(f"  Questions: {sample.get('hypothetical_questions', [])[:2]}")

    # Estimate cost
    total_chars = sum(len(c["text"]) for c in enriched)
    est_tokens = total_chars / 4  # rough estimate
    est_cost = (est_tokens / 1_000_000) * 0.15  # gpt-4o-mini input price
    print(f"\n  Estimated API cost: ~${est_cost:.2f} (input tokens only)")


if __name__ == "__main__":
    main()
