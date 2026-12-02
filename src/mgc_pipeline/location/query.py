"""Pure query stage: no network calls, state writes, inferred approvals or merges."""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass
from itertools import zip_longest

from ..errors import PipelineError
from ..models import Database, stable_id
from ..research.sources import ALERT
from .text import contains, normalize, names
from .matching import KINDS, matching_context
from .extraction import extract_fields, conflict_groups, transaction_candidates
from .event_review import event_reviews
from .statement_rules import alias_regex


@dataclass(frozen=True)
class LocationQuery:
    place: str
    country: str = ""
    aliases: tuple[str, ...] = ()
    max_passages: int = 50
    kind: str = "auto"
    selected_candidate_ids: tuple[str, ...] = ()
    max_field_claims: int = 300

    def __post_init__(self):
        if not normalize(self.place) or len(self.place) > 200:
            raise PipelineError("Enter a place name (1–200 characters)")
        if not 1 <= self.max_passages <= 500:
            raise PipelineError("max_passages must be between 1 and 500")
        if self.kind not in KINDS:
            raise PipelineError("Query kind must be auto, asset, city, region, or country")
        if not 1 <= self.max_field_claims <= 1000:
            raise PipelineError("max_field_claims must be between 1 and 1000")


def query_terms(query: LocationQuery, catalog: dict) -> list[str]:
    return matching_context(query, Database(), catalog)["terms"]


def _draft(row: dict) -> dict:
    result = copy.deepcopy(row)
    if "review_state" in result:
        result["input_review_state"] = result["review_state"]
    result.update(review_state="draft", researcher="", reviewer="", source_verified=False,
                  source_verified_by="", manual_review=True)
    return result


def select_tables(db: Database, candidates: list[dict]) -> dict:
    """Include linked finance/ownership; never fan out through a shared parent company."""
    tables = db.tables
    asset_ids = {c["object_id"] for c in candidates}
    # Include explicitly linked complex definitions, but not unrelated sibling assets.
    asset_ids.update(a["complex_id"] for a in tables["Complexes_Facilities"]
                     if a["object_id"] in asset_ids and a.get("complex_id"))
    asset_rows = {r["source_row_id"] for r in tables["Source_Crosswalk"]
                  if set(r.get("object_ids") or []) & asset_ids}
    txns = {t["transaction_id"]: t for t in tables["Transactions_Crosswalk"]}
    txn_ids = {tid for tid, t in txns.items() if t.get("facility_id") in asset_ids}
    while True:
        parents = {txns[t].get("parent_id") for t in txn_ids if t in txns} & txns.keys()
        if parents <= txn_ids:
            break
        txn_ids.update(parents)
    relations = [r for r in tables["Relationships"] if r.get("subject_id") in asset_ids | txn_ids
                 or r.get("object_id") in asset_ids | txn_ids or r.get("transaction_id") in txn_ids
                 or r.get("source_row_id") in asset_rows]
    ids = asset_ids | txn_ids
    ids.update(r.get(k) for r in relations for k in ("subject_id", "object_id", "relationship_id"))
    # Named parties of a linked transaction (not a fan-out through a parent company).
    ids.update(e for t in txn_ids for k in ("borrower_ids", "lender_ids", "acquirer_ids", "seller_ids") for e in (txns[t].get(k) or []))
    ids.discard(None)
    claims = [_draft(c) for c in tables["Evidence_Claim_Checks"] if c.get("object_id") in ids]
    rows = {r.get("source_row_id") for r in [*claims, *relations, *(txns[t] for t in txn_ids)]}
    rows.discard(None)
    return {
        "Complexes_Facilities": [_draft(a) for a in tables["Complexes_Facilities"] if a["object_id"] in asset_ids],
        "Entities": [_draft(e) for e in tables["Entities"] if e["object_id"] in ids],
        "Relationships": [_draft(r) for r in relations],
        "Transactions_Crosswalk": [_draft(t) for tid, t in txns.items() if tid in txn_ids],
        "Evidence_Claim_Checks": claims,
        "Source_Crosswalk": [copy.deepcopy(r) for r in tables["Source_Crosswalk"] if r.get("source_row_id") in rows],
        "Tasks_Issues": [copy.deepcopy(r) for r in tables["Tasks_Issues"] if r.get("object_id") in ids | rows],
        "QC_Report": [copy.deepcopy(q) for q in tables["QC_Report"] if q.get("object_id") in ids | rows
                      or set(q.get("related_ids") or []) & ids],
    }


