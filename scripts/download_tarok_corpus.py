
from datasets import load_dataset
import pandas as pd
import os

dataset = load_dataset("seeksharp/tarok-nlp-corpus")

os.makedirs("data/external", exist_ok=True)

for split, data in dataset.items():
    df = data.to_pandas()

    output = f"data/external/tarok_{split}.csv"
    df.to_csv(output, index=False, encoding="utf-8-sig")

    print(f"\nSplit: {split}")
    print(f"Rows: {len(df)}")
    print(f"Columns: {list(df.columns)}")
    print(f"Saved: {output}")

    print("\nSample:")
    print(df.head(3).to_string())
