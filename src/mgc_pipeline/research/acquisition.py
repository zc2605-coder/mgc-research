"""Track A orchestration: source snapshots, discovery crosswalks, and explicit gaps."""
from __future__ import annotations

import copy
import csv
import logging
from itertools import zip_longest
from pathlib import Path

import yaml

from ..errors import PipelineError
from ..location.catalog import prepare_documents, validate_catalog
from ..models import stable_id
from .datasets import dataset_sources
from .comparison import compare_discovery_coverage
from .discovery import SearchProvider, canonical_url, combine_candidates, discover_links, domain_allowed, normalize, provider_candidates
from .store import Workspace, atomic_json, now

LOG = logging.getLogger(__name__)


def coverage(documents: list[dict], requirements: list[dict]) -> list[dict]:
    result = []
    for req in requirements:
        family = req["family"]
        members = [d for d in documents if family in d.get("families", [d.get("family")])]
        gaps = []
        for doc in members:
            if doc.get("access_status") != "retrieved":
                gaps.append({"source_id": doc["source_id"], "reason": doc.get("access_status"), "error": doc.get("error")})
            elif doc.get("extraction_status") in {"quarantined", "no_usable_text", "dynamic_or_empty", "ocr_required", "dataset_error"} or doc.get("ocr_required_pages"):
                gaps.append({"source_id": doc["source_id"], "reason": "low_text_pages" if doc.get("ocr_required_pages") else doc.get("extraction_status"), "ocr_pages": doc.get("ocr_required_pages", [])})
            if doc.get("discovery_status") == "no_qualifying_links":
                gaps.append({"source_id": doc["source_id"], "reason": "no_qualifying_links"})
            if doc.get("last_attempt_status") == "unavailable":
                gaps.append({"source_id": doc["source_id"], "reason": "refresh_failed", "error": doc.get("last_attempt_error")})
        if not members:
            gaps.append({"reason": "no_registered_source"})
        result.append({**req, "registered": len(members),
                       "retrieved": sum(d.get("access_status") == "retrieved" for d in members),
                       "readable_documents": sum(d.get("access_status") == "retrieved" and d.get("extraction_status") != "quarantined"
                                                 and any(p.get("text", "").strip() and not p.get("needs_ocr") for p in d.get("pages", [])) for d in members),
                       "discovery_only": sum(d.get("role") == "discovery" for d in members),
                       "verified": 0, "research_complete": False,
                       "status": "coverage_gap" if gaps else "human_review_required", "gaps": gaps,
                       "next_action": req.get("requirement", "Read original sources and confirm applicability")})
    return result


