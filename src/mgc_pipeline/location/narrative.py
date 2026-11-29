"""Bounded narrative rules with explicit evidence anchors and amount semantics.

Context links are hypotheses for review. No cross-page coreference, ownership
arithmetic, conversion of currencies, or automatic event merging is performed.
"""
from __future__ import annotations

import re
from decimal import Decimal

from .statement_rules import (MONEY, NAME, PRODUCTS, QUALIFIED, alias_regex, actor_name,
                              dates, number, statement_rules, statements)
from .text import contains, normalize


def amount(match) -> dict | None:
    value = number(match.group("number"))
    if value is None:
        return None
    factor = {"billion": 10**9, "bn": 10**9, "b": 10**9, "million": 10**6,
              "mn": 10**6, "m": 10**6, "thousand": 1000}.get((match.group("scale") or "").lower(), 1)
    symbol = match.group("currency")
    currency = {"us$": "USD", "usd": "USD", "us dollar": "USD", "us dollars": "USD", "eur": "EUR",
                "€": "EUR", "cny": "CNY", "rmb": "CNY"}.get(symbol.casefold())
    return {"value": format(Decimal(value) * factor, "f"), "currency": currency, "currency_symbol": symbol}


def join(parts):
    text, offsets = "", []
    for sentence, positions in parts:
        if text:
            text += " "
            offsets.append(offsets[-1] + 1)
        text += sentence
        offsets.extend(positions)
    return text, offsets


def span_detail(match, mention, **kwargs):
    return {"target_mention": mention, "_match_start": match.start(), "_match_end": match.end(), **kwargs}


def parties(raw):
    """Preserve collective party text; splitting branch names would invent lenders."""
    return actor_name(raw).strip(" ,;—–-")


def loan_rules(text, target):
    # The target must occur in the stated financing purpose, not just nearby text.
    acquisition = rf"acquisition\s+of\s+(?:an?\s+|the\s+)?(?P<share>\d+(?:\.\d+)?)\s*%\s+(?P<path>direct|indirect)\s+(?:ownership|equity)\s+stake\s+in\s+(?:the\s+)?(?P<target>{target})(?!\s+(?:Holdings|Limited|Ltd)\b)(?:\s+mine)?"
    target_match = re.search(acquisition, text, re.I)
    if not target_match:
        return []
    if re.match(r"\s+(?:and|or)\b", text[target_match.end():], re.I):
        return []  # One amount for multiple named targets needs manual allocation.
    # Signed agreements and loans provided to an explicitly named borrower.
    patterns = [
        ("signed_loan", rf"(?P<borrower>{NAME})(?:—[^—]{{1,240}}—|\s+)signed\s+(?:an?\s+)?{MONEY}(?:\s*\([^)]{{1,80}}\))?\s+(?P<type>syndicated loan|loan|credit facility)\s+agreement\s+with\s+(?P<lenders>.{{2,450}}?)\s+to\s+(?:partially\s+)?finance\s+(?:its|the)\s+"),
        ("provided_acquisition_loan", rf"(?P<lenders>{NAME}(?:\s*\([A-Z]{{2,8}}\))?(?:[,—].{{1,350}}?)?)\s*(?:—|\s)provided\s+(?:an?\s+)?{MONEY}\s+(?P<type>syndicated loan|loan|credit facility)\s+to\s+(?P<borrower>{NAME})\s+to\s+support\s+the\s+"),
    ]
    output = []
    for rule, pattern in patterns:
        m = re.search(pattern, text, re.I)
        if not m or m.end() > target_match.start():
            continue
        # Between the lead-in and target, accept only the acquisition itself and
        # its stated price. A second purpose/asset/loan invalidates this rule.
        gap = text[m.end():target_match.start()]
        price = re.fullmatch(MONEY + r"\s+", gap, re.I) if gap.strip() else None
        if gap.strip() and price is None:
            continue
        parsed = amount(m)
        if not parsed:
            continue
        end, mention = target_match.end(), target_match.group("target")
        borrower, lenders = parties(m.group("borrower")), parties(m.group("lenders"))
        detail = {"target_mention": mention, "actor_mention": None,
                  "borrower_mentions": [borrower] if rule != "signed_loan" else [],
                  "signatory_mentions": [borrower] if rule == "signed_loan" else [], "lender_text": lenders,
                  "party_attribution": "named_signatories_require_role_review" if rule == "signed_loan" else "explicit_lender_and_borrower",
                  "financing_type": m.group("type").lower().replace(" ", "_"), "amount_type": "loan_agreement_amount",
                  "amount_scope": "facility_total", "amount_role": "primary", "price_basis": None,
                  "currency": parsed["currency"], "currency_symbol": parsed["currency_symbol"],
                  "source_event_id": None, "source_parent_event_id": None,
                  "aggregation_status": "excluded_pending_human_event_matching",
                  "purpose_equity_percentage": target_match.group("share"), "purpose_equity_path": target_match.group("path").lower(),
                  "_event_start": m.start(), "_match_start": m.start(), "_match_end": end,
                  "_evidence": [("borrower_or_signatories", m.start("borrower"), m.end("borrower")),
                                ("lenders", m.start("lenders"), m.end("lenders")),
                                ("amount", m.start("currency"), m.end("scale") if m.group("scale") else m.end("number")),
                                ("financing_purpose", target_match.start(), end)]}
        output.append(("financing_amount", parsed["value"], text[m.start("currency"):m.end("scale") if m.group("scale") else m.end("number")], detail, rule))
        output.append(("financing_type", detail["financing_type"], m.group("type"), detail, rule))
        # A parenthesized equivalent is another observation of this event, not a
        # new loan or a second amount to add to its total.
        money_end = m.end("scale") if m.group("scale") else m.end("number")
        equiv = re.match(r"\s*\(\s*" + MONEY + r"\s*\)", text[money_end:], re.I)
        if equiv and (eq := amount(equiv)):
            output.append(("financing_amount", eq["value"], equiv.group().strip(),
                           {**detail, **{k: eq[k] for k in ("currency", "currency_symbol")}, "amount_role": "stated_currency_equivalent",
                            "_evidence": [("currency_equivalent", money_end + equiv.start(), money_end + equiv.end())]}, rule))
        if price and (cost := amount(price)):
            output.append(("financing_amount", cost["value"], price.group().strip(),
                           {**detail, **{k: cost[k] for k in ("currency", "currency_symbol")}, "amount_type": "acquisition_consideration",
                            "financing_type": "acquisition", "amount_scope": "acquired_interest", "amount_role": "financing_purpose_price",
                            "borrower_mentions": [], "signatory_mentions": [], "lender_text": None, "_event_start": m.end(), "_related_start": m.start(),
                            "_date_attribution": "context_only",
                            "_evidence": [("acquisition_price", m.end(), target_match.start())]}, "financing_purpose_price"))
        break
    return output


