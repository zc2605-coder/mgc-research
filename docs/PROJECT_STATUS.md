# Project goal and implementation status

Status: 12 November 2026, `feature/location-extraction`. See the [meeting briefing and verified history](PROGRESS_REPORT_2026-11-12.md).

## Goal

Enter a mine, location or country and receive a traceable research dossier: candidate assets and companies, ownership/finance observations, original evidence, missing or conflicting information and follow-up tasks. Researchers confirm identity, verify sources, resolve conflicts and approve findings.

The reusable Python package accepts CSV/XLSX/JSON/ZIP data and registered document sources. It currently searches supplied inputs and registered snapshots. Comprehensive worldwide discovery is not implemented.

## Current capabilities

| Component | Available | Still needed |
|---|---|---|
| Foundation | Heterogeneous readers, schema mapping, nine internal tables, source crosswalks, missing codes, transaction structures and QC | Broader real-data evaluation and researcher-led identity resolution |
| A | Bounded source discovery/acquisition, immutable raw files/indexes, access gaps, dataset citations and local OCR | General search provider, dynamic connectors, broader catalogues and spatial interpretation |
| B | Hierarchical candidate matching, explicit and bounded narrative field extraction, separate financial scopes, conflict/event-review candidates and selected-page table extraction | Complex tables, unrestricted references, broader language/case coverage and measured extraction evaluation |
| C foundation | Local search form, CLI, HTML/JSON query reports, XLSX/JSON pipeline exports and provenance views | Editing/review workflow, authenticated peer review, shared storage and deployment |
| Review boundary | All automated observations remain draft and unverified | Human source checks, identity confirmation, peer review and final approval |

## Latest local validation

- **193 passing tests**, including the original local TFM, Brasil, pilot and AidData integrations, narrative acceptance and selected-page PDF table acceptance.
- TFM query: five unresolved asset candidates, 19 entity records, 12 imported transactions and 1,193 imported evidence drafts.
- Document extraction: 82 field drafts, 77 evidence passages, 23 discovery leads and one possible duplicate-loan review. No verified findings or automatic totals.
- Table update: three matching detected regions, including overlapping/complex regions. No additional table facts were inferred from this real sample. Explicit asset-row extraction and conflicts are demonstrated in the separate synthetic example.
- Current query catalogue: 28 records, 24 retrieved and four unavailable. Nine required source families have records or gaps; none is marked research-complete. This run reused saved sources rather than rechecking live availability.

Outputs are under `outputs/task-b-tables-tfm-final-2026-11-12/` and `outputs/task-b-tables-demo-2026-11-12/`, excluded from Git. See the [table handoff](tasks/02_table_update.md), [narrative handoff](tasks/02_narrative_update.md), [A handoff](tasks/01_sources_handoff.md) and [OCR usage](tasks/01_ocr.md).

## Branches and next step

`main` contains the initial shared framework. `feature/source-connectors` contains A's acquisition/OCR implementation. `feature/location-extraction` builds on that baseline and contains the latest B work; it has not been merged into `main`. `feature/research-interface` remains the prepared C branch; this status does not assess collaborators' unshared work.

The next priority is an independently evaluated second real mine, followed by integration into C's human-review workflow. Keep the documented A-to-B snapshots and additive B-to-C keys stable. A matching name, parsed cell or extracted number does not establish a verified research fact.
