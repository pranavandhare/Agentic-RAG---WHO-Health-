"""
Parse WHO fact sheet HTML files into structured text elements.

Each fact sheet is split into sections based on h2 headings.
Navigation, footer, and other boilerplate is stripped out.

Output: list of dicts, each representing a section:
    {
        "source_file": "diabetes.html",
        "source_type": "html",
        "topic": "diabetes",
        "section_heading": "Overview",
        "text": "Diabetes is a chronic disease that occurs...",
        "element_index": 2,
    }
"""

import sys
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import FACTSHEET_DIR


def extract_factsheet_content(html_text: str) -> list[dict]:
    """
    Extract the main article content from a WHO fact sheet HTML page.

    Strategy:
    1. Find the main content area (after the page title, before the footer/related links)
    2. Split by h2 headings into sections
    3. For each section, collect all paragraph and list text
    """
    soup = BeautifulSoup(html_text, "html.parser")

    # The fact sheet content sits between the page heading and the footer.
    # Look for the main h1 (page title) and then collect h2-based sections.

    # Find all h2 elements — these are the section headings
    # (Key facts, Overview, Symptoms, Type 1 diabetes, etc.)
    h2_elements = soup.find_all("h2")

    sections = []
    for h2 in h2_elements:
        heading_text = h2.get_text(strip=True)

        # Skip navigation/footer headings
        skip_headings = [
            "Related", "Regions", "Policies", "About us", "Contact us",
            "Newsletters", "News", "Fact sheets",
        ]
        if heading_text in skip_headings:
            continue

        # Collect all content between this h2 and the next h2
        content_parts = []
        sibling = h2.find_next_sibling()

        while sibling and sibling.name != "h2":
            if sibling.name in ("p", "div"):
                text = sibling.get_text(strip=True)
                if text:
                    content_parts.append(text)
            elif sibling.name == "ul":
                # Bullet list — join items with bullet markers
                items = sibling.find_all("li")
                for item in items:
                    text = item.get_text(strip=True)
                    if text:
                        content_parts.append(f"• {text}")
            elif sibling.name == "ol":
                # Numbered list
                items = sibling.find_all("li")
                for i, item in enumerate(items, 1):
                    text = item.get_text(strip=True)
                    if text:
                        content_parts.append(f"{i}. {text}")
            elif sibling.name == "hr":
                pass  # Skip horizontal rules
            else:
                # Catch other content-bearing elements
                text = sibling.get_text(strip=True)
                if text and len(text) > 20:  # Skip tiny fragments
                    content_parts.append(text)

            sibling = sibling.find_next_sibling()

        # Only keep sections that have actual content
        full_text = "\n".join(content_parts)
        if full_text.strip():
            sections.append({
                "section_heading": heading_text,
                "text": full_text.strip(),
            })

    return sections


def parse_factsheet_file(file_path: Path) -> list[dict]:
    """
    Parse a single fact sheet HTML file and return structured elements.
    """
    topic = file_path.stem  # e.g., "diabetes" from "diabetes.html"
    html_text = file_path.read_text(encoding="utf-8")

    sections = extract_factsheet_content(html_text)

    elements = []
    for i, section in enumerate(sections):
        elements.append({
            "source_file": file_path.name,
            "source_type": "html",
            "topic": topic,
            "section_heading": section["section_heading"],
            "text": section["text"],
            "element_index": i,
        })

    return elements


def parse_all_factsheets() -> list[dict]:
    """
    Parse all downloaded fact sheet HTML files.
    Returns a flat list of all section elements across all fact sheets.
    """
    all_elements = []

    html_files = sorted(FACTSHEET_DIR.glob("*.html"))
    if not html_files:
        print(f"WARNING: No HTML files found in {FACTSHEET_DIR}")
        return []

    for html_file in html_files:
        print(f"  Parsing: {html_file.name}")
        elements = parse_factsheet_file(html_file)
        print(f"    → {len(elements)} sections extracted")
        all_elements.extend(elements)

    return all_elements


# ── CLI for testing ────────────────────────────────────────────────────
if __name__ == "__main__":
    import json

    print("=" * 60)
    print("WHO Fact Sheet HTML Parser")
    print("=" * 60)

    elements = parse_all_factsheets()

    print(f"\nTotal sections extracted: {len(elements)}")

    # Show a sample
    if elements:
        print("\n--- Sample (first element) ---")
        sample = elements[0]
        print(f"Topic:   {sample['topic']}")
        print(f"Section: {sample['section_heading']}")
        print(f"Text:    {sample['text'][:200]}...")

        # Save to JSON for inspection
        output_path = FACTSHEET_DIR.parent / "parsed_factsheets.json"
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(elements, f, indent=2, ensure_ascii=False)
        print(f"\nFull output saved to: {output_path}")
