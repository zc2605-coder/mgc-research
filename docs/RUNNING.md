# Running the real cases (TFM and Boa Vista)

The repository holds code and catalogues only. The imported database, source snapshots and input workbooks are shared separately as a data package, because they are large, generated or researcher-owned. This page takes a fresh checkout to the two working search screens.

## 1. Code and environment

Python 3.11 or newer.

```bash
git clone git@github.com:zc2605-coder/mgc-research.git
cd mgc-research
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e '.[research,test]'
```

The VS Code launchers expect the environment at `.venv` in the repository root.

## 2. Data package

Download the latest data package, currently `mgc-data-2026-12-04.zip`, from the repository's [Releases](https://github.com/zc2605-coder/mgc-research/releases/latest) page (repository members only) and unzip it **in the repository root**, the folder that contains `pyproject.toml`:

```bash
unzip -o ~/Downloads/mgc-data-2026-12-04.zip
```

It only creates git-ignored paths:

| Path | Contents |
|---|---|
| `outputs/integration.json` | Database imported from the four inputs below |
| `outputs/source-a-final-2026-11-09/expanded-catalog.yaml` | TFM source catalogue used by the TFM launcher |
| `outputs/task-b-input-snapshots-2026-11-11.json` | Source snapshot file used by the real-data tests |
| `research/source-a-validated-2026-11-08/` | TFM source snapshots, page index and OCR |
| `research/brasil-demo/` | Boa Vista (Brazil) source snapshots |
| `research/manual-brasil/` | Manually captured CMOC Brazil pages and the Goiás licence record (the Goiás portal forbids automated tools) |
| `research/inputs/` | `Zhe_TFM.xlsx`, `Zhe_NB_Cmoc_brasil.xlsx`, `MGC_TFM_Pilot_Case1.xlsx`, AidData CFTM 2.0 ZIP |

Never commit these folders. The researcher workbooks are draft research; work on copies.

## 3. Open the search screen

In VS Code: **Run and Debug** (left bar) → choose a launcher → ▶.

| Launcher | Search for | Address |
|---|---|---|
| MGC: Location search UI — Boa Vista (Brazil) | `Boa Vista` | http://127.0.0.1:8765 |
| MGC: Location search UI — TFM (DRC) | `TFM` or `Tenke Fungurume` | http://127.0.0.1:8766 |

Stop with the red square. "Address already in use" means the previous server is still running. The server reads data and snapshots once at startup: restart it after changing inputs, catalogues or code.

Without VS Code, the same searches as files:

```bash
python -m mgc_pipeline search --database outputs/integration.json \
  --catalog config/research/cmoc_brasil.yaml --workspace research/brasil-demo \
  --place "Boa Vista" --output outputs/search-boa-vista-$(date +%F)

python -m mgc_pipeline search --database outputs/integration.json \
  --catalog outputs/source-a-final-2026-11-09/expanded-catalog.yaml \
  --workspace research/source-a-validated-2026-11-08 \
  --place TFM --output outputs/search-tfm-$(date +%F)
```

Each writes `report.html` and `results.json`. Expected on the 2026-12-04 package: Boa Vista 1 candidate and 18 field drafts (8 distinct statements); TFM 5 candidates and 90 field drafts. Any of the 90 mines in the data, for example `Las Bambas`, returns an overview card from the datasets. Four TFM sources are recorded as unavailable (HTTP 403 from ResourceContracts and ScienceDirect) and four Brazil PDFs are not yet fetched; these are documented gaps, not errors.

Evaluate the Boa Vista result against the researcher workbook:

```bash
python -m mgc_pipeline evaluate --results outputs/search-boa-vista-YYYY-MM-DD/results.json \
  --reference config/evaluation/cmoc_brasil_boa_vista.yaml --output outputs/eval-boa-vista-$(date +%F)
```

## 4. Rebuild the database after changing an input

```bash
python -m mgc_pipeline run research/inputs/AidData_Chinese_Financing_for_Transition_Minerals_Version_2.0.zip \
  research/inputs/MGC_TFM_Pilot_Case1.xlsx research/inputs/Zhe_NB_Cmoc_brasil.xlsx research/inputs/Zhe_TFM.xlsx \
  --output outputs/integration.xlsx --force
```

This rewrites `outputs/integration.xlsx` and `outputs/integration.json`. With unchanged inputs the records are the same as in the package; only file paths and which transaction anchors a QC conflict row can differ. Transaction rows attach to an asset only through a `facility_id` that matches a facility in the same workbook; rows without one appear under "Unlinked transactions in the same input file".

## 5. Adding sources

1. Register the source in a catalogue (`config/research/*.yaml`) with `source_id`, `family`, `title`, `url` or `local_path`, `role`, and `published_date` when known. Relative `local_path` values are read from the catalogue's own folder.
2. Fetch it once with network access by adding `--fetch` to a search with that catalogue and workspace. Already cached sources are reused; changed URLs get a new snapshot and old snapshots are kept.
3. Search again without `--fetch`: everything now runs offline from the workspace.

Registering or fetching a source never makes a value verified. Do not bypass logins, paywalls or sites that forbid automated access; record them as gaps and capture them by hand where allowed.

Note: the TFM launcher reads `expanded-catalog.yaml`. Sources added to `config/research/tfm.yaml` after 2026-11-09 (the 2026-11-24 source access audit) are not in it yet and have no snapshots in the package.

## 6. Tests

```bash
pytest -q                        # as on GitHub CI; real-data tests are skipped
MGC_TEST_DATABASE=outputs/integration.json \
MGC_TEST_DOCUMENTS=outputs/task-b-input-snapshots-2026-11-11.json \
MGC_TEST_INPUTS='["research/inputs/AidData_Chinese_Financing_for_Transition_Minerals_Version_2.0.zip","research/inputs/MGC_TFM_Pilot_Case1.xlsx","research/inputs/Zhe_NB_Cmoc_brasil.xlsx","research/inputs/Zhe_TFM.xlsx"]' \
pytest -q                        # with local data
```