CASE_FILE_MAX_ASSETS = 3


def unlinked_same_file_transactions(db: Database, candidates: list[dict], tables: dict) -> list[dict]:
    """Transactions with no facility link that come from the same input file as a matched asset.

    A researcher's sheet may list an acquisition without a facility column. Such rows
    are leads only: they are never attached to the asset or used in totals.
    """
    asset_ids = {c["object_id"] for c in candidates}
    crosswalk = db.tables["Source_Crosswalk"]
    files = {r.get("source_file") for r in crosswalk if set(r.get("object_ids") or []) & asset_ids} - {None, ""}
    # Only case files (a researcher sheet about a few assets). In a global dataset such as
    # AidData, "same file" says nothing about which asset a row concerns.
    all_assets = {a["object_id"] for a in db.tables["Complexes_Facilities"]}
    assets_in_file: dict = {}
    for r in crosswalk:
        if r.get("source_file") in files:
            assets_in_file.setdefault(r["source_file"], set()).update(set(r.get("object_ids") or []) & all_assets)
    files = {f for f in files if len(assets_in_file.get(f, ())) <= CASE_FILE_MAX_ASSETS}
    if not files:
        return []
    row_file = {r.get("source_row_id"): r.get("source_file") for r in crosswalk}
    linked = {t["transaction_id"] for t in tables["Transactions_Crosswalk"]}
    names = {e["object_id"]: e.get("canonical_name") for e in db.tables["Entities"]}
    leads = []
    for t in db.tables["Transactions_Crosswalk"]:
        if t.get("facility_id") or t["transaction_id"] in linked or row_file.get(t.get("source_row_id")) not in files:
            continue
        leads.append({**_draft(t), "source_file": row_file.get(t.get("source_row_id")),
                      "acquirer_names": [names.get(i, i) for i in t.get("acquirer_ids") or []],
                      "seller_names": [names.get(i, i) for i in t.get("seller_ids") or []],
                      "link_status": "unlinked_same_input_file",
                      "next_action": "Add a facility_id (or mine_id/site_id) column to the transaction row and re-import, or confirm it does not concern this asset."})
    return leads


def _passages(page: dict, terms: list[str]):
    text = page.get("text", "")
    # Paragraph/line windows preserve exact original characters and offsets.
    spans = list(re.finditer(r"[^\n]+", text))
    for i, span in enumerate(spans):
        matched = [t for t in terms if contains(span.group(), t)]
        if not matched:
            continue
        start = spans[max(0, i - 1)].start()
        end = spans[min(len(spans) - 1, i + 1)].end()
        # Long PDF/HTML lines: keep a bounded excerpt centered on a matching token.
        if end - start > 900:
            match = next((m for t in matched for m in re.finditer(alias_regex(t), text[span.start():span.end()], re.I)), None)
            if match:
                center = span.start() + match.start()
                start = max(start, center - 250)
                end = min(end, start + 900)
        yield start, end, text[start:end], matched


