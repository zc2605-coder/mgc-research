from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

Record = dict[str, Any]


class ReviewState(StrEnum):
    DRAFT = "draft"
    RESEARCHER_CHECKED = "researcher_checked"
    PEER_CHECKED = "peer_checked"
    APPROVED = "approved"
    UNRESOLVED = "unresolved"


class MissingCode(StrEnum):
    NOT_YET_SEARCHED = "not_yet_searched"
    NOT_FOUND_AFTER_SEARCH = "not_found_after_search"
    NOT_DISCLOSED = "not_disclosed"
    NOT_APPLICABLE = "not_applicable"
    VERIFIED_NONE = "verified_none"


def json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=json_default)


def stable_id(prefix: str, *parts: Any) -> str:
    return prefix + "_" + hashlib.sha256(dumps(parts).encode()).hexdigest()[:24]


@dataclass
class SourceTable:
    source_file: str
    source_sheet: str
    file_hash: str
    rows: list[tuple[int, list[Any]]]
    metadata: Record = field(default_factory=dict)


@dataclass
class SourceRow:
    source_file: str
    source_sheet: str
    source_row: int
    file_hash: str
    namespace: str
    raw: Record
    source_record_id: str = ""

    @property
    def row_id(self) -> str:
        return stable_id("src", self.file_hash, self.source_sheet, self.source_row, self.raw)

    def provenance(self) -> Record:
        return {"source_file": self.source_file, "source_sheet": self.source_sheet,
                "source_row": self.source_row, "source_hash": self.file_hash,
                "source_row_id": self.row_id, "source_namespace": self.namespace,
                "source_record_id": self.source_record_id}


# Public workbook schema. JSON sidecars preserve arbitrary attributes and full raw values.
TABLE_COLUMNS: dict[str, list[str]] = {
    "Complexes_Facilities": ["object_id", "object_type", "canonical_name", "complex_id", "country", "facility_type", "mineral", "product", "stage", "latitude", "longitude", "coordinate_precision", "aliases", "manual_review", "review_state", "attributes"],
    "Entities": ["object_id", "object_type", "canonical_name", "jurisdiction", "entity_type", "aliases", "identifiers", "manual_review", "review_state", "attributes"],
    "Relationships": ["relationship_id", "subject_id", "subject_type", "object_id", "object_type", "relationship_type", "value", "value_raw", "value_missing_code", "denominator", "direct_or_indirect", "effective_date", "end_date", "transaction_id", "evidence_ids", "source_row_id", "manual_review", "review_state"],
    "Transactions_Crosswalk": ["transaction_id", "source_transaction_id", "parent_id", "source_parent_id", "event_namespace", "loan_event_id", "tranche", "transaction_type", "amount_type", "amount", "amount_raw", "amount_missing_code", "currency", "amount_scope", "price_basis", "borrower_ids", "lender_ids", "facility_id", "date", "aggregation_status", "aggregation_reason", "source_recommended_for_aggregates", "source_record_aliases", "source_row_id", "review_state"],
    "Evidence_Claim_Checks": ["claim_id", "object_id", "field", "value", "raw_value", "missing_code", "source_file", "source_sheet", "source_row", "source_row_id", "source_hash", "source_namespace", "source_record_id", "source_column", "source_url", "source_date", "page_section", "effective_date", "observation_date", "researcher", "reviewer", "review_state", "source_review_state", "source_researcher", "source_reviewer", "source_verified", "source_verified_by", "supporting_text", "evidence_ids", "manual_review"],
    "Tasks_Issues": ["issue_id", "issue_type", "object_id", "question", "owner", "reviewer", "status", "due_date", "hours", "search_attempts", "blocker", "next_action", "missing_code", "source_row_id", "details"],
    "QC_Report": ["qc_id", "code", "severity", "object_id", "message", "related_ids", "requires_human_review"],
    "Source_Crosswalk": ["source_row_id", "source_file", "source_sheet", "source_row", "source_hash", "source_namespace", "source_record_id", "object_ids", "disposition", "mapping", "unmapped_columns", "raw_values", "metadata"],
    "Run_Log": ["event", "level", "message", "details"],
}


@dataclass
class Database:
    tables: dict[str, list[Record]] = field(default_factory=lambda: {k: [] for k in TABLE_COLUMNS})

    def add(self, table: str, row: Record) -> Record:
        if table not in self.tables:
            raise ValueError(f"Unknown internal table: {table}")
        self.tables[table].append(row)
        return row

    def issue(self, code: str, object_id: str, message: str, **details: Any) -> None:
        key = stable_id("issue", code, object_id, message, details)
        self.add("Tasks_Issues", {"issue_id": key, "issue_type": code, "object_id": object_id,
            "question": message, "status": "open", "owner": "", "reviewer": "",
            "next_action": "Researcher review required", "details": details})

    def log(self, event: str, message: str, level: str = "INFO", **details: Any) -> None:
        self.add("Run_Log", {"event": event, "level": level, "message": message, "details": details})
