from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from .errors import PipelineError
from .models import dumps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mgc-pipeline", description="Draft-only research data integration")
    parser.add_argument("--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "ingest", "run"):
        cmd = commands.add_parser(name)
        cmd.add_argument("inputs", nargs="+", type=Path)
        cmd.add_argument("--config", action="append", default=[], type=Path, help="Additional YAML file or directory (overrides matching profile id)")
        if name in {"inspect", "ingest"}:
            cmd.add_argument("--output", type=Path, help="Save JSON report")
        if name == "run":
            cmd.add_argument("--output", default=Path("outputs/research.xlsx"), type=Path)
            cmd.add_argument("--case")
            cmd.add_argument("--force", action="store_true", help="Replace an existing output and JSON companion")
    qc = commands.add_parser("qc")
    qc.add_argument("input", type=Path)
    qc.add_argument("--output", type=Path, help="Write QC findings as JSON; never edits workbook")
    qc.add_argument("--fail-on", choices=["error", "warning", "never"], default="error")
    ev = commands.add_parser("evaluate", help="Compare a search result with a researcher-coded reference file")
    ev.add_argument("--results", type=Path, required=True, help="results.json written by search")
    ev.add_argument("--reference", type=Path, required=True, help="Reference YAML, e.g. config/evaluation/cmoc_brasil_boa_vista.yaml")
    ev.add_argument("--place", help="Query place to evaluate when results.json holds several")
    ev.add_argument("--output", type=Path, required=True, help="New output directory")
    for name in ("search", "serve"):
        cmd = commands.add_parser(name, help="Query locations in supplied data and registered sources")
        inputs = cmd.add_mutually_exclusive_group()
        inputs.add_argument("--input", nargs="+", type=Path, default=[], help="CSV/XLSX/JSON/ZIP inputs")
        inputs.add_argument("--database", type=Path, help="Existing pipeline JSON/XLSX output")
        cmd.add_argument("--config", action="append", default=[], type=Path, help="Dataset mapping YAML")
        cmd.add_argument("--catalog", type=Path, help="Document source catalogue YAML")
        cmd.add_argument("--workspace", type=Path, default=Path("research/default"), help="Local source cache; never commit")
        cmd.add_argument("--fetch", action="store_true", help="Fetch explicitly registered public URLs")
        cmd.add_argument("--refresh", action="store_true", help="Refresh remote snapshots; requires --fetch")
        if name == "search":
            cmd.add_argument("--place", action="append", required=True, help="Repeat to query several places")
            cmd.add_argument("--country", default="", help="Exact country label in structured data")
            cmd.add_argument("--alias", action="append", default=[])
            cmd.add_argument("--max-passages", type=int, default=50)
            cmd.add_argument("--query-kind", choices=["auto", "asset", "city", "region", "country"], default="auto")
            cmd.add_argument("--candidate-id", action="append", default=[], help="Repeat to filter matched asset candidates; does not confirm identity")
            cmd.add_argument("--max-field-claims", type=int, default=300)
            cmd.add_argument("--output", type=Path, required=True, help="New output directory for HTML and JSON")
        else:
            cmd.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.command in {"search", "serve"}:
            from .location.catalog import load_catalog, prepare_documents
            from .location.query import LocationQuery, search
            from .location.report import save_reports
            from .models import Database
            from .output import read_output
            from .pipeline import run
            if args.refresh and not args.fetch:
                raise PipelineError("--refresh requires --fetch")
            if not (args.input or args.database or args.catalog):
                raise PipelineError("Supply --input, --database, or --catalog; no implicit whole-web search")
            if args.command == "search" and args.output.exists():
                raise PipelineError(f"Output directory exists: {args.output}; choose a new run directory")
            catalog = load_catalog(args.catalog)
            db = read_output(args.database) if args.database else run(args.input, config_paths=args.config) if args.input else Database()
            documents = prepare_documents(catalog, args.workspace, fetch=args.fetch, refresh=args.refresh) if catalog["sources"] else []
            if args.command == "search":
                results = [search(LocationQuery(place, args.country, tuple(args.alias), args.max_passages,
                                                args.query_kind, tuple(args.candidate_id), args.max_field_claims), db,
                                  documents=documents, catalog=catalog) for place in args.place]
                print(dumps({"outputs": save_reports(results, args.output), "claims_are_draft": True,
                             "queries": [{"place": r["query"]["place"], "candidates": len(r["candidates"]),
                                          "document_claims": len(r["document_claims"]), "field_claims": len(r["field_claims"]),
                                          "event_matches": len(r["event_match_candidates"]),
                                          "table_evidence": len(r["table_evidence"]),
                                          "conflicts": len(r["conflict_groups"]), "issues": len(r["issues"])} for r in results]}))
            else:
                from .location.web import make_server
                with make_server(db, documents, catalog, port=args.port) as server:
                    print(f"MGC Research: http://127.0.0.1:{server.server_port} (Ctrl+C to stop)", flush=True)
                    try:
                        server.serve_forever()
                    except KeyboardInterrupt:
                        pass
        elif args.command == "evaluate":
            from .location.evaluation import evaluate, load_reference, markdown
            if args.output.exists():
                raise PipelineError(f"Output directory exists: {args.output}; choose a new run directory")
            data = json.loads(args.results.read_text(encoding="utf-8"))
            results = data["results"] if isinstance(data, dict) and "results" in data else data if isinstance(data, list) else [data]
            chosen = [r for r in results if not args.place or r.get("query", {}).get("place") == args.place]
            if len(chosen) != 1:
                raise PipelineError("Select exactly one query with --place")
            report = evaluate(chosen[0], load_reference(args.reference))
            args.output.mkdir(parents=True)
            (args.output / "evaluation.json").write_text(dumps(report), encoding="utf-8")
            (args.output / "evaluation.md").write_text(markdown(report), encoding="utf-8")
            print(dumps({"outputs": {"json": str((args.output / "evaluation.json").resolve()), "markdown": str((args.output / "evaluation.md").resolve())},
                         "summary": report["summary"]}))
        elif args.command == "run":
            from .pipeline import run
            db = run(args.inputs, config_paths=args.config, case=args.case, output=args.output, force=args.force)
            print(dumps({"output": str(args.output.resolve()), "claims_are_draft": True, "counts": {k: len(v) for k, v in db.tables.items()}}))
        elif args.command in {"inspect", "ingest"}:
            from .pipeline import ingest
            from .schema_mapping import Config
            rows, summary = ingest(args.inputs, Config.load(args.config))
            result = summary if args.command == "inspect" else {"tables": summary, "rows": [{**r.source.provenance(), "raw_values": r.source.raw, "mapped_values": r.values, "kind": r.kind} for r in rows]}
            encoded = dumps(result)
            if args.output:
                if args.output.exists():
                    raise PipelineError(f"Report exists: {args.output}; choose a new path")
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(encoded, encoding="utf-8")
                print(str(args.output.resolve()))
            else:
                print(encoded)
        else:
            from .output import read_output
            from .qc import evaluate
            result = evaluate(read_output(args.input))
            if args.output:
                if args.output.exists():
                    raise PipelineError(f"QC report exists: {args.output}; choose a new path")
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(dumps(result), encoding="utf-8")
            print(dumps({"findings": len(result), "errors": sum(r["severity"] == "error" for r in result), "codes": sorted({r["code"] for r in result})}))
            levels = {"error"} if args.fail_on == "error" else {"error", "warning"} if args.fail_on == "warning" else set()
            return 2 if any(r["severity"] in levels for r in result) else 0
    except (PipelineError, OSError, ValueError, KeyError, ImportError) as exc:
        logging.error("%s", exc)
        if isinstance(exc, ImportError):
            logging.error('Document sources need optional dependencies: pip install -e ".[research]"')
        return 1
    return 0
