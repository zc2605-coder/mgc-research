"""Reproducible local integration audit; input files stay outside the package."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
from collections import Counter
from pathlib import Path

import openpyxl
import yaml

from mgc_pipeline import __version__, run
from mgc_pipeline.ingestion import discover
from mgc_pipeline.models import dumps
from mgc_pipeline.output import read_output
from mgc_pipeline.pipeline import inspect
from mgc_pipeline.qc import evaluate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output-dir", default=Path("outputs"), type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in discover(args.inputs)}
    report = {"versions": {"python": platform.python_version(), "package": __version__, "openpyxl": openpyxl.__version__, "PyYAML": yaml.__version__}, "runs": {}}
    for name, case in (("integration", None), ("tfm_case", args.case)):
        output = args.output_dir/f"{name}.xlsx"
        db = run(args.inputs, case=case, output=output, force=True)
        restored = read_output(output)
        assert {k: len(v) for k, v in db.tables.items()} == {k: len(v) for k, v in restored.tables.items()}
        assert all(c["review_state"] == "draft" and not c["researcher"] and not c["reviewer"] and not c["source_verified"] for c in restored.tables["Evidence_Claim_Checks"])
        findings = evaluate(restored)
        errors = [r for r in findings if r["severity"] == "error"]
        assert not errors, errors[:5]
        assert not any(r["code"] == "schema_ambiguity" for r in findings)
        (args.output_dir/f"{name}_qc.json").write_text(dumps(findings), encoding="utf-8")
        report["runs"][name] = {"counts": {k: len(v) for k, v in db.tables.items()},
            "qc_codes": dict(Counter(r["code"] for r in findings)), "qc_errors": len(errors),
            "transaction_statuses": dict(Counter(t["aggregation_status"] for t in db.tables["Transactions_Crosswalk"])),
            "object_types": dict(Counter(r["object_type"] for r in db.tables["Complexes_Facilities"])),
            "roundtrip_counts_match": True, "draft_only_verified": True}
        print(name, dumps(report["runs"][name]), flush=True)
    after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in discover(args.inputs)}
    assert before == after, "Input hashes changed"
    report["source_hashes_unchanged"] = True
    report["source_hashes"] = before
    (args.output_dir/"validation.json").write_text(dumps(report), encoding="utf-8")
    (args.output_dir/"schema.json").write_text(dumps(inspect(args.inputs)), encoding="utf-8")
    print("Source hashes, round-trip records, review states and QC invariants verified", flush=True)


if __name__ == "__main__":
    main()
