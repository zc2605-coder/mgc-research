"""Alias leads from report DEFINITIONS pages.

Issuers define their own short names ("Niobium Mine in Brazil" = "the Boa Vista
niobium mine ..."). Such a definition is evidence for an alias, not proof of asset
identity. Unregistered terms are returned as leads; nothing expands the search.
"""
from __future__ import annotations

import re

from ..models import stable_id
from .statement_rules import alias_regex
from .text import normalize

QUOTE_OPEN, QUOTE_CLOSE = "“\x98\"", "”\x99\""
DEFINITION = re.compile(rf"[{QUOTE_OPEN}](?P<term>[A-Z][^{QUOTE_CLOSE}\n]{{1,80}}?)\s*[{QUOTE_CLOSE}]\s+(?P<body>.{{1,400}}?)(?=\s[{QUOTE_OPEN}][A-Z]|\Z)", re.S)


def defined_aliases(documents: list[dict], terms: list[str], *, limit: int = 50) -> list[dict]:
    targets = sorted({t for t in terms if normalize(t)}, key=len, reverse=True)
    if not targets:
        return []
    target = re.compile("|".join(alias_regex(t) for t in targets), re.I)
    registered = {normalize(t) for t in targets}
    leads, seen = [], set()
    for source in documents:
        if source.get("access_status") != "retrieved" or source.get("role", "evidence_candidate") != "evidence_candidate":
            continue
        for page in source.get("pages", []):
            text = page.get("text", "")
            if not re.search(r"\bDEFINITIONS?\b|\bDEFINITION OF COMMON TERMS\b", text):
                continue
            for m in DEFINITION.finditer(text):
                term, body = " ".join(m.group("term").split()), m.group("body")
                hit = target.search(body)
                # The definition body must name a registered target; the term itself
                # merely matching a target is a self-definition, not a new lead.
                if not hit or normalize(term) == normalize(hit.group()):
                    continue
                key = (normalize(term), normalize(hit.group()))
                if key in seen or len(leads) >= limit:
                    continue
                seen.add(key)
                leads.append({"alias_lead_id": stable_id("alias_lead", source.get("sha256"), page.get("page"), m.start(), term),
                              "defined_term": term, "names_registered_target": hit.group(),
                              "definition_text": " ".join(body.split())[:300],
                              "status": "registered_alias_defined_in_source" if normalize(term) in registered else "unregistered_alias_lead",
                              "source_id": source["source_id"], "source_title": source.get("title"), "source_url": source.get("url"),
                              "page": page.get("page"), "char_start": m.start(), "char_end": m.end(),
                              "review_state": "draft", "identity_confirmed": False,
                              "next_action": "Confirm the definition refers to this asset (not a business or legal entity) before adding the term to the case catalogue."})
    return leads
