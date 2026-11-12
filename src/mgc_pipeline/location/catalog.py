"""Explicit source registration. Configuration is data, never executable code."""
from __future__ import annotations

from pathlib import Path

import yaml

from ..errors import PipelineError
from ..research.store import Workspace


def validate_catalog(config: dict) -> None:
    if not isinstance(config, dict):
        raise PipelineError("Source catalogue must be a YAML mapping")
    for name in ("sources", "requirements", "places"):
        if not isinstance(config.get(name, []), list):
            raise PipelineError(f"Catalogue {name} must be a list")
    seen = set()
    for spec in config.get("sources", []):
        if not isinstance(spec, dict) or not isinstance(spec.get("source_id"), str) or not spec["source_id"].strip():
            raise PipelineError("Each source needs a string source_id")
        if spec["source_id"] in seen:
            raise PipelineError(f"Duplicate source_id: {spec['source_id']}")
        seen.add(spec["source_id"])
        if not spec.get("url") and not spec.get("local_path"):
            raise PipelineError(f"Source {spec['source_id']} needs url or local_path")
        if spec.get("role", "evidence_candidate") not in {"discovery", "evidence_candidate"}:
            raise PipelineError("Source role must be discovery or evidence_candidate")
        if not isinstance(spec.get("discovery", {}), dict):
            raise PipelineError("Source discovery settings must be a mapping")
        notes = spec.get("review_notes", [])
        if not isinstance(notes, list) or any(not isinstance(note, str) or not note.strip() for note in notes):
            raise PipelineError("Source review_notes must be a list of non-empty strings")
        pages = spec.get("table_pages")
        if pages is not None and (not isinstance(pages, list) or not pages or len(pages) > 100
                                  or any(type(p) is not int or p < 1 for p in pages) or len(set(pages)) != len(pages)):
            raise PipelineError("table_pages must contain 1-100 unique positive integer page numbers")
    for requirement in config.get("requirements", []):
        if not isinstance(requirement, dict) or not isinstance(requirement.get("family"), str):
            raise PipelineError("Each requirement needs a family")


def load_catalog(path: Path | None) -> dict:
    if path is None:
        return {"sources": [], "requirements": [], "places": []}
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    validate_catalog(config)
    config.setdefault("sources", [])
    config.setdefault("requirements", [])
    config.setdefault("places", [])
    for spec in config["sources"]:
        if spec.get("local_path"):
            local = Path(spec["local_path"]).expanduser()
            spec["local_path"] = str((path.parent / local).resolve())
    return config


def prepare_documents(config: dict, workspace: Path, *, fetch: bool = False, refresh: bool = False) -> list[dict]:
    """Local files are explicit inputs; network access requires --fetch.

    Returns snapshots only for registered sources. Unregistered cached files never
    silently expand a query's coverage. No claim is created by downloading a file.
    """
    from ..research.sources import fetch_source, read_index

    validate_catalog(config)
    if refresh and not fetch:
        raise PipelineError("refresh requires fetch")
    ws = Workspace(workspace)
    saved = {s["source_id"]: s for s in ws.read("sources")}
    documents = []
    for spec in config.get("sources", []):
        old = saved.get(spec["source_id"])
        same_source = old and all(old.get(k) == spec.get(k) for k in ("url", "local_path"))
        # Re-index local input on every invocation; changed files must not use an old snapshot.
        if spec.get("local_path") or fetch:
            record = fetch_source(ws, spec, refresh=refresh or bool(spec.get("local_path")) or not same_source)
        elif same_source:
            record = dict(old)
            if record.get("last_attempt_status") == "unavailable":
                record.update(access_status="stale_cache", error=record.get("last_attempt_error"))
        else:
            record = {**spec, "access_status": "not_fetched", "source_verified": False}
        record = {**record, "role": spec.get("role", "evidence_candidate"),
                  "family": spec.get("family", "other"), "source_verified": False,
                  "review_state": "draft", "pages": [], "links": []}
        for key in ("discovery", "families", "published_date", "published_date_candidate", "discovered_from", "review_notes"):
            if key in spec:
                record[key] = spec[key]
        if record.get("access_status") == "retrieved":
            try:
                index = read_index(ws, record)
                record.update(pages=index["pages"], links=index.get("links", []))
            except (OSError, ValueError, KeyError, PipelineError) as exc:
                record.update(access_status="cache_error", error=str(exc))
        if spec.get("table_pages") and record.get("access_status") == "retrieved":
            from ..research.tables import enrich_tables
            try:
                record = enrich_tables(ws, record, spec["table_pages"])
            except Exception as exc:
                # Native passages remain available even if optional table processing fails.
                record["table_index"] = {"status": "failed", "pages": spec["table_pages"], "error": str(exc)}
        documents.append(record)
    return documents
