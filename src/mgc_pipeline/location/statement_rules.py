"""Reusable statement primitives; matching never confirms a research claim."""
from __future__ import annotations
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from .text import contains, names, normalize

VERSION = "statement-rules/3"
FIELDS = ("mineral", "product", "stage", "operator", "owner", "location", "ownership_percentage", "financing_amount", "financing_type")
MINERALS = {"copper": "copper", "cobalt": "cobalt", "nickel": "nickel", "lithium": "lithium",
            "niobium": "niobium", "graphite": "graphite", "manganese": "manganese",
            "rare earths": "rare_earths", "zinc": "zinc", "bauxite": "bauxite",
            "铜": "copper", "钴": "cobalt", "镍": "nickel", "锂": "lithium", "铌": "niobium", "石墨": "graphite"}
PRODUCTS = {"copper cathodes": "copper_cathode", "copper cathode": "copper_cathode",
            "cobalt hydroxide": "cobalt_hydroxide", "nickel concentrate": "nickel_concentrate",
            "copper concentrate": "copper_concentrate", "lithium carbonate": "lithium_carbonate",
            "ferroniobium": "ferroniobium", "ferro-niobium": "ferroniobium", "阴极铜": "copper_cathode", "氢氧化钴": "cobalt_hydroxide"}
QUALIFIED = re.compile(r"\b(?:not|never|no longer|proposed|planned|plans? to|expected to|may|might|would|will|could|denied|previously|formerly|sold|sell|increase|decrease)\b|拟|计划|预计|尚未|不持有", re.I)
MONEY = r"(?P<currency>US\$|USD|EUR|CNY|RMB|US dollars?|\$|€|¥)\s*(?P<number>\d[\d,.]*)(?:\s*(?P<scale>billion|million|thousand|bn|mn|m|b))?\b"
# Case-sensitive proper-name tokens, even when the surrounding verb rule is /i.
# A PDF table fragment ending in "it operates" must not become an operator name.
NAME = r"(?-i:(?:[A-ZÀ-ÖØ-Þ][\w'’.,-]*|[\u3400-\u9fff][\w·]*)(?:\s+(?:[A-ZÀ-ÖØ-Þ][\w'’.,-]*|[0-9]+|&|and|of|the|de|del|[\u3400-\u9fff][\w·]*)){0,11})"


def alias_regex(value: str) -> str:
    words = normalize(value).split()
    # PDF extraction can drop a space ("BoaVista"). Only joints between two
    # alphabetic words of 3+ letters may vanish; short tokens (TF M) never merge.
    middle = ""
    for i, w in enumerate(words):
        if i:
            prev = words[i - 1]
            middle += r"[\W_]*" if prev.isalpha() and w.isalpha() and len(prev) >= 3 and len(w) >= 3 else r"[\W_]+"
        middle += re.escape(w)
    return middle if re.search(r"[\u3400-\u9fff]", value) else rf"(?<!\w){middle}(?!\w)"


def statements(text: str):
    # Join PDF line wraps, retaining a character map back to the original page.
    flat, positions, paragraph_ends = [], [], []
    for m in re.finditer(r"\s+|\S", text):
        if re.search(r"\n\s*\n", m.group()):
            paragraph_ends.append(len(flat))
        normalized = " " if m.group().isspace() else unicodedata.normalize("NFKC", m.group())
        flat.extend(normalized)
        positions.extend([m.start()] * len(normalized))
    flat = "".join(flat)
    start = 0
    ends = []
    # The last alternative splits "in Brazil.The mine" where a web page lost the space.
    for m in re.finditer(r"[!?。！？]|(?<=[A-Za-z)])\.\d{1,3}(?=\s+[A-Z])|[.](?=\s+[A-Z]|\s*$)|(?<=[a-z]{3})[.](?=[A-Z][a-z]{2})", flat):
        if m.group() == "." and re.search(r"\b(?:Ltd|Inc|Co|Corp|Dr|Mr|Ms)\.$", flat[:m.end()], re.I):
            continue
        ends.append(m.end())
    # Annual/interim report DEFINITIONS pages list many quoted terms without full
    # stops. Each quoted entry is a separate statement there, so one entry's
    # qualifier or asset never leaks into another. Prose quotes are unaffected.
    if re.search(r"\bDEFINITIONS?\b|\bDEFINITION OF COMMON TERMS\b", flat):
        ends.extend(m.start() for m in re.finditer(r"(?<=\s)[“\x98\"](?=[A-Z][^”\x99\"]{1,80}[”\x99\"])", flat))
    for end in sorted(set(ends + paragraph_ends + [len(flat)])):
        while start < end and flat[start].isspace():
            start += 1
        if end > start:
            yield flat[start:end], positions[start:end]
        start = end


