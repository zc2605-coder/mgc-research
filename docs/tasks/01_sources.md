# Task 1: Source discovery and acquisition (Owner A)

The first implementation is available on `feature/source-connectors`; see [commands, output contracts, validation, and remaining work](01_sources_handoff.md).

Goal: given a location/country, produce accessible, traceable source snapshots and explicit coverage gaps.

Primary files: `research/sources.py`, `research/store.py`, `location/catalog.py`, and `config/research/`. The current foundation includes public HTTP retrieval, HTML/PDF text indexing, hashes, access/OCR/restriction alerts, and explicit catalogues. The next stage adds discovery and source-specific connectors.

- Integrate AidData data and methodology; retain Mining_Site_ID and Loan_Event_ID and register original-source URLs for follow-up.
- Use CGSP's tracker and company map for discovery and cross-checking; document coverage differences with AidData.
- Connect CMOC annual/ESG/interim disclosures and original HKEX filings. Resolve catalogue entries to documents and record publication and retrieval dates separately.
- Add TFM host-country and contract sources from ITIE-RDC, CTCPM, and ResourceContracts. Represent 403 responses, scanned documents, and dynamic pages as explicit gaps.
- Use Maus v2/dated imagery where feasible. Audit access and data availability for both Landry studies. Downloading a catalogue does not complete spatial analysis or literature review.
- Create separate catalogues for new countries/mines. Add any web-search service behind a provider interface, keep credentials in environment variables, and treat search snippets as discovery only.

Deliverable interface: `prepare_documents(...) -> list[SourceSnapshot]`, using the fields in LOCATION_FRAMEWORK. Dynamic pages without usable text must not be reported as fully extracted. Updated or failed URLs must not erase historical snapshots and failed attempts.

Acceptance: demonstrate HTML, a text-readable PDF, an access failure, and an OCR requirement; reuse snapshots offline; generate a new hash after content changes; reject duplicate source IDs; keep `source_verified=false`. Every required TFM source family has an access record or documented gap. Do not bypass login barriers or paywalls.

Handoff to B: snapshots, exact source locators, and access restrictions. Handoff to C: coverage and error fields. Keep presentation changes in C's scope.