def search(query: LocationQuery, db: Database | None = None, *, documents: list[dict] = (), catalog: dict | None = None) -> dict:
    catalog = catalog or {}
    db = db or Database()
    context = matching_context(query, db, catalog)
    terms, candidates = context["terms"], context["candidates"]
    tables = select_tables(db, context["active"])
    unlinked_tx = unlinked_same_file_transactions(db, context["active"], tables) if not context["collection"] else []
    issues = []

    def issue(kind: str, message: str, **detail):
        issues.append({"issue_id": stable_id("issue", query.place, kind, detail), "issue_type": kind,
                       "question": message, "status": "open", "owner": "", "reviewer": "", **detail})

    for kind, message, detail in context["issues"]:
        issue(kind, message, **detail)
    if not candidates:
        issue("no_local_asset_match", "No matching asset in the supplied data; this does not establish absence.")
    if len(candidates) > 1 and not context["collection"]:
        issue("ambiguous_place", "Multiple asset candidates remain separate. A researcher must resolve identity and complex/facility level.",
              candidate_ids=[c["object_id"] for c in candidates])
    scoped = not catalog.get("case_name") or any(normalize(t) in {normalize(catalog["case_name"]),
             *(normalize(a) for a in catalog.get("aliases", []))} for t in terms)
    if not scoped:
        issue("catalog_out_of_scope", "This case-specific catalogue does not cover the requested place. Supply an appropriate catalogue.")
    excerpts, discovery, coverage, all_hits = [], [], [], []
    matched_total = 0
    for source in documents:
        status = source.get("access_status", "not_fetched") if scoped else "out_of_scope"
        view = {k: source.get(k) for k in ("source_id", "family", "title", "url", "resolved_url", "role", "sha256", "retrieved_at", "published_date", "error")}
        view.update(access_status=status, matched_passages=0, returned_passages=0, source_verified=False)
        coverage.append(view)
        for note in source.get("review_notes", []):
            issue("source_metadata_review", note, source_id=source["source_id"])
        if status != "retrieved":
            issue("source_gap", "Source unavailable, outside catalogue scope, or not fetched; coverage is incomplete.", source_id=source["source_id"], detail=status)
            continue
        alerts = source.get("instruction_alerts") or [
            {"page": p.get("page"), "excerpt": text[max(0, m.start()-40):m.end()+120]}
            for p in source.get("pages", []) for text in [p.get("text", ""), *(t.get("text", "") for t in p.get("tables", []))]
            for m in ALERT.finditer(text)]
        if alerts or source.get("extraction_status") == "quarantined":
            view["access_status"] = "quarantined"
            issue("source_instruction_alert", "Possible instruction or AI-use restriction: inspect before using this source.",
                  source_id=source["source_id"], alerts=alerts)
            continue
        if source.get("ocr_required_pages") or not any(p.get("text", "").strip() for p in source.get("pages", [])):
            issue("source_text_gap", "Some source content needs OCR, a dynamic-page connector, or manual extraction.", source_id=source["source_id"], pages=source.get("ocr_required_pages", []))
        if source.get("ocr", {}).get("text_pages"):
            issue("ocr_visual_review", "OCR text is a machine transcription. Compare names, numbers and clauses with the original PDF before using a passage.",
                  source_id=source["source_id"], pages=source["ocr"]["text_pages"])
        seen = set()
        for page in source.get("pages", []):
            if page.get("needs_ocr"):
                continue
            page_hash = hashlib.sha256(page.get("text", "").encode()).hexdigest()
            for start, end, excerpt, matched in _passages(page, terms):
                key = (page.get("page"), start, end)
                if key in seen:
                    continue
                seen.add(key)
                view["matched_passages"] += 1
                matched_total += 1
                claim = {"claim_id": stable_id("passage", source["sha256"], page_hash, key, normalize(query.place)),
                         "object_id": None, "field": "source_passage", "value": excerpt,
                         "query_place": query.place, "matched_terms": matched,
                         "source_id": source["source_id"], "source_hash": source["sha256"],
                         "source_url": source.get("url"), "source_title": source.get("title"),
                         "source_date": source.get("published_date"), "retrieved_at": source.get("retrieved_at"),
                         "page": page.get("page"), "page_section": page.get("locator"),
                         "source_snapshot_id": source.get("snapshot_id"), "source_index_sha256": source.get("index_sha256"),
                         "page_text_sha256": page_hash, "page_text_method": page.get("method"),
                         "text_offset_basis": "indexed_page_text", "ocr_review_required": page.get("method") == "ocr_tesseract",
                         "ocr_provenance": {k: page.get("ocr", {}).get(k) for k in (
                             "engine_version", "languages", "language_model_sha256", "image_path", "image_sha256", "mean_word_confidence")}
                             if page.get("method") == "ocr_tesseract" else None,
                         "char_start": start, "char_end": end, "extraction_method": "keyword_passage",
                         "review_state": "draft", "source_verified": False, "researcher": "", "reviewer": "",
                         "manual_review": True, "source_role": source.get("role", "evidence_candidate")}
                all_hits.append(claim)
    # A long report must not crowd every other required source out of the preview.
    by_source = {s["source_id"]: [] for s in coverage}
    for claim in all_hits:
        by_source[claim["source_id"]].append(claim)
    for batch in zip_longest(*by_source.values()):
        for claim in batch:
            if claim is not None and len(excerpts) + len(discovery) < query.max_passages:
                (discovery if claim["source_role"] == "discovery" else excerpts).append(claim)
        if len(excerpts) + len(discovery) >= query.max_passages:
            break
    for view in coverage:
        view["returned_passages"] = sum(c["source_id"] == view["source_id"] for c in [*excerpts, *discovery])
    if matched_total > len(excerpts) + len(discovery):
        issue("passage_limit", "Document passage output was truncated; use --max-passages or a narrower catalogue.", total=matched_total)
    if excerpts:
        issue("source_verification", "Open original documents, confirm passage relevance, link each claim to the correct asset, and check dates before researcher review.")
    requirements = []
    for req in catalog.get("requirements", []):
        family = [s for s in coverage if s.get("family") == req["family"]]
        requirements.append({**req, "registered": len(family), "retrieved": sum(s["access_status"] == "retrieved" for s in family),
                             "matched_passages": sum(s["matched_passages"] for s in family), "verified": 0,
                             "status": "human_review_required" if any(s["matched_passages"] for s in family) else "coverage_gap"})
    extracted = extract_fields(list(documents) if scoped else [], context["active"], context["extraction_terms"],
                               db.tables["Entities"], collection=context["collection"], limit=query.max_field_claims,
                               known_countries=tuple({r["country"] for r in db.tables["Complexes_Facilities"] if r.get("country")}),
                               known_assets=tuple(n for r in db.tables["Complexes_Facilities"] for n in names(r) if n))
    issues.extend(extracted["issues"])
    from .related import related_entities, annotate, ownership_chains
    entities_registered = related_entities(catalog)
    related_names = [n for e in entities_registered for n in [e["name"], *e["aliases"]]]
    related_claims = []
    if related_names and scoped:
        # Separate pass: entity statements never become asset fields or count in asset coverage.
        side = extract_fields(list(documents), [], related_names, db.tables["Entities"], limit=query.max_field_claims,
                              known_assets=tuple(n for r in db.tables["Complexes_Facilities"] for n in names(r) if n))
        related_claims = annotate(side["claims"], entities_registered)
        kept = {c["claim_id"] for c in related_claims}
        issues.extend(i for i in side["issues"] if set(i.get("claim_ids") or []) & kept)
    chains = ownership_chains(extracted["claims"], related_claims, entities_registered)
    for chain in chains:
        issue("ownership_chain_review", "An asset owner statement and an upstream holding statement share a registered entity name. Do not state an indirect interest until the intermediate's share, identity and dates are confirmed.",
              chain_id=chain["chain_id"], claim_ids=chain["asset_owner_claim_ids"] + [h["claim_id"] for h in chain["upstream_holdings"]])
    if related_claims:
        issue("related_entity_scope", "Entity-level or business-perimeter statements are listed separately. They do not establish asset-level ownership or a mine-specific price.",
              claim_ids=[c["claim_id"] for c in related_claims])
    if unlinked_tx:
        issue("unlinked_transaction_review", "The input file that defines this asset also lists transactions without a facility link. They are shown separately and are not attributed to the asset.",
              transaction_ids=[t["transaction_id"] for t in unlinked_tx])
    from .aliases import defined_aliases
    alias_leads = defined_aliases(list(documents) if scoped else [],
                                  [*context["extraction_terms"], *(n for c in context["active"] for n in names(c) if n)] if not context["collection"] else [])
    if any(a["status"] == "unregistered_alias_lead" for a in alias_leads):
        issue("alias_lead_review", "A report definition names this asset under a term that is not in the catalogue. Review before adding it as an alias.",
              alias_lead_ids=[a["alias_lead_id"] for a in alias_leads if a["status"] == "unregistered_alias_lead"])
    from .table_extraction import extract_tables
    tabular = extract_tables(list(documents) if scoped else [], context["active"], context["extraction_terms"],
                             db.tables["Entities"], collection=context["collection"],
                             limit=max(0, query.max_field_claims-len(extracted["claims"])))
    extracted["claims"].extend(tabular["claims"])
    issues.extend(tabular["issues"])
    for row in extracted["coverage"]:
        row["draft_claims"] = sum(c["field"] == row["field"] for c in extracted["claims"])
        row["status"] = "draft_candidates" if row["draft_claims"] else "no_supported_extraction"
    conflicts = conflict_groups(extracted["claims"])
    events = transaction_candidates(extracted["claims"])
    event_matches, event_matches_limited = event_reviews(extracted["claims"])
    for match in event_matches:
        issue("possible_duplicate_loan", "These loan observations may describe the same event. Check parties, date, currency and amount scope; do not add or merge them automatically.",
              review_id=match["review_id"], claim_ids=match["claim_ids"])
    if event_matches_limited:
        issue("event_comparison_limit", "Potential event comparisons were limited; narrow the query for additional review.")
    if events:
        issue("transaction_scope_review", "Document transaction candidates are excluded from totals. Check event identity, parent labels, amount type and currency before aggregation.",
              transaction_candidate_ids=[t["transaction_candidate_id"] for t in events])
    ambiguous_actors = [c["claim_id"] for c in extracted["claims"] if len(c["actor_entity_candidates"]) > 1]
    if ambiguous_actors:
        issue("ambiguous_actor", "An actor name matches multiple legal entities; keep candidates separate.", claim_ids=ambiguous_actors)
    for conflict in conflicts:
        issue("conflicting_field_claims", "Retain both source claims. Check identity, date, denominator and source before deciding.",
              conflict_id=conflict["conflict_id"], claim_ids=conflict["claim_ids"])
    if extracted["claims"]:
        issue("field_claim_review", "Document fields are unlinked drafts. Confirm asset versus legal entity, actor, scope, date and original source before importing any fact.")
    return {"schema_version": "location-query/1", "query": {"place": query.place, "country": query.country, "terms": terms,
                "kind": query.kind, "selected_candidate_ids": list(query.selected_candidate_ids)},
            "selection": {"active_candidate_ids": [c["object_id"] for c in context["active"]],
                          "collection": context["collection"], "identity_confirmed": False},
            "field_claims": extracted["claims"], "field_coverage": extracted["coverage"], "conflict_groups": conflicts,
            "transaction_candidates": events,
            "related_entity_claims": related_claims, "ownership_chain_candidates": chains, "alias_leads": alias_leads,
            "unlinked_same_file_transactions": unlinked_tx,
            "event_match_candidates": event_matches,
            "table_evidence": tabular["evidence"],
            "extraction_scope": {"version": extracted["extractor_version"], "statements_scanned": extracted["statements_scanned"],
                                 "table_version": tabular["version"], "tables_scanned": tabular["tables_scanned"],
                                 "claim_limit": query.max_field_claims, "independent_of_passage_limit": True,
                                 "limitations": "Bounded narrative and explicit asset-row table rules only. Table indexing is opt-in on selected pages. Merged/multiple headers, scanned tables, unrestricted coreference, identity decisions and financial aggregation need human interpretation. Unextracted fields remain unknown."},
            "review_state": "draft", "candidates": candidates, "tables": tables, "document_claims": excerpts,
            "discovery_hits": discovery, "source_coverage": coverage, "required_sources": requirements, "issues": issues,
            "scope": {"document_passages_found": matched_total, "document_passages_returned": len(excerpts)+len(discovery),
                      "network_search": False, "catalogue_as_of": catalog.get("as_of"),
                      "limitations": "Supplied data and registered documents only. Keyword passages are candidates, not verified facts. Country filtering applies to structured asset records; document identity remains unconfirmed."}}


