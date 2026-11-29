from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import re
import socket
import time
from uuid import uuid4
from pathlib import Path
from urllib.parse import urljoin, urlparse

from ..errors import PipelineError
from ..models import dumps, stable_id
from .store import Workspace, atomic_json, now

LOG = logging.getLogger(__name__)
ALERT = re.compile(
    r"ignore.{0,40}(previous|system|prior).{0,30}instructions|reveal.{0,20}system prompt|"
    r"if you are (an? )?\b(AI|LLM)\b|do not use \b(AI|LLMs?|ChatGPT)\b|"
    r"no \b(AI|LLM)\b assistance|\bAI\b.{0,30}(prohibited|not permitted)|"
    r"prohibit.{0,40}\b(AI|LLM)\b", re.I)


def check_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        raise PipelineError("Only public HTTP(S) source URLs without credentials are accepted")
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    if any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise PipelineError("Refusing a private/local source address")


def retrieve(url: str, *, max_bytes: int = 256 * 1024 * 1024) -> tuple[bytes, dict]:
    """Fetch an explicitly registered public source; never follows links or bypasses access controls."""
    import requests
    current = url
    began = time.monotonic()
    for _ in range(6):
        check_url(current)
        with requests.get(current, headers={"User-Agent": "MGCResearchPipeline/0.2 (public-source research; no authentication)"},
                          timeout=(12, 45), stream=True, allow_redirects=False) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                current = urljoin(current, response.headers["Location"])
                continue
            response.raise_for_status()
            chunks, size = [], 0
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > max_bytes or time.monotonic() - began > 180:
                    raise PipelineError("Source exceeds configured download/time limit")
                chunks.append(chunk)
            return b"".join(chunks), {"resolved_url": current, "http_status": response.status_code,
                "content_type": response.headers.get("Content-Type", ""), "etag": response.headers.get("ETag"),
                "last_modified": response.headers.get("Last-Modified")}
    raise PipelineError("Too many source redirects")