def explicit_rules(text, target):
    t = rf"(?P<target>{target})(?!\s+(?:Holdings|Limited|Ltd|Inc)\b)"
    for pattern in (
        rf"(?:The\s+)?operator\s+of\s+{t}\s+is\s+(?P<actor>{NAME})(?=[.;]?$|\s+as\s+of\b)",
        rf"(?P<actor>{NAME})\s+is\s+the\s+operator\s+of\s+{t}",
        rf"{t},\s+(?:which\s+is\s+)?(?:owned\s+and\s+)?operated\s+by\s+(?P<actor>{NAME})(?=[,;.]|$)",
    ):
        for m in re.finditer(pattern, text, re.I):
            actor = actor_name(m.group("actor")).rstrip(".")
            yield "operator", actor, actor, span_detail(m, m.group("target"), actor_mention=actor), "explicit_operator_role"
    acquisition = rf"(?P<actor>{NAME})\s+(?:completed\s+the\s+acquisition\s+of|(?:formally\s+)?acquired)\s+(?:(?P<intermediary>{NAME})\s+and\s+its\s+)?(?:the\s+|an?\s+)?(?P<share>\d+(?:\.\d+)?)\s*%\s+(?P<path>direct|indirect)\s+(?:equity|ownership)\s+stake\s+in\s+(?:the\s+)?{t}"
    for m in re.finditer(acquisition, text, re.I):
        share = number(m.group("share"))
        if share is not None and 0 <= Decimal(share) <= 100:
            yield "ownership_percentage", share, m.group("share"), span_detail(m, m.group("target"),
                actor_mention=actor_name(m.group("actor")), direct_or_indirect=m.group("path").lower(),
                intermediary_entity_mention=m.group("intermediary"),
                observation_kind="acquired_interest", denominator="transaction_equity_in_named_target", unit="percent",
                target_type="unresolved_asset_or_legal_entity"), "completed_equity_acquisition"
    yield from loan_rules(text, target)


def child_amounts(text, parent, parent_length):
    """Only the immediately following explicit tranche/contribution sentence."""
    statement = text[parent_length:]
    rule = None
    if re.match(r"\s*The loan consisted of (?:\w+\s+)?tranches:", statement, re.I):
        rule = "loan_tranche_context"
        pattern = MONEY + r"\s+tranche\s+from\s+(?P<party>.{2,240}?)\s*\(known as\s+[\"“](?P<label>Tranche [A-Z0-9]+)[\"”]\)"
    elif re.search(r"\bcontributed\b.*\bto the loan syndicate\b", statement, re.I):
        rule = "lender_contribution_context"
        pattern = rf"(?P<party>{NAME})(?:\s+served\s+as\s+[^;.]{{1,180}}?\s+and)?\s+contributed\s+(?:the remaining\s+)?" + MONEY
    if not rule:
        return []
    result = []
    for m in re.finditer(pattern, statement, re.I):
        parsed = amount(m)
        if not parsed:
            continue
        start, end = parent_length + m.start(), parent_length + m.end()
        kind = "loan_tranche" if rule == "loan_tranche_context" else "lender_contribution"
        detail = {**parent, **{k: parsed[k] for k in ("currency", "currency_symbol")},
                  "actor_mention": None, "lender_text": parties(m.group("party")), "amount_type": kind,
                  "amount_scope": "tranche" if kind == "loan_tranche" else "lender_share",
                  "amount_role": "child_amount", "tranche_label": m.groupdict().get("label"),
                  "_event_start": start, "_parent_start": parent["_event_start"],
                  "_match_start": start, "_match_end": end, "_date_attribution": "parent_context_only",
                  "target_attribution": "explicit_parent_event_candidate", "_anchor_start": parent["_match_start"],
                  "_anchor_end": parent["_match_end"], "_evidence": [("child_amount_and_lender", start, end)]}
        result.extend([("financing_amount", parsed["value"], m.group(), detail, rule),
                       ("financing_type", parent["financing_type"], parent["financing_type"], detail, rule)])
    return result


