"""
Chunk AFI paragraphs for better RAG embeddings.

Reads a formatted CSV (doc_reference, chapter, paragraph, text, compliance_tier, page_number)
and produces afi_chunks.csv with merged paragraph groups.

Chunking logic:
- Combine heading + 10-15 bullets into one chunk (e.g., 2.18 → 2.18.11)
- Merge sub-bullets (like 2.18.3.x) into their nearest parent (2.18.3)
- If chunk text exceeds ~1500 tokens, split at sentence boundary
- Keep short standalone sentences or definitions separate
"""

import csv
import re
from pathlib import Path
from typing import List, Dict, Optional

try:
    import tiktoken
    TIKTOKEN_AVAILABLE = True
except ImportError:
    TIKTOKEN_AVAILABLE = False
    print("Warning: tiktoken not installed. Using approximate token counting.")
    print("Install with: pip install tiktoken")

# Token limits for embeddings (adjust based on your model)
MAX_CHUNK_TOKENS = 1500
OVERLAP_TOKENS = 100  # Overlap between split chunks for context continuity

# Fallback approximation if tiktoken not available
CHARS_PER_TOKEN = 4


def get_encoder():
    """Get tiktoken encoder for accurate token counting."""
    if TIKTOKEN_AVAILABLE:
        try:
            return tiktoken.encoding_for_model("text-embedding-3-small")
        except:
            return tiktoken.get_encoding("cl100k_base")
    return None


ENCODER = get_encoder()


def count_tokens(text: str) -> int:
    """Count tokens using tiktoken or fallback approximation."""
    if ENCODER:
        return len(ENCODER.encode(str(text)))
    else:
        # Fallback approximation
        return len(text) // CHARS_PER_TOKEN


def parse_paragraph_number(para: str) -> List[str]:
    """Parse paragraph number into components. E.g., '2.18.3.1' → ['2', '18', '3', '1']"""
    if not para:
        return []
    # Remove trailing letters if present (e.g., '2.18.3a' → '2.18.3')
    para = re.sub(r'[a-z]$', '', para.strip())
    return para.split('.')


def is_parent_of(parent: str, child: str) -> bool:
    """Check if parent paragraph is a parent of child. E.g., '2.18' is parent of '2.18.1'"""
    if not parent or not child:
        return False
    parent_parts = parse_paragraph_number(parent)
    child_parts = parse_paragraph_number(child)
    if len(child_parts) <= len(parent_parts):
        return False
    return child_parts[:len(parent_parts)] == parent_parts


def get_root_paragraph(para: str, depth: int = 2) -> str:
    """Get root paragraph at specified depth. E.g., '2.18.3.1' with depth=2 → '2.18'"""
    parts = parse_paragraph_number(para)
    if len(parts) <= depth:
        return para
    return '.'.join(parts[:depth])


def split_text_at_sentence(text: str, max_tokens: int) -> List[str]:
    """
    Split text into parts at sentence boundaries.
    
    Returns list of text parts, each under max_tokens.
    Includes small overlap for context continuity.
    """
    if count_tokens(text) <= max_tokens:
        return [text]
    
    # Split into sentences
    sentences = re.split(r'(?<=[.!?])\s+', text)
    
    parts = []
    current_part = []
    current_tokens = 0
    
    for sentence in sentences:
        sentence_tokens = count_tokens(sentence)
        
        # If adding this sentence exceeds limit, save current part
        if current_tokens + sentence_tokens > max_tokens and current_part:
            parts.append(" ".join(current_part))
            
            # Start new part with overlap (last few sentences for context)
            overlap_sentences = []
            overlap_tokens = 0
            for s in reversed(current_part):
                s_tokens = count_tokens(s)
                if overlap_tokens + s_tokens <= OVERLAP_TOKENS:
                    overlap_sentences.insert(0, s)
                    overlap_tokens += s_tokens
                else:
                    break
            
            current_part = overlap_sentences + [sentence]
            current_tokens = overlap_tokens + sentence_tokens
        else:
            current_part.append(sentence)
            current_tokens += sentence_tokens
    
    # Add final part
    if current_part:
        parts.append(" ".join(current_part))
    
    return parts


