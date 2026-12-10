
from mgc_pipeline.location.ownership import render_ownership


def sample_result():
    return {
        "candidates": [
            {
                "object_id": "mine_001",
                "name": "Mina Boa Vista"
            }
        ],
        "ownership_chain_candidates": [
            {
                "chain_id": "chain_001",
                "intermediate_entity": "CMOC Brasil",
                "asset_candidate_ids": ["mine_001"],
                "upstream_holdings": [
                    {
                        "holder_mention": "CMOC Group Limited",
                        "percentage": 100,
                        "source_id": "annual_report",
                        "page": 42,
                        "direct_or_indirect": "direct"
                    }
                ],
                "review_state": "draft",
                "effective_interest": None,
                "note": "Manual verification required."
            }
        ]
    }


def test_ownership_visualization():
    html = render_ownership(sample_result())

    assert "Ownership visualization" in html
    assert "<svg" in html
    assert "CMOC Group Limited" in html
    assert "CMOC Brasil" in html
    assert "Mina Boa Vista" in html
    assert "100%" in html


def test_empty_ownership():
    html = render_ownership({})

    assert "No ownership chain identified" in html
    assert "<svg" not in html


def test_unknown_percentage():
    result = sample_result()
    result["ownership_chain_candidates"][0][
        "upstream_holdings"
    ][0]["percentage"] = None

    html = render_ownership(result)

    assert "Share unknown" in html
    assert "None%" not in html


def test_source_and_review_state():
    html = render_ownership(sample_result())

    assert "annual_report" in html
    assert "42" in html
    assert "draft" in html
    assert "Manual verification required." in html


def test_no_inferred_asset_share():
    html = render_ownership(sample_result())

    assert "Asset share unknown" in html
    assert "Effective interest: not calculated." in html


def test_html_escaping():
    result = sample_result()
    result["ownership_chain_candidates"][0][
        "intermediate_entity"
    ] = "<script>alert(1)</script>"

    html = render_ownership(result)

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_multiple_owners():
    result = sample_result()

    result["ownership_chain_candidates"][0][
        "upstream_holdings"
    ].append({
        "holder_mention": "Second Company",
        "percentage": 25,
        "source_id": "report_2",
        "page": 12
    })

    html = render_ownership(result)

    assert "Second Company" in html
    assert "25%" in html
    assert html.count("<svg") == 2
def test_structured_equity():
    result = {
        "tables": {
            "Entities": [
                {
                    "object_id": "company_1",
                    "canonical_name": "Company A"
                },
                {
                    "object_id": "company_2",
                    "canonical_name": "Company B"
                },
                {
                    "object_id": "operator_1",
                    "canonical_name": "Mining Operator"
                }
            ],
            "Relationships": [
                {
                    "relationship_type": "equity",
                    "subject_id": "company_1",
                    "object_id": "operator_1",
                    "value": 80
                },
                {
                    "relationship_type": "equity",
                    "subject_id": "company_2",
                    "object_id": "operator_1",
                    "value": 20
                }
            ]
        }
    }

    html = render_ownership(result)

    assert "Structured equity relationships" in html
    assert "Company A" in html
    assert "Company B" in html
    assert "Mining Operator" in html
    assert "80%" in html
    assert "20%" in html
    assert "No ownership chain identified" not in html


def ownership_claim(**updates):
    claim = {
        "field": "ownership_percentage",
        "actor_mention": "Company A",
        "target_mention": "Example Mine",
        "value": "80",
        "observation_kind": "holding",
        "source_id": "report_1",
        "page": 5,
        "review_state": "draft"
    }

    claim.update(updates)
    return claim


def test_reported_equity():
    result = {
        "field_claims": [ownership_claim()]
    }

    html = render_ownership(result)

    assert "Reported equity holdings" in html
    assert "Company A" in html
    assert "Example Mine" in html
    assert "80%" in html
    assert "report_1" in html



def test_ownership_history():
    result = {
        "field_claims": [
            ownership_claim(
                value="24",
                effective_date="2019-09-27",
                observation_kind="acquired_interest"
            ),
            ownership_claim(
                value="56",
                effective_date="2016-11-17",
                observation_kind="acquired_interest"
            )
        ]
    }

    html = render_ownership(result)

    assert "Acquisition timeline" in html
    assert "56%" in html
    assert "24%" in html
    assert html.index("2016-11-17") < html.index("2019-09-27")
    assert "Reported equity holdings" not in html
    assert "Ownership history" not in html
    assert "Percentages are not cumulative ownership shares" in html




