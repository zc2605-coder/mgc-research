from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from ..evidence import create_draft
from ..missing import missing_code, number, text
from ..models import Database, Record, stable_id
from ..schema_mapping import PreparedRow, normalize

AMOUNT_TYPES = {"acquisition_price", "loan_total", "tranche", "lender_share", "project_cost", "expansion_expenditure", "funding_scope_total", "unknown"}


def create_transaction(db: Database, row: PreparedRow, *, facility_id: str | None,
                       borrower_ids: list[str], lender_ids: list[str]) -> str:
    v = row.values
    tid = stable_id("txn", row.source.row_id)
    amount = number(v.get("amount"), scale=row.plan.get("amount_scale", 1))
    kind = normalize(text(v.get("amount_type"))) or "unknown"
    kind = {"tranche_total": "tranche"}.get(kind, kind)
    if kind not in AMOUNT_TYPES:
        db.issue("unknown_amount_type", tid, "Amount type requires mapping", amount_type=kind)
        kind = "unknown"
    if text(v.get("amount")) and amount is None:
        db.issue("unparsed_amount", tid, "Amount cannot be parsed without guessing units or locale", raw_value=v.get("amount"))
    transaction = {"transaction_id": tid, "source_transaction_id": text(v.get("transaction_id") or v.get("source_record_id")),
        "source_namespace": row.source.namespace, "parent_id": None, "source_parent_id": text(v.get("parent_id")),
        "event_namespace": row.plan.get("event_namespace", row.source.namespace), "loan_event_id": text(v.get("loan_event_id")),
        "tranche": text(v.get("tranche")), "transaction_type": text(v.get("transaction_type")), "amount_type": kind,
        "amount": amount, "amount_raw": v.get("amount"), "amount_missing_code": missing_code(v.get("amount"), v.get("missing_code")),
        "currency": text(v.get("currency")).upper(), "amount_scope": text(v.get("amount_scope")) or "unspecified",
        "price_basis": text(v.get("price_basis")) or "unspecified", "borrower_ids": borrower_ids, "lender_ids": lender_ids,
        "facility_id": facility_id, "date": v.get("date"), "aggregation_status": "needs_review", "aggregation_reason": "not evaluated",
        "source_recommended_for_aggregates": v.get("recommended_for_aggregates"), "source_record_aliases": v.get("source_record_aliases"),
        "source_row_id": row.source.row_id, "review_state": "draft", "synthetic": False}
    if kind == "acquisition_price":
        transaction.update(acquirer_ids=borrower_ids, seller_ids=lender_ids, borrower_ids=[], lender_ids=[])
    # Further source columns a dataset declares (years, USD equivalents, title) are kept
    # as reported. They never replace the original-currency amount used for grouping.
    extra = [f for f in row.plan.get("transaction_profile_fields", ()) if f in v and f not in transaction]
    for field in extra:
        transaction[field] = v.get(field)
    db.add("Transactions_Crosswalk", transaction)
    for field in ("amount", "currency", "date", "amount_type", "amount_scope", "price_basis", "loan_event_id", "tranche", "borrower_ids", "lender_ids", "acquirer_ids", "seller_ids", *extra):
        if field not in transaction:
            continue
        create_draft(db, row, tid, field, transaction[field], raw_value=v.get(field), source_column=str(row.mapping.get(field, "")))
    return tid


