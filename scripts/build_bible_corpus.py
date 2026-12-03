"""Build a reference-aligned Tarok-English Bible corpus from the supplied VPL XML."""

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import sqlite3
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TAROK_ARCHIVE = ROOT / "raw_data" / "yer_vpl(tarokbible).zip"
ENGLISH_ARCHIVE = ROOT / "raw_data" / "eng-web_vpl(englishbible).zip"
STATE_PATH = DATA_DIR / ".bible_extraction_state.sqlite3"

SOURCES = {
    "tarok": {
        "archive": TAROK_ARCHIVE,
        "xml_member": "yer_vpl.xml",
        "text_member": "yer_vpl.txt",
        "source_ref": "raw_data/yer_vpl(tarokbible).zip!/yer_vpl.xml",
    },
    "english": {
        "archive": ENGLISH_ARCHIVE,
        "xml_member": "eng-web_vpl.xml",
        "text_member": "eng-web_vpl.txt",
        "source_ref": "raw_data/eng-web_vpl(englishbible).zip!/eng-web_vpl.xml",
    },
}
TXT_TO_XML_BOOK_CODES = {
    "tarok": {
        "1JO": "1JN",
        "2JO": "2JN",
        "EZE": "EZK",
        "JAM": "JAS",
        "PHI": "PHP",
    },
    "english": {
        "1JO": "1JN",
        "2JO": "2JN",
        "3JO": "3JN",
        "DNG": "DAG",
        "EZE": "EZK",
        "JAM": "JAS",
        "JOE": "JOL",
        "JOH": "JHN",
        "MAR": "MRK",
        "NAH": "NAM",
        "PHI": "PHP",
        "PSX": "PS2",
        "SOL": "SNG",
        "4ES": "2ES",
    },
}

OUTPUTS = {
    "parallel": DATA_DIR / "bible_parallel.csv",
    "review": DATA_DIR / "bible_review.csv",
    "report": DATA_DIR / "bible_extraction_report.md",
}

PARALLEL_FIELDS = [
    "id",
    "book",
    "chapter",
    "verse",
    "tarok",
    "english",
    "source_tarok",
    "source_english",
    "validation_status",
    "notes",
]
REVIEW_FIELDS = [
    "id",
    "issue_type",
    "source_side",
    "book",
    "chapter",
    "verse",
    "text",
    "source",
    "related_references",
    "validation_status",
    "notes",
]

BOOK_NAMES = {
    "GEN": "Genesis",
    "EXO": "Exodus",
    "LEV": "Leviticus",
    "NUM": "Numbers",
    "DEU": "Deuteronomy",
    "JOS": "Joshua",
    "JDG": "Judges",
    "RUT": "Ruth",
    "1SA": "1 Samuel",
    "2SA": "2 Samuel",
    "1KI": "1 Kings",
    "2KI": "2 Kings",
    "1CH": "1 Chronicles",
    "2CH": "2 Chronicles",
    "EZR": "Ezra",
    "NEH": "Nehemiah",
    "EST": "Esther",
    "JOB": "Job",
    "PSA": "Psalms",
    "PRO": "Proverbs",
    "ECC": "Ecclesiastes",
    "SNG": "Song of Solomon",
    "ISA": "Isaiah",
    "JER": "Jeremiah",
    "LAM": "Lamentations",
    "EZK": "Ezekiel",
    "DAN": "Daniel",
    "HOS": "Hosea",
    "JOL": "Joel",
    "AMO": "Amos",
    "OBA": "Obadiah",
    "JON": "Jonah",
    "MIC": "Micah",
    "NAM": "Nahum",
    "HAB": "Habakkuk",
    "ZEP": "Zephaniah",
    "HAG": "Haggai",
    "ZEC": "Zechariah",
    "MAL": "Malachi",
    "MAT": "Matthew",
    "MRK": "Mark",
    "LUK": "Luke",
    "JHN": "John",
    "ACT": "Acts",
    "ROM": "Romans",
    "1CO": "1 Corinthians",
    "2CO": "2 Corinthians",
    "GAL": "Galatians",
    "EPH": "Ephesians",
    "PHP": "Philippians",
    "COL": "Colossians",
    "1TH": "1 Thessalonians",
    "2TH": "2 Thessalonians",
    "1TI": "1 Timothy",
    "2TI": "2 Timothy",
    "TIT": "Titus",
    "PHM": "Philemon",
    "HEB": "Hebrews",
    "JAS": "James",
    "1PE": "1 Peter",
    "2PE": "2 Peter",
    "1JN": "1 John",
    "2JN": "2 John",
    "3JN": "3 John",
    "JUD": "Jude",
    "REV": "Revelation",
    "TOB": "Tobit",
    "JDT": "Judith",
    "ESG": "Greek Esther",
    "WIS": "Wisdom of Solomon",
    "SIR": "Sirach",
    "BAR": "Baruch",
    "DAG": "Daniel (Greek additions)",
    "MAN": "Prayer of Manasseh",
    "1ES": "1 Esdras",
    "2ES": "2 Esdras",
    "1MA": "1 Maccabees",
    "2MA": "2 Maccabees",
    "3MA": "3 Maccabees",
    "4MA": "4 Maccabees",
    "PS2": "Psalm 151",
}
BOOK_ORDER = {code: index for index, code in enumerate(BOOK_NAMES)}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source_file:
        for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def set_meta(connection: sqlite3.Connection, key: str, value: str) -> None:
    connection.execute(
        "INSERT INTO metadata(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def get_meta(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute(
        "SELECT value FROM metadata WHERE key = ?", (key,)
    ).fetchone()
    return row[0] if row else None