def group_paragraphs(rows: List[Dict]) -> List[List[Dict]]:
    """
    Group paragraphs into chunks based on hierarchy.
    
    Groups are formed by:
    1. Starting with root paragraphs (depth 2, e.g., '2.18')
    2. Including all children up to ~10-15 items or until next root
    3. Merging sub-bullets into their immediate parent
    """
    if not rows:
        return []
    
    groups: List[List[Dict]] = []
    current_group: List[Dict] = []
    current_root: Optional[str] = None
    
    for row in rows:
        para = row['paragraph']
        if not para:
            # Skip rows without paragraph numbers
            continue
        
        parts = parse_paragraph_number(para)
        
        # Determine if this is a potential new root (depth 2)
        is_root_level = len(parts) == 2
        
        if is_root_level:
            # Save previous group if exists
            if current_group:
                groups.append(current_group)
            # Start new group
            current_group = [row]
            current_root = para
        elif current_root and is_parent_of(current_root, para):
            # Add to current group if child of current root
            current_group.append(row)
        else:
            # Not a child of current root - start new group
            if current_group:
                groups.append(current_group)
            current_group = [row]
            current_root = get_root_paragraph(para, depth=2)
    
    # Don't forget last group
    if current_group:
        groups.append(current_group)
    
    return groups


def merge_group_to_chunk(group: List[Dict]) -> Dict:
    """
    Merge a group of paragraphs into a single chunk.
    
    Returns dict with:
    - doc_id: e.g., "DAFI 21-101"
    - root_paragraph: e.g., "2.18"
    - child_paragraphs: list of all paragraph numbers
    - combined_text: merged text
    - source_refs: e.g., "DAFI 21-101 ¶2.18–2.18.11"
    - binding_key: e.g., "DAFI21-101:2.18"
    - compliance_tier: highest tier in group
    - page_range: e.g., "45-48"
    - token_count: accurate token count
    """
    if not group:
        return {}
    
    # Extract doc_id from first row's doc_reference
    # Format: "DAFI 21-101 | Chapter 2 | Paragraph 2.18 |"
    doc_ref = group[0].get('doc_reference', '')
    doc_id_match = re.match(r'^((?:DA)?FI\s+[\d\-]+)', doc_ref)
    doc_id = doc_id_match.group(1) if doc_id_match else "UNKNOWN"
    
    # Get root paragraph (first in group)
    root_para = group[0]['paragraph']
    
    # Collect all child paragraphs
    child_paras = [row['paragraph'] for row in group if row['paragraph']]
    
    # Merge text
    text_parts = []
    for row in group:
        para = row['paragraph']
        text = row['text'].strip()
        if text:
            # Optionally prefix with paragraph number for clarity
            text_parts.append(f"[{para}] {text}")
    
    combined_text = " ".join(text_parts)
    
    # Create source reference
    if len(child_paras) > 1:
        source_refs = f"{doc_id} ¶{child_paras[0]}–{child_paras[-1]}"
    else:
        source_refs = f"{doc_id} ¶{child_paras[0]}"
    
    # Create binding key (remove spaces from doc_id)
    binding_key = f"{doc_id.replace(' ', '')}:{root_para}"
    
    # Get highest compliance tier
    tiers = [row.get('compliance_tier', '') for row in group if row.get('compliance_tier')]
    compliance_tier = tiers[0] if tiers else ""
    
    # Get page range
    pages = [int(row.get('page_number', '0')) for row in group if row.get('page_number', '').isdigit()]
    if pages:
        page_range = f"{min(pages)}-{max(pages)}" if min(pages) != max(pages) else str(min(pages))
    else:
        page_range = ""
    
    # Count tokens
    token_count = count_tokens(combined_text)
    
    return {
        'doc_id': doc_id,
        'root_paragraph': root_para,
        'child_paragraphs': ','.join(child_paras),
        'combined_text': combined_text,
        'source_refs': source_refs,
        'binding_key': binding_key,
        'compliance_tier': compliance_tier,
        'page_range': page_range,
        'token_count': token_count,
    }


