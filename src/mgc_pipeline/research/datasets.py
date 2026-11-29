"""Source crosswalks from heterogeneous tables; no research facts are inferred here."""
from __future__ import annotations

import hashlib
import logging
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from ..errors import PipelineError
from ..ingestion.readers import MAX_BYTES, MAX_MEMBERS, read_tables
from ..models import stable_id
from .discovery import canonical_url, matches, normalize
from .sources import ALERT, fetch_source
from .store import Workspace

LOG = logging.getLogger(__name__)
NAME_COLUMNS = {"mining site", "processing site", "facility name", "canonical name", "name", "project name", "mine name"}
COUNTRY_COLUMNS = {"country", "host country", "country of activity"}
ID_COLUMNS = {"mining site id", "loan event id", "loan event ids", "aiddata record id", "parent id", "loan event tranche"}
URL = re.compile(r"https?://[^\s|<>\"']+")


def archive_documents(path: Path, ws: Workspace, parent: dict) -> list[dict]:
    """Keep supporting PDFs/text from a ZIP without trusting archive paths."""
    if path.suffix.lower() != ".zip":
        return []
    specs = []
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_BYTES:
            raise PipelineError("ZIP documentation expansion limit exceeded")
        if len({i.filename for i in infos}) != len(infos):
            raise PipelineError("Duplicate ZIP member names")
        for info in infos:
            name = PurePosixPath(info.filename.replace("\\", "/"))
            if name.is_absolute() or ".." in name.parts or not name.parts or ":" in name.parts[0] or stat.S_ISLNK(info.external_attr >> 16):
                raise PipelineError("Unsafe ZIP documentation member")
        for info in sorted(infos, key=lambda i: i.filename):
            name = PurePosixPath(info.filename)
            if info.is_dir() or "__MACOSX" in name.parts or name.name.startswith("._") or name.suffix.lower() not in {".pdf", ".txt"}:
                continue
            data = archive.read(info)
            digest = hashlib.sha256(data).hexdigest()
            saved = ws.path(f"archive_documents/{digest}{name.suffix.lower()}")
            saved.parent.mkdir(parents=True, exist_ok=True)
            if not saved.exists():
                saved.write_bytes(data)
            specs.append({"source_id": stable_id("archive", parent["source_id"], info.filename),
                          "family": parent["family"], "title": name.name, "role": "discovery",
                          "local_path": str(saved), "archive_member": info.filename,
                          "archive_source_id": parent["source_id"], "archive_sha256": parent["sha256"],
                          "scope_note": "Dataset documentation, not asset evidence; attribution and reuse require review."})
    return specs