def dates(statement: str) -> list[dict]:
    found = []
    month = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    pattern = rf"\b(?:as of|as at|at the end of|in|on)\s+(?:the end of\s+)?(?P<date>\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}\s+[A-Za-z]+\s+\d{{4}}|[A-Za-z]+\s+\d{{1,2}},?\s+\d{{4}}|{month}\s+\d{{4}}|\d{{4}})(?![\d/-])|截至\s*(?P<cn>\d{{4}}年(?:\d{{1,2}}月\d{{1,2}}日)?)"
    for m in re.finditer(pattern, statement, re.I):
        raw = m.group("date") or m.group("cn")
        value, precision = None, None
        formats = [("%Y-%m-%d", "day"), ("%d %B %Y", "day"), ("%d %b %Y", "day"),
                   ("%B %d, %Y", "day"), ("%B %d %Y", "day"), ("%Y年%m月%d日", "day"),
                   ("%B %Y", "month"), ("%b %Y", "month"), ("%Y年", "year"), ("%Y", "year")]
        for fmt, level in formats:
            try:
                parsed = datetime.strptime(raw, fmt)
                value = parsed.strftime("%Y") if level == "year" else parsed.strftime("%Y-%m") if level == "month" else parsed.date().isoformat()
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


MONTH_OR_YEAR = re.compile(r"(?:\d{4}\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)(?:\s+\d{1,4})?|\d{4}", re.I)


def actor_name(raw: str) -> str:
    raw = re.sub(r"^(?:As of|As at|In|On)\s+[^,]+,\s*", "", raw.strip(), flags=re.I)
    return raw.strip(" ,;:")


