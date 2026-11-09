"""Pure query stage: no network calls, state writes, inferred approvals or merges."""
from __future__ import annotations

import copy
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from itertools import zip_longest

from ..errors import PipelineError
from ..models import Database, dumps, stable_id
from ..research.sources import ALERT


def normalize(value: object) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in value).split())


def contains(text: str, term: str) -> bool:
    """Whole tokens for Latin names/acronyms; contiguous matching for CJK names."""
    haystack, needle = normalize(text), normalize(term)
    if not needle:
        return False
    if re.search(r"[\u3400-\u9fff]", needle):
        return needle in haystack
    return f" {needle} " in f" {haystack} "


@dataclass(frozen=True)
class LocationQuery:
    place: str
    country: str = ""
    aliases: tuple[str, ...] = ()
    max_passages: int = 50

    def __post_init__(self):
        if not normalize(self.place) or len(self.place) > 200:
            raise PipelineError("Enter a place name (1–200 characters)")
        if not 1 <= self.max_passages <= 500:
            raise PipelineError("max_passages must be between 1 and 500")


def query_terms(query: LocationQuery, catalog: dict) -> list[str]:
    terms = [query.place, *query.aliases]
    places = list(catalog.get("places", []))
    if catalog.get("case_name"):
        places.append({"name": catalog["case_name"], "aliases": catalog.get("aliases", [])})
    matches = [p for p in places if normalize(query.place) in
               {normalize(x) for x in [p["name"], *p.get("aliases", [])]}
               and (not query.country or not p.get("country") or normalize(query.country) == normalize(p["country"]))]
    # Ambiguous alias definitions cannot supply an automatic canonical place.
    if len(matches) == 1:
        terms.extend([matches[0]["name"], *matches[0].get("aliases", [])])
    return list(dict.fromkeys(t for t in terms if normalize(t)))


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
    ids.update(e for t in txn_ids for k in ("borrower_ids", "lender_ids") for e in (txns[t].get(k) or []))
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
            match = next((m for t in matched for m in re.finditer(r"[\W_]+".join(map(re.escape, normalize(t).split())), text[span.start():span.end()], re.I)), None)
            if match:
                center = span.start() + match.start()
                start = max(start, center - 250)
                end = min(end, start + 900)
        yield start, end, text[start:end], matched


def search(query: LocationQuery, db: Database | None = None, *, documents: list[dict] = (), catalog: dict | None = None) -> dict:
    catalog = catalog or {}
    db = db or Database()
    terms = query_terms(query, catalog)
    candidates = []
    for asset in db.tables["Complexes_Facilities"]:
        if query.country and normalize(asset.get("country")) != normalize(query.country):
            continue
        aliases = asset.get("aliases") or []
        names = [asset.get("canonical_name", ""), *(aliases if isinstance(aliases, list) else [aliases])]
        exact = any(normalize(n) == normalize(t) for n in names for t in terms)
        partial = any(contains(n, t) for n in names for t in terms)
        country_match = any(normalize(asset.get("country")) == normalize(t) for t in terms)
        if exact or partial or country_match:
            candidates.append({"object_id": asset["object_id"], "name": asset.get("canonical_name"),
                               "country": asset.get("country"), "object_type": asset.get("object_type"),
                               "match_reason": "exact_name_or_alias" if exact else "name_contains" if partial else "country_collection",
                               "identity_confirmed": False})
    candidates.sort(key=lambda c: (c["match_reason"], c["name"] or "", c["object_id"]))
    tables = select_tables(db, candidates)
    issues = []

    def issue(kind: str, message: str, **detail):
        issues.append({"issue_id": stable_id("issue", query.place, kind, detail), "issue_type": kind,
                       "question": message, "status": "open", "owner": "", "reviewer": "", **detail})

    if not candidates:
        issue("no_local_asset_match", "No matching asset in the supplied data; this does not establish absence.")
    if len([c for c in candidates if c["match_reason"] != "country_collection"]) > 1:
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
            {"page": p.get("page"), "excerpt": p.get("text", "")[max(0, m.start()-40):m.end()+120]}
            for p in source.get("pages", []) for m in ALERT.finditer(p.get("text", ""))]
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
    return {"schema_version": "location-query/1", "query": {"place": query.place, "country": query.country, "terms": terms},
            "review_state": "draft", "candidates": candidates, "tables": tables, "document_claims": excerpts,
            "discovery_hits": discovery, "source_coverage": coverage, "required_sources": requirements, "issues": issues,
            "scope": {"document_passages_found": matched_total, "document_passages_returned": len(excerpts)+len(discovery),
                      "network_search": False, "catalogue_as_of": catalog.get("as_of"),
                      "limitations": "Supplied data and registered documents only. Keyword passages are candidates, not verified facts. Country filtering applies to structured asset records; document identity remains unconfirmed."}}
