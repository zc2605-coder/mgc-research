"""Second-case features: location/owner rules, definitions, related entities,
ownership chains, alias leads and reference evaluation. Synthetic text only,
except the opt-in acceptance test on local CMOC snapshots."""
import hashlib
import json
import os
import pickle
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from mgc_pipeline.cli import main
from mgc_pipeline.errors import PipelineError
from mgc_pipeline.location import LocationQuery, search
from mgc_pipeline.location.evaluation import evaluate, load_reference
from mgc_pipeline.location.related import related_entities
from mgc_pipeline.location.report import render
from mgc_pipeline.location.text import contains
from mgc_pipeline.models import Database

ROOT = Path(__file__).resolve().parents[1]


def doc(text, source_id="report", page=4):
    return {"source_id": source_id, "access_status": "retrieved", "role": "evidence_candidate", "family": "company",
            "sha256": hashlib.sha256(text.encode()).hexdigest(), "url": "https://example.org/" + source_id,
            "pages": [{"text": text, "page": page, "locator": f"PDF page {page}"}]}


def database():
    db = Database()
    db.tables["Complexes_Facilities"] = [
        {"object_id": "falcon", "canonical_name": "Falcon Mine", "aliases": ["Falcon niobium mine"], "country": "Exampleland"},
        {"object_id": "birch", "canonical_name": "Birch Mine", "country": "Exampleland"}]
    return db


CATALOG = {"related_entities": [
    {"name": "Falcon Holdings Op", "aliases": ["FH Op"], "relation": "reported_owner_or_operator_of_asset"},
    {"name": "Exampleland Nb business", "relation": "business_perimeter_including_asset"}]}

DEFINITIONS = ("SECTION II DEFINITIONS\n"
               "“Niobium Mine in Exampleland” the Falcon niobium mine located in the Rivertown mining area in Exampleland,\n"
               "which is owned by Falcon Holdings Op\n"
               "“Phosphate Mine” the Birch phosphate mine located in the Rivertown mining area, formerly owned by Other Co\n"
               "“FH Op” Falcon Holdings Op Ltda\n")


def q(*docs, place="Falcon Mine", catalog=CATALOG, **kw):
    return search(LocationQuery(place, **kw), database(), documents=list(docs), catalog=catalog)


def field(result, name):
    return [c for c in result["field_claims"] if c["field"] == name]


def test_lost_pdf_space_matches_only_long_alphabetic_words():
    assert contains("226 holes in BoaVista Niobium Mine", "Boa Vista")
    assert not contains("the TFM site", "TF M")       # short tokens never merge
    assert not contains("Boavistas", "Boa Vista")      # still a whole-word match
    r = q(doc("Drilling at FalconRidge Niobium Mine continued."), place="Falcon Ridge")
    assert field(r, "mineral") and field(r, "mineral")[0]["supporting_text"].startswith("FalconRidge")


def test_definition_entries_are_separate_statements_with_location_and_owner():
    source = doc(DEFINITIONS)
    r = q(source)
    loc, = field(r, "location")
    owner, = field(r, "owner")
    assert loc["value"] == "Rivertown" and loc["location_area_type"] == "mining area" and loc["location_country_mention"] == "Exampleland"
    assert owner["value"] == "Falcon Holdings Op" and owner["percentage_stated"] is False and owner["ownership_wording"] == "owned_by"
    assert owner["candidate_object_ids"] == ["falcon"]
    # The second entry's "formerly" qualifies only that entry, not Falcon's.
    assert not any("Birch" in c["supporting_text"] or "Other Co" in c["supporting_text"] for c in r["field_claims"])
    text = source["pages"][0]["text"]
    for c in r["field_claims"]:
        assert text[c["char_start"]:c["char_end"]] == c["supporting_text"]
        assert c["review_state"] == "draft" and c["object_id"] is None


def test_owner_rule_does_not_invent_a_percentage_and_respects_qualifiers():
    r = q(doc("Falcon Mine is wholly owned by Example Owner."))
    owner, = field(r, "owner")
    assert owner["ownership_wording"] == "wholly_owned" and not field(r, "ownership_percentage")
    assert not field(q(doc("Falcon Mine was previously owned by Example Owner.")), "owner")
    assert not field(q(doc("Falcon Mine is located in the area.")), "location")  # lowercase is not a place name


