# Project goal and implementation status

Status: 9 November 2026. This document describes the source-connectors branch.

## Goal

Enter a mine, location or country and receive a traceable research dossier: asset/facility candidates, companies, ownership and financing observations, original-source passages, missing information, conflicting observations and follow-up tasks. Researchers resolve identity, read original sources, adjudicate conflicts and approve the final findings.

The reusable package accepts heterogeneous CSV/XLSX/JSON/ZIP inputs. It is intended to grow into a broader research program. The earlier supplied `main_pipeline.py` was a design reference; the implementation was reorganized into a reusable package, as described in [the migration note](LOCATION_FRAMEWORK.md#migration-from-the-supplied-main_pipelinepy).

## What is available

| Component | Current capability | Remaining work |
|---|---|---|
| Shared data foundation | Readers, schema mapping, nine internal tables, source crosswalks, stable identities, transaction hierarchy, missing codes, draft claims and QC | Broader real-dataset coverage and researcher-led resolution of ambiguous identities |
| A: source collection | Registered-source retrieval; bounded link discovery; raw snapshots and versioned text indexes; dataset original-source URLs; explicit source gaps; optional local PDF OCR | General web-search provider, dynamic-site connectors, broader country/source catalogues, spatial interpretation |
| B: matching and extraction | Name/alias/country candidate searches, explicitly linked structured records, keyword source passages | Reliable field-specific extraction from narrative documents, ambiguity and contradiction handling, broader aliases/geography |
| C: interface and integration | Local search form, HTML/JSON query reports, source coverage and follow-up issues; XLSX/JSON data-pipeline outputs | Integrated researcher workflow, richer result presentation, shared storage/authentication and deployment |
| Human review | Draft-only automation; researcher/reviewer fields and prerequisites checked by QC | Human source checks, entity confirmation, peer review and final approval |

The current workflow searches supplied datasets and registered/selected source snapshots. It cannot yet take an arbitrary place name and comprehensively search the whole web. Query results include passages and observations, not a fully verified research report. All nine required TFM source families have access records or gaps; none is marked research-complete.

## Current validation

- Full test suite with the local TFM, Brasil, pilot and AidData inputs: **102 passed**, with no skipped tests.
- TFM source acquisition: **29 source records**, **25 retrieved**, four recorded HTTP 403 access failures, **130 discovered URL candidates**, and **12 unique matching AidData rows**. The 9 November run reused the 8 November source snapshots offline; it did not re-check website availability. These are not counts of distinct publications, confirmed mines, or verified findings.
- New local OCR: **12 low-text pages processed and text extracted from all 12**, with zero page-processing failures. Earlier PDFs and indexes were preserved. Every page still needs visual review; OCR makes no research claims or approvals.
- End-to-end query with a 100-passage cap: **5 unresolved place/asset candidates**, **1,193 structured drafts**, **77 evidence passages**, including **2 OCR passages**, and **13 follow-up issues**. The larger passage limit differs from the earlier demo; these counts should not be used as a before/after quality measure.
- The CTCPM catalogue/filename label and the saved PDF's first-page heading differ. The catalogue carries an explicit unresolved metadata-review note. Document identity and clause applicability remain human decisions.

Local run artifacts (excluded from Git) are under `outputs/source-a-final-2026-11-09/`, `outputs/source-a-ocr-2026-11-09/`, and `outputs/location-ocr-2026-11-09/`. See [source commands](tasks/01_sources_handoff.md) and [OCR setup and commands](tasks/01_ocr.md) to reproduce with your own inputs. Raw research documents and downloaded model files are not bundled with the code.

## Branches and next milestone

`main` contains the shared initial framework and examples. `feature/source-connectors` contains the newer A implementation and optional OCR; it has not been merged into `main`. B and C have their own prepared branches, and task ownership remains a team decision.

The next useful milestone is a complete, manually reviewable dossier for a second mine using a separate source catalogue: collect its sources, extract a small set of explicitly supported fields with provenance, surface uncertainties, and display those drafts for review. Adding one source family or OCR does not by itself complete that milestone.

For integration, preserve the documented A-to-B snapshots and B-to-C query keys. The OCR update adds provenance fields to the query contract and includes the page-text hash in passage IDs, so downstream code must retain those fields and must not depend on the old passage-ID formula.
