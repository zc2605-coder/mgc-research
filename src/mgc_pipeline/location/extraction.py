"""Conservative statement rules yielding unlinked field drafts with exact offsets.

This is not general semantic understanding. Unsupported/qualified statements stay
in the passage evidence and review queue, never become silently inferred facts.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation

from ..models import stable_id
from ..research.sources import ALERT
from .text import contains, names, normalize

VERSION = "statement-rules/1"
FIELDS = ("mineral", "product", "stage", "operator", "ownership_percentage", "financing_amount", "financing_type")
MINERALS = {"copper": "copper", "cobalt": "cobalt", "nickel": "nickel", "lithium": "lithium",
            "niobium": "niobium", "graphite": "graphite", "manganese": "manganese",
            "rare earths": "rare_earths", "zinc": "zinc", "bauxite": "bauxite",
            "铜": "copper", "钴": "cobalt", "镍": "nickel", "锂": "lithium", "铌": "niobium", "石墨": "graphite"}
PRODUCTS = {"copper cathodes": "copper_cathode", "copper cathode": "copper_cathode",
            "cobalt hydroxide": "cobalt_hydroxide", "nickel concentrate": "nickel_concentrate",
            "copper concentrate": "copper_concentrate", "lithium carbonate": "lithium_carbonate",
            "ferroniobium": "ferroniobium", "阴极铜": "copper_cathode", "氢氧化钴": "cobalt_hydroxide"}
QUALIFIED = re.compile(r"\b(?:not|never|no longer|proposed|planned|plans? to|expected to|may|might|would|will|could|denied|previously|formerly|sold|sell|increase|decrease)\b|拟|计划|预计|尚未|不持有", re.I)
MONEY = r"(?P<currency>US\$|USD|EUR|CNY|RMB|US dollars?|\$|€|¥)\s*(?P<number>\d[\d,.]*)(?:\s*(?P<scale>billion|million|thousand|bn|mn|m|b))?\b"
# Case-sensitive proper-name tokens, even when the surrounding verb rule is /i.
# A PDF table fragment ending in "it operates" must not become an operator name.
NAME = r"(?-i:(?:[A-ZÀ-ÖØ-Þ][\w'’.,-]*|[\u3400-\u9fff][\w·]*)(?:\s+(?:[A-ZÀ-ÖØ-Þ][\w'’.,-]*|[0-9]+|&|and|of|the|de|del|[\u3400-\u9fff][\w·]*)){0,11})"


def alias_regex(value: str) -> str:
    words = normalize(value).split()
    middle = r"[\W_]+".join(re.escape(w) for w in words)
    return middle if re.search(r"[\u3400-\u9fff]", value) else rf"(?<!\w){middle}(?!\w)"


def statements(text: str):
    # Join PDF line wraps, retaining a character map back to the original page.
    flat, positions = [], []
    for m in re.finditer(r"\s+|\S", text):
        normalized = " " if m.group().isspace() else unicodedata.normalize("NFKC", m.group())
        flat.extend(normalized)
        positions.extend([m.start()] * len(normalized))
    flat = "".join(flat)
    start = 0
    ends = []
    for m in re.finditer(r"[!?。！？]|[.](?=\s+[A-Z]|\s*$)", flat):
        if m.group() == "." and re.search(r"\b(?:Ltd|Inc|Co|Corp|Dr|Mr|Ms)\.$", flat[:m.end()], re.I):
            continue
        ends.append(m.end())
    for end in ends + [len(flat)]:
        while start < end and flat[start].isspace():
            start += 1
        if end > start:
            yield flat[start:end], positions[start:end]
        start = end


def dates(statement: str) -> list[dict]:
    found = []
    pattern = r"\b(?:as of|as at|at the end of|in|on)\s+(?:the end of\s+)?(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4}|\d{4})(?![\d/-])|截至\s*(?P<cn>\d{4}年(?:\d{1,2}月\d{1,2}日)?)"
    for m in re.finditer(pattern, statement, re.I):
        raw = m.group("date") or m.group("cn")
        value, precision = None, None
        formats = [("%Y-%m-%d", "day"), ("%d %B %Y", "day"), ("%d %b %Y", "day"),
                   ("%B %d, %Y", "day"), ("%B %d %Y", "day"), ("%Y年%m月%d日", "day"), ("%Y年", "year"), ("%Y", "year")]
        for fmt, level in formats:
            try:
                parsed = datetime.strptime(raw, fmt)
                value = parsed.strftime("%Y") if level == "year" else parsed.date().isoformat()
                precision = level
                break
            except ValueError:
                pass
        found.append({"raw": raw, "value": value, "precision": precision, "basis": "explicit statement date"})
    return found


def number(raw: str, *, percentage: bool = False) -> str | None:
    value = raw.rstrip(".,")
    if "," in value:
        if percentage and "." not in value and value.count(",") == 1:
            value = value.replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", value):
            value = value.replace(",", "")
        else:
            return None
    try:
        return format(Decimal(value), "f")
    except InvalidOperation:
        return None


def actor_name(raw: str) -> str:
    raw = re.sub(r"^(?:As of|As at|In|On)\s+[^,]+,\s*", "", raw.strip(), flags=re.I)
    return raw.strip(" ,;:")


def entity_matches(name: str, entities: list[dict]) -> list[str]:
    if normalize(name) in {"the company", "company", "the group", "group", "it"}:
        return []
    return sorted({e["object_id"] for e in entities if any(normalize(name) == normalize(n) for n in names(e))})


def statement_rules(statement: str, target: str):
    """Yield (field, value, raw value, qualifiers, rule id) for explicit clauses."""
    # A short mine alias must not silently stand for a longer legal-entity name.
    t = rf"(?P<target>{target})(?!\s+(?:Limited|Ltd|Holdings|Corporation|Inc)\b)"
    def span(match, detail):
        return {**detail, "_match_start": match.start(), "_match_end": match.end()}

    list_terms = "|".join(re.escape(x) for x in sorted({*MINERALS, *PRODUCTS}, key=len, reverse=True))
    listing = rf"(?P<list>(?:{list_terms})(?:(?:\s*(?:,|;|and|、|和|及|与|-)\s*|\s+)(?:{list_terms}))*)"
    patterns = [
        ("produce", rf"{t}\s+(?P<verb>produces?|mines?|processes?|refines?|smelts?)\s+{listing}"),
        ("mine_description", rf"{t}\s+is\s+(?:an?\s+)?(?:(?:active|operating|open-pit|underground)\s+)*{listing}\s+(?:mine|operation|project)\b"),
        ("named_mineral_mine", rf"{t}\s+{listing}\s+mine\b"),
        ("named_products", rf"(?:The\s+)?(?:main\s+)?products?\s+of\s+{t}\s+(?:are|include)\s+{listing}"),
        ("chinese_produce", rf"{t}\s*(?:主要)?(?:生产|出产|开采)\s*{listing}"),
    ]
    for rule, pattern in patterns:
        for m in re.finditer(pattern, statement, re.I):
            raw = m.group("list")
            products = sorted({v for k, v in PRODUCTS.items() if contains(raw, k)})
            minerals = sorted({v for k, v in MINERALS.items() if contains(raw, k)})
            # Hyphenated paired minerals and Chinese compounds are controlled terms.
            if minerals:
                yield "mineral", minerals, raw, span(m, {"target_mention": m.group("target")}), rule
            if products:
                yield "product", products, raw, span(m, {"target_mention": m.group("target")}), rule
            verb = (m.groupdict().get("verb") or "").lower()
            stage = "mining" if rule in {"mine_description", "named_mineral_mine"} and re.search(r"\bmine\b", m.group(), re.I) else next(
                (v for k, v in (("mine", "mining"), ("process", "processing"), ("refine", "refining"), ("smelt", "smelting")) if verb.startswith(k)), None)
            if stage:
                yield "stage", stage, m.group(), span(m, {"target_mention": m.group("target")}), rule
    operator_patterns = [
        rf"{t}\s+is\s+operated\s+by\s+(?P<actor>{NAME})(?=[.;]?$|[;]|\s+(?:and|as of|in \d{{4}})\b)",
        rf"(?P<actor>{NAME})\s+operates?\s+{t}",
        rf"{t}\s*由(?P<actor>[\w\u3400-\u9fff&· ]{{2,70}}?)运营",
    ]
    for pattern in operator_patterns:
        for m in re.finditer(pattern, statement, re.I):
            actor = actor_name(m.group("actor"))
            yield "operator", actor, actor, span(m, {"target_mention": m.group("target"), "actor_mention": actor}), "operator_clause"
    equity = [
        rf"(?P<actor>{NAME})\s+(?:(?:thus\s+)?now\s+|currently\s+)?(?:holds?|owns?)\s+(?:an?\s+)?(?P<path>direct|indirect)?\s*(?P<percentage>\d+(?:[.,]\d+)?)\s*%\s*(?P<path2>direct|indirect)?\s*(?:equity\s+(?:interest|stake)|ownership\s+stake|equity|stake|shareholding|interest)\s+in\s+(?:the\s+)?{t}",
        rf"(?P<actor>{NAME})\s+(?:directly\s+|indirectly\s+)?owns?\s+(?P<percentage>\d+(?:[.,]\d+)?)\s*%\s+of\s+{t}",
        rf"(?P<actor>[\w\u3400-\u9fff&· ]{{2,70}}?)(?P<cnpath>直接|间接)?持有\s*{t}\s*(?P<percentage>\d+(?:[.,]\d+)?)\s*%\s*(?:的)?(?:股权|股份)",
    ]
    for pattern in equity:
        for m in re.finditer(pattern, statement, re.I):
            value = number(m.group("percentage"), percentage=True)
            if value is None or not Decimal("0") <= Decimal(value) <= Decimal("100"):
                continue
            groups = m.groupdict()
            path = groups.get("path") or groups.get("path2") or {"直接": "direct", "间接": "indirect"}.get(groups.get("cnpath"))
            if not path:
                path = "indirect" if re.search(r"\bindirectly\b", m.group(), re.I) else "direct" if re.search(r"\bdirectly\b", m.group(), re.I) else None
            actor = actor_name(m.group("actor"))
            yield "ownership_percentage", value, m.group("percentage"), span(m, {
                "target_mention": m.group("target"), "actor_mention": actor, "direct_or_indirect": path,
                "denominator": "equity_in_named_target", "unit": "percent",
                "target_type": "unresolved_asset_or_legal_entity"}), "equity_clause"
    # Finance rules require an explicit event and an explicit link to the target.
    finance = [
        ("loan", rf"(?P<actor>{NAME})\s+(?:provided|extended|committed)\s+(?:an?\s+)?{MONEY}\s+(?P<type>syndicated loan|loan tranche|loan|credit facility|grant)\s+(?:to|for)\s+{t}"),
        ("acquisition", rf"(?P<actor>{NAME})\s+acquired\s+(?:(?P<share>\d+(?:\.\d+)?)\s*%\s+(?:of\s+|(?:direct|indirect)\s+)?(?:equity\s+(?:of|in)\s+|stake\s+in\s+)?)?{t}\s+for\s+{MONEY}"),
    ]
    for rule, pattern in finance:
        for m in re.finditer(pattern, statement, re.I):
            groups = m.groupdict()
            raw = m.group("number")
            value = number(raw)
            if value is None:
                continue
            factor = {"billion": 10**9, "bn": 10**9, "b": 10**9, "million": 10**6, "mn": 10**6, "m": 10**6, "thousand": 1000}.get((groups.get("scale") or "").lower(), 1)
            value = format(Decimal(value) * factor, "f")
            symbol = m.group("currency")
            currency = {"us$": "USD", "usd": "USD", "us dollar": "USD", "us dollars": "USD", "eur": "EUR", "€": "EUR", "cny": "CNY", "rmb": "CNY"}.get(symbol.lower())
            event = re.search(r"\bLoan_Event_ID\s*[:=]\s*([A-Za-z0-9_-]+)", statement, re.I)
            parent = re.search(r"\bParent_Loan_Event_ID\s*[:=]\s*([A-Za-z0-9_-]+)", statement, re.I)
            amount_type = "acquisition_consideration" if rule == "acquisition" else "loan_tranche" if groups["type"].lower() == "loan tranche" else groups["type"].lower().replace(" ", "_")
            details = {"target_mention": groups["target"], "actor_mention": actor_name(m.group("actor")),
                       "currency": currency, "currency_symbol": symbol, "amount_type": amount_type,
                       "amount_scope": "tranche" if amount_type == "loan_tranche" else "named_event_unspecified_scope",
                       "source_event_id": event.group(1) if event else None, "source_parent_event_id": parent.group(1) if parent else None,
                       "aggregation_status": "excluded_pending_human_event_matching",
                       "price_basis": next(("constant_" + x for x in re.findall(r"\bconstant\s+(\d{4})\s+(?:prices|dollars)", statement, re.I)), None)}
            details = span(m, details)
            yield "financing_amount", value, m.group("currency") + " " + raw + (" " + groups["scale"] if groups.get("scale") else ""), details, rule
            yield "financing_type", amount_type, amount_type, details, rule


def extract_fields(documents: list[dict], candidates: list[dict], terms: list[str], entities: list[dict],
                   *, collection: bool = False, limit: int = 300, known_countries: tuple[str, ...] = ()) -> dict:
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
                    ALERT.search(p.get("text", "")) for p in source.get("pages", [])):
                continue
            for page in source.get("pages", []):
                if page.get("needs_ocr"):
                    continue
                text = page.get("text", "")
                page_hash = hashlib.sha256(text.encode()).hexdigest()
                for sentence, offsets in statements(text):
                    if not re.search(combined, sentence, re.I):
                        continue
                    scanned += 1
                    if len(sentence) > 2000:
                        issue("extraction_statement_limit", "Long/unsegmented source text requires manual extraction.", source_id=source["source_id"], page=page.get("page"))
                        continue
                    raw_matches = list(statement_rules(sentence, combined))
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
                        mention = detail["target_mention"]
                        bound = [c for c in candidates if any(normalize(mention) == normalize(n) for n in names(c))]
                        if not bound and not collection and any(normalize(mention) == normalize(t) for t in terms):
                            bound = candidates
                        # Explicit "target in country" must not be attached to same-name
                        # candidates in another country. Unspecified geography stays unresolved.
                        all_countries = {c.get("country") for c in candidates if c.get("country")} | set(known_countries)
                        explicit_country = next((c for c in all_countries if re.search(
                            alias_regex(mention) + r"\s+in\s+" + alias_regex(c), sentence, re.I)), None)
                        if explicit_country:
                            bound = [c for c in bound if normalize(c.get("country")) == normalize(explicit_country)]
                            detail["explicit_country_mention"] = explicit_country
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
                                     "association_status": "ambiguous" if len(ids) > 1 else "unconfirmed" if ids else "unresolved_mention"},
                                 **detail, "actor_entity_candidates": entity_matches(detail.get("actor_mention", ""), entities),
                                 "effective_date": effective if rule != "named_mineral_mine" else None,
                                 "effective_date_precision": precision if rule != "named_mineral_mine" else None,
                                 "date_candidates": explicit_dates,
                                 "date_attribution": "context_only" if rule == "named_mineral_mine" else "statement_candidate",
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
               c.get("denominator"), c.get("direct_or_indirect"), c.get("currency"), c.get("currency_symbol") if not c.get("currency") else None,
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
        key = (namespace, event or claim["transaction_candidate_id"], tuple(claim["candidate_object_ids"]))
        groups.setdefault(key, []).append(claim)
    result = []
    for key, rows in groups.items():
        result.append({"transaction_candidate_id": stable_id("event_candidate", key), "event_namespace": key[0],
                       "source_event_id": rows[0].get("source_event_id"),
                       "source_parent_event_ids": sorted({c["source_parent_event_id"] for c in rows if c.get("source_parent_event_id")}),
                       "candidate_object_ids": list(key[2]), "claim_ids": [c["claim_id"] for c in rows],
                       "amount_observations": [{"claim_id": c["claim_id"], "value": c["value"], "currency": c.get("currency"),
                                                "amount_type": c["amount_type"], "amount_scope": c["amount_scope"]} for c in rows],
                       "parent_candidate_ids": [], "review_state": "draft", "identity_confirmed": False,
                       "aggregation_status": "excluded_pending_human_event_matching", "manual_review": True})
    for row in result:
        row["parent_candidate_ids"] = [p["transaction_candidate_id"] for p in result
            if p["event_namespace"] == row["event_namespace"] and p["candidate_object_ids"] == row["candidate_object_ids"]
            and p["source_event_id"] in row["source_parent_event_ids"]]
        row["parent_link_status"] = "candidate_link_requires_review" if row["parent_candidate_ids"] else (
            "parent_not_in_result" if row["source_parent_event_ids"] else "not_stated")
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
