"""
Master ingestion pipeline — orchestrates the full parse → chunk → enrich flow.

Usage:
    python -m ingestion.run_pipeline                 # full pipeline (no enrichment)
    python -m ingestion.run_pipeline --enrich        # full pipeline with LLM enrichment
    python -m ingestion.run_pipeline --enrich --limit 5  # enrich only first 5 chunks (test)
    python -m ingestion.run_pipeline --step parse    # only run parsing
    python -m ingestion.run_pipeline --step chunk    # only run chunking
    python -m ingestion.run_pipeline --step csv      # only run CSV processing
    python -m ingestion.run_pipeline --step enrich   # only run enrichment

Pipeline steps:
    1. Parse HTML fact sheets → section elements
    2. Parse PDF reports → page elements
    3. Chunk all elements → embedding-ready chunks
    4. Process GHO CSVs → clean tables for SQL
    5. (Optional) Enrich chunks with GPT-4o-mini metadata
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import DATA_DIR, RAW_DIR


def step_parse() -> list[dict]:
    """Step 1-2: Parse HTML and PDF sources into elements."""
    from ingestion.parse_html import parse_all_factsheets
    from ingestion.parse_pdf import parse_all_reports

    all_elements = []

    # Parse HTML fact sheets
    print("\n" + "─" * 50)
    print("STEP 1: Parse HTML fact sheets")
    print("─" * 50)
    html_elements = parse_all_factsheets()
    all_elements.extend(html_elements)
    print(f"  → {len(html_elements)} sections from HTML")

    # Parse PDF reports
    print("\n" + "─" * 50)
    print("STEP 2: Parse PDF reports")
    print("─" * 50)
    pdf_elements = parse_all_reports()
    all_elements.extend(pdf_elements)
    print(f"  → {len(pdf_elements)} pages from PDF")

    # Save intermediate output
    elements_path = DATA_DIR / "parsed_elements.json"
    with open(elements_path, "w", encoding="utf-8") as f:
        json.dump(all_elements, f, indent=2, ensure_ascii=False)
    print(f"\n  Saved {len(all_elements)} elements → {elements_path.name}")

    return all_elements


def step_chunk(elements: list[dict] | None = None) -> list[dict]:
    """Step 3: Chunk parsed elements into embedding-ready pieces."""
    from ingestion.chunk_documents import chunk_elements, print_chunk_stats

    print("\n" + "─" * 50)
    print("STEP 3: Chunk documents")
    print("─" * 50)

    # Load from file if not passed directly
    if elements is None:
        elements_path = DATA_DIR / "parsed_elements.json"
        if not elements_path.exists():
            print("ERROR: No parsed elements found. Run --step parse first.")
            sys.exit(1)
        with open(elements_path) as f:
            elements = json.load(f)
        print(f"  Loaded {len(elements)} elements from {elements_path.name}")

    chunks = chunk_elements(elements)
    print_chunk_stats(chunks)

    # Save
    chunks_path = DATA_DIR / "chunks.json"
    with open(chunks_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, indent=2, ensure_ascii=False)
    print(f"\n  Saved {len(chunks)} chunks → {chunks_path.name}")

    return chunks


def step_csv():
    """Step 4: Process GHO CSVs for SQL loading."""
    from ingestion.process_gho_csv import process_all

    print("\n" + "─" * 50)
    print("STEP 4: Process GHO CSV data")
    print("─" * 50)

    results = process_all()
    return results


def step_enrich(limit: int | None = None):
    """Step 5: Enrich chunks with LLM metadata."""
    from ingestion.enrich_chunks import enrich_all_chunks

    print("\n" + "─" * 50)
    print("STEP 5: Enrich chunks with GPT-4o-mini")
    print("─" * 50)

    chunks_path = DATA_DIR / "chunks.json"
    if not chunks_path.exists():
        print("ERROR: No chunks found. Run --step chunk first.")
        sys.exit(1)

    with open(chunks_path, encoding="utf-8") as f:
        chunks = json.load(f)
    print(f"  Loaded {len(chunks)} chunks")

    if limit:
        chunks = chunks[:limit]
        print(f"  Limited to first {limit} chunks (test mode)")

    enriched = enrich_all_chunks(chunks)

    output_path = DATA_DIR / "chunks_enriched.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2, ensure_ascii=False)
    print(f"\n  Saved {len(enriched)} enriched chunks → {output_path.name}")

    return enriched


def main():
    parser = argparse.ArgumentParser(description="WHO Health RAG — Ingestion Pipeline")
    parser.add_argument("--step", type=str, default=None,
                        choices=["parse", "chunk", "csv", "enrich"],
                        help="Run only a specific step")
    parser.add_argument("--enrich", action="store_true",
                        help="Include LLM enrichment step (requires OPENAI_API_KEY)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Limit enrichment to first N chunks")
    args = parser.parse_args()

    print("╔" + "═" * 58 + "╗")
    print("║   WHO Health RAG — Ingestion Pipeline                    ║")
    print("╚" + "═" * 58 + "╝")

    if args.step:
        # Run single step
        if args.step == "parse":
            step_parse()
        elif args.step == "chunk":
            step_chunk()
        elif args.step == "csv":
            step_csv()
        elif args.step == "enrich":
            step_enrich(limit=args.limit)
    else:
        # Run full pipeline
        elements = step_parse()
        chunks = step_chunk(elements)
        step_csv()

        if args.enrich:
            step_enrich(limit=args.limit)
        else:
            print("\n  Skipping enrichment (use --enrich to include)")

    print("\n" + "╔" + "═" * 58 + "╗")
    print("║   Pipeline complete!                                     ║")
    print("╚" + "═" * 58 + "╝")

    # Summary of output files
    print("\nOutput files:")
    for f in sorted(DATA_DIR.glob("*.json")):
        size_kb = f.stat().st_size / 1024
        print(f"  {f.name} ({size_kb:.1f} KB)")

    processed_dir = DATA_DIR / "processed"
    if processed_dir.exists():
        for f in sorted(processed_dir.glob("*.csv")):
            size_kb = f.stat().st_size / 1024
            print(f"  processed/{f.name} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