def initialize_state(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS source_verses (
            source TEXT NOT NULL,
            book_code TEXT NOT NULL,
            chapter TEXT NOT NULL,
            verse TEXT NOT NULL,
            text TEXT NOT NULL,
            PRIMARY KEY (source, book_code, chapter, verse)
        );
        CREATE INDEX IF NOT EXISTS source_book_idx
            ON source_verses(source, book_code);
        CREATE TABLE IF NOT EXISTS completed_books (
            book_code TEXT PRIMARY KEY,
            pair_count INTEGER NOT NULL,
            review_count INTEGER NOT NULL,
            completed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS processing_errors (
            book_code TEXT PRIMARY KEY,
            error_type TEXT NOT NULL,
            message TEXT NOT NULL,
            failed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS parallel_records (
            id TEXT PRIMARY KEY,
            book_code TEXT NOT NULL,
            book TEXT NOT NULL,
            chapter TEXT NOT NULL,
            verse TEXT NOT NULL,
            tarok TEXT NOT NULL,
            english TEXT NOT NULL,
            source_tarok TEXT NOT NULL,
            source_english TEXT NOT NULL,
            validation_status TEXT NOT NULL,
            notes TEXT NOT NULL,
            UNIQUE(book_code, chapter, verse)
        );
        CREATE TABLE IF NOT EXISTS review_records (
            id TEXT PRIMARY KEY,
            issue_type TEXT NOT NULL,
            source_side TEXT NOT NULL,
            book_code TEXT NOT NULL,
            book TEXT NOT NULL,
            chapter TEXT NOT NULL,
            verse TEXT NOT NULL,
            text TEXT NOT NULL,
            source TEXT NOT NULL,
            related_references TEXT NOT NULL,
            validation_status TEXT NOT NULL,
            notes TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ambiguity_groups (
            group_id TEXT PRIMARY KEY,
            book_code TEXT NOT NULL,
            details TEXT NOT NULL,
            tarok_references TEXT NOT NULL,
            english_references TEXT NOT NULL
        );
        """
    )
    connection.commit()


def import_source(
    connection: sqlite3.Connection, source_side: str
) -> int:
    config = SOURCES[source_side]
    archive_path = config["archive"]
    xml_member = config["xml_member"]
    count = 0
    batch = []

    try:
        connection.execute("BEGIN")
        with ZipFile(archive_path) as archive, archive.open(xml_member) as stream:
            for _, element in ET.iterparse(stream, events=("end",)):
                if element.tag.rsplit("}", 1)[-1] != "v":
                    continue
                book_code = element.attrib.get("b")
                chapter = element.attrib.get("c")
                verse = element.attrib.get("v")
                if not book_code or not chapter or not verse:
                    raise ValueError(
                        f"{source_side} verse is missing a reference attribute."
                    )
                if book_code not in BOOK_NAMES:
                    raise ValueError(
                        f"Unmapped book code {book_code!r} in {xml_member}."
                    )

                # The XML exports add a trailing separator space to each verse.
                text = "".join(element.itertext()).rstrip(" \t\r\n")
                batch.append((source_side, book_code, chapter, verse, text))
                count += 1
                if len(batch) >= 1000:
                    connection.executemany(
                        "INSERT INTO source_verses VALUES (?, ?, ?, ?, ?)",
                        batch,
                    )
                    batch.clear()
                element.clear()

        if batch:
            connection.executemany(
                "INSERT INTO source_verses VALUES (?, ?, ?, ?, ?)", batch
            )
        set_meta(connection, f"loaded_{source_side}", str(count))
        connection.commit()
    except Exception:
        connection.rollback()
        raise

    return count


def source_reference(
    source_side: str, book_code: str, chapter: str, verse: str
) -> str:
    return (
        f"{SOURCES[source_side]['source_ref']}"
        f"#{book_code}.{chapter}.{verse}"
    )


def record_id(book_name: str, chapter: str, verse: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", book_name.lower()).strip("-")
    verse_slug = re.sub(r"[^0-9a-z]+", "-", verse.lower()).strip("-")
    return f"{slug}-{chapter}-{verse_slug}"


def ref_label(source_side: str, book_code: str, chapter: str, verse: str) -> str:
    side = "Tarok" if source_side == "tarok" else "English"
    return f"{side}:{book_code} {chapter}:{verse}"


def find_ambiguity_groups(
    book_code: str,
    tarok_records: dict[tuple[str, str], str],
    english_records: dict[tuple[str, str], str],
) -> list[dict[str, object]]:
    groups = []
    tarok_keys = set(tarok_records)
    english_keys = set(english_records)

    for source_side, own_keys, other_keys in (
        ("tarok", tarok_keys - english_keys, english_keys),
        ("english", english_keys - tarok_keys, tarok_keys),
    ):
        for chapter, verse in sorted(own_keys, key=reference_sort_key):
            match = re.fullmatch(r"(\d+)-(\d+)", verse)
            if not match:
                continue
            start, end = map(int, match.groups())
            if end < start or end - start > 20:
                continue
            split_refs = {(chapter, str(number)) for number in range(start, end + 1)}
            if not split_refs.issubset(other_keys):
                continue

            tarok_refs = (
                [(chapter, verse)]
                if source_side == "tarok"
                else sorted(split_refs, key=reference_sort_key)
            )
            english_refs = (
                sorted(split_refs, key=reference_sort_key)
                if source_side == "tarok"
                else [(chapter, verse)]
            )
            group_id = (
                f"range-{book_code.lower()}-{chapter}-{start}-{end}"
            )
            groups.append(
                {
                    "group_id": group_id,
                    "book_code": book_code,
                    "details": (
                        "One edition combines this verse range while the other "
                        "edition splits it into separate verse references. "
                        "No automatic pairing was made."
                    ),
                    "tarok_refs": tarok_refs,
                    "english_refs": english_refs,
                }
            )

    if book_code == "ROM":
        tarok_refs = [("16", "26"), ("16", "27")]
        english_refs = [("14", "24"), ("14", "25"), ("14", "26")]
        if set(tarok_refs).issubset(tarok_keys) and set(english_refs).issubset(
            english_keys
        ):
            groups.append(
                {
                    "group_id": "numbering-romans-ending",
                    "book_code": book_code,
                    "details": (
                        "The editions place references near the Romans ending "
                        "under different chapter/verse numbers. This is a "
                        "possible numbering difference only; no text-based "
                        "pairing was made."
                    ),
                    "tarok_refs": tarok_refs,
                    "english_refs": english_refs,
                }
            )

    return groups


def reference_sort_key(reference: tuple[str, str]) -> tuple[int, int, str]:
    chapter, verse = reference
    first_verse = re.match(r"\d+", verse)
    return (
        int(chapter) if chapter.isdigit() else 0,
        int(first_verse.group()) if first_verse else 0,
        verse,
    )


def insert_review(
    connection: sqlite3.Connection,
    source_side: str,
    book_code: str,
    chapter: str,
    verse: str,
    text: str,
    issue_type: str,
    related_references: str = "",
    notes: str = "",
) -> None:
    book_name = BOOK_NAMES[book_code]
    identifier = (
        f"{source_side}-{record_id(book_name, chapter, verse)}"
    )
    connection.execute(
        """
        INSERT INTO review_records
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            identifier,
            issue_type,
            source_side,
            book_code,
            book_name,
            chapter,
            verse,
            text,
            source_reference(source_side, book_code, chapter, verse),
            related_references,
            "needs_manual_review",
            notes,
        ),
    )


def process_book(connection: sqlite3.Connection, book_code: str) -> tuple[int, int]:
    records = {}
    for source_side in ("tarok", "english"):
        records[source_side] = {
            (row["chapter"], row["verse"]): row["text"]
            for row in connection.execute(
                """
                SELECT chapter, verse, text
                FROM source_verses
                WHERE source = ? AND book_code = ?
                """,
                (source_side, book_code),
            )
        }

    tarok_records = records["tarok"]
    english_records = records["english"]
    book_name = BOOK_NAMES[book_code]
    matched_refs = {
        reference
        for reference in tarok_records.keys() & english_records.keys()
        if tarok_records[reference] and english_records[reference]
    }
    ambiguity_map = {}
    groups = find_ambiguity_groups(
        book_code, tarok_records, english_records
    )

    connection.execute("BEGIN")
    for group in groups:
        tarok_refs = group["tarok_refs"]
        english_refs = group["english_refs"]
        connection.execute(
            """
            INSERT OR IGNORE INTO ambiguity_groups
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                group["group_id"],
                book_code,
                group["details"],
                json.dumps(tarok_refs, ensure_ascii=False),
                json.dumps(english_refs, ensure_ascii=False),
            ),
        )
        related = [
            ref_label("tarok", book_code, chapter, verse)
            for chapter, verse in tarok_refs
        ] + [
            ref_label("english", book_code, chapter, verse)
            for chapter, verse in english_refs
        ]
        related_json = json.dumps(related, ensure_ascii=False)
        for reference in tarok_refs:
            ambiguity_map[("tarok", reference)] = (
                related_json,
                group["details"],
            )
        for reference in english_refs:
            ambiguity_map[("english", reference)] = (
                related_json,
                group["details"],
            )

    pair_count = 0
    review_count = 0
    try:
        connection.execute(
            "DELETE FROM review_records "
            "WHERE book_code = ? AND issue_type = 'book_processing_error'",
            (book_code,),
        )
        connection.execute(
            "DELETE FROM processing_errors WHERE book_code = ?", (book_code,)
        )
        for chapter, verse in sorted(matched_refs, key=reference_sort_key):
            identifier = record_id(book_name, chapter, verse)
            connection.execute(
                """
                INSERT INTO parallel_records
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    identifier,
                    book_code,
                    book_name,
                    chapter,
                    verse,
                    tarok_records[(chapter, verse)],
                    english_records[(chapter, verse)],
                    source_reference("tarok", book_code, chapter, verse),
                    source_reference("english", book_code, chapter, verse),
                    "extracted",
                    "Matched on identical standardized book, chapter, and "
                    "verse reference; source text was not rewritten.",
                ),
            )
            pair_count += 1

        for source_side, own, other in (
            ("tarok", tarok_records, english_records),
            ("english", english_records, tarok_records),
        ):
            for chapter, verse in sorted(
                own.keys() - matched_refs, key=reference_sort_key
            ):
                text = own[(chapter, verse)]
                ref = (chapter, verse)
                if not text:
                    issue_type = "empty_source_text"
                    related = ""
                    notes = (
                        "The source XML contains this reference but its verse "
                        "text is empty."
                    )
                elif ref in other and not other[ref]:
                    issue_type = "counterpart_empty_text"
                    related = ""
                    notes = (
                        "The other edition has the same reference but no "
                        "verse text; no pair was created."
                    )
                elif (source_side, ref) in ambiguity_map:
                    issue_type = "ambiguous_reference_numbering"
                    related, notes = ambiguity_map[(source_side, ref)]
                else:
                    issue_type = f"unmatched_{source_side}"
                    related = ""
                    notes = (
                        "No non-empty verse with this exact book, chapter, "
                        "and verse reference exists in the other edition."
                    )

                insert_review(
                    connection,
                    source_side,
                    book_code,
                    chapter,
                    verse,
                    text,
                    issue_type,
                    related,
                    notes,
                )
                review_count += 1

        connection.execute(
            """
            INSERT INTO completed_books
            VALUES (?, ?, ?, ?)
            """,
            (
                book_code,
                pair_count,
                review_count,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise

    return pair_count, review_count


def record_book_failure(
    connection: sqlite3.Connection, book_code: str, error: Exception
) -> None:
    message = f"{type(error).__name__}: {error}"
    connection.execute("BEGIN")
    try:
        connection.execute(
            "DELETE FROM review_records "
            "WHERE book_code = ? AND issue_type = 'book_processing_error'",
            (book_code,),
        )
        connection.execute(
            """
            INSERT INTO processing_errors
            VALUES (?, ?, ?, ?)
            ON CONFLICT(book_code) DO UPDATE SET
                error_type = excluded.error_type,
                message = excluded.message,
                failed_at = excluded.failed_at
            """,
            (
                book_code,
                type(error).__name__,
                str(error),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        for source_side in ("tarok", "english"):
            for row in connection.execute(
                """
                SELECT chapter, verse, text
                FROM source_verses
                WHERE source = ? AND book_code = ?
                """,
                (source_side, book_code),
            ):
                insert_review(
                    connection,
                    source_side,
                    book_code,
                    row["chapter"],
                    row["verse"],
                    row["text"],
                    "book_processing_error",
                    "",
                    "Book processing failed and will be retried on the next run. "
                    + message,
                )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def load_text_export(
    source_side: str, wanted: set[tuple[str, str, str]]
) -> dict[tuple[str, str, str], str]:
    config = SOURCES[source_side]
    found = {}
    with ZipFile(config["archive"]) as archive:
        with archive.open(config["text_member"]) as binary_stream:
            text_stream = io.TextIOWrapper(binary_stream, encoding="utf-8-sig")
            for line in text_stream:
                parts = line.rstrip("\r\n").split(maxsplit=2)
                if len(parts) != 3:
                    continue
                reference = re.fullmatch(
                    r"(\d+):(\d+(?:-\d+)?)", parts[1]
                )
                if not reference:
                    continue
                book_code = TXT_TO_XML_BOOK_CODES[source_side].get(
                    parts[0], parts[0]
                )
                key = (book_code, reference.group(1), reference.group(2))
                if key in wanted:
                    found[key] = parts[2].rstrip(" \t\r\n")
                    if len(found) == len(wanted):
                        break
    return found


def run_quality_checks(connection: sqlite3.Connection) -> dict[str, object]:
    connection.execute("BEGIN")
    connection.execute(
        "DELETE FROM review_records WHERE issue_type = 'source_export_mismatch'"
    )
    connection.execute(
        """
        UPDATE parallel_records
        SET validation_status = 'extracted',
            notes = ?
        WHERE validation_status = 'needs_manual_review'
          AND notes LIKE 'XML text did not exactly match%'
        """,
        (
            "Matched on identical standardized book, chapter, and verse "
            "reference; source text was not rewritten.",
        ),
    )
    connection.commit()

    pairs_by_book = defaultdict(list)
    for row in connection.execute(
        "SELECT id, book_code FROM parallel_records"
    ):
        pairs_by_book[row["book_code"]].append(row["id"])

    if sum(map(len, pairs_by_book.values())) < 50:
        raise ValueError("Fewer than 50 exact-reference verse pairs exist.")

    chooser = random.Random(20261203)
    selected_ids = []
    for book_code in sorted(
        pairs_by_book, key=lambda code: BOOK_ORDER[code]
    ):
        selected_ids.append(chooser.choice(pairs_by_book[book_code]))
    selected_set = set(selected_ids)
    remaining = [
        identifier
        for identifiers in pairs_by_book.values()
        for identifier in identifiers
        if identifier not in selected_set
    ]
    selected_ids.extend(chooser.sample(remaining, 50 - len(selected_ids)))

    sample_rows = []
    wanted = {"tarok": set(), "english": set()}
    for identifier in selected_ids:
        row = connection.execute(
            """
            SELECT book_code, chapter, verse
            FROM parallel_records WHERE id = ?
            """,
            (identifier,),
        ).fetchone()
        for side in wanted:
            wanted[side].add((row["book_code"], row["chapter"], row["verse"]))
        sample_rows.append(row)

    exported = {
        side: load_text_export(side, references)
        for side, references in wanted.items()
    }
    mismatches = []
    for row in sample_rows:
        key = (row["book_code"], row["chapter"], row["verse"])
        stored = connection.execute(
            """
            SELECT tarok, english FROM parallel_records
            WHERE book_code = ? AND chapter = ? AND verse = ?
            """,
            key,
        ).fetchone()
        for side, column in (("tarok", "tarok"), ("english", "english")):
            text_export = exported[side].get(key)
            if text_export is None or text_export != stored[column]:
                mismatches.append((side, key, text_export))

    if mismatches:
        connection.execute("BEGIN")
        try:
            for side, (book_code, chapter, verse), text_export in mismatches:
                row = connection.execute(
                    """
                    SELECT tarok, english FROM parallel_records
                    WHERE book_code = ? AND chapter = ? AND verse = ?
                    """,
                    (book_code, chapter, verse),
                ).fetchone()
                notes = (
                    "XML text did not exactly match the same archive's TXT "
                    "export after trimming export-boundary whitespace."
                )
                if text_export is None:
                    notes += " The referenced verse was absent from the TXT export."
                insert_review(
                    connection,
                    side,
                    book_code,
                    chapter,
                    verse,
                    row[side],
                    "source_export_mismatch",
                    "",
                    notes,
                )
                connection.execute(
                    """
                    UPDATE parallel_records
                    SET validation_status = 'needs_manual_review', notes = ?
                    WHERE book_code = ? AND chapter = ? AND verse = ?
                    """,
                    (notes, book_code, chapter, verse),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    references = [
        f"{row['book_code']} {row['chapter']}:{row['verse']}"
        for row in sample_rows
    ]
    return {
        "sample_size": len(sample_rows),
        "sample_books": len(pairs_by_book),
        "passed_text_comparisons": len(sample_rows) * 2 - len(mismatches),
        "total_text_comparisons": len(sample_rows) * 2,
        "mismatches": mismatches,
        "references": references,
    }


def source_statistics(
    connection: sqlite3.Connection, source_side: str
) -> dict[str, object]:
    row = connection.execute(
        """
        SELECT COUNT(*), COUNT(DISTINCT book_code),
               COUNT(DISTINCT book_code || ':' || chapter),
               SUM(CASE WHEN text = '' THEN 1 ELSE 0 END)
        FROM source_verses WHERE source = ?
        """,
        (source_side,),
    ).fetchone()
    book_codes = {
        item[0]
        for item in connection.execute(
            "SELECT DISTINCT book_code FROM source_verses WHERE source = ?",
            (source_side,),
        )
    }
    return {
        "verses": row[0],
        "books": row[1],
        "chapters": row[2],
        "empty": row[3] or 0,
        "book_codes": book_codes,
    }


def format_reference_list(rows: list[tuple[str, str]]) -> str:
    return ", ".join(f"{chapter}:{verse}" for chapter, verse in rows)


def build_report(
    connection: sqlite3.Connection, qc: dict[str, object]
) -> str:
    tarok_stats = source_statistics(connection, "tarok")
    english_stats = source_statistics(connection, "english")
    matched_pairs = connection.execute(
        "SELECT COUNT(*) FROM parallel_records"
    ).fetchone()[0]
    matched_books = connection.execute(
        "SELECT COUNT(DISTINCT book_code) FROM parallel_records"
    ).fetchone()[0]
    tarok_unmatched = tarok_stats["verses"] - matched_pairs
    english_unmatched = english_stats["verses"] - matched_pairs
    ambiguous_groups = list(
        connection.execute(
            """
            SELECT group_id, book_code, details,
                   tarok_references, english_references
            FROM ambiguity_groups
            ORDER BY book_code, group_id
            """
        )
    )
    issue_counts = dict(
        connection.execute(
            "SELECT issue_type, COUNT(*) FROM review_records GROUP BY issue_type"
        )
    )
    books_completed = connection.execute(
        "SELECT COUNT(*) FROM completed_books"
    ).fetchone()[0]
    failed_books = list(
        connection.execute(
            "SELECT book_code, error_type, message FROM processing_errors "
            "ORDER BY book_code"
        )
    )
    empty_english_refs = [
        f"{row['book_code']} {row['chapter']}:{row['verse']}"
        for row in connection.execute(
            """
            SELECT book_code, chapter, verse
            FROM source_verses
            WHERE source = 'english' AND text = ''
            ORDER BY book_code, CAST(chapter AS INTEGER), CAST(verse AS INTEGER)
            """
        )
    ]
    english_only_codes = sorted(
        english_stats["book_codes"] - tarok_stats["book_codes"],
        key=lambda code: BOOK_ORDER[code],
    )
    tarok_only_codes = sorted(
        tarok_stats["book_codes"] - english_stats["book_codes"],
        key=lambda code: BOOK_ORDER[code],
    )
    extra_english_books = ", ".join(
        BOOK_NAMES[code] for code in english_only_codes
    )
    tarok_only_books = (
        ", ".join(BOOK_NAMES[code] for code in tarok_only_codes) or "None"
    )
    ambiguous_lines = "\n".join(
        (
            f"- **{BOOK_NAMES[row['book_code']]}** "
            f"(Tarok `{format_reference_list(json.loads(row['tarok_references']))}`; "
            f"English `{format_reference_list(json.loads(row['english_references']))}`): "
            f"{row['details']}"
        )
        for row in ambiguous_groups
    ) or "- None detected."
    qc_refs = ", ".join(f"`{reference}`" for reference in qc["references"])
    mismatch_total = len(qc["mismatches"])

    return f"""# Tarok–English Bible Parallel Corpus Extraction Report

Generated: {datetime.now(timezone.utc).isoformat()}

## Sources and extraction

- **Tarok:** `raw_data/yer_vpl(tarokbible).zip`, XML member `yer_vpl.xml`; Tarok Bible, copyright © 2024 Luke Initiative for Scripture Translation; contributor The Seed Company. Licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- **English:** `raw_data/eng-web_vpl(englishbible).zip`, XML member `eng-web_vpl.xml`; World English Bible, 2020 stable text edition, public domain (the source notes that “World English Bible” is a trademark of eBible.org).
- Both XML files use verse elements with explicit `b`, `c`, and `v` attributes and contain Bible text only. Their companion TXT exports use `BOOK CHAPTER:VERSE text` records.
- XML text is retained without Unicode normalization or internal punctuation/spacing edits. The single trailing separator whitespace used by these XML exports is omitted from CSV fields. Source exports state that paragraph breaks, introductions, notes, and noncanonical section titles have already been removed.
- Source verses are streamed into a SQLite state file and matched one book at a time. Per-book completion is committed in `{STATE_PATH.name}` so an interrupted run can resume. Raw archives are read in place and never extracted over or modified.
- The output includes Tarok text under CC BY-SA 4.0; retain this attribution and license when redistributing the corpus.

## Extraction totals

| Measure | Tarok | English |
|---|---:|---:|
| Books found | {tarok_stats['books']} | {english_stats['books']} |
| Chapters extracted | {tarok_stats['chapters']} | {english_stats['chapters']} |
| Verse records extracted | {tarok_stats['verses']} | {english_stats['verses']} |
| Empty verse-text records | {tarok_stats['empty']} | {english_stats['empty']} |

- Books completed: {books_completed}/{len(tarok_stats['book_codes'] | english_stats['book_codes'])}
- Failed books currently awaiting retry: {len(failed_books)}.
- Exact-reference pairs exported: **{matched_pairs}** across {matched_books} books.
- Unmatched Tarok verse records: **{tarok_unmatched}**.
- Unmatched English verse records: **{english_unmatched}**.
- Ambiguous numbering groups: **{len(ambiguous_groups)}** ({issue_counts.get('ambiguous_reference_numbering', 0)} source records flagged).
- Review rows by issue: {', '.join(f'`{kind}` {count}' for kind, count in sorted(issue_counts.items())) or 'none'}.

## Book and numbering differences

- The Tarok edition has {len(tarok_stats['book_codes'])} books; all are also present in the English source using the same standard book codes. The English edition has {len(english_only_codes)} additional books: {extra_english_books}.
- Tarok-only book codes: {tarok_only_books}.
- References are matched only when standardized book code, chapter, and verse key are identical and both texts are non-empty. No text-similarity or generated-translation matching is used.
- Detected numbering ambiguities:
{ambiguous_lines}
- The English source contains {english_stats['empty']} empty verse-text records: {', '.join(f'`{reference}`' for reference in empty_english_refs) or 'none'}. These are retained in the review CSV, not emitted as pairs.

## Quality control

- **{qc['sample_size']}** matched references were sampled deterministically across **{qc['sample_books']}** books (seed `20261203`).
- For each sampled reference, extracted XML text was compared exactly with the corresponding TXT export from the same source archive, after removing export-boundary whitespace: **{qc['passed_text_comparisons']}/{qc['total_text_comparisons']}** text comparisons passed; mismatches: **{mismatch_total}**.
- Sampled references: {qc_refs}
- This is an automated source-export integrity check, not human or fluent-speaker verification. All automatically matched rows use `validation_status=extracted`; no records are marked human-verified.
- Exact reference uniqueness is enforced by database keys and checked before CSV export. Combined/split references and the Romans numbering difference are kept in `bible_review.csv` without forced pairing.

## Problems and limitations

- XML parsing failures, missing reference attributes, duplicate source keys, and unmapped book codes: **0**.
- Per-book processing failures: {len(failed_books)}{': ' + '; '.join(f"{BOOK_NAMES[row['book_code']]} ({row['error_type']}: {row['message']})" for row in failed_books) if failed_books else ' (none)'}.
- The source exports do not include paragraph boundaries, so paragraph structure cannot be reconstructed from these files.
- Exact reference agreement is a strong alignment key but does not constitute a human semantic review of every translation pair.
"""


def write_csv_atomically(
    path: Path, fields: list[str], rows
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=".bible-output-",
            suffix=".tmp",
            delete=False,
        ) as output:
            temp_path = Path(output.name)
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temp_path, path)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()


def export_outputs(
    connection: sqlite3.Connection, qc: dict[str, object]
) -> None:
    parallel_rows = (
        dict(row)
        for row in connection.execute(
            """
            SELECT id, book, chapter, verse, tarok, english,
                   source_tarok, source_english, validation_status, notes
            FROM parallel_records
            ORDER BY book_code, CAST(chapter AS INTEGER),
                     CAST(verse AS INTEGER), verse
            """
        )
    )
    write_csv_atomically(
        OUTPUTS["parallel"], PARALLEL_FIELDS, parallel_rows
    )

    review_rows = (
        dict(row)
        for row in connection.execute(
            """
            SELECT id, issue_type, source_side, book, chapter, verse, text,
                   source, related_references, validation_status, notes
            FROM review_records
            ORDER BY book_code, CAST(chapter AS INTEGER),
                     CAST(verse AS INTEGER), source_side, id
            """
        )
    )
    write_csv_atomically(OUTPUTS["review"], REVIEW_FIELDS, review_rows)

    report = build_report(connection, qc)
    write_text_atomically(OUTPUTS["report"], report)
    for key, path in OUTPUTS.items():
        set_meta(connection, f"output_sha256_{key}", sha256_file(path))
    connection.commit()


def write_text_atomically(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=".bible-report-",
            suffix=".tmp",
            delete=False,
        ) as output:
            temp_path = Path(output.name)
            output.write(text)
        os.replace(temp_path, path)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()


def ensure_safe_outputs(connection: sqlite3.Connection | None) -> None:
    state_exists = STATE_PATH.exists()
    for key, path in OUTPUTS.items():
        if not path.exists():
            continue
        if not state_exists or connection is None:
            raise FileExistsError(
                f"Refusing to overwrite existing output: {path}"
            )
        expected_hash = get_meta(connection, f"output_sha256_{key}")
        if not expected_hash or sha256_file(path) != expected_hash:
            raise FileExistsError(
                f"Existing output differs from the last generated version: "
                f"{path}. Preserve or review it before rebuilding."
            )


def load_or_create_state() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    state_preexisted = STATE_PATH.exists()
    connection = sqlite3.connect(STATE_PATH)
    connection.row_factory = sqlite3.Row
    initialize_state(connection)
    ensure_safe_outputs(connection)

    for source_side, config in SOURCES.items():
        archive_path = config["archive"]
        if not archive_path.is_file():
            raise FileNotFoundError(f"Bible archive not found: {archive_path}")
        actual_hash = sha256_file(archive_path)
        hash_key = f"source_sha256_{source_side}"
        previous_hash = get_meta(connection, hash_key)
        if previous_hash and previous_hash != actual_hash:
            raise ValueError(
                f"{archive_path.name} changed since the saved extraction "
                "state was created; refusing to mix source versions."
            )
        if not previous_hash:
            set_meta(connection, hash_key, actual_hash)
            connection.commit()

        if get_meta(connection, f"loaded_{source_side}") is None:
            count = import_source(connection, source_side)
            print(f"Imported {count} {source_side} verse records.")

    if not state_preexisted and any(path.exists() for path in OUTPUTS.values()):
        raise FileExistsError(
            "An output appeared while initializing state; no outputs were "
            "overwritten."
        )
    return connection


def show_status() -> int:
    if not STATE_PATH.exists():
        print("No saved Bible extraction state exists yet.")
        return 0
    connection = sqlite3.connect(STATE_PATH)
    try:
        completed = connection.execute(
            "SELECT COUNT(*) FROM completed_books"
        ).fetchone()[0]
        total_books = connection.execute(
            "SELECT COUNT(DISTINCT book_code) FROM source_verses"
        ).fetchone()[0]
        pair_count = connection.execute(
            "SELECT COUNT(*) FROM parallel_records"
        ).fetchone()[0]
        review_count = connection.execute(
            "SELECT COUNT(*) FROM review_records"
        ).fetchone()[0]
        failed_count = connection.execute(
            "SELECT COUNT(*) FROM processing_errors"
        ).fetchone()[0]
        print(
            f"Completed books: {completed}/{total_books}; "
            f"pairs: {pair_count}; review rows: {review_count}; "
            f"failed books: {failed_count}"
        )
    finally:
        connection.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--status",
        action="store_true",
        help="show resumable progress without running extraction",
    )
    args = parser.parse_args()
    if args.status:
        return show_status()

    connection = load_or_create_state()
    try:
        book_codes = {
            row[0]
            for row in connection.execute(
                "SELECT DISTINCT book_code FROM source_verses"
            )
        }
        ordered_books = sorted(book_codes, key=lambda code: BOOK_ORDER[code])
        completed = {
            row[0]
            for row in connection.execute("SELECT book_code FROM completed_books")
        }
        processing_failed = False
        for index, book_code in enumerate(ordered_books, start=1):
            if book_code in completed:
                continue
            try:
                pairs, review_rows = process_book(connection, book_code)
            except (sqlite3.Error, ValueError, KeyError, ET.ParseError) as error:
                record_book_failure(connection, book_code, error)
                processing_failed = True
                print(
                    f"[{index}/{len(ordered_books)}] FAILED "
                    f"{BOOK_NAMES[book_code]}: {type(error).__name__}: {error}"
                )
                continue
            print(
                f"[{index}/{len(ordered_books)}] {BOOK_NAMES[book_code]}: "
                f"{pairs} pairs, {review_rows} review rows"
            )

        qc = run_quality_checks(connection)
        export_outputs(connection, qc)
        print(
            f"Created {OUTPUTS['parallel'].relative_to(ROOT)} "
            f"({connection.execute('SELECT COUNT(*) FROM parallel_records').fetchone()[0]} pairs), "
            f"{OUTPUTS['review'].relative_to(ROOT)} and "
            f"{OUTPUTS['report'].relative_to(ROOT)}."
        )
        return 1 if processing_failed else 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
