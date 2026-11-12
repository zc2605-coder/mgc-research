"""Conservative statement rules yielding unlinked field drafts with exact offsets.

This is not general semantic understanding. Unsupported/qualified statements stay
in the passage evidence and review queue, never become silently inferred facts.
"""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal

from ..models import stable_id
from ..research.sources import ALERT
from .text import contains, names, normalize

from .statement_rules import (VERSION, FIELDS, QUALIFIED, alias_regex, statements, dates, entity_matches, statement_rules)
from .narrative import observation_frames


def extract_fields(documents: list[dict], candidates: list[dict], terms: list[str], entities: list[dict],
                   *, collection: bool = False, limit: int = 300, known_countries: tuple[str, ...] = (), known_assets: tuple[str, ...] = ()) -> dict:
    targets = [n for c in candidates for n in names(c) if n]
    if not collection:
        targets.extend(terms)
    targets = sorted(set(t for t in targets if normalize(t)), key=len, reverse=True)
    combined = "|".join(alias_regex(t) for t in targets)
    claims, issues, seen = [], [], {}
    scanned = 0
    def issue(kind, message, **detail):
        row = {"issue_id": stable_id("issue", kind, detail), "issue_type": kind, "question": message,
               "status": "open", "owner": "", "reviewer": "", **detail}
        if row not in issues:
            issues.append(row)
    if combined:
        for source in documents:
            if source.get("access_status") != "retrieved" or source.get("role", "evidence_candidate") != "evidence_candidate":
                continue
            if source.get("extraction_status") == "quarantined" or source.get("instruction_alerts") or any(
                    ALERT.search(text) for p in source.get("pages", [])
                    for text in [p.get("text", ""), *(t.get("text", "") for t in p.get("tables", []))]):
                continue
            for page in source.get("pages", []):
                if page.get("needs_ocr"):
                    continue
                text = page.get("text", "")
                page_hash = hashlib.sha256(text.encode()).hexdigest()
                for sentence, offsets, raw_matches, frame_issue in observation_frames(text, combined, known_assets):
                    if not re.search(combined, sentence, re.I):
                        continue
                    scanned += 1
                    if frame_issue:
                        issue("extraction_statement_limit", "Long/unsegmented source text requires manual extraction.", source_id=source["source_id"], page=page.get("page"))
                        continue
                    if raw_matches and QUALIFIED.search(sentence):
                        issue("qualified_statement", "Negated, proposed, historical or otherwise qualified wording requires manual interpretation.",
                              source_id=source["source_id"], page=page.get("page"), supporting_text=text[offsets[0]:offsets[-1]+1])
                        continue
                    explicit_dates = dates(sentence)
                    unique_dates = {(d["value"], d["precision"]) for d in explicit_dates if d["value"]}
                    effective, precision = next(iter(unique_dates)) if len(unique_dates) == 1 and all(d["value"] for d in explicit_dates) else (None, None)
                    for field, value, raw, detail, rule in raw_matches:
                        detail = dict(detail)
                        match_start, match_end = detail.pop("_match_start"), detail.pop("_match_end")
                        attribution = detail.pop("_date_attribution", "context_only" if rule == "named_mineral_mine" else "statement_candidate")
                        evidence = list(detail.pop("_evidence", []))
                        country_scope = sentence[detail.get("_anchor_start", match_start):detail.get("_anchor_end", match_end)+100]
                        for internal, public in (("_event_start", "narrative_event_id"), ("_parent_start", "narrative_parent_event_id"), ("_related_start", "related_narrative_event_id")):
                            if internal in detail:
                                detail[public] = stable_id("narrative_event", source["sha256"], page.get("page"), offsets[detail.pop(internal)])
                        if "_anchor_start" in detail:
                            evidence.append(("association_anchor", detail.pop("_anchor_start"), detail.pop("_anchor_end")))
                        evidence_spans = [{"role": role, "char_start": offsets[a], "char_end": offsets[b-1]+1,
                                           "text": text[offsets[a]:offsets[b-1]+1]} for role,a,b in evidence]
                        mention = detail["target_mention"]
                        bound = [c for c in candidates if any(normalize(mention) == normalize(n) for n in names(c))]
                        if not bound and not collection and any(normalize(mention) == normalize(t) for t in terms):
                            bound = candidates
                        # Explicit "target in country" must not be attached to same-name
                        # candidates in another country. Unspecified geography stays unresolved.
                        all_countries = {c.get("country") for c in candidates if c.get("country")} | set(known_countries)
                        explicit_countries = sorted(c for c in all_countries if re.search(
                            alias_regex(mention) + r"\s+in\s+" + alias_regex(c), country_scope, re.I))
                        if len(explicit_countries) == 1:
                            bound = [c for c in bound if normalize(c.get("country")) == normalize(explicit_countries[0])]
                            detail["explicit_country_mention"] = explicit_countries[0]
                        elif explicit_countries:
                            detail["explicit_country_candidates"] = explicit_countries
                            issue("country_scope_ambiguous", "Several country mentions occur near this statement; no country was selected.",
                                  source_id=source["source_id"], page=page.get("page"))
                        ids = sorted(c["object_id"] for c in bound)
                        start, end = offsets[match_start], offsets[match_end - 1] + 1
                        identity_key = ids or [normalize(mention)]
                        claim_id = stable_id("field", source["sha256"], page_hash, page.get("page"), start, end, field, value, detail, identity_key)
                        origin = {k: source.get(k) for k in ("source_id", "url", "local_path", "snapshot_id", "index_sha256", "retrieved_at")}
                        if claim_id in seen:
                            if origin not in seen[claim_id]["source_origins"]:
                                seen[claim_id]["source_origins"].append(origin)
                            continue
                        if len(claims) >= limit:
                            issue("field_claim_limit", "Structured extraction was truncated; increase max_field_claims or narrow the source set.", limit=limit)
                            continue
                        claim = {"claim_id": claim_id, "object_id": None, "field": field, "value": value, "raw_value": raw,
                                 "candidate_object_ids": ids, "object_candidate": {"mention": mention, "identity_confirmed": False,
                                     "association_status": "context_requires_review" if detail.get("target_attribution") else "ambiguous" if len(ids) > 1 else "unconfirmed" if ids else "unresolved_mention"},
                                 **detail, "actor_entity_candidates": entity_matches(detail.get("actor_mention", ""), entities),
                                 "effective_date": effective if attribution == "statement_candidate" else None,
                                 "effective_date_precision": precision if attribution == "statement_candidate" else None,
                                 "date_candidates": explicit_dates,
                                 "date_attribution": attribution, "evidence_spans": evidence_spans,
                                 "observation_kind": detail.get("observation_kind", "holding" if field == "ownership_percentage" else "statement"),
                                 "source_date": source.get("published_date"), "source_id": source["source_id"], "source_hash": source["sha256"],
                                 "source_url": source.get("url"), "source_file": source.get("local_path"),
                                 "source_role": "evidence_candidate", "source_title": source.get("title"), "retrieved_at": source.get("retrieved_at"),
                                 "source_snapshot_id": source.get("snapshot_id"), "source_index_sha256": source.get("index_sha256"),
                                 "source_origins": [origin], "page": page.get("page"), "page_section": page.get("locator"),
                                 "char_start": start, "char_end": end, "supporting_text": text[start:end],
                                 "context_char_start": offsets[0], "context_char_end": offsets[-1] + 1,
                                 "context_text": text[offsets[0]:offsets[-1]+1], "raw_value_basis": "normalized_match_text",
                                 "text_offset_basis": "indexed_page_text", "page_text_sha256": page_hash,
                                 "page_text_method": page.get("method"), "ocr_review_required": page.get("method") == "ocr_tesseract",
                                 "ocr_provenance": {k: page.get("ocr", {}).get(k) for k in (
                                     "engine_version", "languages", "language_model_sha256", "image_path", "image_sha256", "mean_word_confidence")}
                                     if page.get("method") == "ocr_tesseract" else None,
                                 "extraction_method": VERSION, "extraction_rule": rule, "source_family": source.get("family"),
                                 "review_state": "draft", "source_verified": False, "source_verified_by": "",
                                 "researcher": "", "reviewer": "", "manual_review": True, "missing_code": None}
                        if field.startswith("financing"):
                            claim["event_namespace"] = source["source_id"]
                            claim["transaction_candidate_id"] = stable_id("transaction_candidate", source["sha256"], page.get("page"), start, end, detail)
                        if detail.get("target_attribution"):
                            issue("context_association_review", "Check the quoted anchor and following statement; their asset/event association is a draft hypothesis.", source_id=source["source_id"], claim_ids=[claim_id])
                        claims.append(claim)
                        seen[claim_id] = claim
                        if field == "financing_amount" and not detail["currency"]:
                            issue("currency_ambiguous", "The currency symbol does not identify a currency; do not assume USD.", claim_ids=[claim_id])
                        if len(unique_dates) > 1 or any(d["value"] is None for d in explicit_dates):
                            issue("temporal_scope_ambiguous", "Several or invalid statement dates require human attribution.", claim_ids=[claim_id])
    coverage = [{"field": field, "draft_claims": sum(c["field"] == field for c in claims),
                 "status": "draft_candidates" if any(c["field"] == field for c in claims) else "no_supported_extraction",
                 "value_if_missing": None, "verified": 0,
                 "note": "Rule coverage only; no supported extraction does not establish absence."} for field in FIELDS]
    return {"claims": claims, "issues": issues, "coverage": coverage, "statements_scanned": scanned, "extractor_version": VERSION}


