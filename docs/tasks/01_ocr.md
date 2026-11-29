# Track A: optional local OCR

OCR makes low-text PDF pages searchable while preserving the original PDF and earlier indexes. It creates a machine transcription, not verified evidence or an approved claim. No document is uploaded to an OCR service.

## Setup

The normal Python installation still works without OCR tools. To use this optional command, install **Tesseract**, the required language models, and **Poppler** (`pdftoppm`) on PATH.

```bash
# macOS
brew install tesseract poppler
# Optional: installs additional language models, including French.
brew install tesseract-lang

# Debian / Ubuntu alternative
sudo apt-get install tesseract-ocr tesseract-ocr-fra poppler-utils

tesseract --list-langs
pdftoppm -v
```

For a small custom model directory, download only the needed `.traineddata` files from the official [Tesseract model repository](https://github.com/tesseract-ocr/tessdata_fast), preserve its license, and pass `--tessdata-dir`. The run records model hashes where the model directory can be located. These models are external dependencies, not part of this repository. See the [official Tesseract command-line documentation](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html) for languages and OCR output formats.

## Run after acquiring sources

```bash
python -m mgc_pipeline.research.ocr \
  --workspace research/tfm-sources \
  --source-id ctcpm_1996 \
  --languages fra+eng --max-pages 12 \
  --output outputs/tfm-ocr-001

# Query the updated source index without fetching documents again.
python -m mgc_pipeline search --place TFM \
  --database /path/to/standardized-database.json \
  --catalog outputs/tfm-sources-001/expanded-catalog.yaml \
  --workspace research/tfm-sources --output outputs/tfm-query-002
```

Use a new output directory each time. Repeat `--source-id` for several PDFs. `--max-pages` is one total budget across all selected sources; failures consume budget. The default is 20 pages, with a hard maximum of 200. A later invocation processes the remaining low-text pages and skips pages that already have usable OCR text. The default rendering/recognition timeout is 90 seconds per subprocess. Rendered page sides are limited to 3,500 pixels by default, configurable up to 5,000.

The command requires a retrieved, intact, current PDF snapshot. It rejects stale, quarantined, missing and changed cached files before processing the selected batch. It does not retrieve blocked sources or repair damaged source files. The workspace remains single-writer.

## Outputs and provenance

- `report.md`: page counts, remaining gaps and source statuses.
- `documents.json`: full indexed pages, original source hashes/URLs, and derived OCR metadata.
- `manifest.json`: page budget, results, scope and draft-only state.
- `tasks.json`: outstanding tasks, including visual checks and any OCR failures.

Original PDFs and previous indexes stay intact. Derived indexes have distinct hashes and snapshot IDs; attempts record the parent snapshot and keep the original retrieval date. Re-reading an unchanged local input preserves its OCR index. Changed source bytes or native parser output invalidate the derived index.

Each OCR page preserves `native_text`, the exact recognized text, engine/renderer versions, language models, recognition score, word bounding boxes, and a hash-linked rendered PNG under `ocr_images/` in the workspace. Coordinates refer to this rendered image, not geographic coordinates. Confidence is a machine recognition score, not the likelihood that a research claim is true.

Location-query outputs retain existing keys and add `source_snapshot_id`, `source_index_sha256`, `page_text_sha256`, `page_text_method`, `text_offset_basis`, `ocr_review_required`, and `ocr_provenance`. Excerpt offsets refer to the saved indexed page text. Claim IDs now include the page-text hash, so changed text cannot silently reuse a previous claim ID. C should continue showing the page locator, which explicitly marks OCR drafts; B should retain these provenance fields when adding structured extractors.

OCR does not confirm place identity, interpret contract clauses, or close existing tasks. Successfully extracted pages create new visual-review tasks. Suspected instructions or AI-use restrictions quarantine the source and stop further OCR pages of that source. Detection is incomplete; a human still needs to read the original.

## Limits

The native PDF reader currently flags pages with fewer than 25 extracted text characters. Blank/decorative pages may remain flagged. Images or scanned tables on pages that already contain enough selectable text can be missed. OCR may misread handwriting, columns, names, dates, decimal separators and percentages. This implementation provides searchable drafts; automatic table reconstruction, translation, manual correction, or legal interpretation are separate work.

The engine has been exercised locally on macOS. The interface uses cross-platform subprocess calls, but other operating systems need their own Tesseract/Poppler installation and validation. Research outputs and cached third-party documents remain local and are excluded from Git.
