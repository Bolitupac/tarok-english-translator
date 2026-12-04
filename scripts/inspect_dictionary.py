
import pymupdf

PDF_PATH = "raw_data/tarok_dictionary.pdf"

doc = pymupdf.open(PDF_PATH)

print(f"Total pages: {len(doc)}")

# Printed page 26 corresponds to PDF page 37.
page = doc[36]

print("\n--- EXTRACTED TEXT ---\n")
print(page.get_text("text"))

print("\n--- TEXT BLOCKS ---\n")

for block in page.get_text("dict")["blocks"]:
    for line in block.get("lines", []):
        for span in line["spans"]:
            print({
                "text": span["text"],
                "font": span["font"],
                "size": span["size"],
                "flags": span["flags"]
            })