def is_date_label(raw: str | None) -> bool:
    """Slide timelines put "2016 October" before a verb; a date is never an actor."""
    return bool(raw) and MONTH_OR_YEAR.fullmatch(actor_name(raw)) is not None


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
    # Location and stated owner: "<target> [niobium] [mine] located in the Catalão
    # mining area in Brazil, which is owned by CMOC Brasil". No percentage is implied.
    lead = rf"{t}(?:\s+(?:{list_terms}))?(?:\s+(?:mine|project|operation|complex|deposit))?"
    for m in re.finditer(rf"{lead},?\s+(?:which\s+is\s+|is\s+)?located\s+(?P<prep>in|at|near)\s+(?:the\s+)?(?P<loc>{NAME})"
                         rf"(?:\s+(?P<area>mining\s+area|region|province|state|municipality))?(?:,?\s+in\s+(?:the\s+)?(?P<country>{NAME}))?", statement, re.I):
        loc = actor_name(m.group("loc")).rstrip(".")
        yield "location", loc, m.group("loc"), span(m, {"target_mention": m.group("target"), "location_preposition": m.group("prep").lower(),
            "location_area_type": (m.group("area") or "").lower() or None,
            "location_country_mention": actor_name(m.group("country")).rstrip(".") if m.group("country") else None,
            "location_level": "unresolved_place_name"}), "located_in"
    for m in re.finditer(rf"{lead}(?:,?\s+(?:which\s+is\s+)?located\s+(?:in|at|near)\s+[^,;]{{1,160}}?)?,?\s+(?:which\s+is\s+|is\s+)?"
                         rf"(?P<wholly>wholly[- ]\s*)?owned\s+by\s+(?P<actor>{NAME})", statement, re.I):
        actor = actor_name(m.group("actor")).rstrip(".")
        yield "owner", actor, actor, span(m, {"target_mention": m.group("target"), "actor_mention": actor,
            "ownership_wording": "wholly_owned" if m.group("wholly") else "owned_by", "percentage_stated": False,
            "target_type": "unresolved_asset_or_legal_entity"}), "owned_by_clause"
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
        rf"(?P<actor>{NAME})\s+(?:(?:thus\s+)?now\s+|currently\s+)?(?P<adverb>directly\s+|indirectly\s+)?(?:holds?|owns?)\s+(?:an?\s+)?(?P<path>direct|indirect)?\s*(?P<percentage>\d+(?:[.,]\d+)?)\s*%\s*(?P<path2>direct|indirect)?\s*(?:equity\s+(?:interest|stake)|ownership\s+stake|equity|stake|shareholding|interest)\s+in\s+(?:the\s+)?{t}",
        rf"(?P<actor>{NAME})\s+(?:directly\s+|indirectly\s+)?owns?\s+(?P<percentage>\d+(?:[.,]\d+)?)\s*%\s+of\s+{t}",
        rf"(?P<actor>[\w\u3400-\u9fff&· ]{{2,70}}?)(?P<cnpath>直接|间接)?持有\s*{t}\s*(?P<percentage>\d+(?:[.,]\d+)?)\s*%\s*(?:的)?(?:股权|股份)",
    ]
    for pattern in equity:
        for m in re.finditer(pattern, statement, re.I):
            value = number(m.group("percentage"), percentage=True)
            if value is None or not Decimal("0") <= Decimal(value) <= Decimal("100"):
                continue
            groups = m.groupdict()
            path = groups.get("path") or groups.get("path2") or (groups.get("adverb") or "").strip().lower().removesuffix("ly") or None
            path = path or {"直接": "direct", "间接": "indirect"}.get(groups.get("cnpath"))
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
        ("acquisition", rf"(?:(?P<actor>{NAME})\s+acquired|(?:^|(?<=[\s)）]))(?-i:Acquired))\s+(?:(?P<share>\d+(?:\.\d+)?)\s*%\s+(?:of\s+|(?:direct|indirect)\s+)?(?:equity\s+(?:of|in)\s+|(?:stake|interest)\s+in\s+)?)?(?:the\s+)?{t}\s+for\s+{MONEY}"),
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
            actor = m.group("actor") if m.group("actor") and not is_date_label(m.group("actor")) else None
            details = {"target_mention": groups["target"], "actor_mention": actor_name(actor) if actor else None,
                       "actor_attribution": "explicit" if actor else "implicit_issuer_requires_review",
                       "acquired_share_percent": number(groups["share"], percentage=True) if groups.get("share") else None,
                       "currency": currency, "currency_symbol": symbol, "amount_type": amount_type,
                       "amount_scope": "tranche" if amount_type == "loan_tranche" else "named_event_unspecified_scope",
                       "source_event_id": event.group(1) if event else None, "source_parent_event_id": parent.group(1) if parent else None,
                       "aggregation_status": "excluded_pending_human_event_matching",
                       "price_basis": next(("constant_" + x for x in re.findall(r"\bconstant\s+(\d{4})\s+(?:prices|dollars)", statement, re.I)), None)}
            details = span(m, details)
            yield "financing_amount", value, m.group("currency") + " " + raw + (" " + groups["scale"] if groups.get("scale") else ""), details, rule
            yield "financing_type", amount_type, amount_type, details, rule

