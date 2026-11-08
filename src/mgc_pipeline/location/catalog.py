"""Explicit source registration. Configuration is data, never executable code."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from ..errors import PipelineError
from ..research.store import Workspace


def load_catalog(path: Path | None) -> dict:
    if path is None:
        return {"sources": [], "requirements": [], "places": []}
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise PipelineError("Source catalogue must be a YAML mapping")
    config.setdefault("sources", [])
    config.setdefault("requirements", [])
    config.setdefault("places", [])
    seen = set()
    for spec in config["sources"]:
        if not isinstance(spec, dict) or not spec.get("source_id"):
            raise PipelineError("Each source needs a source_id")
        if spec["source_id"] in seen:
            raise PipelineError(f"Duplicate source_id: {spec['source_id']}")
        seen.add(spec["source_id"])
        if not spec.get("url") and not spec.get("local_path"):
            raise PipelineError(f"Source {spec['source_id']} needs url or local_path")
        if spec.get("role", "evidence_candidate") not in {"discovery", "evidence_candidate"}:
            raise PipelineError("Source role must be discovery or evidence_candidate")
        if spec.get("local_path"):
            local = Path(spec["local_path"]).expanduser()
            spec["local_path"] = str((path.parent / local).resolve())
    return config


def prepare_documents(config: dict, workspace: Path, *, fetch: bool = False, refresh: bool = False) -> list[dict]:
    """Local files are explicit inputs; network access requires --fetch.

    Returns snapshots only for registered sources. Unregistered cached files never
    silently expand a query's coverage. No claim is created by downloading a file.
    """
    from ..research.sources import fetch_source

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
        else:
            record = {**spec, "access_status": "not_fetched", "source_verified": False}
        record = {**record, "role": spec.get("role", "evidence_candidate"),
                  "family": spec.get("family", "other"), "source_verified": False, "pages": []}
        if record.get("access_status") == "retrieved":
            try:
                cached = ws.path(record["cached_path"])
                if hashlib.sha256(cached.read_bytes()).hexdigest() != record["sha256"]:
                    raise PipelineError("Cached source checksum changed; fetch again")
                indexed = ws.path(record["index_path"])
                if record.get("index_sha256") and hashlib.sha256(indexed.read_bytes()).hexdigest() != record["index_sha256"]:
                    raise PipelineError("Cached index checksum changed; fetch again with --refresh")
                record["pages"] = json.loads(indexed.read_text(encoding="utf-8"))["pages"]
            except (OSError, ValueError, KeyError, PipelineError) as exc:
                record.update(access_status="cache_error", error=str(exc))
        documents.append(record)
    return documents
