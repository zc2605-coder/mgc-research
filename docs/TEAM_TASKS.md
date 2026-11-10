# Three-person work plan

Shared outcome: enter a location and retrieve related assets, companies, ownership/financing records, original-source passages, coverage gaps, and human follow-up tasks. Version 0.2 provides running interfaces and examples. These three assignments define the next development stage. A/B/C are owner placeholders; no individual has been assigned.

| Task | Owner | Main deliverable | Brief | GitHub issue |
|---|---|---|---|---|
| 1. Source discovery and acquisition | A | Relevant sources, connectors, traceable document index | [Task 1](tasks/01_sources.md) | [#1](https://github.com/zc2605-coder/mgc-research/issues/1) |
| 2. Location matching and fact extraction | B | Place candidates, field drafts, ambiguity/conflict queues | [Task 2](tasks/02_extraction.md) | [#2](https://github.com/zc2605-coder/mgc-research/issues/2) |
| 3. Search interface, outputs, and integration | C | Input form, research results, exports, integration tests | [Task 3](tasks/03_delivery.md) | [#3](https://github.com/zc2605-coder/mgc-research/issues/3) |

Agree on the [interface contract](LOCATION_FRAMEWORK.md) first, then work independently using synthetic fixtures. A/B can supply mocked outputs so C does not have to wait for every live source. A's snapshots feed B; B's results feed C. Run unit tests before merging, then jointly validate real TFM/AidData inputs and a second country or mine.

The parallel branches are `feature/source-connectors`, `feature/location-extraction`, and `feature/research-interface`. Follow the [parallel development guide](PARALLEL_WORK.md) for separate checkouts, starting commands, ownership, and handoffs. C coordinates changes to `cli.py` and the root README. Review shared-schema changes together. Keep local datasets, downloaded caches, credentials, and reviewed research outputs out of the code repository.

B's first working milestone now includes explicit location hierarchy, field drafts, conflict groups and source-namespaced transaction candidates. The [B handoff](tasks/02_extraction_handoff.md) documents additive CLI/report changes for C to preserve. Its branch builds on A's source and OCR work; integration into `main` remains separate.

Acceptance order: complete one real location, handle ambiguous names and missing sources, then extend to another case. Changing a record to `approved` is never a way to pass automated tests. Approval, conflict adjudication, and source verification are research tasks.
