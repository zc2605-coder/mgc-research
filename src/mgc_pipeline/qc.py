from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from .evidence import validate_review
from .missing import missing, number, text
from .models import Database, Record, dumps, stable_id


def _iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(text(value)[:10])
    except ValueError:
        return None


def evaluate(db: Database) -> list[Record]:
    results: dict[str, Record] = {}
    def flag(code: str, object_id: str, message: str, related: Any = None, severity: str = "warning") -> None:
        key = stable_id("qc", code, object_id, message, related)
        results[key] = {"qc_id": key, "code": code, "severity": severity, "object_id": object_id, "message": message,
                        "related_ids": related or [], "requires_human_review": True}
    objects = {r["object_id"]: r for table in ("Entities", "Complexes_Facilities") for r in db.tables[table]}
    transactions = {r["transaction_id"]: r for r in db.tables["Transactions_Crosswalk"]}
    relationships = {r["relationship_id"]: r for r in db.tables["Relationships"]}
    sources = {r["source_row_id"] for r in db.tables["Source_Crosswalk"]}
    valid_targets = set(objects) | set(transactions) | set(relationships) | sources
    for table, key in (("Entities", "object_id"), ("Complexes_Facilities", "object_id"), ("Transactions_Crosswalk", "transaction_id"), ("Evidence_Claim_Checks", "claim_id")):
        ids = [r.get(key) for r in db.tables[table]]
        if len(ids) != len(set(ids)):
            flag("duplicate_internal_ids", table, "Duplicate internal IDs violate referential integrity", severity="error")
    coords: dict[tuple[Any, Any], list[str]] = defaultdict(list)
    for obj in db.tables["Complexes_Facilities"]:
        oid = obj["object_id"]
        lat, lon = number(obj.get("latitude")), number(obj.get("longitude"))
        if obj["object_type"] == "facility" and (lat is None or lon is None):
            flag("missing_coordinates", oid, "Facility lacks a complete coordinate pair")
        if lat is not None or lon is not None:
            if not text(obj.get("coordinate_precision")):
                flag("coordinate_precision_missing", oid, "Coordinates have no precision label")
            if lat is not None and not -90 <= lat <= 90 or lon is not None and not -180 <= lon <= 180:
                flag("coordinates_out_of_range", oid, "Latitude/longitude outside valid bounds", severity="error")
        if lat is not None and lon is not None and obj["object_type"] == "facility":
            coords[lat, lon].append(oid)
    for ids in coords.values():
        if len(ids) > 1:
            flag("suspicious_coordinate_reuse", ids[0], "Multiple facilities share exactly the same coordinates; check project-level reuse", ids)
    facts: dict[tuple[Any, ...], list[Record]] = defaultdict(list)
    claimed = set()
    missing_urls: dict[str, list[str]] = defaultdict(list)
    for claim in db.tables["Evidence_Claim_Checks"]:
        cid = claim["claim_id"]
        target = claim.get("object_id")
        claimed.add(target)
        if target not in valid_targets:
            flag("orphan_claim", cid, "Claim refers to a missing object", [target], "error")
        if not claim.get("source_file") or claim.get("source_row_id") not in sources or claim.get("source_row") is None or not claim.get("source_hash"):
            flag("claim_without_evidence", cid, "Claim lacks retrievable source-row provenance", severity="error")
        if not text(claim.get("source_url")):
            missing_urls[str(target)].append(cid)
        for code in validate_review(claim):
            flag(code, cid, "Human review state prerequisites are incomplete", severity="error")
        if claim.get("field") not in {"canonical_name", "source_evidence", "source_participation", "activity", "relationship"} and not missing(claim.get("value")):
            facts[target, claim.get("field"), text(claim.get("effective_date"))].append(claim)
    for target, ids in missing_urls.items():
        flag("missing_source_urls", target, "Some claims have local provenance but no source URL", ids)
    for (target, field, period), claims in facts.items():
        if len({dumps(c.get("value")) for c in claims}) > 1:
            flag("conflicting_evidence", target, f"Conflicting {field} observations for period {period or 'unspecified'}", [c["claim_id"] for c in claims])
    for t in transactions.values():
        tid = t["transaction_id"]
        if t.get("parent_id") and t["parent_id"] not in transactions:
            flag("missing_transaction_parent", tid, "Parent transaction does not exist", [t["parent_id"]], "error")
        if t.get("aggregation_status") == "candidate" and t.get("parent_id"):
            parent = transactions.get(t["parent_id"], {})
            if parent.get("aggregation_status") == "candidate":
                flag("potential_loan_double_counting", tid, "Both parent and child are aggregate candidates", [parent["transaction_id"]], "error")
        if not t.get("synthetic") and tid not in claimed:
            flag("transaction_without_evidence", tid, "Transaction has no evidence claims", severity="error")
    event_dates: dict[tuple[Any, ...], list[Record]] = defaultdict(list)
    event_amounts: dict[tuple[Any, ...], list[Record]] = defaultdict(list)
    for t in transactions.values():
        if t.get("loan_event_id") and not t.get("synthetic") and text(t.get("date")):
            event_dates[t.get("event_namespace"), t["loan_event_id"], t.get("tranche")].append(t)
        if t.get("loan_event_id") and not t.get("synthetic") and t.get("amount_type") != "lender_share":
            event_amounts[t.get("event_namespace"), t["loan_event_id"], t.get("tranche"), t.get("amount_type"), t.get("amount_scope"), t.get("price_basis"), t.get("currency")].append(t)
    for records in event_amounts.values():
        if len({number(t.get("amount")) for t in records} - {None}) > 1:
            flag("conflicting_transaction_amounts", records[0]["transaction_id"], "Comparable event observations contain conflicting amounts", [t["transaction_id"] for t in records])
    for t in transactions.values():
        seen, parent = {t["transaction_id"]}, t.get("parent_id")
        while parent and parent in transactions:
            if parent in seen:
                flag("transaction_parent_cycle", t["transaction_id"], "Parent links contain a cycle", sorted(seen), "error")
                break
            seen.add(parent)
            parent = transactions[parent].get("parent_id")
    for records in event_dates.values():
        if len({text(t["date"]) for t in records}) > 1:
            flag("conflicting_dates", records[0]["transaction_id"], "Loan-event observations report different dates", [t["transaction_id"] for t in records])
    equity: dict[tuple[Any, ...], dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for rel in relationships.values():
        rid = rel["relationship_id"]
        if rid not in claimed:
            flag("relationship_without_evidence", rid, "Relationship has no supporting claim", severity="error")
        for end in ("subject", "object"):
            endpoint = rel.get(end + "_id")
            if endpoint not in valid_targets:
                flag("unresolved_relationship_endpoint", rid, f"Unresolved {end} endpoint", [endpoint])
            elif rel.get(end + "_type") in {"entity", "facility", "asset_complex"} and objects.get(endpoint, {}).get("object_type") != rel[end+"_type"]:
                flag("endpoint_type_mismatch", rid, "Endpoint type disagrees with the target object", [endpoint], "error")
        start, finish = _iso_date(rel.get("effective_date")), _iso_date(rel.get("end_date"))
        if start and finish and finish < start:
            flag("conflicting_dates", rid, "Relationship end date precedes its start date", severity="error")
        if rel.get("relationship_type") == "equity":
            value = number(rel.get("value"))
            if value is not None and not 0 <= value <= 100:
                flag("ownership_out_of_range", rid, "Ownership percentage must be between 0 and 100", severity="error")
            key = (rel.get("object_id"), text(rel.get("denominator")), text(rel.get("effective_date")), text(rel.get("direct_or_indirect")), rel.get("source_namespace"))
            equity[key][rel.get("subject_id")].append(rel)
    for key, owners in equity.items():
        amounts = []
        all_ids = []
        for owner, rels in owners.items():
            values = {number(r.get("value")) for r in rels} - {None}
            all_ids.extend(r["relationship_id"] for r in rels)
            if len(values) > 1:
                flag("conflicting_ownership_percentages", key[0] or "", "Same holder/denominator/period has conflicting percentages", [r["relationship_id"] for r in rels])
            elif values:
                amounts.append(next(iter(values)))
        if amounts and len(amounts) == len(owners) and abs(sum(amounts) - Decimal(100)) > Decimal("0.01"):
            flag("ownership_total_not_100", key[0] or "", f"Observed comparable shares total {sum(amounts)}%; may reflect incomplete coverage. Do not fill the remainder automatically.", all_ids)
    # Builder diagnostics remain independently visible in QC and the researcher issue queue.
    for issue in db.tables["Tasks_Issues"]:
        if issue.get("issue_type") != "imported_task":
            flag(issue["issue_type"], issue.get("object_id", ""), issue.get("question", ""), issue.get("details", {}))
    return sorted(results.values(), key=lambda r: (r["code"], r["object_id"], r["qc_id"]))
