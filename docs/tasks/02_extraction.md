# Task 2: Location matching and fact extraction (Owner B)

Goal: associate queries with appropriate asset candidates and produce verifiable field drafts while preserving ambiguity and contradictions.

Status: direct statements, [narrative extraction](02_narrative_update.md) and [selected-page table extraction](02_table_update.md) are implemented on `feature/location-extraction`. See the [B-to-C handoff](02_extraction_handoff.md) for the stable interface. The [November 9 validation record](02_extraction_validation.md) describes the first milestone; subsequent updates record their coverage and limits. See the [12 November progress briefing](../PROGRESS_REPORT_2026-11-12.md) for the project timeline.

Primary files: `location/query.py`, `entity_resolution/`, `facility_resolution/`, `evidence/`, `relationships/`, and `transactions/`. The foundation supports Unicode names, aliases, country queries, explicit record links, and source-text windows. General semantic fact extraction remains future work.

- Define query semantics for mines, facilities, cities, and countries; add location hierarchy and alias tests; keep multiple same-name results available for researcher selection.
- Add source-specific extractors for minerals, products, stages, operators, direct/indirect equity, financing types, and dates. Every value must point to original text; unsupported values remain missing.
- Keep legal entities separate from physical assets. A shared parent company must not mix unrelated mines into the query.
- Preserve ownership denominators, effective dates, and direct/indirect status. Preserve financial amount types, currencies, parent/child relationships, and aggregation eligibility.
- Retain both sides of conflicting evidence and create follow-up tasks. Nearby PDF percentages cannot be attributed to the queried mine without evidence.
- If an LLM is added, restrict it to schema-validated draft candidates and log model/prompt versions. Original-source checks, identity confirmation, and adjudication remain human.

Deliverable interface: `search(LocationQuery, Database, documents, catalog) -> location-query/1`. Keep `tables` compatible with the existing nine-table model. New structured document claims need an object candidate, field, value, source hash, page/section, dates, and extraction method.

Acceptance: multilingual names, identical names in different countries, ambiguous aliases, conflicting numbers, unknown fields, genuine zero versus missing values, parent/child financing deduplication, and fields absent from the source. Generated states remain draft; never infer approved, peer_checked, or verified_none.

Use A's snapshot contract, but begin with `examples/demo` and test fixtures. Supply C with a stable result schema and the human selection actions that must be exposed.
