"""Registered related legal entities and business perimeters around an asset.

A researcher lists these in the case catalogue (``related_entities``). Statements
about them are kept apart from asset fields: "CMOC holds 100% of CMOC Brasil" is
an entity-level observation, not "CMOC holds 100% of Boa Vista". Chains are
hypotheses linking explicit statements; no effective interest is computed.
"""
from __future__ import annotations

from ..errors import PipelineError
from ..models import stable_id
from .text import normalize

RELATIONS = {"reported_owner_or_operator_of_asset", "business_perimeter_including_asset", "parent_group", "other"}
RELATED_FIELDS = {"ownership_percentage", "financing_amount", "financing_type"}


def related_entities(catalog: dict) -> list[dict]:
    rows = catalog.get("related_entities", [])
    if not isinstance(rows, list):
        raise PipelineError("related_entities must be a list")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not normalize(row["name"]):
            raise PipelineError("Each related entity needs a name")
        aliases = row.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(a, str) for a in aliases):
            raise PipelineError("Related entity aliases must be a list of strings")
        relation = row.get("relation", "other")
        if relation not in RELATIONS:
            raise PipelineError(f"Related entity relation must be one of {sorted(RELATIONS)}")
        result.append({**row, "aliases": aliases, "relation": relation,
                       "related_entity_id": stable_id("related_entity", row["name"], relation)})
    return result


def entity_for(mention: str, entities: list[dict]) -> dict | None:
    key = normalize(mention)
    return next((e for e in entities if key in {normalize(n) for n in [e["name"], *e["aliases"]]}), None)


def annotate(claims: list[dict], entities: list[dict]) -> list[dict]:
    """Keep entity-level equity/finance statements, labelled as not asset-level."""
    kept = []
    for claim in claims:
        if claim["field"] not in RELATED_FIELDS:
            continue
        entity = entity_for(claim.get("target_mention", ""), entities)
        if entity is None:
            continue
        claim = {**claim, "candidate_object_ids": [], "target_type": "related_legal_entity" if entity["relation"] != "business_perimeter_including_asset" else "business_perimeter",
                 "related_entity_id": entity["related_entity_id"], "related_entity_name": entity["name"],
                 "related_entity_relation": entity["relation"], "asset_level": False,
                 "object_candidate": {**claim["object_candidate"], "association_status": "related_entity_not_asset"}}
        kept.append(claim)
    return kept


def ownership_chains(asset_claims: list[dict], related_claims: list[dict], entities: list[dict]) -> list[dict]:
    """Link "<asset> owned by X" with "<Y> holds p% in X". Never multiply shares."""
    chains = []
    owners = [c for c in asset_claims if c["field"] == "owner"]
    for entity in entities:
        names = {normalize(n) for n in [entity["name"], *entity["aliases"]]}
        down = [c for c in owners if normalize(c.get("actor_mention")) in names]
        up = [c for c in related_claims if c["field"] == "ownership_percentage" and c.get("related_entity_id") == entity["related_entity_id"]]
        if not down or not up:
            continue
        chains.append({
            "chain_id": stable_id("ownership_chain", entity["related_entity_id"], sorted(c["claim_id"] for c in down + up)),
            "intermediate_entity": entity["name"], "intermediate_relation": entity["relation"],
            "asset_candidate_ids": sorted({i for c in down for i in c["candidate_object_ids"]}),
            "asset_owner_claim_ids": [c["claim_id"] for c in down],
            "upstream_holdings": [{"claim_id": c["claim_id"], "holder_mention": c.get("actor_mention"), "percentage": c["value"],
                                   "direct_or_indirect": c.get("direct_or_indirect"), "source_id": c["source_id"], "page": c["page"]} for c in up],
            "intermediate_share_in_asset": None,
            "effective_interest": None,
            "effective_interest_status": "not_computed_intermediate_share_unstated",
            "note": "Two explicit statements joined through a registered entity name. Confirm the entity identity, dates and the intermediate's share of the asset before stating an indirect interest.",
            "review_state": "draft", "identity_confirmed": False, "manual_review": True})
    return chains
