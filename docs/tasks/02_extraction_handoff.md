# B handoff: matching and statement extraction

The [12 November table update](02_table_update.md) adds opt-in cell indexing, `table_evidence` and `table-rules/1` claims. Their offsets use `indexed_table_text`, not native page text; C must retain this distinction. See the update for the full additive contract and current validation.

Implemented on `feature/location-extraction`, based on A's source/OCR commit `fe54202`. This is the first working deterministic extraction milestone, not a general document-understanding system. The existing `location-query/1` contract is extended additively; imported tables and source passages retain their previous meaning.

Current extension: the [November 11 narrative update](02_narrative_update.md) adds bounded product context, selected multi-party loans, acquisitions and repeated-event review. Its additive fields and acceptance results supplement the original contract below.

## Run the shareable example

From the repository root after installing `.[research,test]`:

```bash
python -m mgc_pipeline search \
  --place 'Falcon Mine' --place 'Birch Mine' \
  --input examples/extraction/facilities.csv \
  --catalog examples/extraction/sources.yaml \
  --workspace research/extraction-demo \
  --output outputs/extraction-demo
```

Open `outputs/extraction-demo/report.html`; `results.json` contains the complete machine-readable result. These inputs are explicitly fictional and safe to share as software fixtures. Use a new output directory for another run.

Falcon has two same-name candidates, 13 field drafts, one unresolved ownership conflict, and three transaction candidates. The two reports disagree about the same dated direct holding; an older observation is retained separately. A loan and its tranche keep their parent link, and `$0` keeps a genuine zero with unknown currency. Birch returns its own three drafts, without inheriting Falcon's financial records through their shared operator.

## Query and matching contract

```python
LocationQuery(
    place, country="", aliases=(), max_passages=50,
    kind="auto", selected_candidate_ids=(), max_field_claims=300,
)
```

The first four positional arguments remain compatible. CLI equivalents are `--query-kind`, repeated `--candidate-id`, and `--max-field-claims` (1–1000). A candidate ID must belong to the query's results. Selecting it filters the returned asset scope; it does **not** confirm identity or source verification.

- `asset`: match names and explicit aliases. Different records and asset levels remain separate.
- `country`: collect imported assets by their country label or a registered country alias.
- `city` / `region`: use explicit catalogue membership only. There is no automatic geocoding or proximity inference.
- `auto`: use the catalogue and existing name/country matching. Supply a kind when the intended scope is ambiguous.

Catalogue `places` entries may contain `place_id`, `name`, `aliases`, `kind`, `country`, `parent_id`, and `asset_ids`. Parent links define a hierarchy. Country context can be inherited from an explicit ancestor; IDs must be unique, parents must exist, and cycles are rejected. `examples/extraction/sources.yaml` demonstrates a country, city, and descendant asset. Try `--place 'Falcon City' --query-kind city` to collect the Exampleland member only. A shared parent company is never used to infer location membership.

## Additive result fields for C

| Key | Meaning |
|---|---|
| `selection` | Active candidate IDs and whether this is a collection; identity remains unconfirmed |
| `field_claims` | Structured document observations, separate from imported `tables` and raw `document_claims` |
| `field_coverage` | Returned draft count per field; missing means `no_supported_extraction`, never verified absence |
| `conflict_groups` | Comparable ownership/operator/explicit-event amount observations with different values; all versions retained |
| `transaction_candidates` | Source-namespaced event labels, parent candidates and amount observations; excluded from aggregation |
| `event_match_candidates` | Possible repeated loan observations, kept separate for human comparison |
| `extraction_scope` | Rule version, scanned statement count, claim limit, and limitations |
| `related_entity_claims` | Equity/finance statements about catalogue `related_entities` (legal entities or business perimeters); never asset fields, `asset_level: false` |
| `ownership_chain_candidates` | "Asset owned by X" joined with "Y holds p% of X"; `effective_interest` is always `null` |
| `alias_leads` | Report DEFINITIONS entries naming a registered target; unregistered terms are leads, never auto-added |
| `unlinked_same_file_transactions` | Transactions with no facility link from the same case file (≤3 assets) as the matched asset; leads only, never attributed or totalled |

