"""Narrative extraction acceptance and counterexamples; all generated data is draft."""
import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from mgc_pipeline.location import LocationQuery, search
from mgc_pipeline.location.event_review import event_reviews
from mgc_pipeline.location.report import render
from mgc_pipeline.cli import main
from mgc_pipeline.models import Database


def document(text, source_id="report", **extra):
    return {"source_id": source_id, "access_status": "retrieved", "role": "evidence_candidate", "family": "test",
            "sha256": hashlib.sha256(text.encode()).hexdigest(), "pages": [{"page": 1, "text": text, "locator": "page 1"}], **extra}


def result(*docs):
    db = Database()
    db.tables["Complexes_Facilities"] = [{"object_id": "alpha", "canonical_name": "Alpha Mine", "country": "A"},
                                         {"object_id": "beta", "canonical_name": "Beta Mine", "country": "A"}]
    return search(LocationQuery("Alpha Mine"), db, documents=list(docs))


def field(r, key):
    return [c for c in r["field_claims"] if c["field"] == key]


def loan(currency="USD", value="100", day="January 15, 2020", target="Alpha Mine"):
    return (f"On {day}, Example SPV—a special purpose vehicle incorporated in Exampleland—signed a {currency} {value} million "
            f"(RMB 700 million) syndicated loan agreement with Bank A and Bank B to partially finance its USD 200 million "
            f"acquisition of a 56% indirect equity stake in {target}.")


def test_bounded_product_context_has_two_exact_evidence_locations():
    text = ("Omega holds an 80% equity interest in Alpha Mine. The mining concession covers a large area. "
            "Operations span mining, processing and sale of copper. The main products are copper\ncathode and cobalt hydroxide.")
    r = result(document(text))
    c, = field(r, "product")
    assert c["value"] == ["cobalt_hydroxide", "copper_cathode"]
    assert c["target_attribution"] == "bounded_context_candidate"
    assert c["object_candidate"]["association_status"] == "context_requires_review"
    assert c["supporting_text"].startswith("The main products")
    assert c["evidence_spans"][0]["text"] == "Omega holds an 80% equity interest in Alpha Mine"
    for c in r["field_claims"]:
        assert text[c["char_start"]:c["char_end"]] == c["supporting_text"]
        for s in c["evidence_spans"]:
            assert text[s["char_start"]:s["char_end"]] == s["text"]
    assert any(i["issue_type"] == "context_association_review" for i in r["issues"])


@pytest.mark.parametrize("middle", [
    "\n\n", " Beta Mine produces nickel. ", " Omega acquired Unknown Deposit. ",
    " The mine acquired Beta Mine. ", " Alpha Mine and Beta Mine are discussed. ",
    " This proposal may be cancelled. ",
    " The mine covers an area. " * 5,
])
def test_product_context_stops_at_new_topic_paragraph_ambiguity_or_limit(middle):
    r = result(document("Omega owns 80% of Alpha Mine." + middle + "The main products are copper cathode."))
    assert not field(r, "product")


def test_context_does_not_cross_pages_and_does_not_inherit_dates():
    d = document("In 2020, Omega owns 80% of Alpha Mine.")
    d["pages"].append({"page": 2, "text": "The main products are copper cathode."})
    assert not field(result(d), "product")
    r = result(document("In 2020, Omega owns 80% of Alpha Mine. The main products are copper cathode."))
    assert field(r, "product")[0]["effective_date"] is None


def test_product_sentence_naming_another_asset_does_not_inherit_target():
    r = result(document("Omega owns 80% of Alpha Mine. The main products are copper cathode from Beta Mine."))
    assert not field(r, "product")


def test_multicurrency_loan_acquisition_and_tranches_are_separate_scopes():
    text = (loan() + " The loan consisted of two tranches: a USD 40 million tranche from Bank A "
            "(known as “Tranche A”), and a USD 60 million tranche from Bank B (known as “Tranche B”).")
    r = result(document(text))
    amounts = field(r, "financing_amount")
    assert len(amounts) == 5
    assert {c["amount_type"] for c in amounts} == {"loan_agreement_amount", "loan_tranche", "acquisition_consideration"}
    primary = next(c for c in amounts if c["amount_role"] == "primary")
    assert primary["effective_date"] == "2020-01-15" and primary["value"] == "100000000"
    assert primary["signatory_mentions"] == ["Example SPV"] and primary["borrower_mentions"] == []
    assert primary["party_attribution"] == "named_signatories_require_role_review"
    assert primary["purpose_equity_percentage"] == "56" and primary["purpose_equity_path"] == "indirect"
    equivalent = next(c for c in amounts if c["amount_role"] == "stated_currency_equivalent")
    assert equivalent["currency"] == "CNY" and equivalent["narrative_event_id"] == primary["narrative_event_id"]
    price = next(c for c in amounts if c["amount_type"] == "acquisition_consideration")
    assert price["value"] == "200000000" and price["effective_date"] is None
    assert price["related_narrative_event_id"] == primary["narrative_event_id"]
    assert "narrative_parent_event_id" not in price  # A loan financing an acquisition is not its accounting parent.
    assert not field(r, "ownership_percentage")  # Purpose share is not a completed acquisition or current holding.
    events = r["transaction_candidates"]
    assert len(events) == 4  # Equivalent currency observations share one event candidate.
    parent = next(e for e in events if e["narrative_event_id"] == primary["narrative_event_id"])
    assert len(parent["amount_observations"]) == 2
    children = [e for e in events if e["parent_candidate_ids"]]
    assert len(children) == 2 and all(e["parent_candidate_ids"] == [parent["transaction_candidate_id"]] for e in children)
    assert all(e["aggregation_status"] == "excluded_pending_human_event_matching" for e in events)
    for c in amounts:
        assert c["object_id"] is None and c["review_state"] == "draft" and not c["source_verified"]
        assert text[c["char_start"]:c["char_end"]] == c["supporting_text"]
        assert all(text[s["char_start"]:s["char_end"]] == s["text"] for s in c["evidence_spans"])
    for c in r["field_claims"]:
        spans = [(s["role"],s["char_start"],s["char_end"]) for s in c["evidence_spans"]]
        assert len(spans) == len(set(spans))
    assert all(c["effective_date"] is None for c in amounts if c["amount_type"] == "loan_tranche")


