"""
Chunk parsed document elements into pieces suitable for embedding.

Strategy:
- HTML fact sheets: Each section is usually the right size already (500-2000 chars).
  If a section is too long, split on paragraph boundaries.
- PDF reports: Each page element gets split into paragraph-based chunks.
  We keep section headings attached so context isn't lost.

Target chunk size: 800-1500 characters (roughly 200-400 tokens).
Overlap: 100 characters to avoid losing context at boundaries.

Output: list of dicts, each a chunk ready for embedding:
    {
        "chunk_id": "diabetes__overview__0",
        "source_file": "diabetes.html",
        "source_type": "html",
        "topic": "diabetes",
        "section_heading": "Overview",
        "text": "...",
        "page_number": null,
        "char_count": 1234,
    }
"""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── Configuration ──────────────────────────────────────────────────────
MAX_CHUNK_CHARS = 1500
MIN_CHUNK_CHARS = 200
OVERLAP_CHARS = 100


def make_chunk_id(source_file: str, section: str, index: int) -> str:
    """Generate a deterministic chunk ID."""
    base = f"{source_file}__{section}__{index}"
    # Use a short hash to keep IDs readable but unique
    short_hash = hashlib.md5(base.encode()).hexdigest()[:8]
    # Clean the section name for readability
    clean_section = section.lower().replace(" ", "_")[:30]
    clean_file = source_file.replace(".html", "").replace(".pdf", "")
    return f"{clean_file}__{clean_section}__{index}_{short_hash}"


def split_text_into_chunks(
    text: str,
    max_chars: int = MAX_CHUNK_CHARS,
    min_chars: int = MIN_CHUNK_CHARS,
    overlap: int = OVERLAP_CHARS,
) -> list[str]:
    """
    Split text into chunks on paragraph boundaries.

    Tries to split on double-newlines (paragraph breaks) first.
    If a paragraph itself is too long, splits on sentence boundaries.
    Small trailing fragments get merged into the previous chunk.
    """
    if len(text) <= max_chars:
        return [text]

    # Split into paragraphs
    paragraphs = text.split("\n\n")
    # If no paragraph breaks, split on single newlines
    if len(paragraphs) == 1:
        paragraphs = text.split("\n")

    chunks = []
    current_chunk = ""

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # If adding this paragraph would exceed the limit
        if len(current_chunk) + len(para) + 2 > max_chars:
            # Save current chunk if it has content
            if current_chunk.strip():
                chunks.append(current_chunk.strip())

            # Start new chunk with overlap from previous
            if chunks and overlap > 0:
                prev = chunks[-1]
                # Take last N chars as overlap context
                overlap_text = prev[-overlap:] if len(prev) > overlap else prev
                # Find a clean break point (start of a sentence)
                sentence_start = overlap_text.find(". ")
                if sentence_start > 0:
                    overlap_text = overlap_text[sentence_start + 2:]
                current_chunk = overlap_text + "\n\n" + para
            else:
                current_chunk = para
        else:
            if current_chunk:
                current_chunk += "\n\n" + para
            else:
                current_chunk = para

    # Don't forget the last chunk
    if current_chunk.strip():
        # If it's too small, merge with previous
        if len(current_chunk.strip()) < min_chars and chunks:
            chunks[-1] += "\n\n" + current_chunk.strip()
        else:
            chunks.append(current_chunk.strip())

    return chunks


def chunk_elements(elements: list[dict]) -> list[dict]:
    """
    Take parsed elements and produce embedding-ready chunks.

    Each element (a section from HTML or a page from PDF) is split into
    chunks if it exceeds MAX_CHUNK_CHARS. Small elements are kept as-is.
    """
    all_chunks = []

    for element in elements:
        text = element["text"]
        source_file = element["source_file"]
        section = element.get("section_heading", "Unknown")

        text_chunks = split_text_into_chunks(text)

        for i, chunk_text in enumerate(text_chunks):
            chunk = {
                "chunk_id": make_chunk_id(source_file, section, i),
                "source_file": source_file,
                "source_type": element["source_type"],
                "topic": element.get("topic", ""),
                "section_heading": section,
                "text": chunk_text,
                "page_number": element.get("page_number"),
                "char_count": len(chunk_text),
            }
            all_chunks.append(chunk)

    return all_chunks


def print_chunk_stats(chunks: list[dict]) -> None:
    """Print summary statistics about the chunks."""
    if not chunks:
        print("  No chunks to report on.")
        return

    total = len(chunks)
    char_counts = [c["char_count"] for c in chunks]
    avg_chars = sum(char_counts) / total
    min_chars = min(char_counts)
    max_chars = max(char_counts)

    # By source type
    by_type = {}
    for c in chunks:
        t = c["source_type"]
        by_type[t] = by_type.get(t, 0) + 1

    # By topic
    by_topic = {}
    for c in chunks:
        t = c.get("topic", "unknown")
        by_topic[t] = by_topic.get(t, 0) + 1

    print(f"\n  Total chunks: {total}")
    print(f"  Char count — avg: {avg_chars:.0f}, min: {min_chars}, max: {max_chars}")
    print(f"  By source type: {by_type}")
    print(f"  By topic: {by_topic}")


# ── CLI for testing ────────────────────────────────────────────────────
if __name__ == "__main__":
    import json

    print("=" * 60)
    print("Document Chunker")
    print("=" * 60)

    # Try to load parsed elements
    from config import RAW_DIR

    parsed_html = RAW_DIR / "parsed_factsheets.json"
    parsed_pdf = RAW_DIR / "parsed_reports.json"

    all_elements = []

    if parsed_html.exists():
        print(f"\nLoading parsed HTML from {parsed_html.name}...")
        with open(parsed_html) as f:
            all_elements.extend(json.load(f))

    if parsed_pdf.exists():
        print(f"Loading parsed PDF from {parsed_pdf.name}...")
        with open(parsed_pdf) as f:
            all_elements.extend(json.load(f))

    if not all_elements:
        print("\nNo parsed elements found. Run parse_html.py and parse_pdf.py first.")
        sys.exit(1)

    print(f"\nInput: {len(all_elements)} elements")
    chunks = chunk_elements(all_elements)
    print_chunk_stats(chunks)

    # Save chunks
    output_path = RAW_DIR.parent / "chunks.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, indent=2, ensure_ascii=False)
    print(f"\nChunks saved to: {output_path}")

    # Show samples
    print("\n--- Sample chunks ---")
    for chunk in chunks[:3]:
        print(f"\n  ID: {chunk['chunk_id']}")
        print(f"  Source: {chunk['source_file']} | {chunk['section_heading']}")
        print(f"  Chars: {chunk['char_count']}")
        print(f"  Text: {chunk['text'][:100]}...")
