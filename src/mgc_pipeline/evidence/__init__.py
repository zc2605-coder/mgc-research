from __future__ import annotations

from typing import Any
from ..missing import missing, missing_code, text
from ..models import Database, Record, stable_id
from ..schema_mapping import PreparedRow


def create_draft(db: Database, row: PreparedRow, object_id: str, field: str, value: Any,
                 *, raw_value: Any = None, source_column: str = "") -> str:
    """The only claim creation path. No state/reviewer override is accepted."""
    v = row.values
    claim_id = stable_id("clm", row.source.row_id, object_id, field, value)
    db.add("Evidence_Claim_Checks", {
        "claim_id": claim_id, "object_id": object_id, "field": field, "value": None if missing(value) else value,
        "raw_value": value if raw_value is None else raw_value, "missing_code": missing_code(value, v.get("missing_code")),
        **row.source.provenance(), "source_column": source_column,
        "source_url": text(v.get("source_url")), "source_date": v.get("source_date"), "page_section": v.get("page_section"),
        "effective_date": v.get("effective_date") or v.get("date"), "observation_date": v.get("observation_date"),
        "researcher": "", "reviewer": "", "review_state": "draft",
        "source_review_state": text(v.get("review_state")), "source_researcher": text(v.get("researcher")),
        "source_reviewer": text(v.get("reviewer")), "source_verified": False, "source_verified_by": "",
        "supporting_text": v.get("supporting_text"), "evidence_ids": v.get("evidence_ids"), "manual_review": True,
    })
    return claim_id


def assert_automation_invariants(db: Database) -> None:
    for row in db.tables["Evidence_Claim_Checks"]:
        if row["review_state"] != "draft" or row.get("reviewer") or row.get("researcher") or row.get("source_verified"):
            raise ValueError("Automation attempted to create a checked/verified claim")


def validate_review(row: Record) -> list[str]:
    """Validate manually edited records; never changes their state."""
    from ..models import ReviewState
    state = row.get("review_state")
    errors = []
    if state not in {x.value for x in ReviewState}:
        errors.append("invalid_review_state")
    if state in {"researcher_checked", "peer_checked", "approved"} and not text(row.get("researcher")):
        errors.append("checked_without_researcher")
    if state in {"peer_checked", "approved"}:
        if not text(row.get("reviewer")):
            errors.append("peer_checked_without_reviewer")
        elif text(row.get("reviewer")).casefold() == text(row.get("researcher")).casefold():
            errors.append("self_peer_review")
    if state == "approved" and (row.get("source_verified") not in {True, "true", "True"} or not text(row.get("source_verified_by"))):
        errors.append("approved_without_source_verification")
    return errors