def test_entity_statements_stay_out_of_asset_fields_and_chain_is_not_multiplied():
    holding = doc("Parent Group holds a 100% equity interest in Falcon Holdings Op.", "esg", 5)
    r = q(doc(DEFINITIONS), holding)
    assert not field(r, "ownership_percentage")
    ent, = r["related_entity_claims"]
    assert ent["value"] == "100" and ent["asset_level"] is False and ent["candidate_object_ids"] == []
    assert ent["target_type"] == "related_legal_entity" and ent["object_candidate"]["association_status"] == "related_entity_not_asset"
    chain, = r["ownership_chain_candidates"]
    assert chain["effective_interest"] is None and chain["intermediate_share_in_asset"] is None
    assert chain["asset_candidate_ids"] == ["falcon"] and chain["upstream_holdings"][0]["holder_mention"] == "Parent Group"
    assert {"ownership_chain_review", "related_entity_scope"} <= {i["issue_type"] for i in r["issues"]}
    # No asset-owner statement: no chain, even with the holding present.
    assert not q(holding)["ownership_chain_candidates"]
    # No registered related entities: nothing entity-level is extracted.
    assert not q(doc(DEFINITIONS), holding, catalog={})["related_entity_claims"]


def test_business_perimeter_price_with_implicit_issuer_is_separate():
    r = q(doc("2016 October Acquired 100% equity of Exampleland Nb business for USD1.5bn."))
    amount = next(c for c in r["related_entity_claims"] if c["field"] == "financing_amount")
    assert Decimal(amount["value"]) == Decimal("1500000000") and amount["currency"] == "USD"
    assert amount["actor_mention"] is None and amount["actor_attribution"] == "implicit_issuer_requires_review"
    assert amount["target_type"] == "business_perimeter" and amount["acquired_share_percent"] == "100"
    assert not field(r, "financing_amount") and not r["transaction_candidates"]
    assert "Related entity and business-perimeter statements" in render([r])


def test_alias_leads_from_definitions_only():
    r = q(doc(DEFINITIONS))
    lead, = [a for a in r["alias_leads"] if a["defined_term"] == "Niobium Mine in Exampleland"]
    assert lead["status"] == "unregistered_alias_lead" and lead["identity_confirmed"] is False
    assert any(i["issue_type"] == "alias_lead_review" for i in r["issues"])
    registered = q(doc(DEFINITIONS), aliases=("Niobium Mine in Exampleland",))
    assert {a["status"] for a in registered["alias_leads"] if a["defined_term"] == "Niobium Mine in Exampleland"} == {"registered_alias_defined_in_source"}
    # Quotes in ordinary prose (no DEFINITIONS heading) are not definitions.
    assert not q(doc("Staff call it “The Big Pit” the Falcon Mine site.")).get("alias_leads")


def test_related_entity_catalogue_validation():
    with pytest.raises(PipelineError):
        related_entities({"related_entities": [{"name": "X", "relation": "owns_everything"}]})
    with pytest.raises(PipelineError):
        related_entities({"related_entities": [{"aliases": ["no name"]}]})
    assert related_entities({})[0:] == []


def reference(tmp_path, expectations):
    path = tmp_path / "ref.yaml"
    path.write_text(yaml.safe_dump({"case": "Falcon", "basis": "synthetic", "expectations": expectations}))
    return load_reference(path)


def test_evaluation_statuses_and_coverage_gaps(tmp_path):
    r = q(doc(DEFINITIONS), doc("Parent Group holds a 100% equity interest in Falcon Holdings Op.", "esg", 5))
    ref = reference(tmp_path, [
        {"id": "loc", "field": "location", "match": {"value_equals": "Rivertown"}, "in_retrieved_sources": True},
        {"id": "wrong", "field": "location", "match": {"value_equals": "Elsewhere"}, "in_retrieved_sources": True},
        {"id": "chain", "collection": "ownership_chain_candidates", "match": {"intermediate_entity": "Falcon Holdings Op", "upstream_holder_percentage": ["Parent Group", "100"]},
         "in_retrieved_sources": True, "status_when_matched": "matched_with_scope_caveat"},
        {"id": "coords", "field": "coordinates", "in_retrieved_sources": False, "no_rule": True},
        {"id": "unfetched", "field": "product", "match": {"value_contains": "ferroniobium"}, "in_retrieved_sources": False},
        {"id": "nofin", "field": "financing_amount", "in_retrieved_sources": False, "expect_absent": True}])
    report = evaluate(r, ref)
    status = {row["id"]: row["status"] for row in report["rows"]}
    assert status == {"loc": "matched", "wrong": "missed", "chain": "matched_with_scope_caveat", "coords": "no_rule_for_field",
                      "unfetched": "not_in_retrieved_sources", "nofin": "absent_as_expected"}
    wrong = next(row for row in report["rows"] if row["id"] == "wrong")
    assert wrong["contradicting_values"] == ["Rivertown"]
    assert report["summary"]["found_of_extractable"] == "2/3" and report["review_state"] == "draft"
    with pytest.raises(PipelineError):
        reference(tmp_path, [{"id": "x", "field": "mineral"}])  # in_retrieved_sources is mandatory


