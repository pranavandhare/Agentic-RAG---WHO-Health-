"""
Parse WHO flagship report PDFs into structured text elements.

Uses PyMuPDF (fitz) for text extraction — it's fast, reliable, and handles
the text-heavy WHO reports well. Falls back gracefully if a page has
no extractable text (e.g., full-page charts).

Output: list of dicts, each representing a page or section:
    {
        "source_file": "whs_2024.pdf",
        "source_type": "pdf",
        "topic": "global_health",
        "section_heading": "Chapter 3: Mortality and global health estimates",
        "text": "Life expectancy at birth has increased...",
        "page_number": 42,
        "element_index": 0,
    }

Install: pip install PyMuPDF
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import REPORT_DIR

try:
    import fitz  # PyMuPDF
except ImportError:
    print("ERROR: PyMuPDF not installed. Run: pip install PyMuPDF")
    sys.exit(1)


def clean_text(text: str) -> str:
    """Clean extracted PDF text."""
    # Remove excessive whitespace but preserve paragraph breaks
    text = re.sub(r"[ \t]+", " ", text)
    # Normalise line breaks (PDF extraction often has odd breaks)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Remove page headers/footers (common patterns in WHO reports)
    # These typically appear as short lines at the top/bottom
    lines = text.split("\n")
    cleaned_lines = []
    for line in lines:
        stripped = line.strip()
        # Skip likely headers/footers: very short lines that are just numbers
        # or common footer patterns
        if re.match(r"^\d{1,3}$", stripped):
            continue  # Page number
        if stripped.lower().startswith("world health statistics"):
            continue  # Running header
        if stripped.lower().startswith("© world health organization"):
            continue
        cleaned_lines.append(line)

    return "\n".join(cleaned_lines).strip()


def detect_heading(text: str) -> str | None:
    """
    Try to detect if a text block starts with a chapter/section heading.

    WHO reports typically use patterns like:
    - "Chapter 3: Title here"
    - "3. Title here"
    - "3.1 Subtitle here"
    - All-caps headings
    """
    first_line = text.split("\n")[0].strip()

    # "Chapter N: ..." pattern
    match = re.match(r"^(Chapter\s+\d+[:.]\s*.+)", first_line, re.IGNORECASE)
    if match:
        return match.group(1)

    # "N. Title" or "N.N Title" pattern (if line is short enough to be a heading)
    if len(first_line) < 100:
        match = re.match(r"^(\d+\.?\d*\.?\s+[A-Z].+)", first_line)
        if match:
            return match.group(1)

    # All-caps line (likely a heading) — must be short
    if first_line.isupper() and 5 < len(first_line) < 80:
        return first_line.title()

    return None


def parse_pdf_file(file_path: Path, topic: str = "global_health") -> list[dict]:
    """
    Parse a single PDF file into structured text elements.

    Each page becomes one element (we'll chunk them further in the chunker).
    Pages with very little text (charts, images) are skipped.
    """
    print(f"  Opening: {file_path.name}")
    doc = fitz.open(str(file_path))

    elements = []
    current_heading = "Introduction"
    min_chars = 100  # Skip pages with less than this (likely charts/images)

    for page_num in range(len(doc)):
        page = doc[page_num]
        raw_text = page.get_text("text")
        text = clean_text(raw_text)

        # Skip near-empty pages (title pages, full-page charts, etc.)
        if len(text) < min_chars:
            continue

        # Try to detect section heading
        heading = detect_heading(text)
        if heading:
            current_heading = heading

        elements.append({
            "source_file": file_path.name,
            "source_type": "pdf",
            "topic": topic,
            "section_heading": current_heading,
            "text": text,
            "page_number": page_num + 1,  # 1-indexed
            "element_index": len(elements),
        })

    doc.close()
    print(f"    → {len(elements)} pages with extractable text (of {page_num + 1} total)")

    return elements


# ── Topic mapping for known reports ────────────────────────────────────
REPORT_TOPICS = {
    "whs_2024": "global_health",
    "global_tb_report": "tuberculosis",
    "world_malaria_report": "malaria",
    "mental_health_atlas": "mental_health",
    "ncd_progress_monitor": "noncommunicable_diseases",
}


def parse_all_reports() -> list[dict]:
    """
    Parse all downloaded report PDFs.
    Returns a flat list of all page elements across all reports.
    """
    all_elements = []

    pdf_files = sorted(REPORT_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"WARNING: No PDF files found in {REPORT_DIR}")
        return []

    for pdf_file in pdf_files:
        # Determine topic from filename
        stem = pdf_file.stem
        topic = REPORT_TOPICS.get(stem, "global_health")

        print(f"\n  Parsing: {pdf_file.name} (topic: {topic})")
        elements = parse_pdf_file(pdf_file, topic=topic)
        all_elements.extend(elements)

    return all_elements


# ── CLI for testing ────────────────────────────────────────────────────
if __name__ == "__main__":
    import json

    print("=" * 60)
    print("WHO Report PDF Parser")
    print("=" * 60)

    elements = parse_all_reports()

    print(f"\nTotal page elements extracted: {len(elements)}")

    # Show a sample
    if elements:
        print("\n--- Sample (first element) ---")
        sample = elements[0]
        print(f"File:    {sample['source_file']}")
        print(f"Page:    {sample['page_number']}")
        print(f"Section: {sample['section_heading']}")
        print(f"Text:    {sample['text'][:200]}...")

        # Save to JSON for inspection
        output_path = REPORT_DIR.parent / "parsed_reports.json"
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(elements, f, indent=2, ensure_ascii=False)
        print(f"\nFull output saved to: {output_path}")