def conflict_groups(claims: list[dict]) -> list[dict]:
    """Compare like scopes only; unknown dates yield potential, not confirmed conflicts."""
    groups = {}
    for c in claims:
        if c["field"] not in {"ownership_percentage", "operator", "financing_amount"}:
            continue
        if c["field"] == "financing_amount" and not c.get("source_event_id"):
            continue  # Separate unnamed loans are not contradictory observations.
        key = (tuple(c["candidate_object_ids"]) or (normalize(c["target_mention"]),), c["field"],
               normalize(c.get("actor_mention")) if c["field"] != "operator" else "",
               c.get("denominator"), c.get("direct_or_indirect"), c.get("observation_kind"), c.get("currency"), c.get("currency_symbol") if not c.get("currency") else None,
               c.get("amount_type"), c.get("amount_scope"), c.get("price_basis"), c.get("source_event_id"),
               c.get("event_namespace"),
               c.get("effective_date"), c.get("effective_date_precision"))
        groups.setdefault(key, []).append(c)
    result = []
    for key, rows in groups.items():
        if len({normalize(r["value"]) if r["field"] == "operator" else Decimal(r["value"]) for r in rows}) < 2:
            continue
        result.append({"conflict_id": stable_id("conflict", key, sorted(r["claim_id"] for r in rows)),
                       "field": rows[0]["field"], "candidate_object_ids": rows[0]["candidate_object_ids"],
                       "claim_ids": [r["claim_id"] for r in rows], "values": [r["value"] for r in rows],
                       "effective_date": rows[0]["effective_date"],
                       "status": "conflicting_values_same_stated_scope" if rows[0]["effective_date"] else "potential_conflict_unknown_date",
                       "decision": None, "resolved": False, "human_review_required": True})
    return result