def test_evaluate_cli_writes_new_directory_only(tmp_path):
    r = q(doc(DEFINITIONS))
    results = tmp_path / "results.json"
    results.write_text(json.dumps({"results": [r]}, default=str))
    ref = tmp_path / "ref.yaml"
    ref.write_text(yaml.safe_dump({"case": "Falcon", "expectations": [{"id": "loc", "field": "location", "match": {"value_equals": "Rivertown"}, "in_retrieved_sources": True}]}))
    out = tmp_path / "eval"
    assert main(["evaluate", "--results", str(results), "--reference", str(ref), "--output", str(out)]) == 0
    assert json.loads((out / "evaluation.json").read_text())["summary"]["found_of_extractable"] == "1/1"
    assert "| loc |" in (out / "evaluation.md").read_text()
    assert main(["evaluate", "--results", str(results), "--reference", str(ref), "--output", str(out)]) == 1


def test_shipped_brasil_catalogue_and_reference_are_valid():
    from mgc_pipeline.location.catalog import load_catalog
    catalog = load_catalog(ROOT / "config/research/cmoc_brasil.yaml")
    assert not any(a.casefold() == "cmoc brasil" for a in catalog["aliases"])  # entity, not asset alias
    assert {e["relation"] for e in related_entities(catalog)} == {"reported_owner_or_operator_of_asset", "business_perimeter_including_asset"}
    ref = load_reference(ROOT / "config/evaluation/cmoc_brasil_boa_vista.yaml")
    assert len(ref["expectations"]) >= 10


@pytest.mark.integration
@pytest.mark.skipif(not (os.environ.get("MGC_TEST_DOCUMENTS") and os.environ.get("MGC_TEST_DATABASE")),
                    reason="Set MGC_TEST_DOCUMENTS (snapshot JSON) and MGC_TEST_DATABASE (pipeline JSON output)")
def test_local_boa_vista_acceptance_against_researcher_reference(tmp_path):
    from mgc_pipeline.location.catalog import load_catalog
    from mgc_pipeline.output import read_output
    catalog = load_catalog(ROOT / "config/research/cmoc_brasil.yaml")
    snapshots = {d["source_id"]: d for d in json.loads(Path(os.environ["MGC_TEST_DOCUMENTS"]).read_text())}
    from mgc_pipeline.location.catalog import prepare_documents
    # Browser captures under research/ are local (not in Git); use them when present.
    local = {**catalog, "sources": [x for x in catalog["sources"] if x.get("local_path") and Path(x["local_path"]).exists()]}
    captured = {d["source_id"]: d for d in prepare_documents(local, Path(tmp_path))} if local["sources"] else {}
    docs = []
    for spec in catalog["sources"]:
        saved = snapshots.get(spec["source_id"])
        docs.append(captured[spec["source_id"]] if spec["source_id"] in captured
                    else {**saved, "family": spec["family"]} if saved and saved.get("url") == spec.get("url")
                    else {**spec, "access_status": "not_fetched", "pages": []})
    r = search(LocationQuery("Boa Vista", max_passages=300), read_output(Path(os.environ["MGC_TEST_DATABASE"])), documents=docs, catalog=catalog)
    report = evaluate(r, load_reference(ROOT / "config/evaluation/cmoc_brasil_boa_vista.yaml"))
    found, total = map(int, report["summary"]["found_of_extractable"].split("/"))
    assert total == 8 and found >= (8 if "cmoc_brazil_business" in captured else 6)
    assert report["summary"]["drafts_disagreeing_with_reference"] == 0 and report["summary"]["unexpected_drafts"] == 0
    assert all(c["review_state"] == "draft" and not c["source_verified"] for c in r["field_claims"] + r["related_entity_claims"])


