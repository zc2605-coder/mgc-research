"""Single-header, explicit-asset-row extraction; other layouts remain review evidence."""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal

from ..models import stable_id
from ..research.sources import ALERT
from .statement_rules import MINERALS, PRODUCTS, QUALIFIED, dates, entity_matches
from .text import contains, names, normalize

VERSION = "table-rules/1"
HEADERS = {
    "asset": "target", "asset name": "target", "facility": "target", "facility name": "target",
    "mine": "target", "mine name": "target", "project": "target", "project name": "target",
    "country": "country", "owner": "actor", "shareholder": "actor", "as of": "date", "effective date": "date",
    "operator": "operator", "mineral": "mineral", "minerals": "mineral", "product": "product", "products": "product",
    "stage": "stage", "mining stage": "stage",
    "ownership (%)": "ownership_percentage", "equity interest (%)": "ownership_percentage",
    "direct ownership (%)": "ownership_percentage", "indirect ownership (%)": "ownership_percentage",
}
FIELDS = {"operator", "mineral", "product", "stage", "ownership_percentage"}
MISSING = {"", "-", "—", "–", "n/a", "na", "not disclosed", "unknown", "null"}


def header(text):
    # Preserve percent and parentheses, which the general name normalizer discards.
    import unicodedata
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def parse_value(field, text):
    clean = " ".join(text.split())
    if clean.casefold() in MISSING or QUALIFIED.search(clean):
        return None
    if field == "ownership_percentage":
        if not re.fullmatch(r"\d+(?:\.\d+)?\s*%?", clean):
            return None
        value = clean.rstrip("% ")
        return value if 0 <= Decimal(value) <= 100 else None
    if field == "operator":
        return clean if 1 < len(clean) <= 200 and not re.search(r"[;|\n]", text) else None
    if field in {"mineral", "product"}:
        vocabulary = MINERALS if field == "mineral" else PRODUCTS
        lookup = {normalize(k): v for k, v in vocabulary.items()}
        parts = re.split(r"\s*(?:,|;|/|\band\b)\s*", clean, flags=re.I)
        if not parts or any(normalize(p) not in lookup for p in parts):
            return None
        return sorted({lookup[normalize(p)] for p in parts})
    return {"mining": "mining", "processing": "processing", "refining": "refining",
            "exploration": "exploration"}.get(clean.casefold())


def span(cell, role):
    return {k: cell.get(k) for k in ("row", "column", "char_start", "char_end", "text", "bbox")} | {"role": role}


