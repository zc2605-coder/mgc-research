MGC research data package (2026-12-04)

Unzip this file in the root of the mgc-research checkout (the folder that contains
pyproject.toml). It adds only git-ignored folders:

  outputs/integration.json                            imported database (from the four inputs)
  outputs/source-a-final-2026-11-09/expanded-catalog.yaml   TFM source catalogue
  outputs/task-b-input-snapshots-2026-11-11.json      source snapshot file used by the real-data tests
  research/source-a-validated-2026-11-08/             TFM source snapshots, index, OCR
  research/brasil-demo/                               Boa Vista (Brazil) source snapshots
  research/manual-brasil/                             manually captured Brazil pages and the Goias record
  research/inputs/                                    the four input files used to build integration.json

All snapshots and extracted values are drafts (source_verified = false). Researcher
workbooks (Zhe_*.xlsx) are draft research by Zhe Chen; do not overwrite them, work on copies.
Do not commit any of these folders. See docs/RUNNING.md in the repository.
