import argparse
import csv
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PAGE_MARKER_RE = re.compile(r"^===\s*Page\s*(\d+)\s*===\s*$", re.IGNORECASE)
# Heading detection: e.g. "Maintenance Supervision Responsibilities." or "General."
HEADING_RE = re.compile(r"^([A-Z][A-Za-z0-9\-\s]+):?\s*$")
# Chapter detection: e.g. "CHAPTER 1 Introduction"
CHAPTER_RE = re.compile(r"^\s*CHAPTER\s+(\d+)\s*[\-\—]?\s*(.*)$", re.IGNORECASE)
# Paragraph number patterns like 1., 1.1., 1.1.1., 2.3.4.5. plus optional trailing letters
PARA_RE = re.compile(r"^\s*(?P<added>\(Added\)\(ACC\)\s*)?(?P<num>\d+(?:\.\d+)*)(?P<letter>[a-z])?\.\s+(?P<text>.+?)\s*$")
TIER_RE = re.compile(r"\((T\-[0-3])\)")
AFI_NUMBER_RE = re.compile(r"(?i)\b(?:DAFI|AFI)\s*(\d{2,3}\-\d{1,3})\b")
# TOC lines often have dotted leaders followed by a page number, e.g.,
# "Aircraft Structural Integrity Program (ASIP). .......................... 160"
TOC_LEADER_RE = re.compile(r"\.{2,}\s*\d+\s*$")
# More robust detection for Unicode dot leaders + trailing page numbers
DOTLIKE_LEADERS_RE = re.compile(r"[\.\u2026\u00B7\u2024\u2027\u2219]{6,}")
DIGIT_TAIL_RE = re.compile(r"\d+\s*$")
ONLY_DIGITS_RE = re.compile(r"^\s*\d+\s*$")

HEADERS = [
    "doc_id",
    "folder",
    "afi_number",
    "binding_key",
    "chapter",
    "chapter_title",
    "heading_path",
    "subheading_number",
    "subheading_title",
    "section",
    "paragraph",
    "text",
    "section_path",
    "category",
    "compliance_tier",
    "page_number",
    "embedding_id",
    "embedding_model",
    "embedding_timestamp",
]


def guess_afi_number(text: str, fallback_from_name: str) -> str:
    m = AFI_NUMBER_RE.search(text)
    if m:
        return m.group(1)
    # fallback from filename like dafi21-101 -> 21-101
    m2 = re.search(r"(\d{2,3}\-\d{1,3})", fallback_from_name)
    return m2.group(1) if m2 else fallback_from_name