def split_oversized_chunk(chunk: Dict) -> List[Dict]:
    """
    Split chunk if it exceeds max token limit.
    
    Returns list of chunks, each under MAX_CHUNK_TOKENS.
    Appends _part1, _part2, etc. to binding_key and root_paragraph.
    """
    text = chunk['combined_text']
    token_count = chunk.get('token_count', count_tokens(text))
    
    if token_count <= MAX_CHUNK_TOKENS:
        return [chunk]
    
    # Split text at sentence boundaries
    text_parts = split_text_at_sentence(text, MAX_CHUNK_TOKENS)
    
    # Create separate chunks for each part
    result_chunks = []
    for i, part in enumerate(text_parts, start=1):
        chunk_copy = chunk.copy()
        chunk_copy['combined_text'] = part
        chunk_copy['token_count'] = count_tokens(part)
        chunk_copy['binding_key'] = f"{chunk['binding_key']}_part{i}"
        chunk_copy['root_paragraph'] = f"{chunk['root_paragraph']}_part{i}"
        result_chunks.append(chunk_copy)
    
    return result_chunks


def process_csv(input_path: Path, output_path: Path):
    """Read formatted CSV and produce chunked CSV."""
    print(f"Reading: {input_path}")
    
    # Read input CSV
    with open(input_path, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    
    print(f"Loaded {len(rows)} rows")
    
    # Group by document first (in case multiple docs in one file)
    docs = {}
    for row in rows:
        doc_ref = row.get('doc_reference', '')
        doc_id_match = re.match(r'^((?:DA)?FI\s+[\d\-]+)', doc_ref)
        doc_id = doc_id_match.group(1) if doc_id_match else "UNKNOWN"
        
        if doc_id not in docs:
            docs[doc_id] = []
        docs[doc_id].append(row)
    
    print(f"Found {len(docs)} document(s)")
    
    # Process each document
    all_chunks = []
    for doc_id, doc_rows in docs.items():
        print(f"Processing {doc_id}: {len(doc_rows)} paragraphs")
        
        # Group paragraphs
        groups = group_paragraphs(doc_rows)
        print(f"  Created {len(groups)} initial groups")
        
        # Merge groups into chunks
        for group in groups:
            chunk = merge_group_to_chunk(group)
            if chunk:
                # Split if oversized
                split_chunks = split_oversized_chunk(chunk)
                all_chunks.extend(split_chunks)
    
    print(f"Generated {len(all_chunks)} chunks total")
    
    # Calculate statistics
    token_counts = [c['token_count'] for c in all_chunks]
    avg_tokens = sum(token_counts) // len(token_counts) if token_counts else 0
    max_tokens = max(token_counts) if token_counts else 0
    
    print(f"Average tokens per chunk: {avg_tokens}")
    print(f"Max tokens in any chunk: {max_tokens}")
    
    # Write output CSV
    fieldnames = [
        'doc_id',
        'root_paragraph',
        'child_paragraphs',
        'combined_text',
        'source_refs',
        'binding_key',
        'compliance_tier',
        'page_range',
        'token_count',
    ]
    
    with open(output_path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_chunks)
    
    print(f"Saved: {output_path}")


def main():
    import argparse
    
    ap = argparse.ArgumentParser(description="Chunk AFI paragraphs for RAG embeddings")
    ap.add_argument("input_csv", help="Path to formatted CSV (with doc_reference, paragraph, text columns)")
    ap.add_argument("-o", "--output", help="Output path (default: afi_chunks.csv in same directory)")
    args = ap.parse_args()
    
    input_path = Path(args.input_csv)
    if not input_path.exists():
        raise SystemExit(f"Input file not found: {input_path}")
    
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = input_path.parent / "afi_chunks.csv"
    
    process_csv(input_path, output_path)
    print("\nDone!")


if __name__ == "__main__":
    main()
