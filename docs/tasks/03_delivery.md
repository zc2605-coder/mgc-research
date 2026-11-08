# Task 3: Search interface, outputs, and integration (Owner C)

Goal: let researchers enter locations, inspect candidates and provenance, export results, and understand outstanding work.

Primary files: `cli.py`, `main_pipeline.py`, `location/web.py`, `location/report.py`, `.vscode/`, `tests/`, and README. The foundation includes a local form, batch CLI, and HTML/JSON exports. The server runs on the local machine only.

- Keep the offline demo runnable with one command. Researchers must be able to replace CSV/XLSX/JSON/ZIP inputs or source catalogues without editing Python.
- Add candidate selection, field/relationship/transaction views, source locators, access status, and required-source coverage.
- Display retrieval timestamps, fact-effective dates, and draft status. An empty search must not imply that a location does not exist.
- Export research records and follow-up tasks. Preserve previous runs and protect researcher-edited files from regeneration.
- If researcher checks, independent peer review, and final approval become application workflows, add identity, separation of responsibilities, and audit records. Do not add automatic approval or allow extractors to advance review states.
- Provide integration fixtures and CI for A/B. Maintain installation instructions, examples, and VS Code tasks. Real datasets stay in local opt-in tests.

Deliverable interface: consume `location-query/1` without changing research facts while rendering. Preserve HTML/script escaping and keep credentials out of both browser responses and repository files.

Acceptance: demo works after installation in a clean environment; CLI and UI return the same candidates; every draft has traceable provenance; batch queries export correctly; one failed source does not hide other results; regression and real TFM/AidData integration tests pass.

Final integration: A acquires sources, B matches/extracts, and C merges and demonstrates the full workflow. Decide on a shared database and deployment only in the next stage.