def acquire(config: dict, workspace: Path, *, place: str, inputs: list[Path] = (), fetch: bool = False,
            refresh: bool = False, follow_links: bool = False, max_follow: int = 12,
            providers: tuple[SearchProvider, ...] = ()) -> dict:
    validate_catalog(config)
    if not normalize(place):
        raise PipelineError("A non-empty place is required")
    if refresh and not fetch or follow_links and not fetch:
        raise PipelineError("refresh and follow_links require fetch")
    if not 0 <= max_follow <= 100:
        raise PipelineError("max_follow must be between 0 and 100")
    if config.get("case_name") and normalize(place) not in {normalize(x) for x in [config["case_name"], *config.get("aliases", [])]}:
        raise PipelineError("Case catalogue does not match this place; supply a catalogue for the new case")
    terms = list(dict.fromkeys([place, config.get("case_name", ""), *config.get("aliases", [])]))
    for entry in config.get("places", []):
        if normalize(place) in {normalize(x) for x in [entry["name"], *entry.get("aliases", [])]}:
            terms.extend([entry["name"], *entry.get("aliases", [])])
    ws = Workspace(workspace)
    ws.verify_audit(ws.read("audit"))
    documents, discoveries, rows, inventories, expanded = [], [], [], [], copy.deepcopy(config)
    aiddata_names = []
    expanded.setdefault("sources", [])
    def add_dataset(dataset):
        documents.append({**dataset["source"], "pages": []})
        rows.extend(dataset["rows"])
        inventories.extend(dataset["inventory"])
        aiddata_names.extend(dataset["asset_names"])
        discoveries.extend(dataset["candidates"])
        for attachment in dataset["attachments"]:
            if attachment["source_id"] not in {s["source_id"] for s in expanded["sources"]}:
                expanded["sources"].append(attachment)
                documents.extend(prepare_documents({"sources": [attachment]}, workspace))

    def add_document(document):
        if document.get("format_kind") == "dataset" and document.get("access_status") == "retrieved":
            try:
                add_dataset(dataset_sources(ws.path(document["cached_path"]), terms, ws, source=document))
            except (OSError, ValueError, PipelineError) as exc:
                documents.append({**document, "extraction_status": "dataset_error", "error": str(exc)})
                ws.task("dataset_access", "Inspect dataset reader error", source_id=document["source_id"], blocker=str(exc))
        else:
            documents.append(document)
    # One source at a time keeps failures isolated and progress observable.
    for spec in config.get("sources", []):
        LOG.info("Source %s", spec["source_id"])
        document = prepare_documents({"sources": [spec]}, workspace, fetch=fetch, refresh=refresh)[0]
        add_document(document)
        for note in spec.get("review_notes", []):
            ws.task("source_metadata_review", note, source_id=spec["source_id"], source_hash=document.get("sha256"), source_url=spec.get("url"))
        discoveries.extend(discover_links(document, terms, as_of=config.get("as_of")))
    for path in inputs:
        LOG.info("Dataset source crosswalk %s", path.name)
        try:
            dataset = dataset_sources(path, terms, ws)
        except (OSError, ValueError, PipelineError) as exc:
            sid = stable_id("dataset", str(path.expanduser().resolve()))
            documents.append({"source_id": sid, "title": path.name, "local_path": str(path), "family": "dataset",
                              "access_status": "unavailable", "source_verified": False, "review_state": "draft", "error": str(exc), "pages": []})
            ws.task("dataset_access", "Inspect unsupported or invalid dataset", source_id=sid, blocker=str(exc))
            continue
        add_dataset(dataset)
    for provider in providers:
        if not fetch:
            ws.task("search_not_run", "Explicit fetch is required to call a search provider", source_id=provider.name)
            continue
        try:
            discoveries.extend(provider_candidates(provider, place))
        except Exception as exc:
            ws.task("search_provider_failed", "Inspect provider failure", source_id=provider.name, blocker=str(exc))
    discoveries = combine_candidates(discoveries)
    existing_urls = {canonical_url(s["url"]): s["source_id"] for s in config.get("sources", []) if s.get("url")}
    groups = {}
    cited_domains = config.get("acquisition", {}).get("cited_domains", [])
    for candidate in discoveries:
        if candidate["url"] in existing_urls:
            candidate.update(acquisition_status="already_registered", registered_source_id=existing_urls[candidate["url"]])
            continue
        if candidate["discovery_status"] != "candidate":
            candidate["acquisition_status"] = candidate["discovery_status"]
            if candidate["discovery_status"] == "quarantined":
                LOG.warning("Discovery instruction/restriction alert: %s", candidate["discovered_from"])
                ws.task("source_instruction_alert", "Inspect link label/snippet before use", source_id=candidate["source_id"], details=candidate["discovered_from"])
            continue
        allowed = candidate["auto_fetch"] or domain_allowed(candidate["url"], cited_domains)
        candidate["acquisition_status"] = "not_requested" if not follow_links else "manual_selection_required" if not allowed else "deferred_limit"
        if allowed:
            groups.setdefault(candidate["family"], []).append(candidate)
    selected = [row for batch in zip_longest(*groups.values()) for row in batch if row is not None][:max_follow] if groups and follow_links else []
    for candidate in selected:
        spec = {k: v for k, v in candidate.items() if k not in {"candidate_id", "auto_fetch", "acquisition_status", "discovery_status"}}
        # Acquisition is bounded to one hop. A child document never enables another crawl.
        spec["discovery"] = {"enabled": False}
        expanded["sources"].append(spec)
        LOG.info("Discovered source %s (%s)", spec["source_id"], spec["family"])
        doc = prepare_documents({"sources": [spec]}, workspace, fetch=True, refresh=refresh)[0]
        candidate["acquisition_status"] = doc["access_status"]
        add_document(doc)
    # Previously selected candidates can be reused offline, but only if rediscovered in this run.
    if not fetch:
        saved = {s["source_id"]: s for s in ws.read("sources")}
        for candidate in list(discoveries):
            if candidate.get("acquisition_status") == "already_registered" or candidate["discovery_status"] != "candidate":
                continue
            old = saved.get(candidate["source_id"])
            if old and old.get("url") == candidate["url"]:
                spec = {k: v for k, v in candidate.items() if k not in {"candidate_id", "auto_fetch", "acquisition_status", "discovery_status"}}
                spec["discovery"] = {"enabled": False}
                expanded["sources"].append(spec)
                doc = prepare_documents({"sources": [spec]}, workspace)[0]
                add_document(doc)
                candidate["acquisition_status"] = doc["access_status"]
    discoveries = combine_candidates(discoveries)
    for candidate in discoveries:
        candidate.setdefault("acquisition_status", "discovered_in_downloaded_dataset")
    for document in documents:
        if document.get("role") == "discovery" and document.get("discovery", {}).get("enabled") is not False and any(
                p.get("method") == "html_text" for p in document.get("pages", [])) and not any(
                any(o.get("source_id") == document["source_id"] for o in c["discovered_from"]) for c in discoveries):
            document["discovery_status"] = "no_qualifying_links"
            ws.task("discovery_gap", "No qualifying links found in this snapshot; inspect pagination, dynamic content and query scope", source_id=document["source_id"])
    unique_rows = {}
    for row in rows:
        origin = {k: row.get(k) for k in ("dataset_source_id", "dataset_url", "source_file", "archive_sha256")}
        if row["source_row_id"] not in unique_rows:
            unique_rows[row["source_row_id"]] = {**row, "dataset_origins": [origin]}
        elif origin not in unique_rows[row["source_row_id"]]["dataset_origins"]:
            unique_rows[row["source_row_id"]]["dataset_origins"].append(origin)
    rows = list(unique_rows.values())
    required = coverage(documents, config.get("requirements", []))
    comparison = compare_discovery_coverage(documents, aiddata_names)
    result = {"schema_version": "source-acquisition/1", "created_at": now(), "place": place, "terms": terms,
              "review_state": "draft", "source_verified": False, "claims_created": 0,
              "documents": documents, "discoveries": discoveries, "dataset_rows": rows, "dataset_inventory": inventories,
              "coverage_comparison": comparison,
              "required_sources": required, "tasks": ws.read("tasks"), "expanded_catalog": expanded,
              "scope": {"network_requested": fetch, "follow_links": follow_links, "max_follow": max_follow,
                        "followed": len(selected), "crawl_depth": 1, "as_of": config.get("as_of"),
                        "cutoff_policy": "Reject links with an explicit catalogue date after cutoff. Unknown dates remain unverified; not a historical completeness guarantee.",
                        "limitations": "Registered catalogues and dataset-cited leads only. Discovery pages, scans, inaccessible sources, spatial analysis and literature/data permissions require human follow-up."}}
    ws.audit("acquisition_run", {"place": place, "sources": len(documents), "discoveries": len(discoveries), "claims_created": 0})
    return result


