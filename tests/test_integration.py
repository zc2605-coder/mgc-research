"""Opt-in local integration test. Source files are never copied into the package."""
import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from mgc_pipeline import run
from mgc_pipeline.output import read_output


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("MGC_TEST_INPUTS"), reason="Set MGC_TEST_INPUTS to a JSON list of local input paths")
def test_existing_tfm_aiddata_end_to_end(tmp_path):
    inputs = [Path(p) for p in json.loads(os.environ["MGC_TEST_INPUTS"])]
    output = tmp_path/"tfm.xlsx"
    db = run(inputs, case="Tenke Fungurume", output=output)
    restored = read_output(output)
    assert restored.tables["Evidence_Claim_Checks"]
    assert all(c["review_state"] == "draft" and not c["reviewer"] and not c["source_verified"] for c in restored.tables["Evidence_Claim_Checks"])
    crosswalk = db.tables["Source_Crosswalk"]
    contribution_rows = {str(r["source_record_id"]): r for r in crosswalk if r["source_sheet"] == "Financial_Contribution"}
    assert {"91899", "91902"} <= set(contribution_rows)
    transactions = db.tables["Transactions_Crosswalk"]
    shares = [t for t in transactions if t.get("source_transaction_id") in {"91899", "91902"}]
    assert {t["amount"] for t in shares} == {Decimal(600000000), Decimal(100000000)}
    assert all(t["aggregation_status"] == "excluded_child" and t["parent_id"] for t in shares)
    official_b = [t for t in transactions if t.get("loan_event_id") == "153" and t.get("tranche") == "B" and t.get("amount_type") == "funding_scope_total"]
    assert len(official_b) == 1 and official_b[0]["amount"] == 175000000
    tracker_b = [t for t in transactions if t.get("source_transaction_id") == "TXN_TFM_2016_B"]
    assert len(tracker_b) == 1 and tracker_b[0]["amount"] == 350000000
    assert official_b[0]["amount_scope"] != tracker_b[0]["amount_scope"]
    by_id = {t["transaction_id"]: t for t in transactions}
    assert all(t.get("parent_id") in by_id for t in shares)
    assert not any(t.get("source_parent_id") == "2706" for t in shares)
    assert {r["object_type"] for r in db.tables["Complexes_Facilities"]} >= {"facility", "asset_complex"}
    assert not any(q["code"] == "schema_ambiguity" for q in db.tables["QC_Report"])
    assert any(c["source_namespace"] == "aiddata_cftm" and c["field"] == "mineral" and c["value"] for c in db.tables["Evidence_Claim_Checks"])
    from mgc_pipeline.location import LocationQuery, search
    result = search(LocationQuery("TFM"), db, catalog={"case_name": "Tenke Fungurume", "aliases": ["TFM"]})
    assert result["candidates"]
    assert {"91899", "91902"} <= {str(t.get("source_transaction_id")) for t in result["tables"]["Transactions_Crosswalk"]}
    assert all(c["review_state"] == "draft" and not c["source_verified"] for c in result["tables"]["Evidence_Claim_Checks"])
    assert any(i["issue_type"] == "ambiguous_place" for i in result["issues"])
