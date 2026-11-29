"""Optional, bounded local OCR of retrieved PDFs; never changes original files.

Run explicitly with ``python -m mgc_pipeline.research.ocr``. Tesseract and
Poppler must be installed separately. No cloud service or network is used.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from ..errors import PipelineError
from ..models import dumps, stable_id
from .sources import ALERT, read_index, save_index
from .store import Workspace, atomic_json, now

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class OcrOptions:
    languages: str = "eng"
    max_pages: int = 20
    timeout: int = 90
    max_dimension: int = 3500
    tessdata_dir: Path | None = None

    def validate(self):
        if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", self.languages):
            raise PipelineError("OCR languages must be codes such as eng, fra, or fra+eng")
        if not 1 <= self.max_pages <= 200 or not 1 <= self.timeout <= 300:
            raise PipelineError("OCR max_pages must be 1-200 and timeout 1-300 seconds")
        if not 500 <= self.max_dimension <= 5000:
            raise PipelineError("OCR max_dimension must be 500-5000 pixels")
        if self.tessdata_dir and not self.tessdata_dir.is_dir():
            raise PipelineError("OCR tessdata directory does not exist")


def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    # Commands and executable names are application-controlled; no source text is
    # passed as an option or executed. Bound both rendering and recognition.
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=timeout, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if result.returncode:
        raise PipelineError(f"{Path(args[0]).name} failed: {result.stderr[-1500:]}")
    return result


class LocalOcrEngine:
    def __init__(self, options: OcrOptions):
        options.validate()
        self.options = options
        self.tesseract, self.renderer = shutil.which("tesseract"), shutil.which("pdftoppm")
        if not self.tesseract or not self.renderer:
            raise PipelineError("Optional OCR requires tesseract and pdftoppm (Poppler) on PATH; see docs/tasks/01_ocr.md")
        self.data_args = ["--tessdata-dir", str(options.tessdata_dir.resolve())] if options.tessdata_dir else []
        available = _run([self.tesseract, *self.data_args, "--list-langs"], 15).stdout
        missing = set(options.languages.split("+")) - set(available.splitlines()[1:])
        if missing:
            raise PipelineError("Missing Tesseract language models: " + ", ".join(sorted(missing)))
        version = _run([self.tesseract, "--version"], 15).stdout.splitlines()[0]
        render_info = _run([self.renderer, "-v"], 15)
        render_version = (render_info.stderr or render_info.stdout).splitlines()[0]
        model_dir = options.tessdata_dir
        if not model_dir:
            match = re.search(r'["\']([^"\']+)["\']', available.splitlines()[0])
            model_dir = Path(match.group(1)) if match else None
        hashes = {}
        for language in options.languages.split("+"):
            model = model_dir / (language + ".traineddata") if model_dir else None
            hashes[language] = hashlib.sha256(model.read_bytes()).hexdigest() if model and model.is_file() else None
        self.metadata = {"engine": "tesseract", "engine_version": version, "renderer_version": render_version,
                         "languages": options.languages, "language_model_sha256": hashes,
                         "max_dimension": options.max_dimension, "page_segmentation_mode": 3}

    def recognize(self, pdf: Path, page: int, directory: Path) -> dict:
        prefix = directory / "page"
        _run([self.renderer, "-f", str(page), "-l", str(page), "-singlefile", "-scale-to",
              str(self.options.max_dimension), "-png", str(pdf), str(prefix)], self.options.timeout)
        image = prefix.with_suffix(".png")
        output = directory / "recognized"
        # Explicit output switches also work with a custom traineddata directory
        # that does not contain Tesseract's named config files.
        _run([self.tesseract, str(image), str(output), *self.data_args, "-l", self.options.languages,
              "--psm", "3", "-c", "tessedit_create_txt=1", "-c", "tessedit_create_tsv=1"], self.options.timeout)
        text = output.with_suffix(".txt").read_text(encoding="utf-8")
        words, dimensions = [], {}
        with output.with_suffix(".tsv").open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE):
                if row["level"] == "1":
                    dimensions = {"image_width": int(row["width"]), "image_height": int(row["height"])}
                if row["level"] == "5" and row.get("text", "").strip():
                    words.append({"text": row["text"], "confidence": float(row["conf"]),
                                  **{k: int(row[k]) for k in ("left", "top", "width", "height")}})
        confidences = [w["confidence"] for w in words if w["confidence"] >= 0]
        return {"text": text, "image": image, "words": words, **dimensions,
                "mean_word_confidence": round(sum(confidences) / len(confidences), 2) if confidences else None}


def _page_artifact(ws: Workspace, image: Path) -> tuple[str, str]:
    data = image.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    path = f"ocr_images/{digest}.png"
    if ws.path(path).exists() and hashlib.sha256(ws.path(path).read_bytes()).hexdigest() != digest:
        path = f"ocr_images/{digest}-{uuid4().hex}.png"
    dest = ws.path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(data)
    return path, digest


def ocr_sources(workspace: Path, source_ids: list[str], *, options: OcrOptions | None = None) -> dict:
    """OCR only pages flagged as low-text, with a single budget across all sources.

    Fail preflight for changed/blocked/quarantined sources. Per-page failures stay
    visible and consume budget. Successful OCR creates a new index version and a
    visual-review task, never closes existing tasks or approves research.
    """
    options = options or OcrOptions()
    options.validate()
    if not source_ids:
        raise PipelineError("Select at least one source_id for OCR")
    ws = Workspace(workspace)
    ws.verify_audit(ws.read("audit"))
    saved = {s["source_id"]: s for s in ws.read("sources")}
    selected = []
    for sid in dict.fromkeys(source_ids):
        source = saved.get(sid)
        if not source or source.get("access_status") != "retrieved" or source.get("last_attempt_status"):
            raise PipelineError(f"OCR requires a current retrieved source: {sid}")
        if source.get("instruction_alerts") or source.get("extraction_status") == "quarantined":
            raise PipelineError(f"Source is quarantined; human restriction review required: {sid}")
        index = read_index(ws, source)
        if any(ALERT.search(p.get("text", "")) for p in index["pages"]):
            raise PipelineError(f"Source contains an instruction/restriction alert; inspect before OCR: {sid}")
        with ws.path(source["cached_path"]).open("rb") as stream:
            if stream.read(4) != b"%PDF":
                raise PipelineError(f"OCR accepts retrieved PDF sources only: {sid}")
        selected.append((source, index))
    needed = any(p.get("needs_ocr") for _, idx in selected for p in idx["pages"])
    engine = LocalOcrEngine(options) if needed else None
    attempted, extracted, failures = 0, 0, 0
    documents = []
    for source, old_index in selected:
        index = copy.deepcopy(old_index)
        changes = []
        for page in index["pages"]:
            if not page.get("needs_ocr") or attempted >= options.max_pages:
                continue
            attempted += 1
            LOG.info("OCR %s page %s (%s/%s)", source["source_id"], page["page"], attempted, options.max_pages)
            try:
                with tempfile.TemporaryDirectory(prefix="mgc-ocr-") as temp:
                    recognized = engine.recognize(ws.path(source["cached_path"]), page["page"], Path(temp))
                    image_path, image_hash = _page_artifact(ws, recognized.pop("image"))
                text = recognized.pop("text")
                usable = len(text.strip()) >= 25
                page.setdefault("native_text", page["text"])
                page["ocr"] = {**engine.metadata, **recognized, "image_path": image_path, "image_sha256": image_hash,
                               "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "recognized_at": now(),
                               "status": "text_extracted" if usable else "no_usable_text", "text": text,
                               "visual_review_required": True, "review_state": "draft", "source_verified": False}
                # Even short OCR text must be scanned for alerts, never discarded
                # before the restriction check.
                alerts = [{"page": page["page"], "excerpt": text[max(0, m.start()-80):m.end()+180]}
                          for m in ALERT.finditer(text)]
                if usable or alerts:
                    page.update(text=text, method="ocr_tesseract", needs_ocr=not usable,
                                locator=f"PDF page {page['page']} (OCR draft; visually check original)", needs_visual_review=True)
                if usable:
                    extracted += 1
                changes.append({"page": page["page"], "status": page["ocr"]["status"]})
                if alerts:
                    LOG.warning("OCR instruction/AI-use alert in %s: %s", source["source_id"], alerts)
                    ws.task("source_instruction_alert", "Read source restriction before using this content", source_id=source["source_id"], details=alerts)
                    break  # Do not process further pages of this source.
            except (OSError, ValueError, KeyError, PipelineError, subprocess.TimeoutExpired) as exc:
                failures += 1
                page["ocr"] = {**engine.metadata, "status": "failed", "error": f"{type(exc).__name__}: {exc}",
                               "attempted_at": now(), "visual_review_required": True}
                changes.append({"page": page["page"], "status": "failed", "error": page["ocr"]["error"]})
                ws.task("ocr_failed", "Inspect OCR failure and retry or transcribe manually", source_id=source["source_id"], details=changes)
        current = copy.deepcopy(source)
        current.update(source_verified=False, review_state="draft", researcher="", reviewer="", human_review="pending")
        if changes:
            index_path, digest = save_index(ws, source["sha256"], index)
            alerts = [{"page": p["page"], "excerpt": p["text"][max(0, m.start()-80):m.end()+180]}
                      for p in index["pages"] for m in ALERT.finditer(p["text"])]
            current.update(index_path=index_path, index_sha256=digest,
                           base_index_sha256=source.get("base_index_sha256", source["index_sha256"]),
                           parent_snapshot_id=source.get("snapshot_id"),
                           snapshot_id=stable_id("snapshot", source["source_id"], source.get("url"), source.get("local_path"), source["sha256"], digest),
                           attempt_id="attempt_" + uuid4().hex, attempt_kind="ocr", attempted_at=now(),
                           source_verified=False, review_state="draft", researcher="", reviewer="", human_review="pending",
                           instruction_alerts=alerts, ocr_required_pages=[p["page"] for p in index["pages"] if p.get("needs_ocr")],
                           ocr={"engine": engine.metadata, "last_run_pages": changes,
                                "text_pages": [p["page"] for p in index["pages"] if p.get("method") == "ocr_tesseract"],
                                "visual_review_required": True})
            current["extraction_status"] = "quarantined" if alerts else "indexed" if any(
                p.get("text", "").strip() and not p.get("needs_ocr") for p in index["pages"]) else "ocr_required"
            ws.write("source_attempts", [*ws.read("source_attempts"), current])
            records = ws.read("sources")
            ws.write("sources", [r for r in records if r["source_id"] != source["source_id"]] + [current])
            ws.task("ocr_visual_review", "Compare OCR with original PDF pages; check names, numbers and clauses",
                    source_id=source["source_id"], claim_id=current["snapshot_id"],
                    pages=[p["page"] for p in changes if p["status"] == "text_extracted"])
            ws.audit("source_ocr", {"source_id": source["source_id"], "parent_snapshot_id": source.get("snapshot_id"),
                                    "snapshot_id": current["snapshot_id"], "changes": changes, "source_verified": False})
        documents.append({**current, "pages": index["pages"], "links": index.get("links", [])})
    remaining = sum(len(d.get("ocr_required_pages", [])) for d in documents)
    return {"schema_version": "source-ocr/1", "created_at": now(), "network_requested": False,
            "review_state": "draft", "source_verified": False, "claims_created": 0,
            "pages_attempted": attempted, "pages_extracted": extracted, "pages_failed": failures,
            "pages_still_needing_ocr": remaining, "page_budget": options.max_pages,
            "documents": documents, "tasks": ws.read("tasks"),
            "limitations": "OCR text can contain errors. Confidence is a recognition score, not evidence accuracy. Human visual/source review is required."}


def save_ocr(result: dict, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(output / "documents.json", result["documents"])
    atomic_json(output / "tasks.json", result["tasks"])
    manifest = {k: v for k, v in result.items() if k not in {"documents", "tasks"}}
    atomic_json(output / "manifest.json", manifest)
    lines = ["# Local OCR report", "", "All extracted text is draft material requiring visual review.", "",
             f"Pages attempted: {result['pages_attempted']}. Text extracted: {result['pages_extracted']}. Failures: {result['pages_failed']}. Still needing OCR: {result['pages_still_needing_ocr']}.", "",
             "| Source | OCR text pages | Remaining low-text pages | Status |", "|---|---|---|---|"]
    for doc in result["documents"]:
        lines.append(f"| {doc['source_id']} | {doc.get('ocr', {}).get('text_pages', [])} | {doc.get('ocr_required_pages', [])} | {doc.get('extraction_status')} |")
    lines += ["", "Original PDFs and earlier indexes are preserved. Existing research tasks are never automatically closed.", "",
              "The same catalogue and workspace now expose the derived text to offline location searches.", "", result["limitations"]]
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"directory": str(output.resolve()), **manifest}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Optional local PDF OCR; drafts only, no network")
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--source-id", action="append", required=True, help="Repeat to select several retrieved PDFs")
    parser.add_argument("--output", required=True, type=Path, help="New directory")
    parser.add_argument("--languages", default="eng")
    parser.add_argument("--tessdata-dir", type=Path)
    parser.add_argument("--max-pages", type=int, default=20, help="Total page budget across selected sources")
    parser.add_argument("--timeout", type=int, default=90, help="Maximum seconds per rendering or recognition subprocess")
    parser.add_argument("--max-dimension", type=int, default=3500, help="Maximum rendered page side in pixels")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.output.exists():
            raise PipelineError("Output directory exists; choose a new run directory")
        result = ocr_sources(args.workspace, args.source_id, options=OcrOptions(
            languages=args.languages, max_pages=args.max_pages, timeout=args.timeout,
            max_dimension=args.max_dimension, tessdata_dir=args.tessdata_dir))
        print(dumps(save_ocr(result, args.output)))
        return 0
    except (OSError, ValueError, KeyError, PipelineError, subprocess.TimeoutExpired) as exc:
        logging.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