def save_acquisition(result: dict, directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=False)
    payloads = {"documents.json": result["documents"], "discoveries.json": result["discoveries"],
                "coverage_comparison.json": result["coverage_comparison"],
                "dataset_crosswalk.json": {"rows": result["dataset_rows"], "inventory": result["dataset_inventory"]},
                "coverage.json": result["required_sources"], "tasks.json": result["tasks"]}
    for filename, value in payloads.items():
        atomic_json(directory / filename, value)
    manifest = {k: v for k, v in result.items() if k not in {"documents", "discoveries", "dataset_rows", "dataset_inventory", "required_sources", "tasks", "expanded_catalog", "coverage_comparison"}}
    manifest["counts"] = {"sources": len(result["documents"]), "discovery_candidates": len(result["discoveries"]),
                          "dataset_rows": len(result["dataset_rows"]), "tasks": len(result["tasks"])}
    atomic_json(directory / "manifest.json", manifest)
    (directory / "expanded-catalog.yaml").write_text(yaml.safe_dump(result["expanded_catalog"], allow_unicode=True, sort_keys=False), encoding="utf-8")
    columns = ["source_id", "family", "title", "url", "resolved_url", "access_status", "extraction_status", "discovery_status", "http_status", "retrieved_at", "published_date", "published_date_candidate", "sha256", "source_verified", "error"]
    with (directory / "source_status.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for doc in result["documents"]:
            safe = {k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v) for k, v in doc.items() if k in columns}
            writer.writerow(safe)
    lines = ["# Source acquisition report", "", f"Query: {result['place']}", "",
             f"Source records: {len(result['documents'])}. Discovery candidates: {len(result['discoveries'])}. Unique matching dataset rows: {len(result['dataset_rows'])}.", "",
             "All records are drafts. No claims, source verification, or approvals were created.", "",
             "| Required family | Registered | Retrieved | Readable documents | Status |", "|---|---:|---:|---:|---|"]
    for row in result["required_sources"]:
        lines.append(f"| {row['family']} | {row['registered']} | {row['retrieved']} | {row['readable_documents']} | {row['status']} |")
    lines += ["", "Counts describe source records, not distinct publications. One source can cover several families. Low-text PDF pages need visual checking or OCR.", "",
              "Files:", "", "- documents.json: indexed source snapshots for extraction.",
              "- discoveries.json: proposed URLs and exact discovery provenance.", "- dataset_crosswalk.json: original row locators and dataset identifiers.",
              "- coverage.json and source_status.csv: access, text extraction, and required-source gaps.",
              "- coverage_comparison.json: CGSP project labels versus supplied AidData names; lexical differences require human investigation.",
              "- tasks.json: human follow-up queue; tasks are not automatically closed.",
              "- expanded-catalog.yaml: selected documents for the existing location query command.", "",
              "Downloading and indexing a source does not complete the research requirement. Dates inferred from listing labels remain unverified."]
    (directory / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"directory": str(directory.resolve()), **manifest["counts"], "claims_created": 0}
