# Required sources: registration, retrieval, and completed research

These source families come from the two previously reviewed project blueprints. Researchers must confirm case applicability, research cutoffs, and document versions. The TFM catalogue's `as_of` is a historical configuration date. Retrieval does not establish that a document was published before that date, and the current framework does not enforce a historical publication cutoff.

| Source | Research purpose | v0.2 support | Human work or future connector |
|---|---|---|---|
| AidData CFTM v2 + methodology | Facility/finance discovery; Mining_Site_ID, Loan_Event_ID, original URLs | ZIP/XLSX ingestion, namespaces, transaction hierarchy, catalogue/profile search | Read methodology and original loan evidence; coverage does not establish current ownership |
| CGSP tracker + company map | Discover candidates and compare coverage | Registered pages and readable HTML | Dynamic map details; cross-check AidData and identify candidates beyond its financing frame |
| CMOC ESG/annual/interim reports | Minerals, production, facilities, ownership disclosures | PDF text index and catalogue discovery | Choose appropriate versions at the research cutoff; verify fields and effective dates |
| HKEX | Original announcements, acquisitions, transaction completion | Registered search entry point | Dynamic search and attachment retrieval; catalogue pages are not transaction evidence |
| ITIE-RDC / CTCPM | Host-country entities, contracts, permits | Page/document retrieval and OCR flags | Historical versus current permits, contract effect, amendments |
| ResourceContracts | Bounded contract-clause research | Original URL registration and access failures | Obtain accessible copies/OCR; locate clauses, parties, dates, and bindingness; do not bypass 403 barriers |
| Maus v2 + dated imagery | Spatial candidates where feasible | Source catalogue registration | Read spatial files, match coordinates, and inspect imagery; geometry does not establish ownership |
| Both Landry studies | Literature and data-access audit | Publication entry points and access status | Read/request accessible versions and assess data permissions; commercial raw-data access is not a prerequisite |

The historical local cache registered 18 TFM sources: 13 retrieved and 5 failed. Failures were a CMOC annual-report path returning 404, and two ResourceContracts and two Landry entries returning 403. These are historical access observations, not a guarantee of current availability or completion of 13 research requirements. Cached documents are not committed to Git.

Each run exposes source-level status. Readable text establishes searchability, not accuracy, completeness, or relevance to the mine. Some pages are catalogues and some documents are scans. Automated `required_sources.verified` remains 0.

For another country or mine, create a separate catalogue with relevant company disclosures, host-country registries, and contracts. The TFM catalogue does not claim coverage for other locations. Task 1 develops discovery/connectors; Task 2 develops traceable field extraction; Task 3 exposes gaps and integrates the workflow.
