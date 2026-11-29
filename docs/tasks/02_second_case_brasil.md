# B update: second real case (CMOC Brasil, Mina Boa Vista)

Status: 18 November 2026, `feature/location-extraction`. Rule version `statement-rules/3`.

## Why this case

The project status named an independently evaluated second real mine as the next priority. Zhe Chen's draft workbook `Zhe_NB_Cmoc_brasil.xlsx` codes Mina Boa Vista (niobium, Catalão, Brazil) with facility, ownership, operator, acquisition and evidence rows. It is used as a reference file: a researcher's draft coding, not verified truth.

The saved CMOC/HKEX snapshots from the TFM workspace also cover the Brazilian niobium business, so the case could be run offline on real text. Live fetching of the Brazil-specific sources (CMOC Brasil site, Goiás licence, ANM, UnB study, 2019 HKEX filing) was not possible from this environment; they are registered as gaps.

## What the first run showed

With the existing rules the query found 15 passages but only mineral and stage drafts (2 of 8 extractable reference facts). The CMOC reports name the mine differently from the workbook and express ownership in two steps:

- "Niobium Mine in Brazil" is a defined term: "the Boa Vista niobium mine located in the Catalão mining area in Brazil, which is owned by CMOC Brasil".
- "CMOC holds a 100% equity interest in CMOC Brasil" is an entity-level statement. CMOC Brasil also holds phosphate and gold businesses.
- The acquisition appears as a slide bullet: "Acquired 100% equity of Brazil's Nb & P business for USD1.5bn" (no subject; the perimeter includes phosphate).
- PDF text drops spaces ("BoaVista Niobium Mine").
- DEFINITIONS pages have no full stops, so a whole page became one statement; any qualifier anywhere in it suppressed every entry.

## Changes

| Change | Where | Boundary |
|---|---|---|
| Lost-space matching ("BoaVista") | `statement_rules.alias_regex`, `text.contains` | Only joints between alphabetic words of 3+ letters; short tokens never merge |
| DEFINITIONS entries split into separate statements | `statement_rules.statements` | Only on pages with a DEFINITIONS heading; prose quotes unchanged |
| `location` field: "<target> [mine] located in the X [mining area] [in Country]" | `statement_rules` | Place name as written; no geocoding or hierarchy decision |
| `owner` field: "<target> ..., which is (wholly) owned by X" | `statement_rules` | No percentage is created; `percentage_stated: false` |
| Catalogue `related_entities` and a separate entity pass | `location/related.py`, `query.py` | Equity/finance only; results go to `related_entity_claims`, never asset fields or coverage |
| Ownership chain candidates | `related.ownership_chains` | Joins two explicit statements through a registered name; `effective_interest` is never computed |
| Slide-style "Acquired ... for USD..." with implicit issuer | `statement_rules` | `actor_attribution: implicit_issuer_requires_review`; date labels ("2016 October") are never actors |
| Alias leads from DEFINITIONS | `location/aliases.py` | Leads only; nothing expands the search automatically |
| Reference evaluation and `evaluate` CLI | `location/evaluation.py`, `cli.py` | Measures agreement with one coding; separates extraction misses from unfetched sources and fields without rules |

New files: `config/research/cmoc_brasil.yaml` (catalogue: aliases, related entities, places, 7 requirement families, 16 sources) and `config/evaluation/cmoc_brasil_boa_vista.yaml` (14 expectations from the workbook).

## Result on real text

| | Before | After |
|---|---:|---:|
| Reference facts in retrieved sources that rules address | 2/8 | 7/8 |
| Document drafts agreeing with the reference | 6 | 19 |
| Drafts disagreeing with the reference | 0 | 0 |
| Unexpected asset-level financing drafts | 0 | 0 |

Found: mineral, stage, location (Catalão), owning entity (CMOC Brasil), the ownership chain CMOC → 100% → CMOC Brasil → owns mine (no indirect share computed), the USD 1.5bn price as a business-perimeter observation, and "Niobium Mine in Brazil" as a defined name.

Still missed or out of reach:

- Product (ferroniobium): the source says "It ... with ferroniobium as its primary product", about the company. Pronoun resolution is deliberately out of scope.
- Completion date (1 Oct 2016), coordinates, mining method, licence/CNPJ: only in sources that were not fetched.
- Seller (Anglo American): mentioned only in an indemnity note; there is no seller field yet.

## Round 2: Brazil-specific sources (18 November, later)

Sources were fetched through the desktop app's built-in browser, because the command-line environments had no outbound network.

