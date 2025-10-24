

import sys
import os
import csv
import fitz  # PyMuPDF

SRC_DIR = r"C:\Users\krced\OneDrive\ASUS\Desktop\Project KRC\AFI SRC"
OUT_DIR = r"C:\Users\krced\OneDrive\ASUS\Desktop\Project KRC\TOOL KIT\DEEPSEEK\AFI CSV"
FORMATTED_CSV_DIR = os.path.join(OUT_DIR, "Formatted CSV")

def find_pdfs(root):
    pdfs = []
    for dirpath, _, filenames in os.walk(root):
        for f in filenames:
            if f.lower().endswith('.pdf'):
                pdfs.append(os.path.join(dirpath, f))
    return pdfs

def normalize_newlines(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n").strip()

def extract_pdf(pdf_path):
    doc = fitz.open(pdf_path)
    parts = []
    for i in range(len(doc)):
        page = doc.load_page(i)
        txt = page.get_text("text") or ""
        if not txt.strip():
            txt = page.get_text("blocks") or ""
        txt = normalize_newlines(txt)
        parts.append(f"\n\n=== Page {i+1} ===\n" + txt)
    doc.close()
    combined = "".join(parts).strip() + "\n"
    return combined

def process_pdf(pdf_path):
    base_name = os.path.splitext(os.path.basename(pdf_path))[0]
    txt_path = os.path.join(OUT_DIR, base_name + '_smart.txt')
    csv_path = os.path.join(OUT_DIR, base_name + '_smart.csv')
    formatted_csv_path = os.path.join(FORMATTED_CSV_DIR, base_name + '_formatted_v3.csv')
    formatted_txt_path = os.path.join(OUT_DIR, base_name + '_formatted_v3.txt')

    try:
        # Step 1: Extract text from PDF (internal logic)
        text = extract_pdf(pdf_path)
        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write(text)

        # Step 2: Parse TXT to CSV (external script)
        result = os.system(f".venv\\Scripts\\python parse_to_csv.py \"{txt_path}\" -o \"{csv_path}\"")
        if result != 0 or not os.path.exists(csv_path):
            print(f"ERROR: Failed to create CSV for {pdf_path}")
            return False

        # Step 3: Format CSV for embedding with extra columns
        with open(csv_path, encoding='utf-8') as f_in, open(formatted_csv_path, 'w', encoding='utf-8', newline='') as f_out:
            writer = csv.writer(f_out)
            writer.writerow(['doc_reference', 'chapter', 'paragraph', 'text', 'compliance_tier', 'page_number'])
            reader = csv.DictReader(f_in)
            for row in reader:
                afi_number = row.get('afi_number', '')
                ref = f"DAFI {afi_number} | Chapter {row['chapter']} | Paragraph {row['paragraph']} |"
                chapter = row['chapter']
                paragraph = row['paragraph']
                text = row['text']
                compliance_tier = row.get('compliance_tier', '')
                page_number = row.get('page_number', '')
                writer.writerow([ref, chapter, paragraph, text, compliance_tier, page_number])

        # Step 4: Create formatted TXT from formatted CSV
        with open(formatted_csv_path, encoding='utf-8') as f_csv, open(formatted_txt_path, 'w', encoding='utf-8') as f_txt:
            reader = csv.DictReader(f_csv)
            for row in reader:
                line = f"[Chapter {row['chapter']}] [Paragraph {row['paragraph']}] [Page {row.get('page_number','')}]\n{row['text']}\n\n"
                f_txt.write(line)

        print(f"Done! Output: {formatted_csv_path} and {formatted_txt_path}")
        return True
    except Exception as e:
        print(f"ERROR processing {pdf_path}: {e}")
        return False

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(FORMATTED_CSV_DIR, exist_ok=True)
    pdfs = find_pdfs(SRC_DIR)
    print(f"Found {len(pdfs)} PDFs to process.")
    failed = []
    for pdf_path in pdfs:
        print(f"Processing: {pdf_path}")
        success = process_pdf(pdf_path)
        if not success:
            failed.append(pdf_path)
    print("\nBatch complete.")
    if failed:
        print(f"{len(failed)} files failed:")
        for f in failed:
            print(f"  {f}")
    else:
        print("All files processed successfully.")

if __name__ == "__main__":
    main()
