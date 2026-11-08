# v0.2 validation record — 2026-11-08

Software checks are separate from factual verification. All generated research outputs remain draft; automation creates no peer_checked, approved, or source_verified=true records.

## Automated tests

Complete local run: **63 passed, 0 failed, 0 skipped**. `MGC_TEST_INPUTS` supplied the TFM tracker, CMOC Brasil tracker, TFM pilot, and AidData CFTM v2 ZIP. Tests use temporary outputs and do not edit original inputs. Without these local files, ordinary `pytest` skips one opt-in integration test.

Coverage includes heterogeneous formats, crosswalks, missing values, parent/child finance, amount semantics, QC, and review constraints. New location tests cover:

- Multilingual names, aliases, country collections, identical names in different countries, and no-match cases.
- Explicit asset/transaction/source-row links, including ownership, without expanding through shared companies into unrelated assets.
- Exact source offsets, pages, hashes, stable claim IDs, and a passage budget shared across matching sources.
- Discovery versus evidence candidates, case-catalogue scope, access failures, scans, and instruction/restriction alerts.
- Index integrity, changed source content, and no network retrieval without `--fetch`.
- HTML escaping, local JSON downloads, Host checks, and output-overwrite protection.
- Draft derivation from approved inputs without mutating the original objects.

## Actual runs

The CLI queried `TFM` and `Brazil` using the existing complete standardized database and local TFM source snapshots. English reports are saved under `outputs/location-research-english/` and remain local.

| Query | Asset candidates | Entities | Relationships | Transactions | Structured drafts | Evidence passages | Discovery hits |
|---|---:|---:|---:|---:|---:|---:|---:|
| TFM | 5 | 19 | 37 | 12 | 1,193 | 33 | 17 |
| Brazil | 3 | 9 | 9 | 3 | 332 | 0 | 0 |

TFM's five candidates include different source representations and asset levels; they are not five confirmed mines. Entity candidates are not confirmed unique legal organizations. Repeated identity observations can have multiple source rows, so claim counts are not counts of independent facts. Unlinked transactions/evidence are not guessed into the result.

TFM document search found 303 text windows and returned the configured maximum of 50: 33 evidence candidates and 17 discovery hits. Truncation is reported. The historical cache contains 13 retrieved sources and five failures; this run reused those snapshots and did not revisit every website. Brazil has no document matches because the catalogue is TFM-specific; the report marks it out of scope and requires a Brazil catalogue.

The fictional demo was also queried for both example mines. Each returned one asset candidate and one source passage. HTML and JSON exports succeeded.

## Packaging and interface

`mgc_pipeline-0.2.0-py3-none-any.whl` built successfully and included the location modules, source modules, and AidData YAML. A wheel installed into an independent temporary directory ran its CLI from outside the source checkout; dependencies came from the current test environment.

Browser checks confirmed that the local form returns TFM candidates, draft counts, ambiguity notices, sources, and passages. The interface uses the same `search()` contract as the CLI. English presentation is used throughout the current interface, documentation, examples, and task briefs. Multilingual input remains covered by internal tests.

Reports are software outputs. Whether their source evidence is correct and satisfies the blueprint remains a human research judgment.