def parse_txt(lines: List[str], doc_id: str, folder: str, afi_number: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    page = 0
    current_chapter_num: Optional[str] = None
    current_chapter_title: str = ""
    last_heading: str = ""

    # For collecting paragraph blocks
    current_para_num: Optional[str] = None
    current_para_text_parts: List[str] = []
    current_para_page: int = 0

    def is_toc_entry(text_parts: List[str]) -> bool:
        # ...existing code...
        combined = " ".join(p.strip() for p in text_parts if p.strip())
        if DOTLIKE_LEADERS_RE.search(combined) and DIGIT_TAIL_RE.search(combined):
            return True
        last = text_parts[-1].strip() if text_parts else ""
        if ONLY_DIGITS_RE.match(last):
            if any(DOTLIKE_LEADERS_RE.search(tp) for tp in text_parts[:-1]):
                return True
        return False

    def flush_current():
        nonlocal current_para_num, current_para_text_parts, current_para_page
        if current_para_num is None:
            return
        if is_toc_entry(current_para_text_parts):
            current_para_num = None
            current_para_text_parts = []
            current_para_page = 0
            return

        full_text = " ".join(p.strip() for p in current_para_text_parts if p.strip()).strip()
        if not full_text and not current_para_num:
            current_para_num = None
            current_para_text_parts = []
            return
        chapter = (current_para_num.split(".")[0] if current_para_num else (current_chapter_num or ""))
        parent_section = ""
        section_path = ""
        subheading_number = ""
        subheading_title = last_heading if last_heading else ""
        if current_para_num:
            parts = current_para_num.split(".")
            if len(parts) > 1:
                parent_section = ".".join(parts[:-1])
            running: List[str] = []
            for pnum in parts:
                running.append(pnum)
            section_path = " > ".join([".".join(running[:i]) for i in range(1, len(running) + 1)])
            if len(parts) >= 2:
                subheading_number = ".".join(parts[:2])
        category = "note" if full_text.upper().startswith("NOTE:") else "text"
        m_tier = TIER_RE.search(full_text)
        tier = m_tier.group(1) if m_tier else ""
        heading_path = ""
        if current_chapter_num:
            t = f"Chapter {current_chapter_num}"
            if current_chapter_title:
                t += f" - {current_chapter_title}"
            heading_path = t
        if subheading_title:
            heading_path += f", {subheading_title}" if heading_path else subheading_title
        if current_para_num:
            heading_path += f" > {current_para_num}" if heading_path else current_para_num
        binding_key = f"{afi_number}:{current_para_num or (current_chapter_num or '')}:{current_para_page or page}"

        rows.append({
            "doc_id": doc_id,
            "folder": folder,
            "afi_number": afi_number,
            "binding_key": binding_key,
            "chapter": current_chapter_num or chapter or "",
            "chapter_title": current_chapter_title,
            "heading_path": heading_path,
            "subheading_number": subheading_number,
            "subheading_title": subheading_title,
            "section": parent_section,
            "paragraph": current_para_num or "",
            "text": full_text,
            "section_path": section_path,
            "category": category,
            "compliance_tier": tier,
            "page_number": str(current_para_page or page),
            "embedding_id": "",
            "embedding_model": "",
            "embedding_timestamp": "",
        })
        current_para_num = None
        current_para_text_parts = []
        current_para_page = 0

    for raw in lines:
        line = raw.rstrip("\n")
        m_page = PAGE_MARKER_RE.match(line)
        if m_page:
            flush_current()
            page = int(m_page.group(1))
            continue

        m_ch = CHAPTER_RE.match(line)
        if m_ch:
            flush_current()
            current_chapter_num = m_ch.group(1)
            current_chapter_title = m_ch.group(2).strip().rstrip('.')
            last_heading = ""
            continue

        m_head = HEADING_RE.match(line)
        if m_head:
            last_heading = m_head.group(1).strip().rstrip(':').rstrip('.')
            continue

        m_para = PARA_RE.match(line)
        if m_para:
            first_text = m_para.group("text").strip()
            added_marker = m_para.group("added") or ""
            if TOC_LEADER_RE.search(first_text) or (DIGIT_TAIL_RE.search(first_text) and DOTLIKE_LEADERS_RE.search(first_text)):
                continue
            flush_current()
            current_para_num = m_para.group("num")
            current_para_num = current_para_num.rstrip(".")
            # Prepend marker to text if present
            if added_marker:
                first_text = f"{added_marker.strip()} {first_text}".strip()
            current_para_text_parts = [first_text]
            current_para_page = page
            continue

        if current_para_num is not None:
            if line.strip():
                current_para_text_parts.append(line.strip())
        else:
            pass

    flush_current()
    return rows


def main():
    ap = argparse.ArgumentParser(description="Convert *_smart.txt into a CSV with structured fields for AFI docs")
    ap.add_argument("input_txt", help="Path to *_smart.txt produced by smart_extract.py")
    ap.add_argument("-o", "--out", help="Output CSV path (default: alongside TXT with .csv)")
    ap.add_argument("--doc-id", dest="doc_id", help="Document id (default: file stem)")
    ap.add_argument("--afi", dest="afi_number", help="AFI/DAFI number (e.g., 21-101). Default: parsed from file or content")
    args = ap.parse_args()

    in_path = Path(args.input_txt)
    if not in_path.exists():
        raise SystemExit(f"Not found: {in_path}")

    text = in_path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()

    doc_id = args.doc_id or in_path.stem.replace("_smart", "")
    folder = in_path.parent.name
    afi_number = args.afi_number or guess_afi_number(text, doc_id)

    rows = parse_txt(lines, doc_id=doc_id, folder=folder, afi_number=afi_number)

    out_path = Path(args.out) if args.out else in_path.with_suffix(".csv")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HEADERS)
        w.writeheader()
        for r in rows:
            w.writerow(r)

    print(f"Saved CSV: {out_path}  (rows={len(rows)})")


if __name__ == "__main__":
    main()