def test_indirect_adverb_hyphenated_product_and_lost_space_after_full_stop():
    text = ("Example Group indirectly holds a 100% stake in Falcon niobium mine in Exampleland.The mine's businesses cover "
            "mining and processing of niobium, with ferro-niobium as the main product.")
    r = q(doc(text))
    equity, = field(r, "ownership_percentage")
    assert equity["value"] == "100" and equity["direct_or_indirect"] == "indirect" and equity["actor_mention"] == "Example Group"
    product, = field(r, "product")
    assert product["value"] == ["ferroniobium"] and product["target_attribution"] == "bounded_context_candidate"
    assert "Falcon niobium mine" in product["evidence_spans"][0]["text"]


def test_mine_product_context_does_not_cross_another_asset():
    text = ("Example Group indirectly holds a 100% stake in Falcon niobium mine. "
            "Example Group indirectly holds a 100% stake in Birch Mine. "
            "The mine's businesses cover phosphate, with ferro-niobium as the main product.")
    assert not field(q(doc(text)), "product")
    # A sentence about another company's mine in between also breaks the context.
    text2 = ("Example Group indirectly holds a 100% stake in Falcon niobium mine. Birch Mine produces copper cathode. "
             "The mine's businesses cover mining, with ferro-niobium as the main product.")
    assert not field(q(doc(text2)), "product")


def test_web_split_does_not_break_abbreviations_or_decimals():
    from mgc_pipeline.location.statement_rules import statements
    parts = [s for s, _ in statements("Revenue was RMB7.693 billion in the U.S.A. market. Brazil.The mine is open.")]
    assert parts == ["Revenue was RMB7.693 billion in the U.S.A. market.", "Brazil.", "The mine is open."]


def _db_with_files():
    db = database()
    db.tables["Source_Crosswalk"] = [
        {"source_row_id": "r_fac", "source_file": "case.xlsx", "object_ids": ["falcon"]},
        {"source_row_id": "r_tx", "source_file": "case.xlsx", "object_ids": []},
        {"source_row_id": "r_linked", "source_file": "case.xlsx", "object_ids": []},
        {"source_row_id": "r_global_fac", "source_file": "global.xlsx", "object_ids": ["falcon", "birch", "x1", "x2"]},
        {"source_row_id": "r_global_tx", "source_file": "global.xlsx", "object_ids": []}]
    db.tables["Complexes_Facilities"] += [{"object_id": "x1", "canonical_name": "X1"}, {"object_id": "x2", "canonical_name": "X2"}]
    db.tables["Entities"] = [{"object_id": "e_buyer", "canonical_name": "Example Buyer"}]
    db.tables["Transactions_Crosswalk"] = [
        {"transaction_id": "t_unlinked", "source_transaction_id": "TX1", "source_row_id": "r_tx", "facility_id": None,
         "transaction_type": "acquisition", "amount": "10", "currency": "USD", "acquirer_ids": ["e_buyer"]},
        {"transaction_id": "t_linked", "source_row_id": "r_linked", "facility_id": "falcon", "transaction_type": "loan"},
        {"transaction_id": "t_global", "source_row_id": "r_global_tx", "facility_id": None, "transaction_type": "loan"}]
    return db


def test_unlinked_transactions_from_case_file_are_leads_not_links():
    r = search(LocationQuery("Falcon Mine"), _db_with_files(), documents=[], catalog={})
    assert [t["transaction_id"] for t in r["tables"]["Transactions_Crosswalk"]] == ["t_linked"]
    lead, = r["unlinked_same_file_transactions"]
    assert lead["transaction_id"] == "t_unlinked" and lead["acquirer_names"] == ["Example Buyer"]
    assert lead["link_status"] == "unlinked_same_input_file" and lead["review_state"] == "draft"
    assert any(i["issue_type"] == "unlinked_transaction_review" for i in r["issues"])
    assert "Unlinked transactions in the same input file" in render([r])
    # A global dataset row (file defines more than a few assets) is never offered.
    assert "t_global" not in {t["transaction_id"] for t in r["unlinked_same_file_transactions"]}


def test_linked_acquisition_parties_appear_in_entities():
    db = _db_with_files()
    db.tables["Entities"].append({"object_id": "e_seller", "canonical_name": "Example Seller"})
    db.tables["Transactions_Crosswalk"][1].update(transaction_type="acquisition", acquirer_ids=["e_buyer"], seller_ids=["e_seller"])
    r = search(LocationQuery("Falcon Mine"), db, documents=[], catalog={})
    assert {"Example Buyer", "Example Seller"} <= {e["canonical_name"] for e in r["tables"]["Entities"]}
