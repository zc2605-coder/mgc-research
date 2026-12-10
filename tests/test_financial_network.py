
from mgc_pipeline.location.financial_network import (
    render_financial_network,
)


def sample_result():

    return {
        "field_claims": [
            {
                "claim_id": "claim_parent",
                "financing_type": "syndicated_loan",
                "effective_date": "2020-01-15",
                "signatory_mentions": ["Mining Company"],
                "target_mention": "Example Mine",
                "purpose_equity_percentage": 56,
                "currency_symbol": "$",
                "source_title": "Example report",
                "page": 6,
                "supporting_text": "Reported loan agreement.",
            },
            {
                "claim_id": "claim_child",
                "lender_text": ["Bank A and Bank B"],
                "tranche_label": "Tranche A",
                "currency_symbol": "$",
                "source_title": "Example report",
                "page": 7,
                "supporting_text": "Reported joint tranche.",
            },
        ],
        "transaction_candidates": [
            {
                "transaction_candidate_id": "loan_1",
                "claim_ids": ["claim_parent"],
                "parent_candidate_ids": [],
                "amount_observations": [
                    {
                        "claim_id": "claim_parent",
                        "value": 1000000000,
                        "currency": None,
                        "amount_type": "loan_agreement_amount",
                        "amount_scope": "facility_total",
                    }
                ],
            },
            {
                "transaction_candidate_id": "tranche_1",
                "claim_ids": ["claim_child"],
                "parent_candidate_ids": ["loan_1"],
                "parent_link_status": "candidate_link_requires_review",
                "amount_observations": [
                    {
                        "claim_id": "claim_child",
                        "value": 400000000,
                        "currency": None,
                        "amount_type": "loan_tranche",
                        "amount_scope": "tranche",
                    }
                ],
            },
        ],
    }


def test_empty_network():

    assert render_financial_network({}) == ""


def test_network_contains_svg():

    html = render_financial_network(sample_result())

    assert "Financial actor network" in html
    assert "<svg" in html
    assert "stroke-dasharray" in html


def test_network_contains_lenders():

    html = render_financial_network(sample_result())

    assert "Bank A and Bank B" in html
    assert "Tranche A" in html


def test_network_contains_target():

    html = render_financial_network(sample_result())

    assert "Example Mine" in html
    assert "Reported financing target" in html


def test_network_preserves_signatory_role():

    html = render_financial_network(sample_result())

    assert "Mining Company" in html
    assert ">Signatory</text>" in html
    assert ">Borrower</text>" not in html


def test_network_preserves_explicit_borrower():

    result = sample_result()

    result["field_claims"][0]["borrower_mentions"] = [
        "Explicit Borrower"
    ]

    html = render_financial_network(result)

    assert "Explicit Borrower" in html
    assert ">Borrower</text>" in html


def test_network_preserves_currency_uncertainty():

    html = render_financial_network(sample_result())

    assert "unresolved currency" in html
    assert "400 million" in html
    assert "1 billion" in html


def test_network_preserves_date_and_equity():

    html = render_financial_network(sample_result())

    assert "2020-01-15" in html
    assert "Reported equity interest financed (%): 56" in html


def test_network_preserves_evidence():

    html = render_financial_network(sample_result())

    assert "Example report" in html
    assert "claim_parent" in html
    assert "claim_child" in html
    assert "loan_1" in html
    assert "Reported joint tranche." in html


def test_network_excludes_unlinked_children():

    result = sample_result()

    result["transaction_candidates"][1][
        "parent_candidate_ids"
    ] = ["another_loan"]

    html = render_financial_network(result)

    assert "Bank A and Bank B" not in html


def test_network_excludes_cyclic_links():

    result = sample_result()

    result["transaction_candidates"][1][
        "parent_link_status"
    ] = "cyclic_source_labels_require_review"

    html = render_financial_network(result)

    assert "Bank A and Bank B" not in html


def test_network_escapes_html():

    result = sample_result()

    result["field_claims"][0]["target_mention"] = (
        "<script>alert(1)</script>"
    )

    html = render_financial_network(result)

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_network_does_not_aggregate_amounts():

    html = render_financial_network(sample_result())

    assert "1.4 billion" not in html
    assert "financial aggregation" in html


def test_network_excludes_acquisition_price_as_loan():

    result = sample_result()

    result["transaction_candidates"][0][
        "amount_observations"
    ][0]["amount_type"] = "acquisition_consideration"

    assert render_financial_network(result) == ""
