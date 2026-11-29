"""Explicit location hierarchy, candidate selection, and unresolved alias matches."""
from __future__ import annotations

from ..errors import PipelineError
from ..models import stable_id
from .text import contains, names, normalize

KINDS = {"auto", "asset", "city", "region", "country"}


def place_entries(catalog: dict) -> list[dict]:
    if any(not isinstance(p, dict) for p in catalog.get("places", [])):
        raise PipelineError("Place entries must be mappings")
    entries = [dict(p) for p in catalog.get("places", [])]
    if catalog.get("case_name") and not any(normalize(p.get("name")) == normalize(catalog["case_name"]) for p in entries):
        entries.append({"name": catalog["case_name"], "aliases": catalog.get("aliases", []), "kind": "asset"})
    seen = set()
    for p in entries:
        if not isinstance(p.get("name"), str) or not normalize(p["name"]):
            raise PipelineError("Each place entry needs a name")
        if p.get("kind", "asset") not in KINDS - {"auto"}:
            raise PipelineError("Place kind must be asset, city, region, or country")
        if not isinstance(p.get("aliases", []), list) or any(not isinstance(a, str) for a in p.get("aliases", [])):
            raise PipelineError("Place aliases must be a list of strings")
        if not isinstance(p.get("asset_ids", []), list) or any(not isinstance(a, str) for a in p.get("asset_ids", [])):
            raise PipelineError("Place asset_ids must be a list of strings")
        p.setdefault("place_id", stable_id("place", p["name"], p.get("country"), p.get("kind", "asset")))
        if not isinstance(p["place_id"], str) or p["place_id"] in seen:
            raise PipelineError("Place IDs must be unique strings")
        seen.add(p["place_id"])
    by_id = {p["place_id"]: p for p in entries}
    for p in entries:
        chain = {p["place_id"]}
        parent = p.get("parent_id")
        while parent:
            if parent not in by_id or parent in chain:
                raise PipelineError("Place hierarchy contains an unknown parent or cycle")
            chain.add(parent)
            parent = by_id[parent].get("parent_id")
    return entries


def country_labels(value: str, places: list[dict]) -> set[str]:
    result = {normalize(value)}
    for p in places:
        if p.get("kind") == "country" and normalize(value) in {normalize(n) for n in names(p)}:
            result.update(normalize(n) for n in names(p))
    return result


def matching_context(query, db, catalog: dict) -> dict:
    places = place_entries(catalog)
    by_id = {p["place_id"]: p for p in places}
    for p in places:
        parent = p
        while not p.get("country"):
            if parent.get("country") or parent.get("kind") == "country":
                p["country"] = parent.get("country") or parent["name"]
                break
            if not parent.get("parent_id"):
                break
            parent = by_id[parent["parent_id"]]
    country = country_labels(query.country, places) if query.country else set()
    matched_places = [p for p in places if normalize(query.place) in {normalize(n) for n in names(p)}
                      and (query.kind == "auto" or p.get("kind", "asset") == query.kind)
                      and (not country or not p.get("country") or normalize(p["country"]) in country)]
    terms = list(dict.fromkeys([query.place, *query.aliases,
                              *(n for p in matched_places for n in names(p) if n)]))
    issues = []
    if len(matched_places) > 1:
        issues.append(("ambiguous_alias", "This alias names several catalogue locations; no identity was resolved.",
                       {"place_ids": [p["place_id"] for p in matched_places]}))
    collections = [p for p in matched_places if p.get("kind") in {"city", "region", "country"}]
    included = {p["place_id"] for p in collections}
    while True:
        children = {p["place_id"] for p in places if p.get("parent_id") in included}
        if children <= included:
            break
        included.update(children)
    # asset_ids can directly register members or bind a descendant asset entry.
    hierarchy_ids = {i for p in places if p["place_id"] in included for i in p.get("asset_ids", [])}
    hierarchy_names = [(n, country_labels(p["country"], places) if p.get("country") else set())
                       for p in places if p["place_id"] in included and p.get("kind", "asset") == "asset"
                       and not p.get("asset_ids") for n in names(p)]
    collection_countries = {normalize(n) for p in collections if p.get("kind") == "country" for n in names(p)}
    if query.kind in {"auto", "country"}:
        collection_countries.update(country_labels(query.place, places))
    explicit_ids = {i for p in matched_places if p.get("kind", "asset") == "asset" for i in p.get("asset_ids", [])}
    candidates = []
    for asset in db.tables["Complexes_Facilities"]:
        if country and normalize(asset.get("country")) not in country:
            continue
        ns = names(asset)
        exact = any(normalize(n) == normalize(t) for n in ns for t in terms)
        partial = any(contains(n, t) for n in ns for t in terms)
        is_member = asset["object_id"] in hierarchy_ids or any(normalize(n) == normalize(t)
            and (not countries or normalize(asset.get("country")) in countries) for n in ns for t, countries in hierarchy_names)
        country_match = bool(normalize(asset.get("country"))) and normalize(asset.get("country")) in collection_countries
        # Cities and regions only collect registered members, never substring guesses.
        reason = "location_hierarchy" if is_member else "country_collection" if country_match else None
        if query.kind in {"auto", "asset"} and not collections:
            reason = "catalogue_asset_id" if asset["object_id"] in explicit_ids else "exact_name_or_alias" if exact else "name_contains" if partial else reason
        if reason:
            candidates.append({"object_id": asset["object_id"], "name": asset.get("canonical_name"),
                               "aliases": asset.get("aliases") or [], "country": asset.get("country"),
                               "object_type": asset.get("object_type"), "match_reason": reason, "identity_confirmed": False})
    candidates.sort(key=lambda c: (c["match_reason"], c["name"] or "", c["object_id"]))
    selected = set(query.selected_candidate_ids)
    if selected - {c["object_id"] for c in candidates}:
        raise PipelineError("Selected candidate IDs must belong to this query's candidate list")
    for candidate in candidates:
        candidate["selected"] = not selected or candidate["object_id"] in selected
    active = [c for c in candidates if c["selected"]]
    collection = query.kind in {"city", "region", "country"} or bool(collections) or any(c["match_reason"] == "country_collection" for c in candidates)
    # An explicit filter must not make an unselected location's expanded alias
    # fall back to the selected asset. Shared aliases remain unconfirmed.
    extraction_terms = [t for t in terms if not selected
                        or not any(normalize(t) == normalize(n) for c in candidates for n in names(c))
                        or any(normalize(t) == normalize(n) for c in active for n in names(c))]
    if collection:
        terms = list(dict.fromkeys([*terms, *(n for c in active for n in names(c) if n)]))
    return {"terms": terms, "extraction_terms": extraction_terms, "candidates": candidates, "active": active,
            "issues": issues, "collection": collection,
            "matched_place_ids": [p["place_id"] for p in matched_places]}
