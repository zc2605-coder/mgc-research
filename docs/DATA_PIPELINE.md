# Mapping Global China pipeline

A reusable Python package for integrating CSV, multi-sheet XLSX, JSON and ZIP research datasets into a facility-oriented database. All automated claims are **drafts**. The pipeline never verifies a source, adjudicates contradictory evidence, or advances a claim to `researcher_checked`, `peer_checked` or `approved`.

## Run in VS Code

This folder contains the complete Python project. Use the project `.venv` interpreter. Source code is in `src/mgc_pipeline/`, dataset profiles in `config/datasets/`, and tests in `tests/`.

- **TFM case:** press `Cmd+Shift+B` to run `MGC: Run TFM case`. Outputs are `outputs/vscode_tfm.xlsx` and its JSON companion.
- **All configured local data:** choose **Terminal → Run Task → MGC: Run full integration**.
- **Tests with local sources:** choose **MGC: Test all (including TFM/AidData)**.
- **Other datasets:** choose **MGC: Run another dataset** and provide a CSV/XLSX/JSON/ZIP file or directory and a new XLSX output path.
- **Debug:** set a breakpoint in `src/mgc_pipeline/pipeline.py`, press `F5`, and choose **MGC: Debug TFM pipeline**.

Tasks use the project interpreter without manual environment activation. TFM/full-data tasks regenerate their respective `vscode_` outputs; save manually reviewed results separately. Configure local input paths in `.vscode/tasks.json` and `.vscode/launch.json`. Ordinary tests use synthetic fixtures; the full VS Code task supplies the local TFM/AidData inputs as well.

## Install and run

Requires Python 3.11 or newer. The runtime dependencies are openpyxl and PyYAML; no external account, model API or Node installation is needed.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'

python -m mgc_pipeline inspect data/ --output outputs/schema.json
python -m mgc_pipeline ingest data/ --output outputs/ingested.json
python -m mgc_pipeline run data/ --output outputs/research.xlsx
python -m mgc_pipeline run data/ --case "Tenke Fungurume" --output outputs/tfm.xlsx
python -m mgc_pipeline qc outputs/research.xlsx
pytest
```

Each input command accepts multiple files or directories, so the original files can remain wherever the researcher keeps them. Inspection and ingestion reports contain full source information; save them locally. Inputs are never changed. Output replacement requires `--force`. Keep manually reviewed workbooks separately from generated runs. Directory discovery excludes `.venv`, `.git`, `node_modules`, `outputs`, symlinks and Excel temporary files.

`run` produces the requested nine sheets and a **lossless JSON companion** with the same basename. Keep both files together. Long metadata (over 240 characters), long cell text (over 700 characters), and characters Excel cannot store use an explicit `@json:` pointer to keep the workbook readable and avoid Excel's cell limit. `read_output()` resolves these references automatically. Decimal values beyond Excel's numeric precision remain text in Excel and exact decimal strings in JSON. Raw source data, unmapped fields, missing markers and source review labels survive in `Source_Crosswalk`.

The Python API returns a `Database`:

```python
from mgc_pipeline import run

database = run(["data/"], config_paths=["config/datasets/new_source.yaml"])
draft_claims = database.tables["Evidence_Claim_Checks"]
```

## Data model

| Table / output sheet | Row meaning |
|---|---|
| Complexes_Facilities | One canonical asset complex, physical facility, or explicitly unclassified asset. `object_type` separates these identities. `complex_id` links a facility to a complex. |
| Entities | One canonical legal organization with aliases and namespaced identifiers. Legal companies never merge with physical assets. |
| Relationships | One evidenced, dated observation of equity, control, operator, finance, offtake, guarantee, collateral or security-agent relationships, with typed endpoints. Unknown roles stay unresolved. |
| Transactions_Crosswalk | One source transaction observation or an explicitly synthetic event grouping. Includes amount type, funding scope, currency, price basis, tranche, parent and aggregation eligibility. |
| Evidence_Claim_Checks | One field or relationship observation with source hash, file, sheet, row, source URL and dates where available. All generated claims are draft. |
| Tasks_Issues | Imported research tasks and generated interpretation/matching/conflict issues, with human owner/reviewer fields. Imported completion labels stay in source metadata. |
| QC_Report | Reproducible findings. Warnings identify research work; errors identify broken structural or review invariants. |
| Source_Crosswalk | One imported source row, its original values, mapping and canonical object links. Unmapped/documentation rows remain retrievable. |
| Run_Log | Inputs, complete detected schemas, preambles, formula/visibility metadata, source attribution, duplicate-file notices, case-filter scope and run counts. |

Facility activities are represented as linked `activity` claims containing mineral, product and stage, so a multi-mineral facility is not duplicated. Relationship values retain their denominator, direct/indirect classification and date. The pipeline does not infer control from ownership or a state connection from bank lending.

Generated object and claim IDs are deterministic hashes of typed identities and source observations. Source-row IDs include the source content hash, sheet, row and original values. A changed source creates new source/claim IDs. Crosswalk identifiers have a configurable source namespace; equal IDs from unrelated datasets do not imply the same object. Full SHA-256 source hashes remain in provenance.

## Adding a source with YAML

Built-in profiles are in `src/mgc_pipeline/config/datasets/`. Editable examples are in `config/datasets/`. Use `--config path.yaml` or `--config directory/`. A profile with the same `id` replaces a bundled profile; overlapping different profiles fail clearly. No Python expressions or arbitrary code are executed from YAML.

```yaml
id: regional_register
match:
  filename: 'regional_*.csv'
