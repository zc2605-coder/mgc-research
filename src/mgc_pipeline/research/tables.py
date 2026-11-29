"""Opt-in, immutable table indexes. No OCR, merged-cell filling or fact creation."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import logging

from ..errors import PipelineError
from ..models import stable_id
from .sources import ALERT, read_index, save_index

VERSION = "table-index/1"
MAX_CELLS = 5000
MAX_TABLES = 20


def indexed_table(rows, *, page, number, method, bbox=None, caption="", ambiguous=False):
    """Offsets refer to this serialized table, never to native PDF page text."""
    cells, text = [], ""
    for ri, row in enumerate(rows, 1):
        line = []
        for ci, item in enumerate(row, 1):
            if ci > 1:
                text += "\t"
            cell = dict(item) if item is not None else {"text": "", "missing_geometry": True}
            cell.update(row=ri, column=ci, char_start=len(text))
            text += cell["text"]
            cell["char_end"] = len(text)
            line.append(cell)
        cells.append(line)
        text += "\n"
    regular = bool(cells) and len({len(r) for r in cells}) == 1
    ambiguous = ambiguous or not regular or any(c.get("missing_geometry") for r in cells for c in r)
    digest = hashlib.sha256(text.encode()).hexdigest()
    return {"table_id": stable_id("table", VERSION, page, number, method, bbox, cells),
            "table_number": number, "page": page, "method": method, "bbox": bbox,
            "caption": caption, "rows": cells, "text": text, "text_sha256": digest,
            "structure_status": "ambiguous_requires_review" if ambiguous else "rectangular_candidate",
            "coordinate_system": "PDF points from top left (x0, top, x1, bottom)" if bbox else None}


def html_tables(data):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(data, "html.parser")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    tables, issues = [], []
    for n, tag in enumerate(soup.find_all("table"), 1):
        if n > MAX_TABLES:
            issues.append("table_count_limit")
            break
        rows, ambiguous = [], bool(tag.find("table")) or bool(tag.find_parent("table"))
        count = 0
        for tr in tag.find_all("tr"):
            if tr.find_parent("table") is not tag:
                continue
            row = []
            for c in tr.find_all(["td", "th"], recursive=False):
                ambiguous |= str(c.get("rowspan", "1")) != "1" or str(c.get("colspan", "1")) != "1"
                row.append({"text": c.get_text(" ", strip=True), "html_header": c.name == "th"})
            if row:
                rows.append(row)
                count += len(row)
            if count > MAX_CELLS:
                break
        if count > MAX_CELLS:
            issues.append("table_cell_limit")
            continue
        caption = tag.find("caption", recursive=False)
        tables.append(indexed_table(rows, page=1, number=n, method="html_dom",
                                    caption=caption.get_text(" ", strip=True) if caption else "", ambiguous=ambiguous))
    return tables, issues


def enrich_tables(ws, source, page_numbers):
    """Derive a query snapshot from verified cached bytes; never fetch or replace A's index."""
    index = deepcopy(read_index(ws, source))
    selected = set(page_numbers)
    available = {p["page"] for p in index["pages"]}
    if not selected <= available:
        raise PipelineError("table_pages includes pages absent from the indexed document")
    if source.get("instruction_alerts") or source.get("extraction_status") == "quarantined":
        return source
    cached = ws.path(source["cached_path"])
    data = cached.read_bytes()
    metadata = {"version": VERSION, "pages": sorted(selected), "parent_index_sha256": source["index_sha256"],
                "status": "indexed", "source_verified": False}
    if data.startswith(b"%PDF"):
        try:
            import pdfplumber
        except ImportError as exc:
            raise PipelineError("PDF table indexing requires pip install 'mgc-pipeline[tables]'") from exc
        metadata["engine_version"] = pdfplumber.__version__
        settings = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
        metadata["settings"] = settings
        with pdfplumber.open(cached, pages=sorted(selected)) as pdf:
            by_page = {p.page_number: p for p in pdf.pages}
            for p in index["pages"]:
                if p["page"] not in selected:
                    continue
                p["tables"], p["table_issues"] = [], []
                if p.get("needs_ocr") or p.get("method") == "ocr_tesseract":
                    p["table_issues"].append("scanned_table_requires_manual_review")
                    continue
                found = by_page[p["page"]].find_tables(settings)
                if len(found) > MAX_TABLES:
                    p["table_issues"].append("table_count_limit")
                for n, t in enumerate(found[:MAX_TABLES], 1):
                    if len(t.cells) > MAX_CELLS:
                        p["table_issues"].append("table_cell_limit")
                        continue
                    values = t.extract()
                    rows = [[{"text": value or "", "bbox": list(box)} if box else None
                             for value, box in zip(row, geometry.cells)] for row, geometry in zip(values, t.rows)]
                    p["tables"].append(indexed_table(rows, page=p["page"], number=n,
                                                     method="pdfplumber_lines", bbox=list(t.bbox)))
    elif "html" in source.get("content_type", "") or data.lstrip().lower().startswith((b"<html", b"<!doctype html")):
        metadata["engine_version"] = __import__("bs4").__version__
        for p in index["pages"]:
            if p["page"] in selected:
                p["tables"], p["table_issues"] = html_tables(data)
    else:
        raise PipelineError("Table indexing currently supports HTML and native-text PDF only")
    # Check derived cell text as well as native page text: parser readings can differ.
    alerts = [{"page": p["page"], "excerpt": text[max(0,m.start()-80):m.end()+180]}
              for p in index["pages"] for text in [p.get("text", ""), *(t["text"] for t in p.get("tables", []))]
              for m in ALERT.finditer(text)]
    index["table_index"] = metadata
    path, digest = save_index(ws, source["sha256"], index)
    result = {**source, "pages": index["pages"], "links": index.get("links", []),
              "index_path": path, "index_sha256": digest, "table_index": metadata,
              "parent_snapshot_id": source.get("snapshot_id"),
              "snapshot_id": stable_id("snapshot", source["source_id"], source.get("url"), source.get("local_path"), source["sha256"], digest),
              "source_verified": False, "review_state": "draft"}
    if alerts:
        result.update(instruction_alerts=alerts, extraction_status="quarantined")
        logging.getLogger(__name__).warning("Table source instruction/AI-use alert in %s: %s", source["source_id"], alerts[:3])
    return result
