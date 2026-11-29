# Project goal and implementation status

Status: 18 November 2026, `feature/location-extraction`. See the [second-case update](tasks/02_second_case_brasil.md) and the [12 November briefing](PROGRESS_REPORT_2026-11-12.md).

## Goal

Enter a mine, location or country and receive a traceable research dossier: candidate assets and companies, ownership/finance observations, original evidence, missing or conflicting information and follow-up tasks. Researchers confirm identity, verify sources, resolve conflicts and approve findings.

The reusable Python package accepts CSV/XLSX/JSON/ZIP data and registered document sources. It currently searches supplied inputs and registered snapshots. Comprehensive worldwide discovery is not implemented.

## Current capabilities

| Component | Available | Still needed |
|---|---|---|
| Foundation | Heterogeneous readers, schema mapping, nine internal tables, source crosswalks, missing codes, transaction structures and QC | Broader real-data evaluation and researcher-led identity resolution |
| A | Bounded source discovery/acquisition, immutable raw files/indexes, access gaps, dataset citations and local OCR | General search provider, dynamic connectors, broader catalogues and spatial interpretation |
| B | Hierarchical candidate matching, explicit and bounded narrative field extraction (incl. stated owner and location), separate financial scopes, related-entity statements and ownership chain candidates, alias leads from report definitions, conflict/event-review candidates, selected-page table extraction, and evaluation against a researcher-coded reference | Complex tables, pronoun/cross-page references, a third case from another issuer and language, and reviewed reference files |
| C foundation | Local search form, CLI, HTML/JSON query reports, XLSX/JSON pipeline exports and provenance views | Editing/review workflow, authenticated peer review, shared storage and deployment |
| Review boundary | All automated observations remain draft and unverified | Human source checks, identity confirmation, peer review and final approval |

## Second real case (18 November)

Mina Boa Vista (CMOC Brasil, niobium) was run on the saved CMOC/HKEX snapshots and compared with Zhe Chen's draft workbook. Reference facts found in indexed sources: **8 of 8** (2 of 8 before this update), with 20 agreeing drafts and none disagreeing. Two Brazil-specific web pages were captured; four Brazil PDFs were downloaded and await indexing; the Goiás portal is manual-only by its terms. Details: [second-case update](tasks/02_second_case_brasil.md).

**204 passing tests** with local snapshot data (202 without it). The TFM query keeps every earlier draft and adds eight from its definitions page.

## Validation as of 12 November

- **193 passing tests**, including the original local TFM, Brasil, pilot and AidData integrations, narrative acceptance and selected-page PDF table acceptance.
- TFM query: five unresolved asset candidates, 19 entity records, 12 imported transactions and 1,193 imported evidence drafts.
- Document extraction: 82 field drafts, 77 evidence passages, 23 discovery leads and one possible duplicate-loan review. No verified findings or automatic totals.
- Table update: three matching detected regions, including overlapping/complex regions. No additional table facts were inferred from this real sample. Explicit asset-row extraction and conflicts are demonstrated in the separate synthetic example.
- Current query catalogue: 28 records, 24 retrieved and four unavailable. Nine required source families have records or gaps; none is marked research-complete. This run reused saved sources rather than rechecking live availability.

Outputs are under `outputs/task-b-tables-tfm-final-2026-11-12/` and `outputs/task-b-tables-demo-2026-11-12/`, excluded from Git. See the [table handoff](tasks/02_table_update.md), [narrative handoff](tasks/02_narrative_update.md), [A handoff](tasks/01_sources_handoff.md) and [OCR usage](tasks/01_ocr.md).

## Branches and next step

`main` contains the initial shared framework. `feature/source-connectors` contains A's acquisition/OCR implementation. `feature/location-extraction` builds on that baseline and contains the latest B work; it has not been merged into `main`. `feature/research-interface` remains the prepared C branch; this status does not assess collaborators' unshared work.

The second real mine has a first evaluation. Next: fetch its Brazil-specific sources, have a second researcher review the reference workbook, run a third case from a different issuer, then integrate into C's human-review workflow. Keep the documented A-to-B snapshots and additive B-to-C keys stable. A matching name, parsed cell or extracted number does not establish a verified research fact.
