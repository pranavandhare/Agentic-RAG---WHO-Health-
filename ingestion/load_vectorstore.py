"""
Load enriched chunks into Qdrant Cloud vector store.

Steps:
1. Create (or recreate) a Qdrant collection with 512-dimension vectors
2. Embed each chunk using OpenAI text-embedding-3-small (512-d Matryoshka)
3. Upload vectors with metadata payload for filtering
4. Verify with a test search

Usage:
    python -m ingestion.load_vectorstore                    # load all chunks
    python -m ingestion.load_vectorstore --limit 10         # load first 10 (test)
    python -m ingestion.load_vectorstore --recreate         # delete and recreate collection

Requires: OPENAI_API_KEY, QDRANT_URL, QDRANT_API_KEY in .env
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import DATA_DIR

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import os

try:
    from openai import OpenAI
except ImportError:
    print("ERROR: openai not installed. Run: pip install openai")
    sys.exit(1)

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import (
        Distance,
        PointStruct,
        VectorParams,
        Filter,
        FieldCondition,
        MatchValue,
    )
except ImportError:
    print("ERROR: qdrant-client not installed. Run: pip install qdrant-client")
    sys.exit(1)


# ── Configuration ──────────────────────────────────────────────────────
COLLECTION_NAME = "who_health_chunks"
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMS = 512  # Matryoshka reduction from 1536 → 512
BATCH_SIZE = 50  # Chunks per Qdrant upsert batch


def get_qdrant_client() -> QdrantClient:
    """Create a Qdrant client from environment variables."""
    url = os.getenv("QDRANT_URL")
    api_key = os.getenv("QDRANT_API_KEY")

    if not url or not api_key:
        print("ERROR: QDRANT_URL and QDRANT_API_KEY must be set in .env")
        sys.exit(1)

    return QdrantClient(url=url, api_key=api_key)


def create_collection(client: QdrantClient, recreate: bool = False):
    """Create the Qdrant collection (or recreate if requested)."""
    collections = [c.name for c in client.get_collections().collections]

    if COLLECTION_NAME in collections:
        if recreate:
            print(f"  Deleting existing collection: {COLLECTION_NAME}")
            client.delete_collection(COLLECTION_NAME)
        else:
            print(f"  Collection '{COLLECTION_NAME}' already exists ({client.get_collection(COLLECTION_NAME).points_count} points)")
            return

    print(f"  Creating collection: {COLLECTION_NAME} ({EMBEDDING_DIMS}-d, cosine)")
    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(
            size=EMBEDDING_DIMS,
            distance=Distance.COSINE,
        ),
    )


def embed_texts(openai_client: OpenAI, texts: list[str]) -> list[list[float]]:
    """
    Embed a batch of texts using OpenAI text-embedding-3-small.
    Uses the dimensions parameter for Matryoshka reduction to 512-d.
    """
    response = openai_client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=texts,
        dimensions=EMBEDDING_DIMS,
    )
    return [item.embedding for item in response.data]


def prepare_embedding_text(chunk: dict) -> str:
    """
    Prepare the text to embed for a chunk.

    We combine the section heading + summary + main text for richer embeddings.
    The hypothetical questions are also included to improve query matching.
    """
    parts = []

    # Section heading gives context
    heading = chunk.get("section_heading", "")
    if heading:
        parts.append(f"Section: {heading}")

    # Summary (from enrichment) is a concise representation
    summary = chunk.get("summary", "")
    if summary:
        parts.append(f"Summary: {summary}")

    # Main text
    parts.append(chunk["text"])

    # Hypothetical questions improve query matching
    questions = chunk.get("hypothetical_questions", [])
    if questions:
        parts.append("Questions this answers: " + " | ".join(questions))

    return "\n\n".join(parts)


def chunk_to_payload(chunk: dict) -> dict:
    """
    Extract the metadata payload to store alongside the vector in Qdrant.
    This is what we filter on during search.
    """
    return {
        "chunk_id": chunk.get("chunk_id", ""),
        "source_file": chunk.get("source_file", ""),
        "source_type": chunk.get("source_type", ""),
        "topic": chunk.get("topic", ""),
        "section_heading": chunk.get("section_heading", ""),
        "page_number": chunk.get("page_number"),
        "text": chunk["text"],
        "summary": chunk.get("summary", ""),
        "topics_covered": chunk.get("topics_covered", []),
        "countries_mentioned": chunk.get("countries_mentioned", []),
        "hypothetical_questions": chunk.get("hypothetical_questions", []),
        "char_count": chunk.get("char_count", len(chunk["text"])),
    }


def load_chunks(
    chunks: list[dict],
    qdrant_client: QdrantClient,
    openai_client: OpenAI,
):
    """Embed and upload chunks to Qdrant in batches."""
    total = len(chunks)
    uploaded = 0

    for batch_start in range(0, total, BATCH_SIZE):
        batch = chunks[batch_start : batch_start + BATCH_SIZE]
        batch_num = batch_start // BATCH_SIZE + 1
        total_batches = (total + BATCH_SIZE - 1) // BATCH_SIZE

        print(f"  Batch {batch_num}/{total_batches}: embedding {len(batch)} chunks...")

        # Prepare texts for embedding
        texts = [prepare_embedding_text(c) for c in batch]

        # Embed
        embeddings = embed_texts(openai_client, texts)

        # Create Qdrant points
        points = []
        for i, (chunk, embedding) in enumerate(zip(batch, embeddings)):
            point_id = batch_start + i  # Simple integer ID
            points.append(
                PointStruct(
                    id=point_id,
                    vector=embedding,
                    payload=chunk_to_payload(chunk),
                )
            )

        # Upload batch
        qdrant_client.upsert(
            collection_name=COLLECTION_NAME,
            points=points,
        )
        uploaded += len(points)

        # Small pause between batches to be polite to APIs
        if batch_start + BATCH_SIZE < total:
            time.sleep(0.5)

    print(f"  Uploaded {uploaded} vectors to '{COLLECTION_NAME}'")
    return uploaded


def verify_collection(qdrant_client: QdrantClient):
    """Run a quick verification on the collection."""
    info = qdrant_client.get_collection(COLLECTION_NAME)
    print(f"\n  Collection: {COLLECTION_NAME}")
    print(f"  Total points: {info.points_count}")
    print(f"  Vector size: {info.config.params.vectors.size}")
    print(f"  Distance: {info.config.params.vectors.distance}")


def test_search(qdrant_client: QdrantClient, openai_client: OpenAI):
    """Run a test search to verify everything works."""
    test_query = "What is the diabetes prevalence in New Zealand?"
    print(f"\n  Test search: '{test_query}'")

    # Embed the query
    embeddings = embed_texts(openai_client, [test_query])

    # Search
    results = qdrant_client.search(
        collection_name=COLLECTION_NAME,
        query_vector=embeddings[0],
        limit=3,
    )

    for i, result in enumerate(results):
        print(f"\n  Result {i+1} (score: {result.score:.4f}):")
        print(f"    Source: {result.payload.get('source_file', '?')}")
        print(f"    Section: {result.payload.get('section_heading', '?')}")
        print(f"    Topics: {result.payload.get('topics_covered', [])}")
        text = result.payload.get("text", "")
        print(f"    Text: {text[:150]}...")


# ── CLI ────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Load enriched chunks into Qdrant")
    parser.add_argument("--limit", type=int, default=None, help="Only load first N chunks")
    parser.add_argument("--recreate", action="store_true", help="Delete and recreate collection")
    parser.add_argument("--skip-verify", action="store_true", help="Skip test search")
    args = parser.parse_args()

    print("=" * 60)
    print("Load Chunks → Qdrant Cloud")
    print("=" * 60)

    # Load enriched chunks
    enriched_path = DATA_DIR / "chunks_enriched.json"
    if not enriched_path.exists():
        # Fall back to non-enriched chunks
        enriched_path = DATA_DIR / "chunks.json"
        print("  NOTE: Using non-enriched chunks (run enrich step for better results)")

    with open(enriched_path, encoding="utf-8") as f:
        chunks = json.load(f)
    print(f"  Loaded {len(chunks)} chunks from {enriched_path.name}")

    if args.limit:
        chunks = chunks[:args.limit]
        print(f"  Limited to first {args.limit} chunks")

    # Connect to Qdrant
    print("\n  Connecting to Qdrant Cloud...")
    qdrant = get_qdrant_client()
    openai = OpenAI()

    # Create collection
    create_collection(qdrant, recreate=args.recreate)

    # Load chunks
    print()
    load_chunks(chunks, qdrant, openai)

    # Verify
    verify_collection(qdrant)

    if not args.skip_verify:
        test_search(qdrant, openai)

    # Cost estimate
    total_chars = sum(len(prepare_embedding_text(c)) for c in chunks)
    est_tokens = total_chars / 4
    est_cost = (est_tokens / 1_000_000) * 0.02  # text-embedding-3-small price
    print(f"\n  Estimated embedding cost: ~${est_cost:.3f}")


if __name__ == "__main__":
    main()
