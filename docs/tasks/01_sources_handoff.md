# Track A: implementation and handoff

The source-acquisition module runs independently of the location interface. It creates source records and discovery leads, with **zero research claims or approvals**. It preserves `prepare_documents(...) -> list[dict]` for B and C.

## Run

Install the existing `research` extra; it now includes FontTools for PDF font decoding:

```bash
python -m pip install -e '.[research,test]'

# Offline example; no external service or API key.
python -m mgc_pipeline.research \
  --place 'Example Copper Mine' --catalog examples/demo/sources.yaml \
  --input examples/demo/facilities.csv \
  --workspace research/source-demo --output outputs/source-demo-001

# TFM: retrieve registered sources and at most eight additional permitted links.
python -m mgc_pipeline.research \
  --place TFM --catalog config/research/tfm.yaml \
  --input /path/to/AidData_Chinese_Financing_for_Transition_Minerals_Version_2.0.zip \
  --workspace research/tfm-sources --fetch --follow-links --max-follow 8 \
  --output outputs/tfm-sources-001
```

Use a new output directory on each run. Without `--fetch`, remote sources are not requested. Previously selected links can be reused offline if rediscovered in the current catalogue snapshots. `--refresh` and `--follow-links` require `--fetch`. Local inputs are reread. Keep one writer per cache workspace.

## Implemented

- Family-specific link selection for AidData downloads, CMOC reports/HKEX attachments, CGSP project pages, and host-country contract links. Generic sources can override discovery domains, keywords, extensions, and query matching in YAML. Acquisition is bounded to one hop; pagination and dynamic searches are not exhaustively crawled.
- AidData and generic CSV/XLSX/JSON/ZIP source-URL discovery, original row locators, unmodified project/loan identifiers, and safe extraction of ZIP methodology PDFs/text. Parallel source-title and publisher lists are not paired automatically. Identical rows in local/downloaded copies share a crosswalk with both origins preserved.
- CGSP project-heading versus supplied AidData name comparison. This is a literal-name coverage check, not entity matching or a finding that financing is absent. Aliases and geography require B and human review.
- Content-addressed original files and versioned indexes. Refresh attempts, failures, and historical snapshots remain recorded. A failed refresh is visible as stale cached material on offline replay. Damaged cache files/indexes are not silently trusted.
- Separate download, text extraction, OCR/low-text, restriction/quarantine, and discovery-gap statuses. Detected instruction/AI-use alerts block discovery; detection is incomplete and human inspection remains necessary.
- An optional Python `SearchProvider` interface; no web-search service or paid account is configured. Provider snippets remain discovery leads and are not automatically fetched or treated as evidence.
- Optional [local PDF OCR](01_ocr.md), with explicit source/page limits, immutable derived indexes, per-page recognition provenance, and human visual-review tasks. It runs separately after acquisition and exposes its draft text through the same document interface.

## Output contract

| File | Consumer and purpose |
|---|---|
| `documents.json` | B: original source IDs, hashes, URLs, dates, indexed pages, roles, and access status |
| `discoveries.json` | A/B: proposed URLs, link labels/locators, parent-source hashes or dataset row provenance, and acquisition outcomes |
| `dataset_crosswalk.json` | B: selected original rows, Mining_Site_ID/Loan_Event_ID and other identifiers, with dataset origins |
| `coverage_comparison.json` | Researcher: candidate differences between CGSP project labels and supplied AidData names |
| `coverage.json`, `source_status.csv` | C: required-source access/text gaps, with verified count always zero |
| `tasks.json` | Researcher: unresolved access, OCR, restriction, and discovery work; existing tasks are not automatically closed |
| `expanded-catalog.yaml` | Existing location CLI: seed sources and selected original documents |
| `manifest.json`, `report.md` | Run scope, counts, limits, and readable source coverage |

To use the handoff with the existing query workflow:

```bash
python -m mgc_pipeline search --place TFM \
  --database /path/to/standardized-database.json \
  --catalog outputs/tfm-sources-001/expanded-catalog.yaml \
  --workspace research/tfm-sources --output outputs/tfm-query-001
```

Catalogue-local paths point into the local cache; a research handoff needs its referenced workspace or appropriately relocated files. Share code and synthetic examples separately from original third-party documents. Source licensing and attribution still apply.

Publication dates parsed from link labels use `published_date_candidate`; they are not verified publication dates or fact-effective dates. Explicit label dates after the catalogue cutoff are excluded; unknown dates remain unresolved. This does not establish historical completeness.

## Validation and remaining source work

The 9 November update adds optional local OCR and source metadata-review notes. The full suite now passes 102 tests with the local research inputs. The CTCPM low-text PDF produced draft text on all 12 pages; the downstream location search returned its OCR passages with page/index hashes and visual-review issues. See [current project status](../PROJECT_STATUS.md) and [OCR usage](01_ocr.md).

Automated checks cover provenance, format handling, restricted/failed sources, archive safety, immutable history, cache integrity, bounded retrieval, offline replay, and the existing TFM/AidData pipeline. Opt-in integration uses `MGC_TEST_INPUTS` as before.

The live TFM acquisition on 2026-11-08 recorded 29 source records: 25 retrieved, four HTTP 403 failures (two ResourceContracts entries and both Landry entries). It discovered 130 unique URL candidates and retained 12 unique matching AidData rows. Local/downloaded copies of the same dataset and methodology are separate source records with shared underlying bytes. Low-text pages remain flagged. All nine required families have access records or gaps; none is marked research-complete.

The CMOC annual-report directory was corrected through the company's own navigation to `Performance/Annals/`. Dynamic HKEX searches and the CGSP company map still need targeted connectors or manual work; static reports linked from CMOC and dataset citations are available. Maus data-file links are recorded without downloading large geospatial files or claiming spatial analysis. ResourceContracts/Landry barriers are not bypassed. General web discovery, spatial interpretation, and comprehensive literature review remain separate work. Optional OCR now handles low-text PDF pages; its transcription still requires visual checking.
