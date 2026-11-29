# MGC Research

A reusable research program for Mapping Global China's critical-minerals project: **enter a location → retrieve relevant records and source passages → export traceable research drafts**. The Python package retains the name `mgc-pipeline`; the broader program lives in the `mgc-research` repository.

**Automation creates drafts only. Source verification, ambiguous matches, conflicting evidence, peer review, and final approval remain human responsibilities.**

## Current capabilities

- Read CSV, XLSX, JSON, and ZIP datasets into facilities, entities, relationships, transactions, evidence, tasks, and QC tables.
- Search by mine name, multilingual alias, or country and retrieve linked records.
- Fetch explicitly registered public webpages/PDFs or index local documents, preserving URLs, page locations, hashes, and retrieval timestamps.
- Export HTML reports, complete JSON, required-source coverage, and human follow-up tasks.
- Use a simple local search form or run multiple location queries through the CLI.

This is a **working foundation**. Its scope is the data and source catalogues you supply. Whole-web discovery for arbitrary locations, OCR, full contract interpretation, and automatic factual verification are not implemented.

## Install and try the demo

Requires Python 3.11+. No model API key is needed. All demo places and companies are fictional.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,test]'

# Start the form, then open http://127.0.0.1:8765
mgc-research serve --input examples/demo/facilities.csv \
  --catalog examples/demo/sources.yaml --workspace research/demo
```

Search for **Example Copper Mine**, **Example Nickel Mine**, or **Demo Republic**. Click **Download JSON** to save the current result. The server loads a fixed snapshot at startup; restart after changing inputs. Stop it with Ctrl+C.

To generate files directly:

```bash
mgc-research search --place 'Example Copper Mine' --place 'Example Nickel Mine' \
  --input examples/demo/facilities.csv \
  --catalog examples/demo/sources.yaml --workspace research/demo \
  --output outputs/demo-001
```

Open `outputs/demo-001/report.html` to read the report. `results.json` contains complete records and provenance. Use a new output directory for each run to protect researcher-edited results.

`python -m mgc_pipeline`, `mgc-pipeline`, and `python main_pipeline.py` accept the same arguments. The root script is an entry point; implementation lives in `src/mgc_pipeline/`.

## Use different data

```bash
# Inspect headers and detected mappings first
mgc-research inspect '/path/to/new_data.zip'

# Query raw files or dataset directories
mgc-research search --place 'Your mine name' \
  --input '/path/to/new_data.zip' '/path/to/tracker.xlsx' \
  --output outputs/my-case-001

# Reuse an existing standardized database
mgc-research search --place 'Tenke Fungurume' \
  --database outputs/integration.json --output outputs/tfm-001
```

For unfamiliar headers, adapt `config/datasets/regional.example.yaml` and pass `--config path/to/mapping.yaml`. Ambiguous places remain separate candidates. Use `--country` with the country label recorded in your data, or add a query alias with `--alias`. Repeat `--place` for multiple locations.

For new webpages or PDFs, copy `config/research/general.example.yaml` and register `source_id`, `family`, `url` or `local_path`, and `role`. Local paths are resolved relative to the YAML file. Catalogue/search pages use `discovery`; original reports use `evidence_candidate` and still require human verification.

```bash
mgc-research search --place 'Your mine name' \
  --input '/path/to/data.csv' --catalog config/research/my-case.yaml \
  --workspace research/my-case --fetch --output outputs/my-case-002
```

Only `--fetch` permits requests to registered public URLs. Without it, the program uses saved snapshots and reports unfetched sources as gaps. Use `--fetch --refresh` to update remote snapshots. Access failures, scans, and empty pages become follow-up tasks. Login barriers and paywalls are not bypassed.

## TFM and required resources

`config/research/tfm.yaml` is a TFM-specific starting catalogue covering AidData, CGSP, CMOC, HKEX, ITIE-RDC, CTCPM, ResourceContracts, Maus, and Landry. It records known access gaps; **registration or retrieval does not mean the research requirement is complete**. See [source requirements](docs/SOURCE_REQUIREMENTS.md).

Original workbooks, ZIPs, PDFs, downloaded caches, and research results remain local and are shared as a separate data package. To run the real TFM and Boa Vista searches from a fresh checkout, follow [Running the real cases](docs/RUNNING.md).

## Development and three-person work plan

- [Architecture, interfaces, and review of the supplied script](docs/LOCATION_FRAMEWORK.md)
- [Three-person work plan](docs/TEAM_TASKS.md): source acquisition; location matching and extraction; interface and integration
- [Detailed data-pipeline guide](docs/DATA_PIPELINE.md)
- [Validation record](docs/VALIDATION_LOCATION.md)

```bash
pytest
# Optional local integration; original research data is not bundled
MGC_TEST_INPUTS='["/path/to/tracker.xlsx","/path/to/pilot.xlsx","/path/to/aiddata.zip"]' pytest
```

In VS Code, choose **Terminal → Run Task → MGC: Start location search (demo)**. **MGC: Search a location (existing data)** prompts for a location and database path. Existing data-processing tasks remain available.

## Research boundaries

Imported `approved` or `peer_checked` labels never approve newly derived records. Source values, missing-value distinctions, dates, transaction hierarchy, and crosswalks remain traceable. Document passages are evidence candidates requiring interpretation. Reports expose unfetched, failed, out-of-scope, OCR-dependent, quarantined, and unverified sources.

The local interface binds to `127.0.0.1`. Use one writer per cache workspace. This basic HTTP server is not a public multiuser deployment. Source licensing is separate from program code; downloading a document does not grant permission to republish its full text.