def test_syndicate_contributions_keep_collective_bank_text_and_real_zero():
    text = (loan() + " Bank A served as the mandated lead arranger and contributed USD 100 million to the loan syndicate, "
            "while Bank B contributed the remaining $0.")
    r = result(document(text))
    parts = [c for c in field(r, "financing_amount") if c["amount_type"] == "lender_contribution"]
    assert len(parts) == 2 and {c["lender_text"] for c in parts} == {"Bank A", "Bank B"}
    zero = next(c for c in parts if Decimal(c["value"]) == 0)
    assert zero["missing_code"] is None and zero["currency"] is None
    assert all(c["narrative_parent_event_id"] for c in parts)
    assert any(i["issue_type"] == "currency_ambiguous" for i in r["issues"])


@pytest.mark.parametrize("tail", [
    "\n\nThe loan consisted of two tranches: a USD 40 million tranche from Bank A (known as “Tranche A”).",
    " Beta Mine is discussed. The loan consisted of two tranches: a USD 40 million tranche from Bank A (known as “Tranche A”).",
    " The loan did not include a USD 40 million tranche from Bank A (known as “Tranche A”).",
    " The loan consisted of two tranches: a USD 40 million tranche from Bank A (known as “Tranche A”) for Beta Mine.",
])
def test_tranche_parent_is_not_inferred_across_boundaries(tail):
    assert not [c for c in field(result(document(loan() + tail)), "financing_amount") if c["amount_type"] == "loan_tranche"]


@pytest.mark.parametrize("text", [
    loan(target="Beta Mine") + " Alpha Mine is nearby.",
    loan(target="Alpha Mine and Beta Mine"),
    loan().replace("signed", "planned to sign"),
    loan().replace("to partially finance", "but did not finance"),
    loan().replace("Alpha Mine", "Alpha Mine Holdings"),
])
def test_financial_nearby_mentions_and_intentions_do_not_create_loans(text):
    assert not field(result(document(text)), "financing_amount")


def test_completed_acquisitions_preserve_event_kind_and_intermediary_not_current_equity():
    text = ("On March 1, 2016, Omega completed the acquisition of a 56% indirect equity stake in Alpha Mine from Seller. "
            "On April 20, 2017, Other Co completed the acquisition of a 24% indirect equity stake in Alpha Mine. "
            "Then, on September 27, 2019, Omega formally acquired Other Co and its 24% indirect equity stake in Alpha Mine. "
            "As of 2025, Omega indirectly owns 80% of Alpha Mine.")
    r = result(document(text))
    claims = field(r, "ownership_percentage")
    assert len(claims) == 4 and not r["conflict_groups"]
    assert [c["value"] for c in claims] == ["56", "24", "24", "80"]
    assert [c["effective_date"] for c in claims] == ["2016-03-01", "2017-04-20", "2019-09-27", "2025"]
    assert claims[2]["intermediary_entity_mention"] == "Other Co"
    assert all(c["observation_kind"] == "acquired_interest" for c in claims[:3])
    assert claims[3]["observation_kind"] == "holding"


@pytest.mark.parametrize("text", [
    "The operator of Alpha Mine is Example Mining Ltd.",
    "Example Mining Ltd is the operator of Alpha Mine.",
    "Alpha Mine, operated by Example Mining Ltd, produces copper.",
])
def test_explicit_operator_roles(text):
    claims = field(result(document(text)), "operator")
    assert len(claims) == 1 and claims[0]["value"] == "Example Mining Ltd"


def test_repeated_loan_comparisons_keep_versions_without_merging():
    r = result(document(loan()), document(loan(value="110"), "second"))
    match, = r["event_match_candidates"]
    assert not match["resolved"] and match["decision"] is None
    assert match["amount_comparison"] == "different_values_scope_unconfirmed"
    assert match["source_independence"] == "not_established"
    assert len([e for e in r["transaction_candidates"] if not e["related_narrative_event_ids"]]) == 2
    assert any(i["issue_type"] == "possible_duplicate_loan" for i in r["issues"])


