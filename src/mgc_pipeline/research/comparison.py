"""A source-coverage check, not entity resolution or a finding of absence."""
from urllib.parse import urljoin, urlsplit

from .discovery import canonical_url, domain_allowed, normalize
from .sources import ALERT


def compare_discovery_coverage(documents: list[dict], aiddata_names: list[dict]) -> list[dict]:
    names = {}
    for row in aiddata_names:
        names.setdefault(normalize(row["name"]), []).append(row)
    seen, result = set(), []
    for doc in documents:
        if doc.get("family") != "cgsp" or doc.get("access_status") != "retrieved" or doc.get("instruction_alerts") or doc.get("extraction_status") == "quarantined":
            continue
        for link in doc.get("links", []):
            base = doc.get("resolved_url") or doc.get("url", "")
            href = urljoin(base, link.get("href", ""))
            if not domain_allowed(href, ["chinaglobalsouth.com"]) or not urlsplit(href).path.startswith("/projects/"):
                continue
            url = canonical_url(href)
            if url in seen or ALERT.search(link.get("text", "") + link.get("context", "")):
                continue
            seen.add(url)
            label = link.get("heading", "")
            matching = names.get(normalize(label), []) if label else []
            status = "name_unavailable" if not label else "aiddata_not_supplied" if not aiddata_names else "exact_name_overlap" if matching else "no_exact_name_overlap"
            result.append({"cgsp_label": label, "url": url, "source_id": doc["source_id"], "source_hash": doc.get("sha256"),
                           "locator": link.get("locator"), "comparison_status": status, "aiddata_matches": matching,
                           "identity_confirmed": False, "review_state": "draft", "source_verified": False,
                           "next_action": "Check aliases and source scope manually. A missing exact name does not establish absence from AidData or absence of Chinese financing."})
    return result
