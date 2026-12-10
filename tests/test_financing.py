
from mgc_pipeline.location.financing import render_financing


def financing_candidate(**updates):
    candidate = {
        "transaction_candidate_id": "loan_001",
        "source_event_id": "Syndicated loan",
        "amount_observations": [
            {
                "claim_id": "claim_001",
                "value": 1590000000,
                "currency": "USD",
                "amount_type": "loan_commitment",
                "amount_role": "parent",
                "amount_scope": "facility",
            }
        ],
        "claim_ids": ["claim_001"],
        "parent_candidate_ids": [],
        "parent_link_status": "not_stated",
        "aggregation_status": (
            "excluded_pending_human_event_matching"
        ),
        "review_state": "draft",
    }
    candidate.update(updates)
    return candidate


def test_empty_financing():
    assert render_financing({}) == ""


def test_financing_amount():
    result = {
        "transaction_candidates": [
            financing_candidate()
        ]
    }

    html = render_financing(result)

    assert "Financing visualization" in html
    assert "1.59 billion USD" in html
    assert "Syndicated loan" in html


def test_financing_preserves_evidence():
    result = {
        "transaction_candidates": [
            financing_candidate()
        ],
        "field_claims": [
            {
                "claim_id": "claim_001",
                "source_title": "AidData report",
                "page": 6,
                "actor_mention": "Bank of China",
                "target_mention": "Example Mine",
                "effective_date": "2016-11-17",
                "supporting_text": "Reported loan commitment.",
                "review_state": "draft",
            }
        ],
    }

    html = render_financing(result)

    assert "AidData report" in html
    assert "Page: 6" in html
    assert "Bank of China" in html
    assert "Example Mine" in html
    assert "2016-11-17" in html
    assert "Reported loan commitment." in html
    assert "claim_001" in html


def test_financing_parent_relationship():
    parent = financing_candidate()

    child = financing_candidate(
        transaction_candidate_id="loan_002",
        source_event_id="Loan tranche",
        parent_candidate_ids=["loan_001"],
        parent_link_status="candidate_link_requires_review",
    )

    html = render_financing({
        "transaction_candidates": [parent, child]
    })

    assert "Possible parent financing events" in html
    assert "Syndicated loan" in html
    assert "Loan tranche" in html
    assert "candidate_link_requires_review" in html


def test_financing_no_automatic_aggregation():
    parent = financing_candidate()

    child = financing_candidate(
        transaction_candidate_id="loan_002",
        parent_candidate_ids=["loan_001"],
        amount_observations=[
            {
                "value": 450000000,
                "currency": "USD",
                "amount_type": "loan_commitment",
                "amount_role": "tranche",
            }
        ],
    )

    html = render_financing({
        "transaction_candidates": [parent, child]
    })

    assert "1.59 billion USD" in html
    assert "450 million USD" in html
    assert "2.04 billion" not in html
    assert "Amounts are not automatically aggregated" in html


def test_financing_html_escaping():
    candidate = financing_candidate(
        source_event_id="<script>alert(1)</script>"
    )

    html = render_financing({
        "transaction_candidates": [candidate]
    })

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_financing_missing_amount():
    candidate = financing_candidate(
        amount_observations=[
            {"value": None, "currency": None}
        ]
    )

    html = render_financing({
        "transaction_candidates": [candidate]
    })

    assert "Unknown" in html


def test_financing_graph():
    parent = financing_candidate()

    child = financing_candidate(
        transaction_candidate_id="loan_002",
        source_event_id="Bank loan tranche",
        parent_candidate_ids=["loan_001"],
    )

    html = render_financing({
        "transaction_candidates": [parent, child]
    })

    assert "Financing relationship graph" in html
    assert "<svg" in html
    assert "stroke-dasharray" in html
    assert "Bank loan tranche" in html
    assert "human review" in html


def test_financing_graph_without_links():
    html = render_financing({
        "transaction_candidates": [
            financing_candidate()
        ]
    })

    assert "<svg" not in html


def test_financing_graph_missing_parent():
    child = financing_candidate(
        parent_candidate_ids=["missing_parent"]
    )

    html = render_financing({
        "transaction_candidates": [child]
    })

    assert "<svg" not in html
    assert "missing_parent" in html