def test_different_dates_or_parties_do_not_match_loans():
    assert not result(document(loan()), document(loan(day="January 15, 2021"), "second"))["event_match_candidates"]
    assert not result(document(loan()), document(loan().replace("Example SPV", "Other SPV"), "second"))["event_match_candidates"]


def test_pdf_footnote_after_finance_sentence_does_not_extend_its_temporal_scope():
    text = loan() + "1 In January 2022, the company would acquire another asset."
    r = result(document(text))
    claim = next(c for c in field(r, "financing_amount") if c["amount_role"] == "primary")
    assert claim["effective_date"] == "2020-01-15"
    assert "2022" not in claim["context_text"]


def test_month_precision_and_price_basis_year_have_distinct_meanings():
    r = result(document("In December 2020, Bank A provided a USD 2 million loan to Alpha Mine in constant 2021 prices."))
    c, = field(r, "financing_amount")
    assert c["effective_date"] == "2020-12" and c["effective_date_precision"] == "month"
    assert c["price_basis"] == "constant_2021"
    assert len(c["date_candidates"]) == 1


def test_snapshot_mirrors_are_not_independent_loans_and_comparisons_are_bounded():
    d = document(loan())
    r = result(d, {**d, "source_id": "mirror"})
    assert len(field(r, "financing_amount")) == 3
    assert all(len(c["source_origins"]) == 2 for c in r["field_claims"])
    assert not r["event_match_candidates"]
    r = result(d, document(loan(value="110"), "second"), document(loan(value="120"), "third"))
    matches, truncated = event_reviews(r["field_claims"], limit=1)
    assert len(matches) == 1 and truncated


def test_narrative_cli_demo_preserves_mine_scope_and_produces_review_output(tmp_path):
    examples = Path(__file__).resolve().parents[1] / "examples"
    out = tmp_path / "result"
    assert main(["search", "--place", "Falcon Mine", "--place", "Birch Mine", "--input", str(examples/"extraction/facilities.csv"),
                 "--catalog", str(examples/"narrative/sources.yaml"), "--workspace", str(tmp_path/"cache"), "--output", str(out)]) == 0
    falcon,birch = json.loads((out/"results.json").read_text(encoding="utf-8"))["results"]    
    assert falcon["event_match_candidates"] and falcon["conflict_groups"]
    assert field(falcon,"operator")[0]["value"] == "Example Mining Ltd"
    assert not field(birch,"financing_amount") and not field(birch,"ownership_percentage")
    html = render([falcon])
    assert "Association anchor" in html and "Possible repeated loans" in html
    assert "Currency: USD" in html and "acquired_interest" in html


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("MGC_TEST_DOCUMENTS"), reason="Set MGC_TEST_DOCUMENTS to a local snapshot JSON file")
def test_local_tfm_document_acceptance():
    docs = json.loads(Path(os.environ["MGC_TEST_DOCUMENTS"]).read_text())
    docs = [d for d in docs if d["source_id"] in {"cmoc_esg_2025", "aiddata_tfm_profile"}]
    db = Database()
    db.tables["Complexes_Facilities"] = [{"object_id": "tfm", "canonical_name": "Tenke Fungurume", "aliases": ["TFM"], "country": "DRC"}]
    r = search(LocationQuery("TFM", aliases=("Tenke Fungurume",)), db, documents=docs)
    assert field(r, "product")[0]["value"] == ["cobalt_hydroxide", "copper_cathode"]
    amounts = field(r, "financing_amount")
    loan_values = {Decimal(c["value"]) for c in amounts if c["amount_role"] == "primary"}
    assert loan_values == {Decimal("1590000000"), Decimal("700000000")}
    assert {Decimal(c["value"]) for c in amounts if c["amount_type"] == "loan_tranche"} == {Decimal(450000000), Decimal(350000000), Decimal(790000000)}
    assert {Decimal(c["value"]) for c in amounts if c["amount_type"] == "lender_contribution"} == {Decimal(600000000), Decimal(100000000)}
    assert any(c["currency"] == "CNY" and Decimal(c["value"]) == Decimal(11000000000) for c in amounts)
    assert {Decimal(c["value"]) for c in amounts if c["amount_type"] == "acquisition_consideration"} == {Decimal(2650000000), Decimal(1150000000)}
    assert {c["effective_date"] for c in field(r, "ownership_percentage") if c["observation_kind"] == "acquired_interest"} >= {"2016-11-17", "2017-04-20", "2019-09-27"}
    assert r["event_match_candidates"]
    pages = {(d["source_id"],p["page"]):p["text"] for d in docs for p in d["pages"]}
    for c in r["field_claims"]:
        text = pages[c["source_id"],c["page"]]
        assert text[c["char_start"]:c["char_end"]] == c["supporting_text"]
        assert all(text[s["char_start"]:s["char_end"]] == s["text"] for s in c["evidence_spans"])
        assert c["review_state"] == "draft" and c["object_id"] is None and not c["source_verified"]
