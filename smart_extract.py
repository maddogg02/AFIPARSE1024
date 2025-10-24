import argparse
from pathlib import Path
import sys
from typing import List

import fitz  # PyMuPDF


def page_text(page: fitz.Page) -> str:
    """Extracts text from a page using fast text layer parsing (no OCR)."""
    # Plain text extraction is typically best for clean text
    txt = page.get_text("text") or ""
    if txt.strip():
        return normalize_newlines(txt)
    # Try a slightly different extractor in case of odd encodings
    txt = page.get_text("blocks") or ""
    return normalize_newlines(txt)


def normalize_newlines(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n").strip()


def extract_pdf(pdf_path: Path) -> str:
    """Parse text from PDF pages using the embedded text layer only (no OCR)."""
    doc = fitz.open(pdf_path)
    parts: List[str] = []

    for i in range(len(doc)):
        page = doc.load_page(i)
        txt = page_text(page)
        # Prefix with page marker to preserve order in downstream processing
        parts.append(f"\n\n=== Page {i+1} ===\n" + txt)

    doc.close()
    combined = "".join(parts).strip() + "\n"
    return combined


def main():
    p = argparse.ArgumentParser(description="Parse PDF text using embedded text layer only (no OCR)")
    p.add_argument("pdf", help="Path to input PDF")
    p.add_argument("-o", "--out", help="Output .txt path (default: alongside PDF with _smart.txt)")
    args = p.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"ERROR: File not found: {pdf_path}", file=sys.stderr)
        sys.exit(2)

    combined = extract_pdf(pdf_path)

    out_path = Path(args.out) if args.out else pdf_path.with_name(pdf_path.stem + "_smart.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(combined, encoding="utf-8")

    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