| Source | Result |
|---|---|
| CMOC Brazil business page | Captured as text (`research/manual-brasil/`), HTML hash recorded |
| CMOC Brasil niobium page (Portuguese) | Captured as text, HTML hash recorded |
| CMOC Brasil sustainability report | Workbook's 2023 link returns 404; the 2025 report was downloaded (12 MB, hash recorded) |
| ANM Desempenho Mineral GO/DF 2017 | Downloaded (11.5 MB, hash recorded) |
| UnB technical study | Downloaded (3.8 MB, hash recorded) |
| HKEX 2019 filing | Downloaded (2.8 MB, hash recorded) |
| Goiás licence portal | **Not used.** The portal forbids automated query tools. The catalogue now points to a manual record of the researcher's hand-entered values |

The four PDFs are in the browser's download folder and still need to be moved into `research/manual-brasil/` and indexed.

The business page names the mine "NML niobium mine" (added as an alias) and states "CMOC indirectly holds a 100% stake in NML niobium mine in Brazil", an asset-level statement. Three rule changes let the existing pipeline read it:

- Equity clauses accept "directly/indirectly holds" and record the path.
- "ferro-niobium" is a product spelling of ferroniobium.
- Web text that lost the space after a full stop ("Brazil.The mine") is split into sentences; abbreviations and decimals are unaffected.
- A sentence starting "The mine's ... with X as the main product" can attach a product to the immediately preceding asset statement, as a bounded context candidate.

Evaluation after round 2: **8 of 8** reference facts in indexed sources found (ownership now matched by the asset-level statement, not only the chain); 20 agreeing drafts, 0 disagreeing. Whether "NML niobium mine" and Mina Boa Vista are the same asset is left for the researcher.

## Data finding: transactions without a facility link (28 November)

Both researcher workbooks list transactions without a `facility_id` column, so the importer could not attach them to an asset: `Zhe_NB_Cmoc_brasil.xlsx` (TXN_BR_2016_ACQ, TXN_BR_FINANCE_SEARCH) and `Zhe_TFM.xlsx` (nine 2016–2017 acquisitions, loans and tranches). The search correctly did not attach them through the parent company. They are now shown as `unlinked_same_file_transactions`, only for case files that define at most three assets, so a global dataset such as AidData never floods the list. The lasting fix is to add a `facility_id` (or `mine_id`/`site_id`) column to those transaction rows and re-import.

**Importer fix (28 November, local, not yet pushed).** The importer used to ignore `facility_id` on transaction rows: only activity rows were looked up by ID. Transaction rows without a `facility_name` now attach to the facility with that ID in the same source, whatever the sheet order; an unknown ID never creates a facility. Re-importing the four current inputs gives identical tables (Run_Log aside). On *copies* of the two workbooks with a `facility_id` column added (FAC_BR_BV_001 on the two Brazil rows, FAC_TFM_001 on the nine TFM rows), all 11 transactions attach and the unlinked-lead list is empty for both assets. Whether to add the column to the real workbooks is the researcher's decision; in particular TXN_BR_2016_ACQ is the purchase of the whole "Brazil Nb & P business", a business perimeter rather than the mine alone, so linking it to Mina Boa Vista needs a scope note. The search now also lists the acquirer and seller of a linked transaction under Entities (named parties only, no parent-company fan-out).

**Search speed.** `observation_frames` checked every sentence against every known asset name. That check is now only made for matched sentences or while a context anchor is open; output is unchanged. A Boa Vista search on the full database fell from about 81 s to about 11 s.

## TFM regression

Same snapshots and database as the 12 November report. No TFM field draft was removed; tables, passages, transaction candidates and the duplicate-loan review are unchanged. Eight drafts were added, all from the TFM definitions entry "TFM Copper and Cobalt Mine" (copper/cobalt, mining), which the one-statement page had previously hidden. Two spurious `qualified_statement` issues disappeared. One new alias lead appears: "TFM Copper and Cobalt Mine".

## Run it

On a machine with the saved workspace:

```bash
.venv/bin/python -m mgc_pipeline search --place "Boa Vista" --database outputs/integration.json \
  --catalog config/research/cmoc_brasil.yaml --workspace research/source-a-validated-2026-11-08 \
  --max-passages 300 --output outputs/brasil-boa-vista-run
.venv/bin/python -m mgc_pipeline evaluate --results outputs/brasil-boa-vista-run/results.json \
  --reference config/evaluation/cmoc_brasil_boa_vista.yaml --output outputs/brasil-boa-vista-eval
```

Add `--fetch` where network access allows, to retrieve the Brazil-specific sources. Then update `in_retrieved_sources` in the reference file for facts that become available.

Acceptance test on local data (skipped otherwise):

```bash
MGC_TEST_DOCUMENTS=outputs/task-b-input-snapshots-2026-11-11.json MGC_TEST_DATABASE=outputs/integration.json \
  .venv/bin/python -m pytest tests/test_second_case.py
```

## Next

1. Fetch the Brazil-specific sources and re-run the evaluation.
2. Ask a second researcher to review both the workbook and the drafts (TASK_BR_03). The reference is unreviewed.
3. A third case from a different issuer and language, so the rules are not tuned only to CMOC disclosures.
