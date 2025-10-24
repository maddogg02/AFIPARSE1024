"""
Batch process all formatted CSVs to create chunked versions.

Reads all *_formatted_v3.csv files from Formatted CSV folder
and produces chunked versions in Chunk CSV folder.
"""

import os
import sys
from pathlib import Path

# Import the chunking logic
sys.path.insert(0, str(Path(__file__).parent))
from chunk_paragraphs import process_csv

# Directories
FORMATTED_DIR = r"C:\Users\krced\OneDrive\ASUS\Desktop\Project KRC\TOOL KIT\DEEPSEEK\AFI CSV\Formatted CSV"
CHUNK_DIR = r"C:\Users\krced\OneDrive\ASUS\Desktop\Project KRC\TOOL KIT\DEEPSEEK\AFI CSV\Chunk CSV"


def main():
    # Ensure output directory exists
    os.makedirs(CHUNK_DIR, exist_ok=True)
    
    # Find all formatted CSV files
    formatted_dir = Path(FORMATTED_DIR)
    csv_files = list(formatted_dir.glob("*_formatted_v3.csv"))
    
    print(f"Found {len(csv_files)} formatted CSV files to process.")
    print()
    
    failed = []
    
    for csv_file in csv_files:
        try:
            # Create output filename
            output_name = csv_file.stem.replace("_formatted_v3", "_chunks") + ".csv"
            output_path = Path(CHUNK_DIR) / output_name
            
            print(f"Processing: {csv_file.name}")
            process_csv(csv_file, output_path)
            print()
            
        except Exception as e:
            print(f"ERROR processing {csv_file.name}: {e}")
            failed.append(str(csv_file))
            print()
    
    print("\nBatch complete.")
    if failed:
        print(f"{len(failed)} files failed:")
        for f in failed:
            print(f"  {f}")


if __name__ == "__main__":
    main()