def transaction_candidates(claims: list[dict]) -> list[dict]:
    """Group explicit source event labels; retain uncertain links and never sum them.

    IDs are namespaced by source, so two publishers' event 123 is not one loan.
    Missing event IDs remain individual statement-level candidates.
    """
    groups = {}
    for claim in claims:
        if claim["field"] != "financing_amount":
            continue
        namespace, event = claim["event_namespace"], claim.get("source_event_id")
        key = (namespace, event or claim.get("narrative_event_id") or claim["transaction_candidate_id"], tuple(claim["candidate_object_ids"]))
        groups.setdefault(key, []).append(claim)
    result = []
    for key, rows in groups.items():
        result.append({"transaction_candidate_id": stable_id("event_candidate", key), "event_namespace": key[0],
                       "source_event_id": rows[0].get("source_event_id"),
                       "narrative_event_id": rows[0].get("narrative_event_id"),
                       "narrative_parent_event_ids": sorted({c["narrative_parent_event_id"] for c in rows if c.get("narrative_parent_event_id")}),
                       "related_narrative_event_ids": sorted({c["related_narrative_event_id"] for c in rows if c.get("related_narrative_event_id")}),
                       "source_parent_event_ids": sorted({c["source_parent_event_id"] for c in rows if c.get("source_parent_event_id")}),
                       "candidate_object_ids": list(key[2]), "claim_ids": [c["claim_id"] for c in rows],
                       "amount_observations": [{"claim_id": c["claim_id"], "value": c["value"], "currency": c.get("currency"),
                                                "amount_type": c["amount_type"], "amount_scope": c["amount_scope"],
                                                "amount_role": c.get("amount_role"), "price_basis": c.get("price_basis")} for c in rows],
                       "parent_candidate_ids": [], "review_state": "draft", "identity_confirmed": False,
                       "aggregation_status": "excluded_pending_human_event_matching", "manual_review": True})
    for row in result:
        row["parent_candidate_ids"] = [p["transaction_candidate_id"] for p in result
            if p["event_namespace"] == row["event_namespace"] and p["candidate_object_ids"] == row["candidate_object_ids"]
            and (p["source_event_id"] in row["source_parent_event_ids"]
                 or (p.get("narrative_event_id") and p["narrative_event_id"] in row["narrative_parent_event_ids"]))]
        row["parent_link_status"] = "candidate_link_requires_review" if row["parent_candidate_ids"] else (
            "parent_not_in_result" if row["source_parent_event_ids"] or row["narrative_parent_event_ids"] else "not_stated")
    by_id = {r["transaction_candidate_id"]: r for r in result}
    for row in result:
        pending, visited = list(row["parent_candidate_ids"]), set()
        while pending:
            current = pending.pop()
            if current == row["transaction_candidate_id"]:
                row["parent_link_status"] = "cyclic_source_labels_require_review"
                break
            if current not in visited:
                visited.add(current)
                pending.extend(by_id[current]["parent_candidate_ids"])
    return result
