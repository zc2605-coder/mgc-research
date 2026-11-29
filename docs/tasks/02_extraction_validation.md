# B validation — 2026-11-09

Historical record for the first B milestone. See the [November 11 narrative update](02_narrative_update.md) for subsequent changes and current validation results.

Software validation is separate from factual verification. No output has been marked source-verified, peer-checked, or approved.

## Automated checks

The complete local suite passed **134 tests**, including the opt-in TFM/AidData integrations. The 32 new extraction tests cover Unicode aliases and offsets, same-name assets, explicit location hierarchy, candidate filtering, actor ambiguity, exact source spans, source deduplication, dates, changing ownership, true zero versus unknown, financial parent/child labels, currency ambiguity, price bases, cycles, limits, quarantine, HTML escaping, and the offline CLI handoff.

Regression fixtures address two errors exposed while testing real PDFs: table fragments ending in “it operates” must not become operator names, and PDF glyph labels before a company name must not become part of that company name. A descriptive mineral-mine name must not inherit an unrelated financing date from its sentence.

The package wheel built successfully and was installed into an independent temporary directory. Its CLI, run outside the checkout, produced the fictional ownership conflict and financial parent/child candidates. Dependencies came from the existing test environment. No dependency or public schema-version change was needed.

## Local end-to-end runs

Original local inputs included the TFM tracker, CMOC Brasil tracker, TFM pilot workbook, and AidData Chinese Financing for Transition Minerals v2 ZIP. Original files were not edited or uploaded.

The TFM search used the standardized database and A's expanded source catalogue/cache, including OCR metadata. It reused local snapshots without fetching websites again. The registered query catalogue had 28 source records: 24 retrieved snapshots and four unavailable sources. Access failures, OCR review and the existing CTCPM document-title discrepancy remain visible.

| Result | TFM | Fictional Falcon Mine | Fictional Birch Mine |
|---|---:|---:|---:|
| Asset candidates | 5 | 2 | 1 |
| Imported field drafts | 1,193 | 11 | 6 |
| Document field drafts | 59 | 13 | 3 |
| Returned evidence passages | 77 | 9 | 2 |
| Returned discovery leads | 23 | 0 | 0 |
| Detected field-conflict groups | 0 | 1 | 0 |
| Document transaction candidates | 0 | 3 | 0 |

TFM's 59 document field drafts consist of **28 mineral observations, 28 mining-stage observations and three ownership observations**. They include repeated descriptions across pages and documents; these counts do not represent 59 distinct facts or independent confirmations. The ownership observations retain the explicitly stated 80% wording from the CMOC ESG report and AidData profile, with asset/entity linkage and effective dates still unconfirmed.

No TFM product, operator or financing amount was emitted by the conservative document rules in this run. Complex financing descriptions and product wording requiring context across sentences remain passages for human review. Existing imported financing records are still present: this zero refers only to the new document extractor. Zero detected conflicts does not establish agreement across all sources.

Local reports are `outputs/task-b-tfm-2026-11-09/` and `outputs/task-b-demo-2026-11-09/`, each containing HTML and JSON. The TFM HTML was checked in the browser for field counts, exact supporting clauses, source/page links, ambiguity, and draft labels. A local screenshot is saved beside that report. Outputs and cached research documents remain ignored by Git; the fictional example can be regenerated from committed inputs.

## Remaining research and product work

- Human resolution of the five TFM records and the legal-entity versus physical-asset relationship.
- Original-document verification and independent review, including OCR and source-title discrepancies.
- Broader extraction coverage for multi-party finance, complex tables, temporal ownership chains and additional languages.
- Source-specific checks against the research blueprint and unresolved access gaps.
- C's interactive candidate-selection, editing and review workflow. B currently supplies CLI filters and a read-only report.
