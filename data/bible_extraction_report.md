# Tarok–English Bible Parallel Corpus Extraction Report

Generated: 2026-12-03T21:16:54.327608+00:00

## Sources and extraction

- **Tarok:** `raw_data/yer_vpl(tarokbible).zip`, XML member `yer_vpl.xml`; Tarok Bible, copyright © 2024 Luke Initiative for Scripture Translation; contributor The Seed Company. Licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- **English:** `raw_data/eng-web_vpl(englishbible).zip`, XML member `eng-web_vpl.xml`; World English Bible, 2020 stable text edition, public domain (the source notes that “World English Bible” is a trademark of eBible.org).
- Both XML files use verse elements with explicit `b`, `c`, and `v` attributes and contain Bible text only. Their companion TXT exports use `BOOK CHAPTER:VERSE text` records.
- XML text is retained without Unicode normalization or internal punctuation/spacing edits. The single trailing separator whitespace used by these XML exports is omitted from CSV fields. Source exports state that paragraph breaks, introductions, notes, and noncanonical section titles have already been removed.
- Source verses are streamed into a SQLite state file and matched one book at a time. Per-book completion is committed in `.bible_extraction_state.sqlite3` so an interrupted run can resume. Raw archives are read in place and never extracted over or modified.
- The output includes Tarok text under CC BY-SA 4.0; retain this attribution and license when redistributing the corpus.

## Extraction totals

| Measure | Tarok | English |
|---|---:|---:|
| Books found | 32 | 81 |
| Chapters extracted | 403 | 1402 |
| Verse records extracted | 10499 | 38058 |
| Empty verse-text records | 0 | 29 |

- Books completed: 81/81
- Failed books currently awaiting retry: 0.
- Exact-reference pairs exported: **10491** across 32 books.
- Unmatched Tarok verse records: **8**.
- Unmatched English verse records: **27567**.
- Ambiguous numbering groups: **3** (12 source records flagged).
- Review rows by issue: `ambiguous_reference_numbering` 12, `counterpart_empty_text` 4, `empty_source_text` 29, `unmatched_english` 27530.

## Book and numbering differences

- The Tarok edition has 32 books; all are also present in the English source using the same standard book codes. The English edition has 49 additional books: Genesis, Numbers, Deuteronomy, 1 Kings, 2 Kings, 1 Chronicles, 2 Chronicles, Ezra, Nehemiah, Esther, Job, Psalms, Proverbs, Ecclesiastes, Song of Solomon, Isaiah, Jeremiah, Lamentations, Daniel, Joel, Obadiah, Jonah, Micah, Nahum, Habakkuk, Zephaniah, Malachi, Matthew, Mark, Luke, John, 2 Peter, 3 John, Revelation, Tobit, Judith, Greek Esther, Wisdom of Solomon, Sirach, Baruch, Daniel (Greek additions), Prayer of Manasseh, 1 Esdras, 2 Esdras, 1 Maccabees, 2 Maccabees, 3 Maccabees, 4 Maccabees, Psalm 151.
- Tarok-only book codes: None.
- References are matched only when standardized book code, chapter, and verse key are identical and both texts are non-empty. No text-similarity or generated-translation matching is used.
- Detected numbering ambiguities:
- **Exodus** (Tarok `4:4-5`; English `4:4, 4:5`): One edition combines this verse range while the other edition splits it into separate verse references. No automatic pairing was made.
- **Romans** (Tarok `16:26, 16:27`; English `14:24, 14:25, 14:26`): The editions place references near the Romans ending under different chapter/verse numbers. This is a possible numbering difference only; no text-based pairing was made.
- **Zechariah** (Tarok `12:12-14`; English `12:12, 12:13, 12:14`): One edition combines this verse range while the other edition splits it into separate verse references. No automatic pairing was made.
- The English source contains 29 empty verse-text records: `ACT 8:37`, `ACT 15:34`, `ACT 24:7`, `LUK 17:36`, `ROM 16:25`, `SIR 1:5`, `SIR 1:7`, `SIR 1:21`, `SIR 3:19`, `SIR 10:21`, `SIR 11:15-16`, `SIR 13:14`, `SIR 16:15-16`, `SIR 17:5`, `SIR 17:9`, `SIR 17:16`, `SIR 17:18`, `SIR 17:21`, `SIR 18:3`, `SIR 19:18-19`, `SIR 19:21`, `SIR 20:3`, `SIR 20:32`, `SIR 22:9-10`, `SIR 23:28`, `SIR 24:18`, `SIR 24:24`, `SIR 25:12`, `SIR 26:19-27`. These are retained in the review CSV, not emitted as pairs.

## Quality control

- **50** matched references were sampled deterministically across **32** books (seed `20261203`).
- For each sampled reference, extracted XML text was compared exactly with the corresponding TXT export from the same source archive, after removing export-boundary whitespace: **100/100** text comparisons passed; mismatches: **0**.
- Sampled references: `EXO 10:15`, `LEV 3:13`, `JOS 8:29`, `JDG 10:16`, `RUT 2:13`, `1SA 14:21`, `2SA 3:29`, `EZK 43:6`, `HOS 7:10`, `AMO 3:3`, `HAG 1:6`, `ZEC 11:13`, `ACT 15:32`, `ROM 8:32`, `1CO 10:22`, `2CO 5:1`, `GAL 5:4`, `EPH 4:13`, `PHP 1:23`, `COL 3:20`, `1TH 3:5`, `2TH 3:7`, `1TI 4:6`, `2TI 4:7`, `TIT 1:9`, `PHM 1:21`, `HEB 10:32`, `JAS 1:5`, `1PE 3:1`, `1JN 5:14`, `2JN 1:9`, `JUD 1:15`, `EXO 23:10`, `ACT 16:36`, `EXO 2:9`, `1TH 2:16`, `ACT 12:14`, `JDG 1:4`, `2SA 23:18`, `2SA 22:35`, `1TH 4:13`, `1SA 26:5`, `2SA 12:18`, `EZK 20:42`, `2SA 2:31`, `ACT 2:24`, `EXO 39:10`, `LEV 25:43`, `ACT 8:8`, `JDG 9:48`
- This is an automated source-export integrity check, not human or fluent-speaker verification. All automatically matched rows use `validation_status=extracted`; no records are marked human-verified.
- Exact reference uniqueness is enforced by database keys and checked before CSV export. Combined/split references and the Romans numbering difference are kept in `bible_review.csv` without forced pairing.

## Problems and limitations

- XML parsing failures, missing reference attributes, duplicate source keys, and unmapped book codes: **0**.
- Per-book processing failures: 0 (none).
- The source exports do not include paragraph boundaries, so paragraph structure cannot be reconstructed from these files.
- Exact reference agreement is a strong alignment key but does not constitute a human semantic review of every translation pair.
