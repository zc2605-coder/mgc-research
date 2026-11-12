# B table extraction update — 12 November 2026

This milestone adds opt-in HTML/native-PDF table indexing and conservative field extraction from explicit asset rows. Existing narrative rules remain `statement-rules/2`; table claims use `table-rules/1`. The public query contract remains additive `location-query/1`.

## Run the shared example

```bash
python -m pip install -e '.[research,tables,test]'
python -m mgc_pipeline search \
  --place 'Falcon Mine' --place 'Birch Mine' \
  --input examples/extraction/facilities.csv \
  --catalog examples/tables/sources.yaml \
  --workspace research/table-demo --output outputs/table-demo-001
```

The fictional Falcon result has six table field drafts and one unresolved ownership conflict; Birch has five drafts, including a true zero ownership observation. The mixed monetary total in the merged table remains evidence only. Example files contain no real research findings. Use a new output directory for each run.

Enable indexing for individual registered sources in a catalogue:

```yaml
sources:
  - source_id: example_report
    local_path: report.pdf
    role: evidence_candidate
    table_pages: [3, 7]
```

Pages are one-based PDF file pages, which may differ from printed page labels. HTML uses `[1]`. Each source allows 1–100 unique page numbers. Omit `table_pages` to retain the existing text-only workflow. A URL source must already be cached, or be fetched explicitly through the existing `--fetch` workflow. Enrichment itself never requests the network.

## Boundaries and provenance

- `research/tables.py` uses HTML DOM cells or PDF line boundaries. PDF support is an optional dependency, tested with pdfplumber 0.11.10; see its [upstream table-extraction documentation](https://github.com/jsvine/pdfplumber#extracting-tables).
- Original bytes, A's saved index and native page text remain unchanged. A derived index is saved immutably; it records selected pages, parser version/settings and parent index hash. Query snapshots reference the derived index. A's primary source registry is not overwritten by table enrichment.
- `table_pages` is explicit and bounded. At most 20 detected tables and 5,000 cells per table are indexed. Limits, unsupported scanned pages, parser failures and invalid page selections become visible issues. Native passages remain available if optional indexing fails.
- Merged/absent cell geometry, nested HTML tables, ragged rows and duplicate semantic headers are not filled or guessed. Multiple headers, table titles and captions do not automatically supply dates, units or asset identity.
- Supported field schemas require one recognized asset column and a single header row. Known mineral/product terms, operator text, selected stage labels and explicitly percent-labelled ownership can become drafts. Ownership also requires a named owner/shareholder. Current holdings and historical acquisition interests remain separate observation types.
- Target row cells must match a supplied name/alias exactly after normalization. A row country restricts structured candidates; ambiguous identities remain unconfirmed. Dates come from a dedicated row date cell, not publication dates. Blank/dash/unknown cells do not become zero or `verified_none`.
- Monetary cells, production figures, reserves, complex headers and other unsupported fields remain table evidence. No totals, currency conversions, ownership arithmetic or financial event linking are inferred from these tables.
- Native text and derived cell text are checked for instruction/AI-use signatures. Detected alerts quarantine the source from both statement and table extraction. Signature matching does not replace human inspection.

## Additions for C

`table_evidence` is a top-level list of matching table regions, with complete cells, matched-cell references, source/index hashes, page numbers, table status and PDF coordinates. Overlapping detected regions are not independent tables or independent corroboration. Evidence is not automatically a fact.

Table field claims retain the existing common draft fields and add:

| Key | Meaning |
|---|---|
| `table_id`, `table_row`, `table_column` | Table-local identity and one-based row/column |
| `table_headers`, `table_row_values` | Original parsed header/row strings for review |
| `table_bbox`, `table_cell_bbox` | PDF points measured from top left: x0, top, x1, bottom |
| `table_text_sha256` | Hash of serialized parsed cell text |
| `text_offset_basis` | `indexed_table_text`; offsets must not be applied to native page text |
| `evidence_spans` | Exact header, asset, value, actor/date/country cell spans |
| `explicit_country_mention` | Country cell, where present; not an identity decision |

`extraction_scope` adds `table_version` and `tables_scanned`. Statement and table claims share `max_field_claims`; native statement claims are retained first. The separate table-evidence preview limit is 50 regions, with a visible truncation issue. The HTML report displays table regions and up to 30 rows per region; JSON retains all indexed cells.

All claims and table evidence remain `draft`, `source_verified=false`, with blank researcher/reviewer fields. Field conflicts retain both observations; no approvals are added.

## Validation

The full suite with all local integrations passed **193 tests**. Twenty-seven new checks cover HTML/PDF cells, exact provenance, immutable indexes, page/claim limits, parser failure, merged layouts, name/country isolation, unknown values, zero, date precision, conflicts, mirror deduplication, discovery-only sources, HTML escaping and deliberate quarantine fixtures. A wheel was also installed and the example run outside the checkout.

The real acceptance run used the existing TFM/AidData database and registered snapshots, with table indexing on CMOC ESG PDF pages 5 and 14 and AidData profile PDF pages 5 and 6. Four regions were detected; three matched TFM terms. The matching regions include merged and unsupported layouts, so no extra structured table facts were created. The AidData regions overlap and must not be counted as independent sources.

The final result retains 82 document field drafts, 1,193 imported evidence drafts, 77 evidence passages, 23 discovery leads and one possible duplicate-loan review. Original A acquisition and B narrative behavior remain intact. This is a selected-page acceptance check, not a whole-document table accuracy benchmark.

Local outputs, excluded from Git:

- `outputs/task-b-tables-tfm-final-2026-11-12/`: real HTML report and JSON.
- `outputs/task-b-tables-demo-2026-11-12/`: fictional schema/field/conflict demonstration.

Remaining work includes broader real-case evaluation, complex/multiple headers, scanned table geometry, semantic numeric table schemas, cross-page references and the separate human-review application workflow.