namespace: regional_register_v1
tables:
  '*':
    kind: facility
    facility_level: facility
    columns:
      facility_name: Asset Label
      facility_id: Asset Code
      country: Host Nation
      latitude: North Coordinate
      longitude: East Coordinate
      operator: Operating Company
      source_url: Reference Link
```

Table keys match Excel sheet names or JSON paths with shell-style wildcards. CSV has an empty sheet name. Supported kinds: `facility`, `entity`, `relationship`, `transaction`, `ownership`, `role`, `evidence`, `activity`, `task`, `mixed`, `documentation`, `unmapped`. For `mixed`, a `row_type` column chooses `row_rules`.

Useful options:

- `header_row`: exact source row; otherwise inferred from the first 20 nonempty rows. Header choices, ambiguous mappings and duplicate columns are reported.
- `columns`: canonical field to source-column name, or a transform mapping. `null` disables an unsafe automatic mapping. `optional_columns` applies only if the source column exists.
- Transform mapping: `{column: 'Name / Country', split: ' / ', index: 0}`, `{column: 'Percent', regex: '^([0-9.]+)%', group: 1}`, `{literal: value}`, or a controlled `map` dictionary. No unrestricted expressions.
- `defaults`: explicit source semantics such as amount type, amount scope and price basis. A source default does not confer verification.
- `ownership_scale`: use `100` for fractions such as `0.8`; `1` for percentages such as `80`. Never inferred from a value of `1`.
- `amount_scale`: explicit factor for amounts recorded in thousands or millions. Currency conversions are not inferred.
- `value_maps`: canonical field to controlled spelling substitutions, such as country abbreviations. Original labels remain in the source crosswalk.
- `party_separator`: exact delimiter, default `;`. Commas are not split because legal company names often contain them.
- `facility_level`: `asset_complex`, `facility` or `unclassified_asset`; `facility_exclude_regex` retains unallocable records without inventing facilities.
- `event_namespace`: shared identifier system for transaction event IDs. Do not share it across unrelated publishers.
- `entity_aliases`: a researcher-maintained alias-to-canonical-name dictionary. Exact normalized spelling and jurisdiction may match; fuzzy results always become review candidates.
- `entity_identity_keys` and `facility_identity_keys`: external ID to agreed canonical key. Use these only after a researcher accepts a cross-source identity match. Object types remain separate even when keys match.
- `case_context: workbook`: include a whole tracker workbook when its asset name/alias matches `--case`. Other sources select matching asset rows and linked event rows. Case filtering uses names and explicit links, not narrative substring matches.

The detector recognizes common field labels, normalizes Unicode/case/punctuation and reports primitive column types. Ambiguous field mappings remain unmapped until configured. Nested JSON objects within records are flattened; arrays in a row remain arrays. Tables in an object such as `{"facilities": [...], "entities": [...]}` receive separate JSON-path sheet names. Unknown or narrative schemas are preserved and queued for mapping; the pipeline does not invent a reliable schema from free text.

## Transactions and counting

Amounts are classified as acquisition price, loan total, tranche, lender share, project cost, expansion expenditure, funding-scope total or unknown. Acquisition counterparties are kept as acquirers/sellers instead of being called borrowers/lenders.

An event group is a **structural record with no amount**. Explicit parents and configured event/tranche semantics connect observations. Children are excluded from parent-level totals. Duplicate comparable totals retain both evidence observations but nominate only one draft candidate. Conflicting comparable totals have no selected amount. Amounts with missing currency/category remain outside candidate totals. Source exclusions and debt rescheduling/forgiveness are not new financing commitments.

`candidate_totals(database, amount_type=..., amount_scope=..., price_basis=...)` requires a category, funding scope and price basis and returns separate totals by currency. These are exploratory draft totals, not approved research results. Never add totals across funding scopes: an official-funding slice may overlap an all-financier total. Missing numbers stay null; the function does not infer a loan total by adding incomplete lender shares.

The AidData profile uses `Loan_Event_ID` plus tranche, and preserves `Parent_ID` as a related-activity identifier. It explicitly distinguishes Chinese official finance from all-financier totals. It preserves the source `Recommended_for_Aggregates` field without treating it as human approval in this project. Source roles such as `Operator_Owner` remain participation observations until a researcher determines the specific relationship.

## Missing data, review and QC

Controlled missing codes: `not_yet_searched`, `not_found_after_search`, `not_disclosed`, `not_applicable`, `verified_none`. A plain blank/unknown is unsearched; it cannot prove a completed search or verified absence. Explicit source missing codes are preserved as unverified source assertions. A genuine zero remains zero. A row-level missing code does not erase a present amount.

Researchers can edit review fields in a separate copy of the workbook, then run `qc` on that copy. QC re-reads those cells and never advances any state. `researcher_checked` requires a researcher; `peer_checked` and `approved` require a different reviewer; `approved` also requires `source_verified=true` and `source_verified_by`. These checks validate recorded prerequisites; a local file cannot authenticate a person's identity or attest that they actually reviewed a source. There is no automation command to approve claims.

QC checks coordinates and precision, reused facility coordinates, possible duplicates, ownership percentages and partial totals, conflicting comparable amounts/dates/claims, parent cycles, potential double counting, orphan references, missing URLs/provenance and invalid review states. Ownership totals below 100% are warnings about incomplete coverage, not permission to manufacture the remaining shares. Cross-source identities that are not yet matched cannot reliably be checked for cross-source factual conflicts; resolve those identities first.

`qc` exits `2` for errors by default. Use `--fail-on warning` for stricter runs, or `--fail-on never` to generate a report without failing. Read/configuration failures exit `1`. Warnings in research data are expected and are not silently fixed.

## Provenance, input handling and limits

- The original `run` command makes no network or model calls. The optional location `search`/`serve` commands can fetch explicitly registered sources with `--fetch`. No formula, macro, or source instruction execution.
- UTF-8/UTF-16 CSV with delimiter detection and physical start-line provenance; unknown encodings fail explicitly.
- Hidden Excel sheets are inspected. Formula text and cached values are recorded; missing/stale caches require review. Macros and external links are not executed.
- ZIPs are read in memory, with traversal/symlink checks, duplicate-member rejection and expansion/depth limits. Unsupported members are logged.
- Source text beginning with `=` stays literal text in exported Excel. Potential AI instructions/restrictions in source cells produce alerts and remain data.
- Default limits: 256 MiB per source and cumulative archive expansion, 500,000 rows per table, 2,000 ZIP/XLSX members and three ZIP nesting levels. The initial implementation loads tables in memory and is intended for research-scale datasets, not a distributed data lake.
- A signature scan cannot guarantee discovery of every hidden instruction or AI-use restriction. The imported source review state never overrides draft-only automation.

## Tests and source integration

`pytest` exercises heterogeneous formats, exact/alias/fuzzy resolution, preservation of unknown fields, source provenance, missing values, archive safety, workbook round-trips, transaction hierarchy and human-review safeguards.

The opt-in integration test uses real local files without bundling or redistributing them:

```bash
export MGC_TEST_INPUTS='["data/tracker.xlsx", "data/pilot.xlsx", "data/aiddata.zip"]'
pytest -m integration
```

That test is specifically an acceptance fixture for the inspected TFM/AidData files. The core implementation contains no TFM-specific code. Local inspection reports and original datasets are deliberately excluded from Git. See [location validation](VALIDATION_LOCATION.md) for the reproducible framework checks.

## Package layout

```text
src/mgc_pipeline/
  ingestion/          discovery and safe CSV/XLSX/JSON/ZIP readers
  schema_mapping/     schema detection and declarative YAML mapping
  entity_resolution/  canonical names, aliases, source IDs, match candidates
  facility_resolution/ separate complex/facility identities
  relationships/      typed relationship observations
  transactions/       amount semantics, hierarchy and candidate totals
  evidence/           draft-only claim creation and review validation
  output/             Excel export, lossless JSON and output reader
  config/datasets/    bundled source profiles
  models.py           canonical table contracts and stable IDs
  missing.py          explicit missing codes and conservative number parsing
  qc.py               independent validation
  pipeline.py         staged orchestration
  cli.py              command-line interface
tests/                synthetic tests and opt-in source acceptance test
```

AidData source attribution and license notices are retained in `Run_Log`, `Source_Crosswalk` and the original input files. The input dataset's license is separate from the package implementation. Source URLs in output are retrieval pointers, not a claim that the cited pages have been opened or verified by this pipeline.