Field drafts can now also have `field` = `owner` (stated owner, no percentage) and `location` (place name as written). See the [second-case update](02_second_case_brasil.md).

Every field claim includes:

- `claim_id`, `field`, `value`, `raw_value`, `object_id=null`, `candidate_object_ids`, and an unconfirmed `object_candidate`.
- Source ID, URL/local path, raw-file hash, snapshot/index hashes, page/section, page-text hash, and retrieval metadata. `source_origins` retains duplicate snapshot origins without counting identical text twice.
- Exact `supporting_text` with zero-based, end-exclusive `char_start` / `char_end` in **indexed page text**. `context_text` and separate context offsets preserve the surrounding statement, including date qualifications. These are not PDF byte offsets or bounding boxes.
- `extraction_method=statement-rules/2` and the specific rule. `raw_value` reflects normalized match text; the supporting text preserves original characters, including Unicode ligatures and line wraps. Additional evidence spans preserve narrative anchors and amount/party context.
- Statement date candidates, candidate effective date and precision, and a separate publication date. Named mineral descriptions do not inherit a loan date from their surrounding sentence. Publication or retrieval dates never fill missing effective dates.
- Actor mentions and exact-name entity candidates. These are not resolved legal entities. Equity preserves direct/indirect wording and a denominator of equity in the named target; whether that target is a facility or its legal entity remains unresolved.
- Finance preserves currency or an ambiguous symbol, amount type/scope, explicit constant-price basis, source event/parent labels, and an aggregation exclusion. Dollar signs alone do not establish USD.
- OCR method and available engine/model/image provenance with a visual-review flag.
- `review_state=draft`, `source_verified=false`, blank researcher/reviewer fields, and `manual_review=true`.

Extraction reads eligible indexed pages independently of the passage preview limit. The field-claim cap is separate; reaching it generates an issue and means conflict/coverage output may be incomplete. Discovery pages, unavailable sources, quarantined instructions/restrictions, and pages still awaiting OCR produce no field claims.

## Rule coverage and boundaries

Rules cover controlled mineral/product terms, explicit production and processing verbs, named mineral mines, operator clauses, direct/indirect equity percentages, and simple explicitly linked loans/grants/acquisition amounts. English forms have broader coverage; selected Chinese production and equity forms are supported. `stage` describes an activity such as mining or refining, not confirmation that the facility is currently operating.

No LLM/API or extra dependency is required. Selected multi-party acquisition-finance and product-context forms are now covered by the narrative update. Unsupported languages, unnamed actors, unrestricted pronouns, complex ownership chains, general PDF tables, legal interpretation, and unrestricted relationships across paragraphs remain outside these rules. Source passages remain available for manual reading. A zero field count can reflect these limitations; it is not proof that the information is absent from a document.

Conflict comparison is limited to compatible stated scopes: same target candidates, actor (where relevant), ownership denominator/path or financial namespace/type/currency/price basis, and date precision. Unknown dates produce potential conflicts. Different explicit dates are not automatically contradictory. Event IDs from different sources are not automatically merged. Parent labels and even source cycles are retained for review, never summed. This is not comprehensive contradiction detection or cross-source event resolution.

## C integration work

The CLI and existing HTML report received minimal additions to expose B's output. C should retain these additions while developing the full interface:

1. Offer candidate filtering and query-kind selection; clearly distinguish a filter from confirmed identity.
2. Display every conflict value with its source. Show field coverage, statement context, and extraction/truncation warnings.
3. Provide human workflows for asset-versus-entity linking, source verification, date and denominator review, conflict decisions, independent review, and final approval. No such action is automated by B.
4. Keep document transaction candidates out of totals until their event hierarchy and amount semantics are reviewed.
5. Continue treating `document_claims` as passages and `tables` as imported-data views. Do not silently promote `field_claims` into canonical tables.

The branch includes A's earlier work. `main` is not automatically merged. Code review/merge and research approval remain separate processes.

See [B validation](02_extraction_validation.md) for tested cases and observed limitations.
