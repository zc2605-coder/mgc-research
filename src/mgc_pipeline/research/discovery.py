"""Bounded discovery from saved source links, never from executable page instructions."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Iterable, Protocol
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from ..errors import PipelineError
from ..models import stable_id
from .sources import ALERT


class SearchProvider(Protocol):
    """Optional application-supplied adapter; credentials never belong in catalogues."""
    name: str

    def search(self, query: str, *, limit: int) -> Iterable[dict]:
        """Return {url, title, snippet}; results are discovery leads, not evidence."""
        ...


POLICIES = {
    "aiddata": {"domains": ["aiddata.org"], "extensions": [".zip", ".xlsx", ".pdf"], "require_query": False,
                "keywords": ["transition", "cftm", "methodology"], "role": "evidence_candidate"},
    "cmoc": {"domains": ["cmoc.com", "hkexnews.hk"], "extensions": [".pdf"], "require_query": False,
             "keywords": ["report", "results", "esg"], "role": "evidence_candidate"},
    "hkex": {"domains": ["hkexnews.hk"], "extensions": [".pdf"], "require_query": False,
             "role": "evidence_candidate"},
    "cgsp": {"domains": ["chinaglobalsouth.com"], "require_query": True, "role": "discovery"},
    "itie": {"domains": ["itierdc.net", "ctcpm.cd", "resourcecontracts.org"], "require_query": True,
             "extensions": [".pdf", "/download/pdf"], "role": "evidence_candidate"},
    "ctcpm": {"domains": ["ctcpm.cd"], "require_query": True, "extensions": [".pdf"], "role": "evidence_candidate"},
    "resourcecontracts": {"domains": ["resourcecontracts.org"], "require_query": True, "role": "discovery"},
    "maus": {"domains": ["pangaea.de"], "extensions": [".gpkg", ".csv", ".zip", ".tif"],
             "require_query": False, "role": "discovery", "auto_fetch": False},
    "landry": {"domains": ["sciencedirect.com", "doi.org"], "require_query": True, "role": "discovery", "auto_fetch": False},
}


def normalize(text: object) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).split())


def matches(text: str, terms: list[str]) -> bool:
    haystack = normalize(unquote(text))
    return any((normalize(t) in haystack if re.search(r"[\u3400-\u9fff]", t) else
                f" {normalize(t)} " in f" {haystack} ") for t in terms if normalize(t))


def canonical_url(url: str) -> str:
    """Keep meaningful query strings. Network validation happens at retrieval time."""
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise PipelineError("Discovery URL must use HTTP(S) without credentials")
    _ = parsed.port  # Validate malformed ports before recording a candidate.
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", parsed.query, ""))


def domain_allowed(url: str, domains: list[str]) -> bool:
    host = urlsplit(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in domains)


def listing_date(text: str) -> str | None:
    for pattern, fmt in [(r"\b\d{4}-\d{2}-\d{2}\b", "%Y-%m-%d"), (r"\b\d{2}/\d{2}/\d{4}\b", "%m/%d/%Y")]:
        match = re.search(pattern, text)
        if match:
            try:
                return datetime.strptime(match.group(), fmt).date().isoformat()
            except ValueError:
                pass
    return None


def discover_links(source: dict, terms: list[str], *, as_of: str | None = None) -> list[dict]:
    if source.get("access_status") != "retrieved" or source.get("instruction_alerts") or source.get("extraction_status") == "quarantined":
        return []
    settings = source.get("discovery", {})
    if settings.get("enabled") is False or source.get("role") != "discovery":
        return []
    base = source.get("resolved_url") or source.get("url")
    if not base:
        return []
    family = source.get("family", "other")
    policy = {"domains": [urlsplit(base).hostname], "require_query": True, "role": "discovery", "auto_fetch": True,
              **POLICIES.get(family, {}), **settings}
    found = []
    for index, link in enumerate(source.get("links", []), 1):
        label = link.get("text", "")
        context = link.get("context", "")
        try:
            url = canonical_url(urljoin(base, link.get("href", "")))
        except (PipelineError, ValueError):
            continue
        if not domain_allowed(url, policy["domains"]) or url == canonical_url(base):
            continue
        text = " ".join([label, context, unquote(url)])
        if policy.get("extensions") and not any(urlsplit(url).path.lower().endswith(e) for e in policy["extensions"]):
            continue
        if policy.get("keywords") and not any(k.casefold() in (label + " " + url).casefold() for k in policy["keywords"]):
            continue
        if policy["require_query"] and not matches(text, terms):
            continue
        date = listing_date(label)
        status = "candidate"
        if ALERT.search(text):
            status = "quarantined"
        elif as_of and date and date > str(as_of):
            status = "after_cutoff"
        host = urlsplit(url).hostname or ""
        target_family = "hkex" if host.endswith(".hkexnews.hk") or host == "hkexnews.hk" else family
        found.append({"candidate_id": stable_id("candidate", url), "source_id": stable_id("source", url),
                      "url": url, "title": label[:500] or urlsplit(url).path.rsplit("/", 1)[-1],
                      "family": target_family, "families": sorted({family, target_family}),
                      "role": policy["role"], "discovery_status": status, "auto_fetch": policy["auto_fetch"],
                      "review_state": "draft", "source_verified": False, "published_date": None,
                      "published_date_candidate": date, "publication_date_basis": "unverified catalogue link label" if date else "unknown",
                      "discovered_from": [{"source_id": source["source_id"], "sha256": source.get("sha256"),
                                           "url": base, "locator": link.get("locator", f"HTML link {index}"),
                                           "label": label, "context": context}],
                      "scope_note": "Source lead only; identity, relevance, publication date and content require human review."})
        if family == "aiddata" and urlsplit(url).path.lower().endswith((".zip", ".xlsx", ".csv")):
            found[-1]["format_kind"] = "dataset"
    return found


def combine_candidates(rows: list[dict]) -> list[dict]:
    by_url = {}
    for row in rows:
        if row["url"] not in by_url:
            by_url[row["url"]] = {**row, "discovered_from": list(row.get("discovered_from", []))}
        else:
            target = by_url[row["url"]]
            for origin in row.get("discovered_from", []):
                if origin not in target["discovered_from"]:
                    target["discovered_from"].append(origin)
            target["families"] = sorted(set(target.get("families", [target["family"]])) | set(row.get("families", [row["family"]])))
            # Any restriction takes precedence over an unrestricted duplicate.
            if row.get("discovery_status") in {"quarantined", "after_cutoff"}:
                target["discovery_status"] = row["discovery_status"]
    return sorted(by_url.values(), key=lambda r: (r.get("published_date_candidate") or "", r["url"]), reverse=True)


def provider_candidates(provider: SearchProvider, query: str, limit: int = 20) -> list[dict]:
    result = []
    for i, row in enumerate(provider.search(query, limit=limit)):
        if i >= limit:
            break
        url = canonical_url(row["url"])
        text = str(row.get("title", "")) + " " + str(row.get("snippet", ""))
        result.append({"candidate_id": stable_id("candidate", url), "source_id": stable_id("source", url),
                       "url": url, "title": str(row.get("title", "")), "family": "web_search", "role": "discovery",
                       "source_verified": False, "review_state": "draft", "auto_fetch": False,
                       "discovery_status": "quarantined" if ALERT.search(text) else "candidate",
                       "discovered_from": [{"provider": provider.name, "query": query, "snippet": str(row.get("snippet", ""))}]})
    return result
