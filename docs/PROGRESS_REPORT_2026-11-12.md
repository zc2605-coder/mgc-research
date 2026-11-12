# MGC Research progress briefing

12 November 2026 · Implementation and local validation status

## Meeting summary

Since setting up the GitHub project, we have organized the work into three connected parts: source collection, matching and extraction, and the research interface. The initial script informed the design, and the implementation is now a reusable Python package with shared data structures, examples and separate development branches.

Part A can collect registered sources, preserve original files and their provenance, track access failures, and produce draft OCR text. Part B can match location candidates and extract a bounded set of ownership, product, operator and financing observations with source references. It also flags ambiguity, conflicts and possible repeated loans. The latest addition preserves table cells and supports explicit asset-row schemas.

The current TFM run contains 1,193 imported evidence drafts and 82 document field drafts. Today's table update adds three reviewable table regions, without inventing additional facts from their complex layouts. The full local test suite passes 193 tests. Everything generated remains draft and unverified.

The next priority is to evaluate the workflow on a second real mine and integrate the researcher review interface. The program currently searches supplied data and registered sources; comprehensive worldwide discovery and final research approval are not yet complete.

## Objective

Enter a mine, facility, city, region or country and obtain a traceable research dossier: candidate assets and entities, relationships, ownership and finance observations, original evidence, conflicting or missing information, and follow-up tasks. Researchers confirm identities, verify sources, resolve conflicts and approve findings.

The current implementation supports a controlled portion of that goal. It is a research foundation with working integrations, not an exhaustive global information service or a verified database.

## Work since the repository was established

The repository's first recorded commits are dated 8 November 2026. The timeline below is based on Git history and checked-in handoffs, rather than an estimate of time spent.

