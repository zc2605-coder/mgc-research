# B narrative extraction update — 2026-11-11

B now supports bounded product context, selected multi-party acquisition-finance narratives, explicit operator-role wording and dated equity-acquisition observations. This advances the first B milestone without changing the human-review boundary. It is still not unrestricted document understanding, comprehensive table extraction or a verified research database.

## What changed

`location/extraction.py` remains the provenance/draft orchestrator. Reusable direct-statement primitives moved to `location/statement_rules.py`; `location/narrative.py` implements the new bounded rules; `location/event_review.py` proposes possible repeated loan observations for human comparison. The extractor version is now `statement-rules/2`. No new dependency or public `location-query/1` version change was required.

- Product sentences such as “The main products are …” can produce an association candidate after a direct asset statement and up to a few permitted mine-description sentences. Both the original anchor and product sentence are quoted. A new topic, known other asset, paragraph/page boundary, qualified wording or context limit stops propagation. This is an explicitly unconfirmed association, not automatic coreference resolution.
- Named parties signing loan agreements or providing loans for an explicit equity acquisition can yield loan-amount drafts. Signatory text is kept separate from explicitly identified borrowers; collective lender/branch text is retained rather than split into invented legal entities.
- A parenthesized currency equivalent is retained as another amount observation for the same event candidate. An acquisition price is a related event, not a child loan amount. No currency conversion is performed; `$` alone remains an unresolved currency.
- An immediately following explicit tranche or syndicate-contribution sentence can supply child amount candidates. Parent links quote their anchor, preserve tranche/lender wording, require human review, and remain excluded from aggregation. Child contribution dates are not assumed from a parent's signing date.
- Completed acquisitions produce `ownership_percentage` observations with `observation_kind=acquired_interest` and `denominator=transaction_equity_in_named_target`. They do not become current holdings. An explicitly named intermediary is retained; no ownership-chain multiplication or inferred consolidated percentage occurs.
- Operator-role statements such as “The operator of [asset] is [entity]” are supported. An ownership statement alone never establishes the operator.
- Sentence handling preserves PDF line-wrap/Unicode offsets, paragraph boundaries and numeric footnote markers. Month precision is preserved separately from year/day dates; constant-price base years are not effective dates.

All original source, snapshot, index, page-text and OCR provenance remains attached. `field_claims` are still separate from canonical imported `tables`. Every generated claim remains `draft`, `object_id=null`, unverified, with blank researcher/reviewer fields.

## Additional output contract for C

The existing `search(...)` signature and earlier result keys are preserved.

| Field | Meaning |
|---|---|
| `evidence_spans` | Exact page-text spans with `role`, `char_start`, `char_end`, `text`; includes context anchor, parties, purpose or amount evidence |
| `target_attribution` | `bounded_context_candidate` or `explicit_parent_event_candidate` for contextual associations; absence means an explicit statement rule |
| `observation_kind` | `holding`, `acquired_interest`, or `statement`; acquired interest is not current equity |
| `borrower_mentions` / `signatory_mentions` | Explicit borrower text versus parties named as signing the agreement; roles and entity identity remain unconfirmed |
| `lender_text` / `party_attribution` | Collective named-party wording and the role-attribution limitation |
| `amount_role` | Primary, stated currency equivalent, financing-purpose price, or child amount |
| `amount_scope` | Facility total, acquired interest, tranche or lender share; existing direct rules retain their previous scope |
| `narrative_event_id` | Source-hash/page/offset based event candidate; not a global event identifier |
| `narrative_parent_event_id` | An explicitly anchored narrative parent candidate |
| `related_narrative_event_id` | Financing purpose relationship; not an accounting parent |
| `date_attribution` | Statement date candidate, context-only date or parent-context-only date; only statement candidates can populate effective date |
| `event_match_candidates` | New top-level review list for potentially repeated loan observations |