def dataset_sources(path: Path, terms: list[str], ws: Workspace, *, source: dict | None = None) -> dict:
    path = path.expanduser().resolve()
    if path.stat().st_size > MAX_BYTES:
        raise PipelineError("Dataset exceeds size limit")
    tables = list(read_tables(path))
    parsed, alerts, inventory = [], [], []
    for table in tables:
        inventory.append({"source_file": table.source_file, "source_sheet": table.source_sheet,
                          "source_hash": table.file_hash, "rows": len(table.rows), "status": table.metadata.get("status", "read")})
        for number, values in table.rows:
            for cell in values:
                match = ALERT.search(str(cell or ""))
                if match:
                    alerts.append({"sheet": table.source_sheet, "row": number,
                                   "excerpt": str(cell)[max(0, match.start()-60):match.end()+160]})
        header = next(((i, values) for i, (_, values) in enumerate(table.rows[:20])
                       if {normalize(v) for v in values} & (NAME_COLUMNS | COUNTRY_COLUMNS | ID_COLUMNS)), None)
        if header is None:
            continue
        offset, columns = header
        for number, values in table.rows[offset+1:]:
            row = dict(zip(map(str, columns), values))
            parsed.append((table, number, row))
    family = "aiddata" if any("Mining_Site_ID" in row or "AidData_Record_ID" in row for _, _, row in parsed) else "dataset"
    spec = {"source_id": stable_id("dataset", str(path)), "family": family, "local_path": str(path),
            "role": "discovery", "title": path.name, "format_kind": "dataset"}
    source = source or fetch_source(ws, spec, refresh=True)
    source = {**source, "format_kind": "dataset"}
    if source["access_status"] != "retrieved":
        return {"source": source, "rows": [], "candidates": [], "inventory": inventory, "attachments": [], "alerts": [], "asset_names": []}
    if alerts:
        source.update(extraction_status="quarantined", instruction_alerts=alerts)
        LOG.warning("Dataset instruction/AI-use alert in %s: %s", path.name, alerts[:3])
        ws.task("source_instruction_alert", "Review dataset restriction before discovery", source_id=source["source_id"], details=alerts)
        ws.write("sources", [s if s["source_id"] != source["source_id"] else source for s in ws.read("sources")])
        return {"source": source, "rows": [], "candidates": [], "inventory": inventory, "attachments": [], "alerts": alerts, "asset_names": []}
    source["extraction_status"] = "tabular_inventory"
    ws.write("sources", [s if s["source_id"] != source["source_id"] else source for s in ws.read("sources")])
    selected = []
    for table, number, row in parsed:
        labels = [str(v) for k, v in row.items() if normalize(k) in NAME_COLUMNS | COUNTRY_COLUMNS]
        if any(matches(label, terms) for label in labels):
            selected.append((table, number, row))
    # Crosswalk IDs retain their original spelling. No entity identity is established.
    rows, candidates = [], []
    for table, number, row in selected:
        crosswalk = {"source_row_id": stable_id("source_row", table.file_hash, table.source_sheet, number),
                     "source_file": table.source_file, "source_sheet": table.source_sheet, "source_row": number,
                     "source_hash": table.file_hash, "dataset_source_id": source["source_id"],
                     "dataset_url": source.get("url"), "archive_sha256": source.get("sha256"),
                     "identifiers": {k: v for k, v in row.items() if normalize(k) in ID_COLUMNS},
                     "labels": {k: v for k, v in row.items() if normalize(k) in NAME_COLUMNS | COUNTRY_COLUMNS},
                     "identity_confirmed": False, "review_state": "draft"}
        rows.append(crosswalk)
        for column, cell in row.items():
            if "url" not in normalize(column) and "source" not in normalize(column):
                continue
            for match in URL.finditer(str(cell or "")):
                raw = match.group().rstrip(".,;")
                try:
                    url = canonical_url(raw)
                except (PipelineError, ValueError):
                    continue
                host = urlsplit(url).hostname or ""
                target_family = "hkex" if host == "hkexnews.hk" or host.endswith(".hkexnews.hk") else "cmoc" if host.endswith(".cmoc.com") or host == "cmoc.com" else "original_source"
                candidates.append({"candidate_id": stable_id("candidate", url), "source_id": stable_id("source", url),
                                   "url": url, "title": url.rsplit("/", 1)[-1], "family": target_family,
                                   "families": [target_family], "role": "evidence_candidate", "auto_fetch": False,
                                   "discovery_status": "candidate", "source_verified": False, "review_state": "draft",
                                   "discovered_from": [{**crosswalk, "column": column, "raw_url": raw,
                                                        "locator": f"{table.source_sheet}, row {number}, {column}"}],
                                   "scope_note": "Dataset-cited source, not yet read or verified. No automatic pairing of parallel title/publisher lists."})
    attachments = archive_documents(path, ws, source)
    names = [{"name": str(row["Mining_Site"]), "source_id": source["source_id"], "source_sheet": table.source_sheet,
              "source_row": number, "source_hash": table.file_hash, "mining_site_id": row.get("Mining_Site_ID")}
             for table, number, row in parsed if family == "aiddata" and row.get("Mining_Site")]
    return {"source": source, "rows": rows, "candidates": candidates, "inventory": inventory,
            "attachments": attachments, "alerts": alerts, "asset_names": names}
