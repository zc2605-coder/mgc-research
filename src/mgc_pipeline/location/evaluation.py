"""Compare one query result with a researcher-coded reference ("gold") file.

The reference is a researcher's draft, not ground truth: it measures agreement
with that coding. Each expectation states whether the registered, retrieved
sources were found to contain the fact, so a miss on text that was never fetched
is reported as a coverage gap, not an extraction error. Nothing is approved.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from ..errors import PipelineError
from .text import normalize

COLLECTIONS = {"field_claims", "related_entity_claims", "ownership_chain_candidates", "alias_leads"}
STATUSES = ("matched", "matched_with_scope_caveat", "partial", "missed", "not_in_retrieved_sources", "no_rule_for_field", "absent_as_expected", "unexpected_draft")


def load_reference(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("expectations"), list) or not data["expectations"]:
        raise PipelineError("Reference file needs a non-empty expectations list")
    seen = set()
    for item in data["expectations"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] in seen:
            raise PipelineError("Each expectation needs a unique string id")
        seen.add(item["id"])
        if item.get("collection", "field_claims") not in COLLECTIONS:
            raise PipelineError(f"{item['id']}: collection must be one of {sorted(COLLECTIONS)}")
        if item.get("in_retrieved_sources") not in {True, False}:
            raise PipelineError(f"{item['id']}: in_retrieved_sources must be true or false")
    return data


def _decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _values(value) -> list[str]:
    return [normalize(v) for v in value] if isinstance(value, list) else [normalize(value)]


def _agrees(row: dict, match: dict) -> bool:
    """All stated conditions must hold. Values compare after Unicode normalization."""
    for key, expected in match.items():
        if key == "value_contains":
            if normalize(expected) not in _values(row.get("value")):
                return False
        elif key == "value_equals":
            if _values(row.get("value")) != [normalize(expected)]:
                return False
        elif key == "decimal_equals":
            if _decimal(row.get("value")) != _decimal(expected):
                return False
        elif key == "actor_equals":
            if normalize(row.get("actor_mention")) != normalize(expected):
                return False
        elif key == "effective_date":
            if row.get("effective_date") != expected:
                return False
        elif key == "upstream_holder_percentage":
            holder, pct = expected
            if not any(normalize(h.get("holder_mention")) == normalize(holder) and _decimal(h.get("percentage")) == _decimal(pct)
                       for h in row.get("upstream_holdings", [])):
                return False
        elif key == "intermediate_entity":
            if normalize(row.get("intermediate_entity")) != normalize(expected):
                return False
        elif key == "defined_term":
            if normalize(row.get("defined_term")) != normalize(expected):
                return False
        elif row.get(key) != expected:
            return False
    return True


def evaluate(result: dict, reference: dict) -> dict:
    rows = []
    for item in reference["expectations"]:
        collection = item.get("collection", "field_claims")
        pool = [r for r in result.get(collection, []) if not item.get("field") or r.get("field") in (item["field"] if isinstance(item["field"], list) else [item["field"]])]
        hits = [r for r in pool if _agrees(r, item.get("match", {}))]
        contradicting = [r for r in pool if r not in hits] if item.get("check_contradictions", True) and collection == "field_claims" else []
        if item.get("expect_absent"):
            status = "unexpected_draft" if pool else "absent_as_expected"
        elif hits:
            status = item.get("status_when_matched", "matched")
        elif item.get("no_rule"):
            status = "no_rule_for_field"
        elif not item["in_retrieved_sources"]:
            status = "not_in_retrieved_sources"
        elif item.get("partial_match") and any(_agrees(r, item["partial_match"]) for r in result.get(item.get("partial_collection", collection), [])):
            status = "partial"
        else:
            status = "missed"
        rows.append({"id": item["id"], "description": item.get("description", ""), "reference_value": item.get("reference_value"),
                     "reference_source": item.get("reference_source"), "in_retrieved_sources": item["in_retrieved_sources"],
                     "evidence_location": item.get("evidence_location"), "status": status,
                     "matching_draft_ids": [r.get("claim_id") or r.get("chain_id") or r.get("alias_lead_id") for r in hits],
                     "contradicting_draft_ids": [r.get("claim_id") for r in contradicting],
                     "contradicting_values": sorted({str(r.get("value")) for r in contradicting}),
                     "note": item.get("note", "")})
    counts = {s: sum(r["status"] == s for r in rows) for s in STATUSES}
    scored = [r for r in rows if r["in_retrieved_sources"] and r["status"] not in {"absent_as_expected", "unexpected_draft", "no_rule_for_field"}]
    found = [r for r in scored if r["status"] in {"matched", "matched_with_scope_caveat"}]
    checked = [r for r in rows if r["matching_draft_ids"] or r["contradicting_draft_ids"]]
    agreeing = sum(len(r["matching_draft_ids"]) for r in checked)
    disagreeing = sum(len(r["contradicting_draft_ids"]) for r in checked)
    return {"schema_version": "location-evaluation/1", "case": reference.get("case"), "query_place": result.get("query", {}).get("place"),
            "reference_file_basis": reference.get("basis"), "rows": rows, "counts": counts,
            "summary": {"expectations": len(rows),
                        "in_retrieved_sources": sum(r["in_retrieved_sources"] for r in rows),
                        "found_of_extractable": f"{len(found)}/{len(scored)}",
                        "partial": counts["partial"],
                        "drafts_agreeing_with_reference": agreeing,
                        "drafts_disagreeing_with_reference": disagreeing,
                        "unexpected_drafts": counts["unexpected_draft"]},
            "interpretation": "Agreement with one researcher's draft coding on one case. Not an accuracy estimate for other mines, and not verification of either side.",
            "review_state": "draft"}


def markdown(report: dict) -> str:
    s = report["summary"]
    lines = [f"# Extraction evaluation: {report['case']}", "",
             f"Query: `{report['query_place']}`. Reference: {report['reference_file_basis']}", "",
             f"- Facts the retrieved sources contain and the rules can address: **{s['found_of_extractable']} found**, {s['partial']} partial",
             f"- Document drafts agreeing with the reference: {s['drafts_agreeing_with_reference']}; disagreeing: {s['drafts_disagreeing_with_reference']}",
             f"- Unexpected drafts (fields the reference says are unknown): {s['unexpected_drafts']}", "",
             "| ID | Fact | Reference value | In retrieved sources | Result | Note |", "|---|---|---|---|---|---|"]
    for r in report["rows"]:
        value = str(r["reference_value"]).replace("|", "/")
        lines.append(f"| {r['id']} | {r['description']} | {value} | {'yes' if r['in_retrieved_sources'] else 'no'} | {r['status']} | {r['note'].replace('|', '/')} |")
    lines += ["", report["interpretation"], ""]
    return "\n".join(lines)