def test_financing_graph_self_reference():
    candidate = financing_candidate(
        parent_candidate_ids=["loan_001"]
    )

    html = render_financing({
        "transaction_candidates": [candidate]
    })

    assert "<svg" not in html



def test_financing_v3_readable_label():
    candidate = financing_candidate(
        source_event_id=None,
        narrative_event_id="narrative_event_123",
        amount_observations=[
            {
                "claim_id": "claim_001",
                "value": 1590000000,
                "currency": "USD",
                "amount_type": "loan_agreement_amount",
            }
        ],
    )

    html = render_financing({
        "transaction_candidates": [candidate],
        "field_claims": [{
            "claim_id": "claim_001",
            "financing_type": "syndicated_loan",
        }],
    })

    assert "<h3>Syndicated loan</h3>" in html
    assert "<h3>narrative_event_123</h3>" not in html


def test_financing_v3_unresolved_currency():
    candidate = financing_candidate(
        amount_observations=[{
            "claim_id": "claim_001",
            "value": 1590000000,
            "currency": None,
        }]
    )

    html = render_financing({
        "transaction_candidates": [candidate],
        "field_claims": [{
            "claim_id": "claim_001",
            "currency_symbol": "$",
        }],
    })

    assert "1.59 billion $ (unresolved currency)" in html
    assert "1.59 billion USD" not in html


def test_financing_v3_explicit_currency():
    candidate = financing_candidate(
        amount_observations=[{
            "claim_id": "claim_001",
            "value": 11000000000,
            "currency": "CNY",
        }]
    )

    html = render_financing({
        "transaction_candidates": [candidate]
    })

    assert "11 billion CNY" in html


def test_financing_v3_parties():
    html = render_financing({
        "transaction_candidates": [financing_candidate()],
        "field_claims": [{
            "claim_id": "claim_001",
            "borrower_mentions": ["Example Mining Ltd"],
            "lender_text": "Example Development Bank",
            "target_mention": "Example Mine",
        }],
    })

    assert "<strong>Borrower:</strong>" in html
    assert "Example Mining Ltd" in html
    assert "Example Development Bank" in html
    assert "Example Mine" in html


def test_financing_v3_signatories_not_borrowers():
    html = render_financing({
        "transaction_candidates": [financing_candidate()],
        "field_claims": [{
            "claim_id": "claim_001",
            "signatory_mentions": ["Example Holding"],
            "borrower_mentions": [],
            "party_attribution":
                "named_signatories_require_role_review",
        }],
    })

    assert "<strong>Signatories:</strong>" in html
    assert "Example Holding" in html
    assert "<strong>Borrower:</strong>" not in html


def test_financing_v3_date_and_purpose():
    html = render_financing({
        "transaction_candidates": [financing_candidate()],
        "field_claims": [{
            "claim_id": "claim_001",
            "effective_date": "2016-11-15",
            "purpose_equity_percentage": "56",
            "purpose_equity_path": "indirect",
        }],
    })

    assert "<strong>Reported date:</strong> 2016-11-15" in html
    assert "<strong>Equity interest financed (%):</strong> 56" in html
    assert "<strong>Equity path:</strong> indirect" in html


def test_financing_v3_tranche_label():
    candidate = financing_candidate(
        source_event_id=None,
        amount_observations=[{
            "claim_id": "claim_001",
            "value": 450000000,
            "currency": "USD",
            "amount_type": "loan_tranche",
        }]
    )

    html = render_financing({
        "transaction_candidates": [candidate],
        "field_claims": [{
            "claim_id": "claim_001",
            "tranche_label": "Tranche A",
            "lender_text": "Example Bank",
        }],
    })

    assert "<h3>Tranche A</h3>" in html
    assert "Example Bank" in html


def test_financing_v3_metadata_escaping():
    html = render_financing({
        "transaction_candidates": [financing_candidate()],
        "field_claims": [{
            "claim_id": "claim_001",
            "lender_text": "<script>alert(1)</script>",
        }],
    })

    assert "<script>" not in html
    assert "&lt;script&gt;" in html



def test_financing_detail_cards_are_folded_below_the_graph():
    html = render_financing({"transaction_candidates": [financing_candidate()]})

    folded = html.index("<details><summary>Financing details: 1 candidates")
    assert folded < html.index("Document financing candidate")