def group_transactions(db: Database) -> None:
    transactions = db.tables["Transactions_Crosswalk"]
    explicit: dict[tuple[str, str], list[Record]] = defaultdict(list)
    events: dict[tuple[str, str], list[Record]] = defaultdict(list)
    for t in transactions:
        if t["source_transaction_id"]:
            explicit[t["source_namespace"], t["source_transaction_id"]].append(t)
        if t["loan_event_id"]:
            events[t["event_namespace"], t["loan_event_id"]].append(t)
        if t["amount"] is not None and t["currency"] and t["amount_type"] in {"loan_total", "tranche", "acquisition_price", "project_cost", "expansion_expenditure", "funding_scope_total"}:
            t["aggregation_status"], t["aggregation_reason"] = "candidate", "Draft amount in a defined category; not approved for publication"
        else:
            t["aggregation_reason"] = "Missing amount/currency, unknown category, or contribution without an established total"
        if text(t.get("source_recommended_for_aggregates")).casefold() in {"no", "false", "0"}:
            t["aggregation_status"], t["aggregation_reason"] = "excluded_source", "Source explicitly excludes this record from aggregates"
        if normalize(t.get("transaction_type", "")) in {"debt_rescheduling", "debt_forgiveness"}:
            t["aggregation_status"], t["aggregation_reason"] = "excluded_noncommitment", "Debt treatment is not a new financing commitment"
    for t in transactions:
        if t["source_parent_id"]:
            parents = explicit.get((t["source_namespace"], t["source_parent_id"]), [])
            if len(parents) == 1:
                t["parent_id"] = parents[0]["transaction_id"]
            else:
                t["aggregation_status"] = "needs_review"
                db.issue("unresolved_transaction_parent", t["transaction_id"], "Explicit parent missing or ambiguous", source_parent_id=t["source_parent_id"])
    for (namespace, event), group in sorted(events.items()):
        group_id = stable_id("txn_group", namespace, event)
        transactions.append({"transaction_id": group_id, "source_transaction_id": "", "source_namespace": namespace,
            "event_namespace": namespace, "loan_event_id": event, "tranche": "", "parent_id": None, "source_parent_id": "",
            "transaction_type": "event_group", "amount_type": "unknown", "amount": None, "amount_scope": "group_only",
            "currency": "", "aggregation_status": "excluded_group", "aggregation_reason": "Structural grouping only; no inferred amount",
            "review_state": "draft", "synthetic": True})
        for t in group:
            if not t["parent_id"]:
                parents = [p for p in group if p is not t and p["amount_scope"] == t["amount_scope"] and p["price_basis"] == t["price_basis"] and p["currency"] == t["currency"] and (
                    (t["amount_type"] == "lender_share" and p["amount_type"] in {"tranche", "funding_scope_total"} and p["tranche"] == t["tranche"]) or
                    (t["amount_type"] in {"lender_share", "tranche", "funding_scope_total"} and p["amount_type"] == "loan_total" and not p["tranche"]))]
                t["parent_id"] = parents[0]["transaction_id"] if len(parents) == 1 else group_id
                if len(parents) > 1:
                    t["aggregation_status"] = "needs_review"
                    db.issue("ambiguous_transaction_group", t["transaction_id"], "Multiple candidate parent totals", candidate_ids=[p["transaction_id"] for p in parents])
        # Same event/tranche/scope/basis observations are alternatives, not additive totals.
        equivalent: dict[tuple[Any, ...], list[Record]] = defaultdict(list)
        for t in group:
            if t["amount_type"] != "lender_share":
                equivalent[t["tranche"], t["amount_type"], t["amount_scope"], t["price_basis"], t["currency"]].append(t)
        for records in equivalent.values():
            if len(records) < 2:
                continue
            values = {t["amount"] for t in records if t["amount"] is not None}
            if len(values) > 1:
                for t in records:
                    t["aggregation_status"], t["aggregation_reason"] = "needs_review", "Conflicting amounts; no amount selected"
                db.issue("conflicting_transaction_amounts", records[0]["transaction_id"], "Conflicting amounts for comparable event observations", transaction_ids=[t["transaction_id"] for t in records], amounts=sorted(str(v) for v in values))
            else:
                candidates = sorted((t for t in records if t["aggregation_status"] == "candidate"), key=lambda t: t["transaction_id"])
                for t in candidates[1:]:
                    t["aggregation_status"], t["aggregation_reason"] = "excluded_duplicate", "Equivalent source observation retained as evidence"
    by_id = {t["transaction_id"]: t for t in transactions}
    for t in transactions:
        if t.get("synthetic"):
            continue
        seen, parent_id = {t["transaction_id"]}, t.get("parent_id")
        while parent_id:
            if parent_id in seen:
                t["aggregation_status"], t["aggregation_reason"] = "needs_review", "Parent cycle"
                db.issue("transaction_parent_cycle", t["transaction_id"], "Transaction parent cycle must be corrected")
                break
            seen.add(parent_id)
            parent = by_id.get(parent_id)
            if not parent:
                break
            if not parent.get("synthetic"):
                if t["aggregation_status"] not in {"excluded_source", "excluded_duplicate"}:
                    t["aggregation_status"], t["aggregation_reason"] = "excluded_child", "Child amount retained; never add it to parent amount"
            parent_id = parent.get("parent_id")


def candidate_totals(db: Database, *, amount_type: str, amount_scope: str, price_basis: str) -> dict[str, Decimal]:
    """Exploratory totals only. Mandatory category/scope/basis; never mixes currencies."""
    totals: dict[str, Decimal] = {}
    for t in db.tables["Transactions_Crosswalk"]:
        if t.get("aggregation_status") == "candidate" and (t.get("amount_type"), t.get("amount_scope"), t.get("price_basis")) == (amount_type, amount_scope, price_basis):
            currency = t["currency"]
            totals[currency] = totals.get(currency, Decimal(0)) + Decimal(str(t["amount"]))
    return totals