def test_duplicate_ownership_claims():
    result = {
        "field_claims": [
            ownership_claim(source_id="report_1"),
            ownership_claim(source_id="report_2")
        ]
    }

    html = render_ownership(result)

    assert html.count("Company A - 80%") == 1
    assert "report_1" in html
    assert "report_2" in html
    assert "2 observations" in html


def test_invalid_ownership_percentage():
    result = {
        "field_claims": [
            ownership_claim(value="150"),
            ownership_claim(value="-20"),
            ownership_claim(value="invalid")
        ]
    }

    html = render_ownership(result)

    assert "150%" not in html
    assert "-20%" not in html
    assert "No ownership chain identified" in html


def test_unresolved_targets_remain_separate():
    result = {
        "field_claims": [
            ownership_claim(target_mention="TFM"),
            ownership_claim(target_mention="Tenke Fungurume")
        ]
    }

    html = render_ownership(result)

    assert html.count("Company A - 80%") == 2
    assert "Target: TFM" in html
    assert "Target: Tenke Fungurume" in html


def test_non_equity_relationship_excluded():
    result = {
        "tables": {
            "Relationships": [
                {
                    "relationship_type": "loan",
                    "subject_id": "bank_1",
                    "object_id": "mine_1",
                    "value": 80
                }
            ]
        }
    }

    html = render_ownership(result)

    assert "Structured equity relationships" not in html
    assert "No ownership chain identified" in html

def test_acquisition_timeline_preserves_evidence():
    result = {
        "field_claims": [
            ownership_claim(
                value="56",
                effective_date="2016-11-17",
                observation_kind="acquired_interest",
                source_id="acquisition_report",
                page=7,
                supporting_text="Acquisition of a 56% equity stake.",
                claim_id="claim_001"
            )
        ]
    }

    html = render_ownership(result)

    assert "Acquisition timeline" in html
    assert "acquisition_report" in html
    assert "Page: 7" in html
    assert "claim_001" in html
    assert "Acquisition of a 56% equity stake." in html


def test_acquisition_timeline_no_cumulative_shares():
    result = {
        "field_claims": [
            ownership_claim(
                value="56",
                effective_date="2016-11-17",
                observation_kind="acquired_interest"
            ),
            ownership_claim(
                value="24",
                effective_date="2017-04-20",
                observation_kind="acquired_interest"
            ),
            ownership_claim(
                value="24",
                effective_date="2019-09-27",
                observation_kind="acquired_interest"
            )
        ]
    }

    html = render_ownership(result)

    assert "56%" in html
    assert "24%" in html
    assert "104%" not in html
    assert "80%" not in html


def test_duplicate_acquisition_events():
    result = {
        "field_claims": [
            ownership_claim(
                value="56",
                effective_date="2016-11-17",
                observation_kind="acquired_interest",
                source_id="report_1"
            ),
            ownership_claim(
                value="56",
                effective_date="2016-11-17",
                observation_kind="acquired_interest",
                source_id="report_2"
            )
        ]
    }

    html = render_ownership(result)

    assert html.count("2016-11-17") == 1
    assert "report_1" in html
    assert "report_2" in html


def test_acquisition_unknown_date():
    result = {
        "field_claims": [
            ownership_claim(
                value="24",
                observation_kind="acquired_interest"
            ),
            ownership_claim(
                value="56",
                effective_date="2016-11-17",
                observation_kind="acquired_interest"
            )
        ]
    }

    html = render_ownership(result)

    assert "Date unknown" in html
    assert html.index("2016-11-17") < html.index("Date unknown")


def test_equity_target_that_is_a_complex_is_named_by_its_sites():
    result = {"tables": {
        "Entities": [{"object_id": "ent_1", "canonical_name": "CMOC Group Limited"}],
        "Complexes_Facilities": [
            {"object_id": "cmp_1", "canonical_name": "CMP_BR_NB_001"},
            {"object_id": "fac_1", "canonical_name": "Mina Boa Vista", "complex_id": "cmp_1"},
        ],
        "Relationships": [{"relationship_type": "equity", "subject_id": "ent_1", "object_id": "cmp_1", "value": 100}],
    }}

    html = render_ownership(result)

    assert "Mina Boa Vista complex (CMP_BR_NB_001)" in html
    assert "cmp_1" not in html.replace('"cmp_1"', "")


def test_reported_holdings_and_chains_are_folded():
    html = render_ownership(sample_result())

    assert '<details class="card"><summary><strong>Candidate ownership chains</strong>' in html