def observation_frames(text, target, known_assets=()):
    """Yield normalized context, original-offset map, and field matches."""
    parts = list(statements(text))
    anchor = None
    loan_anchor = None
    for i, (sentence, offsets) in enumerate(parts):
        if len(sentence) > 2000:
            if re.search(target, sentence, re.I):
                yield sentence, offsets, [], "extraction_statement_limit"
            anchor = loan_anchor = None
            continue
        matched = bool(re.search(target, sentence, re.I))
        # Checking every sentence against every known asset name dominated run time.
        # The result only matters for a matched sentence or while a context anchor is
        # open, so it is computed only then; output is unchanged.
        if matched or anchor is not None or loan_anchor is not None:
            other_asset = any(contains(sentence, n) and not re.search(target, n, re.I) for n in known_assets if n)
            other_asset = other_asset or bool(re.search(rf"(?:{target})\s+(?:and|or)\s+", sentence, re.I))
        else:
            other_asset = False
        raw = list(statement_rules(sentence, target)) + list(explicit_rules(sentence, target)) if matched else []
        if raw:
            yield sentence, offsets, raw, None
        if QUALIFIED.search(sentence):
            anchor = loan_anchor = None
            continue
        # A parent context expires after one sentence, even if the following
        # text is a heading, a different facility, or a paragraph boundary.
        if loan_anchor is not None:
            parent_index, parent = loan_anchor
            gap = text[parts[parent_index][1][-1] + 1:offsets[0]]
            if not other_asset and not re.search(r"\n\s*\n", gap):
                joined, positions = join(parts[parent_index:i+1])
                child = child_amounts(joined, parent, len(parts[parent_index][0]) + 1)
                if child:
                    yield joined, positions, child, None
        loan_anchor = None
        parents = [r for r in raw if r[0] == "financing_amount" and r[3].get("amount_scope") == "facility_total" and r[3].get("amount_role") == "primary"]
        if len(parents) == 1:
            loan_anchor = (i, parents[0][3])
        # Product context allows only tightly bounded, neutral mine-description
        # sentences following a direct asset statement. Any new topic resets it.
        product = (re.match(r"(?:The\s+)?(?:main\s+)?products?\s+(?:are|include)\s+(.+?)(?:[.]|$)", sentence, re.I)
                   # "The mine's businesses cover ..., with ferro-niobium as the main product."
                   or re.match(r"The\s+mine(?:'s|’s)?\s+[^.]{0,200}?\bwith\s+(.{2,80}?)\s+as\s+(?:its|the)\s+(?:main|primary|principal)\s+products?\b", sentence, re.I))
        if anchor is not None and product:
            a, mention, anchor_start, anchor_end = anchor
            joined, positions = join(parts[a:i+1])
            gap = text[parts[a][1][-1]+1:offsets[0]]
            values = sorted({v for k,v in PRODUCTS.items() if contains(product.group(1), k)})
            if values and not other_asset and i-a <= 4 and len(joined) <= 1500 and not re.search(r"\n\s*\n", gap):
                start = len(joined) - len(sentence)
                yield joined, positions, [("product", values, product.group(1), {
                    "target_mention": mention, "target_attribution": "bounded_context_candidate",
                    "_match_start": start + product.start(), "_match_end": start + product.end(),
                    "_anchor_start": anchor_start, "_anchor_end": anchor_end,
                    "_date_attribution": "context_only"}, "product_context")], None
            anchor = None
        # A matched query can coexist with another asset in the same statement;
        # neither then supplies a unique context for the next sentence.
        strong = [r for r in raw if r[0] in {"ownership_percentage", "operator", "mineral"}]
        if strong and not other_asset:
            mentions = {normalize(r[3]["target_mention"]) for r in strong}
            if len(mentions) == 1:
                d = strong[0][3]
                anchor = (i, d["target_mention"], d["_match_start"], d["_match_end"])
                continue
        neutral = re.match(r"(?:The (?:mining concession|mine|operation)\s+(?:covers|contains|hosts)\b|Operations span\b)", sentence, re.I)
        if not neutral or other_asset or (anchor and i-anchor[0] >= 4):
            anchor = None
