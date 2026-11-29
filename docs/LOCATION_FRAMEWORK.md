# Location-led research framework / v0.2

Enter a mine, location alias, or country to retrieve relevant imported records and passages from registered webpages/PDFs. Every result remains a traceable, reviewable research draft.

## Flow

```mermaid
flowchart LR
  Q[Location / alias / country] --> M[Candidate matching]
  D[CSV / XLSX / JSON / ZIP] --> I[Readers and schema mapping]
  I --> DB[Facilities / entities / relationships / transactions / drafts / QC]
  DB --> M
  C[Source catalogue YAML] --> F[Explicit retrieval and caching]
  F --> P[HTML / PDF / text index]
  M --> R[Query orchestration]
  P --> R
  R --> O[HTML + JSON + coverage + follow-up tasks]
  O --> H[Researcher verification / independent review / human approval]
```

## Inputs and interfaces

- `LocationQuery(place, country='', aliases=(), max_passages=50, kind='auto', selected_candidate_ids=(), max_field_claims=300)`: one query. Repeat `--place` in the CLI. Multilingual names are supported. Country filtering uses the exact country label in structured data; there is no automatic geocoding.
- `Database`: the existing nine-table internal model. Asset complexes, physical facilities, and legal entities remain distinct.
- `load_catalog(path) -> dict`: source catalogue loader. Relative paths resolve against the YAML directory. `places` contains researcher-maintained aliases, `requirements` identifies required source families, and `sources` registers documents or discovery pages.
- `prepare_documents(catalog, workspace, fetch=False, refresh=False) -> list[dict]`: processes registered sources only. Network access requires `--fetch`; 403/404/timeouts remain gaps. Local documents are reread each invocation to detect changed content.
- Source snapshot fields: `source_id, family, role, url/local_path, sha256, retrieved_at, published_date, access_status, pages`. Page fields: `page, locator, text, method, needs_ocr`.
- `search(query, db, documents=..., catalog=...) -> dict`: pure query, with no network or state writes. The `location-query/1` contract retains `candidates, tables, document_claims, discovery_hits, source_coverage, required_sources, issues, scope` and adds `selection, field_claims, field_coverage, conflict_groups, transaction_candidates, event_match_candidates, table_evidence, extraction_scope, related_entity_claims, ownership_chain_candidates, alias_leads`. See the [B handoff](tasks/02_extraction_handoff.md), [narrative update](tasks/02_narrative_update.md), [table update](tasks/02_table_update.md) and [second-case update](tasks/02_second_case_brasil.md).
- `save_reports(results, new_directory)`: writes `results.json` and a self-contained `report.html`. Existing run directories cannot be overwritten.

Queries match names, aliases, or countries. Multiple candidates remain separate; name similarity never authorizes a merge. Financial and ownership records follow explicit asset, transaction, relationship, and source-row links. Queries do not expand to unrelated operations through a shared parent company. Amount types, currencies, parent/child groups, and aggregation exclusions remain intact.

## Extraction boundaries

Structured observations retain their mapped values and provenance. Document extraction returns relevant source-text windows and conservative statement-rule field drafts with page numbers, exact character ranges, hashes, and retrieval dates. New field drafts are separate from imported tables; unsupported forms remain unextracted. Explicit location hierarchy and candidate filters are documented in the [B handoff](tasks/02_extraction_handoff.md). It does not assign every nearby percentage or amount to the queried mine. Each passage has `object_id=null` until a researcher confirms the entity and factual relationship.

Catalogue pages use `role: discovery` and appear in `discovery_hits`, outside evidence-candidate claims. Original reports/contracts may use `evidence_candidate`, but successful retrieval never verifies their contents. `retrieved_at` records fetching; `published_date` records a registered publication date. Neither substitutes for the other.

`source_coverage` records access and matches per source. `required_sources` summarizes source families and always starts with `verified=0`. Requirements are case-specific. Unregistered required families appear as `coverage_gap`; a TFM catalogue is not automatically applied to unrelated places. Passage limits are reported explicitly and distributed across matching sources.

## Package responsibilities

| Layer | Implementation | Responsibility |
|---|---|---|
| Datasets | `ingestion/`, `schema_mapping/`, `pipeline.py` | Heterogeneous readers, schema mapping, nine-table model |
| Acquisition | `research/sources.py`, `research/store.py`, `location/catalog.py` | Public sources, snapshots, access records, audit chain |
| Tables | `research/tables.py`, `location/table_extraction.py` | Opt-in immutable cell indexes, explicit asset-row drafts and unsupported-layout evidence |
| Matching and extraction | `location/query.py`, `location/matching.py`, `location/extraction.py`, `location/statement_rules.py`, `location/narrative.py`, `location/event_review.py`, `location/related.py`, `location/aliases.py`, `location/text.py` | Candidate places, explicit hierarchy, linked records, source passages, field drafts, bounded narrative candidates, conflicts, potential repeated loans, related-entity statements, ownership chain candidates, alias leads, coverage |
| Evaluation | `location/evaluation.py`, `config/evaluation/*.yaml` | Agreement of one query result with a researcher-coded reference file |
| Entry points | `cli.py`, `main_pipeline.py`, `location/web.py` | CLI, compatibility entry point, local form |
| Delivery | `location/report.py` | HTML and complete JSON |

## Human review

All generated results use `draft`, `source_verified=false`, and blank researcher/reviewer fields. An approved input workbook still produces new draft results; the input remains unchanged. Keep reviewed workbooks separately and use the existing `qc` command to check recorded prerequisites. There is no automatic approval command.

Suspected prompt injection or AI-use restrictions in indexed documents trigger quarantine and quoted alerts. Signature detection may miss content or produce false positives. Sources remain data, never executable instructions. Automation does not decide whether a restriction applies or replace human reading.

## Limits and next steps

This is not a whole-web search engine. Search APIs, dynamic-site connectors, coordinate search, a global gazetteer, structured contract interpretation, and authenticated independent review are not implemented. [Optional local OCR](tasks/01_ocr.md) supplies draft text from low-text PDF pages with source/index/page hashes and visual-review flags. Website changes, access restrictions, snapshot age, and source permissions require per-source handling. A textual mention does not establish place identity; country filtering applies only to structured assets.

The form binds to `127.0.0.1`, loads inputs at startup, and does not fetch documents during a query. Cache workspaces support one writer, not concurrent editing. A shared application will need a database, access controls, and a release workflow. Do not expose this basic local server to the public internet.

## Migration from the supplied main_pipeline.py

The uploaded script was reviewed as a design reference; the original download was preserved. It assumes one Excel file, one sheet, and fixed columns, and exports four CSV categories: facilities, companies, ownership, and financing links. It does not implement location retrieval.

Findings included an early return inside `standarize_data`'s column loop, inconsistent `loan_events_ids`/`loan_event_ids` spelling, ASCII-only normalization that removes non-Latin names, first-row deduplication that conceals conflicts, order-dependent identifiers, and missing independent source verification. The new root `main_pipeline.py` delegates to the reusable package instead of extending the single-file implementation.