def extract_tables(documents, candidates, terms, entities, *, collection=False, limit=300, evidence_limit=50):
    target_names = {normalize(n) for c in candidates for n in names(c) if n}
    if not collection:
        target_names.update(normalize(t) for t in terms if t)
    claims, evidence, issues, seen, seen_evidence = [], [], [], {}, {}
    scanned = 0

    def issue(kind, message, **detail):
        r = {"issue_id": stable_id("issue", kind, detail), "issue_type": kind, "question": message,
             "status": "open", "owner": "", "reviewer": "", **detail}
        if r not in issues:
            issues.append(r)

    for source in documents:
        if source.get("access_status") != "retrieved" or source.get("role", "evidence_candidate") != "evidence_candidate":
            continue
        if source.get("instruction_alerts") or source.get("extraction_status") == "quarantined" or any(
                ALERT.search(text) for p in source.get("pages", [])
                for text in [p.get("text", ""), *(t.get("text", "") for t in p.get("tables", []))]):
            continue
        if source.get("table_index", {}).get("status") == "failed":
            issue("table_index_failed", "Optional table indexing failed; native passages remain available.",
                  source_id=source["source_id"], detail=source["table_index"])
        for page in source.get("pages", []):
            for code in page.get("table_issues", []):
                issue(code, "Table indexing is incomplete on this page; inspect the original source.", source_id=source["source_id"], page=page["page"])
            if page.get("needs_ocr") or page.get("method") == "ocr_tesseract":
                continue
            for table in page.get("tables", []):
                scanned += 1
                rows = table["rows"]
                matches = [span(c, "target_candidate") for row in rows for c in row if any(contains(c["text"], n) for n in target_names)]
                if not matches:
                    continue
                origin = {k: source.get(k) for k in ("source_id", "url", "local_path", "snapshot_id", "index_sha256", "retrieved_at")}
                base = {"object_id": None, "source_id": source["source_id"], "source_hash": source["sha256"],
                        "source_url": source.get("url"), "source_file": source.get("local_path"), "source_title": source.get("title"),
                        "source_date": source.get("published_date"), "source_family": source.get("family"),
                        "source_snapshot_id": source.get("snapshot_id"), "source_index_sha256": source.get("index_sha256"),
                        "source_origins": [origin], "retrieved_at": source.get("retrieved_at"), "source_role": "evidence_candidate",
                        "page": page["page"], "page_section": f'{page.get("locator", "Page")} / table {table["table_number"]}',
                        "table_id": table["table_id"], "table_text_sha256": table["text_sha256"],
                        "table_method": table["method"], "table_bbox": table.get("bbox"),
                        "page_text_sha256": hashlib.sha256(page.get("text", "").encode()).hexdigest(),
                        "page_text_method": page.get("method"), "text_offset_basis": "indexed_table_text",
                        "review_state": "draft", "source_verified": False, "source_verified_by": "", "researcher": "", "reviewer": "",
                        "manual_review": True, "ocr_review_required": False, "ocr_provenance": None}
                evidence_id = stable_id("table_evidence", source["sha256"], table["table_id"], matches)
                if evidence_id in seen_evidence:
                    if origin not in seen_evidence[evidence_id]["source_origins"]:
                        seen_evidence[evidence_id]["source_origins"].append(origin)
                elif len(evidence) < evidence_limit:
                    item = {**base, "evidence_id": evidence_id, "matched_cells": matches, "rows": rows,
                            "table_text": table["text"], "caption": table.get("caption", ""),
                            "structure_status": table["structure_status"], "identity_confirmed": False}
                    evidence.append(item); seen_evidence[evidence_id] = item
                else:
                    issue("table_evidence_limit", "Matching table evidence was truncated; narrow the source/page selection.", limit=evidence_limit)
                if table["structure_status"] != "rectangular_candidate" or len(rows) < 2:
                    issue("table_structure_review", "Merged, ragged or incomplete table geometry requires manual interpretation; cells were not filled.",
                          source_id=source["source_id"], table_id=table["table_id"])
                    continue
                labels = [header(c["text"]) for c in rows[0]]
                schema = [HEADERS.get(label) for label in labels]
                mapped = [s for s in schema if s]
                if mapped.count("target") != 1 or len(mapped) != len(set(mapped)) or not set(schema) & FIELDS:
                    issue("table_schema_review", "No unambiguous supported asset-row schema. Review the saved table without inferring headers or units.",
                          source_id=source["source_id"], table_id=table["table_id"])
                    continue
                indices = {s: i for i,s in enumerate(schema) if s}
                for row in rows[1:]:
                    target = row[indices["target"]]
                    mention = target["text"]
                    if normalize(mention) not in target_names:
                        continue
                    bound = [c for c in candidates if any(normalize(mention) == normalize(n) for n in names(c))]
                    if not bound and not collection and normalize(mention) in {normalize(t) for t in terms}:
                        bound = candidates
                    country = row[indices["country"]] if "country" in indices else None
                    if country and header(country["text"]) not in MISSING:
                        bound = [c for c in bound if normalize(c.get("country")) == normalize(country["text"])]
                    ids = sorted(c["object_id"] for c in bound)
                    date_cell = row[indices["date"]] if "date" in indices else None
                    ds = dates("as of " + date_cell["text"]) if date_cell else []
                    effective = ds[0] if len(ds) == 1 and ds[0]["value"] else None
                    # Require an entire date cell, not a date extracted from unrelated prose.
                    if effective and header(date_cell["text"]) != header(effective["raw"]):
                        effective = None
                    if date_cell and date_cell["text"].strip() and not effective:
                        issue("table_date_review", "Date cell is ambiguous or unsupported; no effective date assigned.", source_id=source["source_id"], table_id=table["table_id"], row=target["row"])
                    for column, field in enumerate(schema):
                        if field not in FIELDS:
                            continue
                        cell = row[column]
                        value = parse_value(field, cell["text"])
                        actor_cell = row[indices["actor"]] if "actor" in indices else None
                        if field == "ownership_percentage" and (not actor_cell or header(actor_cell["text"]) in MISSING or QUALIFIED.search(actor_cell["text"])):
                            value = None
                        if value is None:
                            issue("table_cell_review", "Missing, qualified or unsupported cell value; inspect its raw text and header. No fact or missing-value code was inferred.",
                                  source_id=source["source_id"], table_id=table["table_id"], row=cell["row"], column=cell["column"], raw_value=cell["text"], header=rows[0][column]["text"])
                            continue
                        actor = cell["text"].strip() if field == "operator" else actor_cell["text"].strip() if field == "ownership_percentage" else None
                        cid = stable_id("table_field", VERSION, source["sha256"], table["table_id"], cell["row"], cell["column"], field, value, ids)
                        if cid in seen:
                            if origin not in seen[cid]["source_origins"]:
                                seen[cid]["source_origins"].append(origin)
                            continue
                        if len(claims) >= limit:
                            issue("field_claim_limit", "Structured extraction was truncated; increase max_field_claims or narrow the source set.")
                            continue
                        spans = [span(rows[0][column], "field_header"), span(rows[0][indices["target"]], "target_header"),
                                 span(target, "asset_cell"), span(cell, "value_cell")]
                        for role, extra in (("actor_cell", actor_cell if field == "ownership_percentage" else None), ("date_cell", date_cell), ("country_cell", country)):
                            if extra:
                                spans.append(span(extra, role))
                        claim = {**base, "claim_id": cid, "field": field, "value": value, "raw_value": cell["text"],
                                 "raw_value_basis": "indexed_cell_text", "target_mention": mention, "candidate_object_ids": ids,
                                 "object_candidate": {"mention": mention, "identity_confirmed": False, "association_status": "table_row_requires_review"},
                                 "actor_mention": actor, "actor_entity_candidates": entity_matches(actor or "", entities),
                                 "effective_date": effective["value"] if effective else None, "effective_date_precision": effective["precision"] if effective else None,
                                 "date_candidates": ds, "date_attribution": "explicit_row_cell", "evidence_spans": spans,
                                 "char_start": cell["char_start"], "char_end": cell["char_end"], "supporting_text": cell["text"],
                                 "context_text": table["text"], "context_char_start": 0, "context_char_end": len(table["text"]),
                                 "table_row": cell["row"], "table_column": cell["column"], "table_cell_bbox": cell.get("bbox"),
                                 "table_headers": [c["text"] for c in rows[0]], "table_row_values": [c["text"] for c in row],
                                 "extraction_method": VERSION, "extraction_rule": "explicit_asset_row",
                                 "observation_kind": "holding" if field == "ownership_percentage" else "statement", "missing_code": None}
                        if field == "ownership_percentage":
                            claim.update(unit="percent", denominator="equity_in_named_target", target_type="unresolved_asset_or_legal_entity",
                                         direct_or_indirect="indirect" if labels[column].startswith("indirect") else "direct" if labels[column].startswith("direct") else "not_stated")
                        if country and header(country["text"]) not in MISSING:
                            claim["explicit_country_mention"] = country["text"]
                        claims.append(claim); seen[cid] = claim
    if claims:
        issue("table_field_review", "Check each header, asset row, date, unit and cell against the original table before confirming a claim.")
    return {"claims": claims, "evidence": evidence, "issues": issues, "tables_scanned": scanned, "version": VERSION}
