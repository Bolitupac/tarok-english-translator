"""Export PDF text blocks for manual linguistic classification.

This script deliberately does not infer whether text is a sentence, a headword,
a definition, or a grammar note. Every exported block needs review.
"""

import argparse
import csv
import re
import sys
from pathlib import Path
from typing import Any

import pymupdf


ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = ROOT / "raw_data" / "tarok_dictionary.pdf"
REVIEW_PATH = ROOT / "data" / "review_candidates.csv"
LOG_PATH = ROOT / "data" / "extraction_log.csv"
BATCH_SIZE = 15
SOURCE = "Tarok-English Dictionary"
REVIEW_REASON = (
    "Raw PDF text block only; no linguistic type or sentence pairing inferred. "
    "Inspect the original page before moving content to a structured output."
)
REVIEW_FIELDS = [
    "id",
    "raw_block_text",
    "source",
    "printed_page",
    "pdf_page",
    "validation_status",
    "review_reason",
]
LOG_FIELDS = [
    "batch_id",
    "first_pdf_page",
    "last_pdf_page",
    "pdf_pages_attempted",
    "pdf_pages_completed",
    "failed_pages",
    "candidate_blocks",
    "notes",
]


def is_bold(span: dict[str, Any]) -> bool:
    font = span.get("font", "").lower()
    return "bold" in font or bool(span.get("flags", 0) & 16)


def block_text(block: dict[str, Any]) -> str:
    lines = block.get("lines", [])
    return " ".join(
        "".join(span["text"] for span in line.get("spans", []))
        for line in lines
    ).strip()


def printed_page_number(page: pymupdf.Page) -> str:
    page_height = page.rect.height
    footer_numbers = []
    for block in page.get_text("dict")["blocks"]:
        _, y0, _, _ = block.get("bbox", (0, 0, 0, 0))
        spans = [
            span
            for line in block.get("lines", [])
            for span in line.get("spans", [])
        ]
        text = block_text(block)
        if (
            spans
            and y0 > page_height * 0.4
            and all(9 <= span.get("size", 0) <= 11 for span in spans)
            and all(is_bold(span) for span in spans)
            and re.fullmatch(r"(?:\d{1,3}|[ivxlcdm]+)", text, re.IGNORECASE)
        ):
            footer_numbers.append((y0, text))
    return max(footer_numbers)[1] if footer_numbers else ""


def candidates_for_page(
    page: pymupdf.Page, pdf_page_number: int
) -> list[dict[str, str]]:
    page_dict = page.get_text("dict")
    printed_page = printed_page_number(page)
    candidates = []

    for block_number, block in enumerate(page_dict["blocks"], start=1):
        lines = block.get("lines")
        if not lines:
            continue
        text = block_text(block)
        if not text or not any(character.isalpha() for character in text):
            continue

        candidates.append(
            {
                "id": f"review-p{pdf_page_number:03d}-b{block_number:02d}",
                "raw_block_text": text,
                "source": SOURCE,
                "printed_page": printed_page,
                "pdf_page": str(pdf_page_number),
                "validation_status": "needs_manual_review",
                "review_reason": REVIEW_REASON,
            }
        )

    return candidates


def process_document(
    pdf_path: Path, first_page: int, last_page: int
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[str]]:
    review_rows: list[dict[str, str]] = []
    log_rows: list[dict[str, str]] = []
    failures: list[str] = []

    with pymupdf.open(pdf_path) as document:
        if first_page < 1 or last_page > len(document) or first_page > last_page:
            raise ValueError(
                f"Page range {first_page}-{last_page} is outside the "
                f"document's 1-{len(document)} page range."
            )

        for batch_number, batch_start in enumerate(
            range(first_page, last_page + 1, BATCH_SIZE), start=1
        ):
            batch_end = min(batch_start + BATCH_SIZE - 1, last_page)
            completed_pages = []
            batch_failures = []
            candidate_count = 0

            for pdf_page_number in range(batch_start, batch_end + 1):
                try:
                    page_candidates = candidates_for_page(
                        document[pdf_page_number - 1], pdf_page_number
                    )
                except Exception as error:
                    failure = (
                        f"{pdf_page_number}: {type(error).__name__}: {error}"
                    )
                    batch_failures.append(failure)
                    failures.append(failure)
                    continue

                review_rows.extend(page_candidates)
                candidate_count += len(page_candidates)
                completed_pages.append(str(pdf_page_number))

            log_rows.append(
                {
                    "batch_id": f"batch-{batch_number:03d}",
                    "first_pdf_page": str(batch_start),
                    "last_pdf_page": str(batch_end),
                    "pdf_pages_attempted": str(batch_end - batch_start + 1),
                    "pdf_pages_completed": ",".join(completed_pages),
                    "failed_pages": "; ".join(batch_failures),
                    "candidate_blocks": str(candidate_count),
                    "notes": (
                        "Blocks are raw PDF text only; no linguistic "
                        "classification or record promotion was performed. "
                        "All require source review."
                        + (
                            " User-approved pilot sample is on PDF pages 37-39; "
                            "accepted rows remain in sentence_pairs.csv."
                            if batch_start <= 39 and batch_end >= 37
                            else ""
                        )
                    ),
                }
            )

    return review_rows, log_rows, failures


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--end-page", type=int)
    args = parser.parse_args()

    if not PDF_PATH.is_file():
        raise FileNotFoundError(f"Dictionary not found: {PDF_PATH}")

    with pymupdf.open(PDF_PATH) as document:
        last_page = (
            args.end_page if args.end_page is not None else len(document)
        )

    review_rows, log_rows, failures = process_document(
        PDF_PATH, args.start_page, last_page
    )
    write_csv(REVIEW_PATH, REVIEW_FIELDS, review_rows)
    write_csv(LOG_PATH, LOG_FIELDS, log_rows)

    completed = sum(int(row["pdf_pages_attempted"]) for row in log_rows) - len(
        failures
    )
    print(f"Pages completed: {completed}/{last_page - args.start_page + 1}")
    print(f"Pages failed: {len(failures)}")
    print(f"Raw text blocks retained for review: {len(review_rows)}")
    print(f"Review candidates: {REVIEW_PATH.relative_to(ROOT)}")
    print(f"Processing log: {LOG_PATH.relative_to(ROOT)}")
    for failure in failures:
        print(f"FAILED: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