Loan comparison requires compatible explicit dates, the same participant text and loan/amount type, plus overlapping unresolved asset candidates or the same unresolved name. The original candidate sets and all claims remain available. A match is a review hypothesis, never an event merge. Amount differences require currency/price-basis checks. Repeated pages of one document are explicitly marked as the same source bytes, not independent corroboration. Missing dates, different parties, and incompatible asset scopes are not guessed together. Comparison limits generate a visible issue.

The read-only report shows association anchors, amount meaning, unresolved currencies, acquisition-versus-holding observations, parent candidates and possible repeated loans. C's full editing, identity confirmation, independent review and approval workflow remains separate work.

## Shareable offline example

```bash
python -m mgc_pipeline search \
  --place 'Falcon Mine' --place 'Birch Mine' \
  --input examples/extraction/facilities.csv \
  --catalog examples/narrative/sources.yaml \
  --workspace research/narrative-demo \
  --output outputs/narrative-demo
```

All example statements are explicitly fictional. Falcon returns 24 document field drafts, an ownership conflict, and a possible repeated loan with different amounts. Birch returns three drafts for its own product/mineral statements and receives no Falcon financing or ownership observations. The old direct-rule demo remains available. Choose a fresh output directory for each run.

## Validation

Full local suite: **166 passed**, including the original TFM/AidData data integrations and the new local-document acceptance test. Thirty-two new tests cover context boundaries (including another asset named in the candidate sentence), exact evidence spans, signatory roles, currency equivalents, loan/tranche/contribution scopes, completed acquisitions, explicit operators, repeated-event review, mirrored sources, comparison limits, PDF footnotes, month/date semantics and the CLI demo. These are bounded software acceptance checks, not estimates of general extraction precision or recall.

The local-document test is opt-in through `MGC_TEST_DOCUMENTS`, a JSON file containing A-compatible snapshots. It reads local sources without committing their contents. The normal dataset integrations continue to use `MGC_TEST_INPUTS`. CI without the original local files skips the opt-in integrations.

The real CLI search used the existing TFM/AidData database and A's registered catalogue/cache. It did not refetch websites. It retained 5 unresolved asset candidates, 19 entity records, 12 imported transaction records and 1,193 imported evidence drafts. The registered catalogue still has 24 retrieved source snapshots and four unavailable sources; source/OCR verification gaps remain.

| Document field | First B run, November 9 | Narrative update |
|---|---:|---:|
| Mineral | 28 | 28 |
| Mining stage | 28 | 28 |
| Product | 0 | 1 |
| Ownership / acquisition percentage | 3 | 6 |
| Financing amount observation | 0 | 11 |
| Financing type | 0 | 8 |
| Total | 59 | 82 |

The product draft quotes the CMOC ESG report's copper cathode/cobalt hydroxide statement and its preceding TFM anchor. The added acquisition observations retain the explicitly stated 56% acquisition in 2016 and 24% acquisitions in 2017 and 2019; they are not summed into a holding.

The eleven amount observations include three primary loan descriptions (one repeated), one stated CNY equivalent, two acquisition prices, three tranches and two lender contributions. They form ten unmerged event candidates, with five candidate child links and one possible duplicate-loan review. These are **not eleven loans or ten verified distinct transactions**. All are excluded from totals. `$` values remain unresolved currency candidates even where readers may expect USD.

The report still contains 77 returned evidence passages and 23 discovery leads. Zero structured document conflicts does not establish agreement across sources; the repeated-loan review is separate. No operator draft was inferred for TFM: supported operator patterns passed independent fixtures, but this run did not find an eligible explicit TFM operator clause.

Local outputs are `outputs/task-b-narrative-tfm-final-2026-11-11/` and `outputs/task-b-narrative-demo-final-2026-11-11/`, with HTML and full JSON. Research documents, snapshots, outputs and built wheels remain outside Git.

## Remaining limits

General PDF tables, unrestricted cross-paragraph/page references, multilingual contract interpretation, complex ownership-chain reasoning and automatic cross-source identity decisions remain outside these rules. Broader real-case evaluation is still needed. Source verification, ambiguous matching, conflict decisions, independent review and final approval remain human responsibilities by design. B is more capable, but this update does not establish complete coverage of every blueprint requirement.