| Date | Work delivered | Evidence |
|---|---|---|
| 8 November | Reusable location-research framework, package entry points, examples and three-part work plan | [`cd30439`](https://github.com/zc2605-coder/mgc-research/commit/cd30439) |
| 8 November | English project materials, A/B/C branch structure and parallel-development contracts | [`3545bdf`](https://github.com/zc2605-coder/mgc-research/commit/3545bdf) |
| 8 November | Bounded source discovery, original-source URL crosswalks, retrieval/cache records and provenance | [`e51395b`](https://github.com/zc2605-coder/mgc-research/commit/e51395b) |
| 9 November | Optional local PDF OCR, immutable derived indexes and visual-review tasks | [`fe54202`](https://github.com/zc2605-coder/mgc-research/commit/fe54202) |
| 9 November | First B extraction milestone: location hierarchy, explicit field drafts, ambiguity and conflict handling | [`3b322e7`](https://github.com/zc2605-coder/mgc-research/commit/3b322e7) |
| 11 November | Contextual products, acquisition/finance narratives, separate amount scopes, child-event candidates and repeated-loan review | [`34ae626`](https://github.com/zc2605-coder/mgc-research/commit/34ae626) |
| 12 November | Selected-page table indexing, cell provenance, explicit asset-row extraction, table review output and this briefing | [B branch](https://github.com/zc2605-coder/mgc-research/tree/feature/location-extraction), [table handoff](tasks/02_table_update.md) |

The supplied `main_pipeline.py` was used as a design reference. Its original file was preserved. The reusable implementation and compatibility entry point are described in the [migration note](LOCATION_FRAMEWORK.md#migration-from-the-supplied-main_pipelinepy).

## Shared foundation

- Heterogeneous CSV, XLSX, JSON and ZIP ingestion, schema detection/mapping and configurable adapters.
- Nine internal tables: facilities, entities, relationships, transactions, evidence/claims, tasks/issues, QC, source crosswalks and run logs.
- Separate facility and legal-entity records, stable candidate identifiers, original-row provenance, transaction parent/child structures and missing-value codes.
- CLI and VS Code entry points, synthetic examples and opt-in local-data integration tests. Research data and cached third-party documents stay outside Git.
- Draft-only automation. Reviewed inputs do not authorize automatic approval of newly generated outputs.

## Part A — source collection

Implemented registered-source acquisition, bounded link following, source URL discovery from datasets, content hashes, immutable snapshots, failure/access records, source-family coverage and optional local OCR. A produces source records and discovery leads; acquisition alone creates no research findings.

The TFM catalogue includes nine required source families. The current query catalogue has 28 source records: 24 retrieved and four unavailable. These are source-record counts, not counts of distinct publications or completed requirements. This run reused saved snapshots; it did not recheck current website availability.

| Source family | Current use / limitation |
|---|---|
| AidData | Dataset, methodology, site profile, original row/source identifiers and loan labels used in the integration |
| CGSP | Project/resource discovery and literal-name coverage comparison; full map integration remains incomplete |
| CMOC | Registered company disclosures supply narrative evidence and selected-page table evidence |
| HKEX | Original linked filings retained as sources; dynamic exchange search is not fully integrated |
| ITIE-RDC | Contract/disclosure discovery records; source access does not establish clause applicability |
| CTCPM | Saved document and draft OCR; an unresolved document-title/identity discrepancy remains flagged |
| ResourceContracts | Two access failures recorded; substantive contract review remains incomplete |
| Maus | Dataset catalogue registered; mining polygons and imagery analysis are not implemented |
| Landry | Two access failures recorded; the studies have not been substantively verified |

All nine families have records or explicit gaps. None is marked research-complete. The OCR milestone produced draft text for 12 low-text pages; transcription still requires visual source checking.

## Part B — matching and extraction

Implemented:

- Location/name/alias/country candidate matching, explicit hierarchy traversal and candidate selection without automatic identity confirmation.
- Direct mineral, product, stage, operator and ownership observations with exact source references and date handling.
- Bounded context-based product candidates, explicit operator-role wording and historical equity acquisitions kept separate from current holdings.
- Acquisition-finance narratives with separate loan totals, currency-equivalent observations, acquisition prices, loan tranches and lender contributions.
- Candidate parent/child links, unresolved-currency handling and possible repeated-loan comparisons. Values are not automatically merged or added.
- Conflicting field observations retained side by side with human-review issues.
- Today's HTML/native-PDF table indexing, exact cell evidence and conservative asset-row schemas. Complex tables stay available for review without guessed facts.

Every generated observation retains provenance and remains draft. Ambiguous entity matches, source verification, conflicting evidence, independent review and final approval remain human decisions.

## Part C — interface and outputs

The shared framework already includes a local search form, batch CLI, HTML/JSON query reports and XLSX/JSON pipeline outputs. Reports now display extracted fields, provenance, uncertainty, possible duplicate loans, table regions and follow-up issues.

This is the current interface foundation. A complete editing/review workflow, authenticated independent reviewers, shared database, deployment and final integration are still outstanding. This briefing does not claim that Part C is finished or that other collaborators' separate work has been reviewed.

## What the current real TFM run demonstrates

| Output | Count and interpretation |
|---|---|
| Asset/place candidates | 5 unresolved candidates; not five confirmed distinct mines |
| Imported evidence | 1,193 draft evidence records |
| Imported entities / transactions | 19 entity records / 12 transaction records |
| Document fields | 82 drafts: 28 mineral, 28 stage, 6 ownership/acquisition, 1 product, 11 amount observations, 8 financing-type observations |
| Narrative development | 59 field drafts in the first B run increased to 82 after the 11 November update |
| Evidence passages / discovery leads | 77 passages / 23 leads, under the selected query limit |
| Financial event candidates | 10 unmerged candidates, five child links and one possible duplicate-loan review |
| Today's table evidence | Three matching detected regions from four selected PDF pages; two regions overlap. No extra table facts inferred |
| Automated validation | 193 passing tests with the original local integrations; separate installed-package demo |

The 11 amount observations include loan descriptions, an equivalent-currency observation, acquisition prices, tranches and lender contributions. They are not 11 separate loans. Dollar signs without explicit currency remain unresolved. No financing total should be reported from these draft candidates.

The current TFM sources did not yield an eligible explicit operator clause. Supported operator rules pass separate fixtures; that does not establish the real operator. These tests are software acceptance checks, not a measured precision/recall benchmark or proof of worldwide coverage.

## Where the team should look

- [Latest implementation: B branch](https://github.com/zc2605-coder/mgc-research/tree/feature/location-extraction).
- [Part A handoff](tasks/01_sources_handoff.md), [B contract](tasks/02_extraction_handoff.md), [narrative update](tasks/02_narrative_update.md), [table update](tasks/02_table_update.md), [Part C task](tasks/03_delivery.md).
- Local real report: `outputs/task-b-tables-tfm-final-2026-11-12/report.html`; full data: adjacent `results.json`.
- Shareable fictional table demo: `examples/tables/`; narrative demo: `examples/narrative/`.

`main` still contains the initial shared framework. The A branch contains acquisition/OCR work. The B branch contains that A baseline plus subsequent B improvements; these changes have not been merged into `main`. Opening only `main` will not show the latest implementation.

## Next priorities

1. Validate a second real mine with an independent source catalogue, then record extraction errors and unsupported cases.
2. Extend table coverage and numeric schemas only where dates, units, denominators and asset scope can be preserved reliably.
3. Integrate B's contract into C's researcher interface and agree on a branch merge/release plan.
4. Complete human source checks and the required research tasks; broader discovery and spatial analysis remain separate development work.
