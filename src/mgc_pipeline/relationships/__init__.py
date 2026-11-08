from __future__ import annotations

from typing import Any
from ..models import Database, Record, stable_id
from ..schema_mapping import PreparedRow, normalize
from ..missing import missing_code, number, text
from ..evidence import create_draft

RELATION_TYPES = {"equity", "control", "operator", "finance", "offtake", "guarantee", "collateral", "security_agent"}
TYPE_ALIASES = {"equity_ownership": "equity", "ownership": "equity", "lending": "finance", "loan": "finance", "operatorship": "operator"}


def create_relationship(db: Database, row: PreparedRow, subject_id: str | None, object_id: str | None,
                        relationship_type: str, *, subject_type: str = "entity", object_type: str = "entity",
                        value: Any = None, transaction_id: str | None = None) -> str:
    v = row.values
    kind = normalize(relationship_type)
    kind = TYPE_ALIASES.get(kind, kind)
    raw = value if value is not None else v.get("value")
    parsed = number(raw, percentage=kind == "equity", scale=row.plan.get("ownership_scale", 1)) if kind == "equity" else raw
    rid = stable_id("rel", row.source.row_id, subject_id, object_id, kind, raw, transaction_id)
    needs_review = not subject_id or not object_id or kind not in RELATION_TYPES
    if kind not in RELATION_TYPES:
        db.issue("unmapped_relationship_type", rid, "Relationship role requires interpretation", source_role=relationship_type)
    if not subject_id or not object_id:
        db.issue("unresolved_relationship_endpoint", rid, "Relationship endpoint could not be matched unambiguously", subject=subject_id, object=object_id)
    if kind == "equity" and raw is not None and parsed is None:
        db.issue("unparsed_ownership", rid, "Ownership value is preserved verbatim; a numeric percentage was not inferred", value=raw)
    relation: Record = {"relationship_id": rid, "subject_id": subject_id, "subject_type": subject_type,
        "object_id": object_id, "object_type": object_type, "relationship_type": kind if kind in RELATION_TYPES else "unresolved",
        "source_relationship_type": relationship_type, "value": parsed, "value_raw": raw,
        "value_missing_code": missing_code(raw, v.get("missing_code")),
        "denominator": v.get("denominator"), "direct_or_indirect": v.get("direct_or_indirect"),
        "effective_date": v.get("effective_date"), "end_date": v.get("end_date"), "transaction_id": transaction_id,
        "source_row_id": row.source.row_id, "source_namespace": row.source.namespace,
        "manual_review": needs_review, "review_state": "draft"}
    relation["evidence_ids"] = [create_draft(db, row, rid, "relationship", {k: relation[k] for k in ("subject_id", "object_id", "relationship_type", "value", "denominator", "direct_or_indirect", "effective_date")}, raw_value=raw)]
    db.add("Relationships", relation)
    return rid
