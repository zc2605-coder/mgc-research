# Parallel development

All three tracks can start from the same tested baseline. A/B/C are roles, not assigned people. Assign each GitHub issue to one named contributor when the team is known. Alternatively, give each track to an AI coding agent in its own checkout and have an integration owner review their changes. Creating branches does not start workers or grant repository access.

| Track | Branch | Owns | Can start immediately with |
|---|---|---|---|
| A: sources, [#1](https://github.com/zc2605-coder/mgc-research/issues/1) | `feature/source-connectors` | `research/`, `location/catalog.py`, `config/research/`, `tests/test_sources.py` | `examples/demo/sources.yaml` and local text fixtures |
| B: matching/extraction, [#2](https://github.com/zc2605-coder/mgc-research/issues/2) | `feature/location-extraction` | `location/query.py`, resolution/evidence/transaction modules, `tests/test_extraction.py` | Synthetic databases and document dictionaries in `tests/test_location.py` |
| C: interface/integration, [#3](https://github.com/zc2605-coder/mgc-research/issues/3) | `feature/research-interface` | `location/web.py`, `location/report.py`, `cli.py`, `.vscode/`, README, CI, `tests/test_delivery.py` | Demo query JSON from the command below |

Package paths above are relative to `src/mgc_pipeline/`. Test paths are relative to the repository root. Keep each track's new tests in its own file. Changes to `models.py`, `pyproject.toml`, shared schemas, and existing shared tests require coordination with C; do not independently change their contracts in three branches.

## Separate checkouts

Each person or agent needs a separate directory. Branches alone do not isolate simultaneous edits in one directory. For three contributors on one computer, use these separate clones:

```bash
git clone --branch feature/source-connectors git@github.com:zc2605-coder/mgc-research.git mgc-sources
git clone --branch feature/location-extraction git@github.com:zc2605-coder/mgc-research.git mgc-extraction
git clone --branch feature/research-interface git@github.com:zc2605-coder/mgc-research.git mgc-interface
```

Open the corresponding folder in VS Code. In each checkout, create a separate environment and install the package:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,test]'
python -m pytest -q
```

The repository is private; contributors need existing authorized access. Each checkout must use its own `research/` cache and `outputs/` directory. The current cache is single-writer. If running several interfaces on one computer, use different `--port` values such as 8765, 8766, and 8767.

## Stable handoffs

**A to B:** use `prepare_documents(...) -> list[dict]` as documented in [the architecture](LOCATION_FRAMEWORK.md). A snapshot supplies its source ID, family, role, URL/path, access status, hash, retrieval date, and indexed pages. A failed source remains an explicit access record. B can develop against synthetic snapshots before connectors are complete.

**B to C:** use `search(...) -> location-query/1`. Preserve the existing result keys and nine tables. C can render saved demo JSON before new extraction fields are implemented. Make additive changes first; discuss breaking changes and version changes before coding them.

Generate demo results offline in any checkout:

```bash
python -m mgc_pipeline search \
  --place 'Example Copper Mine' \
  --input examples/demo/facilities.csv \
  --catalog examples/demo/sources.yaml \
  --workspace research/parallel-demo \
  --output outputs/parallel-demo
```

This produces `outputs/parallel-demo/results.json` and `report.html`. Choose a new output directory on a repeat run. The source text is synthetic, so the demo can be shared without uploading the local TFM/AidData research files.

## First parallel milestone

1. A adds one source adapter and demonstrates successful, missing, and blocked-source outcomes with provenance.
2. B adds one field extractor with ambiguity/conflict fixtures, leaving unknown values missing and every generated claim in draft.
3. C adds a result view for candidates, provenance, and gaps using the existing JSON contract, with an offline CLI/UI integration test.

Each track opens a pull request to `main` that references its issue and records its tests and limitations. A and B do not need to finish before C starts. C coordinates integration and runs the combined regression suite after merging. Before a research release, run the local opt-in TFM/AidData integration test and a second location case; see [validation](VALIDATION_LOCATION.md).

Code review and research review are separate. Merging a pull request must never mark claims `peer_checked`, `approved`, or source-verified. Humans still confirm identities, original sources, conflicting evidence, and final research conclusions.