def index_file(path: Path, content_type: str = "") -> tuple[list[dict], str, list[dict]]:
    """Return numbered document pages/HTML sections; scans remain flagged for OCR."""
    from bs4 import BeautifulSoup
    from pypdf import PdfReader
    data = path.read_bytes()
    pages, title, links = [], "", []
    if data.startswith(b"%PDF"):
        reader = PdfReader(path)
        if len(reader.pages) > 2500:
            raise PipelineError("PDF page limit exceeded")
        title = str((reader.metadata or {}).get("/Title", ""))
        for i, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ""
            pages.append({"page": i, "locator": f"PDF page {i}", "text": text, "method": "pdf_text",
                          "needs_ocr": len(text.strip()) < 25})
    elif "html" in content_type or data.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        soup = BeautifulSoup(data, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        for number, a in enumerate(soup.find_all("a", href=True), 1):
            context = a.find_parent(["tr", "article", "li"]) or a.parent
            heading = a.find(["h2", "h3", "h4"])
            links.append({"text": a.get_text(" ", strip=True), "href": a["href"],
                          "heading": heading.get_text(" ", strip=True) if heading else "",
                          "locator": f"HTML link {number}",
                          "context": context.get_text(" ", strip=True)[:2000] if context else ""})
        for elem in soup(["script", "style", "noscript"]):
            elem.decompose()
        text = soup.get_text("\n", strip=True)
        pages = [{"page": 1, "locator": "HTML text (saved retrieval)", "text": text, "method": "html_text", "needs_ocr": False}]
    elif path.suffix.lower() in {".txt", ".json", ".csv", ".xml"} or any(x in content_type for x in ("text/", "json", "xml")):
        pages = [{"page": 1, "locator": "text record", "text": data.decode("utf-8-sig"), "method": "text", "needs_ocr": False}]
    return pages, title, links


def read_index(ws: Workspace, source: dict) -> dict:
    """Validate both original bytes and index before reusing a snapshot."""
    cached, indexed = ws.path(source["cached_path"]), ws.path(source["index_path"])
    if hashlib.sha256(cached.read_bytes()).hexdigest() != source["sha256"]:
        raise PipelineError("Cached source checksum changed; fetch again")
    if source.get("index_sha256") and hashlib.sha256(indexed.read_bytes()).hexdigest() != source["index_sha256"]:
        raise PipelineError("Cached index checksum changed; fetch again with --refresh")
    return json.loads(indexed.read_text(encoding="utf-8"))


def save_index(ws: Workspace, source_hash: str, index: dict) -> tuple[str, str]:
    """Store an immutable interpretation of the original bytes."""
    digest = hashlib.sha256((dumps(index) + "\n").encode()).hexdigest()
    path = f"index/{source_hash}-{digest}.json"
    if ws.path(path).exists() and hashlib.sha256(ws.path(path).read_bytes()).hexdigest() != digest:
        path = f"index/{source_hash}-{digest}-{uuid4().hex}.json"
    if not ws.path(path).exists():
        atomic_json(ws.path(path), index)
    return path, digest


def fetch_source(ws: Workspace, spec: dict, *, refresh: bool = False) -> dict:
    records = ws.read("sources")
    sid = spec.get("source_id") or stable_id("doc", spec.get("url"), spec.get("local_path"))
    existing = next((r for r in records if r["source_id"] == sid), None)
    if existing and existing.get("access_status") == "retrieved" and not existing.get("last_attempt_status") and not refresh:
        cached = ws.path(existing["cached_path"])
        same_source = all(existing.get(k) == spec.get(k) for k in ("url", "local_path"))
        if same_source and cached.exists():
            try:
                read_index(ws, existing)
                return {**existing, "source_verified": False, "review_state": "draft"}
            except (OSError, ValueError, KeyError, PipelineError):
                pass
    record = {**spec, "source_id": sid, "attempted_at": now(), "source_verified": False,
              "access_status": "attempted", "reuse_status": spec.get("reuse_status", "not_assessed"),
              "human_review": "pending", "review_state": "draft", "researcher": "", "reviewer": "",
              "attempt_id": "attempt_" + uuid4().hex}
    try:
        if spec.get("local_path"):
            local = Path(spec["local_path"]).expanduser().resolve()
            data = local.read_bytes()
            if len(data) > spec.get("max_bytes", 256 * 1024 * 1024):
                raise PipelineError("Local document exceeds size limit")
            record.update(content_type=spec.get("content_type", ""), resolved_url=spec.get("url", ""), local_origin=str(local))
        else:
            data, metadata = retrieve(spec["url"], max_bytes=spec.get("max_bytes", 256 * 1024 * 1024))
            record.update(metadata)
        digest = hashlib.sha256(data).hexdigest()
        suffix = ".pdf" if data.startswith(b"%PDF") else (Path(urlparse(spec.get("url", "")).path).suffix or Path(spec.get("local_path", "")).suffix or ".html")
        if not re.fullmatch(r"\.[A-Za-z0-9]{1,8}", suffix):
            suffix = ".bin"
        cached = ws.path(f"cache/{digest}{suffix.lower()}")
        cached.parent.mkdir(parents=True, exist_ok=True)
        if cached.exists() and hashlib.sha256(cached.read_bytes()).hexdigest() != digest:
            cached = ws.path(f"cache/{digest}-{uuid4().hex}{suffix.lower()}")
        if not cached.exists():
            cached.write_bytes(data)
        record.update(sha256=digest, bytes=len(data), cached_path=str(cached.relative_to(ws.root)),
                      retrieved_at=now(), retrieval_status="downloaded")
        pages, detected_title, links = index_file(cached, record.get("content_type", ""))
        index = {"pages": pages, "links": links}
        base_digest = hashlib.sha256((dumps(index) + "\n").encode()).hexdigest()
        # Local inputs are re-read; retain OCR only if both bytes and native parsing
        # are unchanged. A new source or parser interpretation invalidates it.
        if existing and existing.get("ocr") and existing.get("sha256") == digest and existing.get("base_index_sha256") == base_digest:
            try:
                index = read_index(ws, existing)
                pages, links = index["pages"], index.get("links", [])
                record.update(ocr=existing["ocr"], base_index_sha256=base_digest)
            except (OSError, ValueError, KeyError, PipelineError):
                pass
        alerts = [{"page": p["page"], "excerpt": p["text"][max(0,m.start()-80):m.end()+180]} for p in pages for m in ALERT.finditer(p["text"])]
        index_path, index_digest = save_index(ws, digest, index)
        readable = any(p["text"].strip() and not p["needs_ocr"] for p in pages)
        extraction = "indexed" if readable else "ocr_required" if pages and any(p["needs_ocr"] for p in pages) else "no_usable_text"
        if record.get("content_type", "").startswith("text/html") and not readable:
            extraction = "dynamic_or_empty"
        record.update(sha256=digest, index_sha256=index_digest,
                      bytes=len(data), cached_path=str(cached.relative_to(ws.root)),
                      index_path=index_path, title=spec.get("title") or detected_title,
                      detected_title=detected_title, retrieved_at=now(), access_status="retrieved",
                      page_count=len(pages), ocr_required_pages=[p["page"] for p in pages if p["needs_ocr"]],
                      instruction_alerts=alerts, extraction_status="quarantined" if alerts else extraction)
        record["snapshot_id"] = stable_id("snapshot", sid, spec.get("url"), spec.get("local_path"), digest, index_digest)
        if alerts:
            LOG.warning("Source instruction/AI-use alert in %s: %s", sid, alerts[:3])
            ws.task("source_instruction_alert", "Read source restriction before using this content", source_id=sid, details=alerts)
        if record["ocr_required_pages"]:
            ws.task("ocr_needed", "Scanned pages require OCR and visual source checking", source_id=sid, pages=record["ocr_required_pages"])
        if extraction in {"no_usable_text", "dynamic_or_empty"} and spec.get("format_kind") != "dataset":
            ws.task("source_text_gap", "Download succeeded but a format-specific reader or dynamic-page connector is required", source_id=sid)
    except Exception as exc:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None) or record.get("http_status")
        record.update(access_status="unavailable", http_status=status,
                      failure_kind="access_blocked" if status in {401, 403, 429} else "not_found" if status == 404 else "retrieval_or_index_error",
                      error=f"{type(exc).__name__}: {exc}")
        ws.task("source_access", "Retrieve original source or record a bounded access gap", source_id=sid, url=spec.get("url"), blocker=record["error"])
    versions = ws.read("source_attempts")
    versions.append(record.copy())
    ws.write("source_attempts", versions)
    # A failed refresh cannot erase a previously retrieved snapshot.
    current = record if record["access_status"] == "retrieved" or not existing else {
        **existing, "last_attempt_status": record["access_status"], "last_attempt_error": record.get("error"),
        "last_attempt_at": record["attempted_at"], "last_attempt_id": record["attempt_id"]}
    ws.write("sources", [r for r in records if r["source_id"] != sid] + [current])
    ws.audit("source_attempt", {"source_id": sid, "access_status": record["access_status"], "sha256": record.get("sha256"), "error": record.get("error")})
    return record


def search_pages(ws: Workspace, source_id: str, terms: list[str]) -> list[dict]:
    source = next((s for s in ws.read("sources") if s["source_id"] == source_id), None)
    if not source or source.get("access_status") != "retrieved":
        return []
    if source.get("extraction_status") == "quarantined":
        raise PipelineError("Source quarantined pending instruction/restriction review")
    pages = read_index(ws, source)["pages"]
    return [{"source_id": source_id, "page": p["page"], "locator": p["locator"], "terms": [t for t in terms if t.casefold() in p["text"].casefold()], "text": p["text"]}
            for p in pages if any(t.casefold() in p["text"].casefold() for t in terms)]
