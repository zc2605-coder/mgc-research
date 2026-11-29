"""Potential repeated loan observations for human review, never transaction merges."""
from itertools import combinations
from decimal import Decimal

from ..models import stable_id
from .text import normalize


def event_reviews(claims, *, limit=300, comparison_limit=10000):
    groups = {}
    for c in claims:
        party = c.get("borrower_mentions") or c.get("signatory_mentions")
        if c["field"] != "financing_amount" or c.get("amount_scope") != "facility_total" or not party:
            continue
        if not c.get("effective_date") or c.get("amount_role") != "primary":
            continue
        key = (tuple(sorted(normalize(p) for p in party)), c.get("financing_type"), c.get("amount_type"))
        groups.setdefault(key, []).append(c)
    result, comparisons = [], 0
    for key, rows in groups.items():
        for a, b in combinations(rows, 2):
            comparisons += 1
            if comparisons > comparison_limit or len(result) >= limit:
                return result, True
            if a.get("narrative_event_id") == b.get("narrative_event_id"):
                continue
            overlap = sorted(set(a["candidate_object_ids"]) & set(b["candidate_object_ids"]))
            if not overlap and (a["candidate_object_ids"] or b["candidate_object_ids"]
                                or normalize(a["target_mention"]) != normalize(b["target_mention"])):
                continue
            if not (a["effective_date"].startswith(b["effective_date"]) or b["effective_date"].startswith(a["effective_date"])):
                continue
            comparable = bool(a.get("currency") and a["currency"] == b.get("currency")
                              and a.get("price_basis") and a["price_basis"] == b.get("price_basis"))
            same_value = Decimal(a["value"]) == Decimal(b["value"])
            result.append({"review_id": stable_id("event_review", sorted([a["claim_id"], b["claim_id"]])),
                           "claim_ids": [a["claim_id"], b["claim_id"]], "candidate_object_ids": overlap,
                           "claim_candidate_sets": [a["candidate_object_ids"], b["candidate_object_ids"]],
                           "status": "possible_same_event", "review_state": "draft", "resolved": False, "decision": None,
                           "basis": ["overlapping unresolved asset candidates or same unresolved name", "same participant text", "compatible explicit dates", "same loan type and facility-total scope"],
                           "source_independence": "same_source_bytes" if a["source_hash"] == b["source_hash"] else "not_established",
                           "amount_comparison": "same_numeric_value_not_verified" if same_value else (
                               "different_values_same_stated_currency_and_basis" if comparable else "different_values_scope_unconfirmed"),
                           "observations": [{"claim_id": c["claim_id"], "value": c["value"], "currency": c.get("currency"),
                                             "effective_date": c["effective_date"], "price_basis": c.get("price_basis")} for c in (a,b)],
                           "human_review_required": True, "aggregation_status": "excluded_pending_human_event_matching"})
    return result, False
