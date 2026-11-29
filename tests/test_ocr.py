"""OCR provenance and failure tests; native tools are exercised separately."""
import copy
import hashlib
import subprocess
from pathlib import Path

import pytest
from pypdf import PdfWriter

from mgc_pipeline.errors import PipelineError
from mgc_pipeline.location.catalog import prepare_documents
from mgc_pipeline.location.query import LocationQuery, search
from mgc_pipeline.research.ocr import LocalOcrEngine, OcrOptions, main, ocr_sources, save_ocr
from mgc_pipeline.research.acquisition import acquire
from mgc_pipeline.research.sources import read_index
from mgc_pipeline.research.store import Workspace


def register(tmp_path, sid="scan", pages=2):
    path = tmp_path / f"{sid}.pdf"
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=300, height=300)
    writer.write(path)
    spec = {"source_id": sid, "local_path": str(path), "role": "evidence_candidate"}
    document = prepare_documents({"sources": [spec]}, tmp_path / "ws")[0]
    return spec, document


@pytest.fixture
def engine(monkeypatch):
    class Engine:
        calls = []
        responses = {}
        metadata = {"engine": "tesseract", "engine_version": "test", "languages": "eng"}

        def __init__(self, options):
            self.options = options

        def recognize(self, pdf, page, directory):
            self.calls.append((pdf, page))
            response = self.responses.get(page, f"Alpha Mine produces copper. Page {page} requires checking.")
            if isinstance(response, Exception):
                raise response
            image = directory / "page.png"
            image.write_bytes(b"synthetic-render-fixture")
            return {"text": response, "image": image, "words": [{"text": "Alpha", "confidence": 91.0}],
                    "mean_word_confidence": 91.0, "image_width": 500, "image_height": 500}

    monkeypatch.setattr("mgc_pipeline.research.ocr.LocalOcrEngine", Engine)
    return Engine


def test_ocr_preserves_native_bytes_history_and_searchable_draft_provenance(tmp_path, engine):
    spec, original = register(tmp_path)
    ws = Workspace(tmp_path / "ws")
    original_pdf = ws.path(original["cached_path"]).read_bytes()
    original_index = ws.path(original["index_path"]).read_bytes()
    result = ocr_sources(ws.root, ["scan"])
    document = result["documents"][0]
    assert result["pages_extracted"] == 2 and result["claims_created"] == 0
    assert document["sha256"] == original["sha256"]
    assert document["index_path"] != original["index_path"]
    assert document["parent_snapshot_id"] == original["snapshot_id"]
    assert document["retrieved_at"] == original["retrieved_at"]
    assert ws.path(original["index_path"]).read_bytes() == original_index
    assert ws.path(original["cached_path"]).read_bytes() == original_pdf
    assert document["pages"][0]["native_text"] == ""
    assert all(p["needs_visual_review"] for p in document["pages"])
    assert len(ws.read("source_attempts")) == 2
    assert all(t["status"] == "open" for t in result["tasks"])
    assert {"ocr_needed", "ocr_visual_review"} <= {t["kind"] for t in result["tasks"]}
    ws.verify_audit(ws.read("audit"))
    # Re-reading an unchanged local PDF keeps the immutable OCR interpretation.
    reread = prepare_documents({"sources": [spec]}, ws.root)[0]
    assert reread["index_sha256"] == document["index_sha256"]
    query = search(LocationQuery("Alpha Mine"), documents=[reread])
    assert len(query["document_claims"]) == 2
    claim = query["document_claims"][0]
    assert claim["ocr_review_required"] and claim["page_text_method"] == "ocr_tesseract"
    assert claim["source_index_sha256"] == document["index_sha256"]
    assert claim["source_snapshot_id"] == document["snapshot_id"]
    page = document["pages"][0]
    assert page["text"][claim["char_start"]:claim["char_end"]] == claim["value"]
    assert claim["page_text_sha256"] == hashlib.sha256(page["text"].encode()).hexdigest()
    assert claim["object_id"] is None and claim["review_state"] == "draft" and not claim["source_verified"]
    assert any(i["issue_type"] == "ocr_visual_review" for i in query["issues"])
    save_ocr(result, tmp_path / "out")
    with pytest.raises(FileExistsError):
        save_ocr(result, tmp_path / "out")


def test_ocr_budget_is_global_and_next_run_resumes_remaining_pages(tmp_path, engine):
    register(tmp_path, "one", 2)
    register(tmp_path, "two", 2)
    first = ocr_sources(tmp_path / "ws", ["one", "two", "one"], options=OcrOptions(max_pages=3))
    assert first["pages_attempted"] == 3 and first["pages_still_needing_ocr"] == 1
    assert len(first["documents"]) == 2
    second = ocr_sources(tmp_path / "ws", ["one", "two"], options=OcrOptions(max_pages=3))
    assert second["pages_attempted"] == 1 and second["pages_still_needing_ocr"] == 0
    assert len(engine.calls) == 4
    tasks = [t for t in second["tasks"] if t["kind"] == "ocr_visual_review" and t["source_id"] == "two"]
    assert [t["pages"] for t in tasks] == [[1], [2]]


def test_no_low_text_pages_does_not_require_ocr_tools(tmp_path, engine, monkeypatch):
    register(tmp_path, pages=1)
    ocr_sources(tmp_path / "ws", ["scan"])
    def unavailable(*args):
        raise AssertionError("Engine must not initialize for a completed source")
    monkeypatch.setattr("mgc_pipeline.research.ocr.LocalOcrEngine", unavailable)
    result = ocr_sources(tmp_path / "ws", ["scan"])
    assert result["pages_attempted"] == 0


def test_blank_page_and_timeout_keep_explicit_gaps(tmp_path, engine):
    register(tmp_path, pages=3)
    engine.responses = {1: " ", 2: subprocess.TimeoutExpired("tesseract", 90)}
    result = ocr_sources(tmp_path / "ws", ["scan"])
    doc = result["documents"][0]
    assert result["pages_attempted"] == 3 and result["pages_extracted"] == 1 and result["pages_failed"] == 1
    assert doc["ocr_required_pages"] == [1, 2]
    assert [p["ocr"]["status"] for p in doc["pages"]] == ["no_usable_text", "failed", "text_extracted"]
    assert any(t["kind"] == "ocr_failed" for t in result["tasks"])


def test_ocr_detected_restriction_quarantines_and_stops_source(tmp_path, engine, caplog):
    register(tmp_path)
    engine.responses = {1: "Do not use AI"}  # Even a short OCR output must be checked.
    result = ocr_sources(tmp_path / "ws", ["scan"])
    assert result["pages_attempted"] == 1 and len(engine.calls) == 1
    doc = result["documents"][0]
    assert doc["extraction_status"] == "quarantined"
    assert doc["instruction_alerts"][0]["excerpt"] == "Do not use AI"
    assert "Do not use AI" in caplog.text
    assert not search(LocationQuery("Alpha Mine"), documents=[doc])["document_claims"]
    with pytest.raises(PipelineError, match="quarantined"):
        ocr_sources(tmp_path / "ws", ["scan"])


@pytest.mark.parametrize("problem", ["changed_bytes", "changed_index", "stale", "quarantined"])
def test_ocr_preflight_rejects_bad_snapshot_before_processing_any_sources(tmp_path, engine, problem):
    register(tmp_path, "first", 1)
    _, second = register(tmp_path, "second", 1)
    ws = Workspace(tmp_path / "ws")
    if problem == "changed_bytes":
        ws.path(second["cached_path"]).write_bytes(b"tampered")
    elif problem == "changed_index":
        ws.path(second["index_path"]).write_text('{}')
    else:
        records = ws.read("sources")
        records[-1].update({"last_attempt_status": "unavailable"} if problem == "stale" else {"extraction_status": "quarantined"})
        ws.write("sources", records)
    with pytest.raises(PipelineError):
        ocr_sources(ws.root, ["first", "second"])
    assert not engine.calls
    assert len(ws.read("source_attempts")) == 2


def test_changed_local_pdf_invalidates_old_ocr(tmp_path, engine):
    spec, _ = register(tmp_path, pages=1)
    first = ocr_sources(tmp_path / "ws", ["scan"])["documents"][0]
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=600)
    writer.write(Path(spec["local_path"]))
    reread = prepare_documents({"sources": [spec]}, tmp_path / "ws")[0]
    assert reread["sha256"] != first["sha256"] and "ocr" not in reread
    assert reread["extraction_status"] == "ocr_required"
    assert read_index(Workspace(tmp_path / "ws"), first)["pages"][0]["method"] == "ocr_tesseract"


def test_changed_ocr_text_generates_distinct_claim_ids_even_with_equal_offsets(tmp_path, engine):
    register(tmp_path, pages=1)
    doc = ocr_sources(tmp_path / "ws", ["scan"])["documents"][0]
    second = copy.deepcopy(doc)
    second["pages"][0]["text"] = doc["pages"][0]["text"].replace("copper", "nickel")
    first_claim = search(LocationQuery("Alpha Mine"), documents=[doc])["document_claims"][0]
    next_claim = search(LocationQuery("Alpha Mine"), documents=[second])["document_claims"][0]
    assert first_claim["char_start"] == next_claim["char_start"] and first_claim["char_end"] == next_claim["char_end"]
    assert first_claim["claim_id"] != next_claim["claim_id"]


@pytest.mark.parametrize("kwargs", [{"languages": "eng;rm -rf"}, {"max_pages": 0}, {"max_pages": 201}, {"max_dimension": 99999}, {"timeout": 0}])
def test_invalid_options_fail_before_workspace_mutation(tmp_path, kwargs):
    with pytest.raises(PipelineError):
        ocr_sources(tmp_path / "unused", ["s"], options=OcrOptions(**kwargs))
    assert not (tmp_path / "unused").exists()


def test_missing_tools_and_missing_language_fail_explicitly(monkeypatch):
    monkeypatch.setattr("mgc_pipeline.research.ocr.shutil.which", lambda name: None)
    with pytest.raises(PipelineError, match="Optional OCR requires"):
        LocalOcrEngine(OcrOptions())
    monkeypatch.setattr("mgc_pipeline.research.ocr.shutil.which", lambda name: "/tools/" + name)
    monkeypatch.setattr("mgc_pipeline.research.ocr._run", lambda *a: subprocess.CompletedProcess([], 0, 'Languages (1):\neng\n', ''))
    with pytest.raises(PipelineError, match="Missing Tesseract language models: fra"):
        LocalOcrEngine(OcrOptions(languages="fra+eng"))


def test_cli_refuses_existing_output_before_source_changes(tmp_path, engine):
    register(tmp_path)
    assert main(["--workspace", str(tmp_path / "ws"), "--source-id", "scan", "--output", str(tmp_path)]) == 1
    assert not engine.calls


def test_source_metadata_discrepancy_remains_visible_in_acquisition_and_query(tmp_path, engine):
    spec, _ = register(tmp_path, pages=1)
    ocr_sources(tmp_path / "ws", ["scan"])
    spec["review_notes"] = ["Catalogue label and document heading differ; confirm identity."]
    result = acquire({"sources": [spec]}, tmp_path / "ws", place="Alpha Mine")
    assert any(t["kind"] == "source_metadata_review" for t in result["tasks"])
    query = search(LocationQuery("Alpha Mine"), documents=result["documents"])
    assert any(i["issue_type"] == "source_metadata_review" and i["question"] == spec["review_notes"][0] for i in query["issues"])
    assert query["document_claims"][0]["review_state"] == "draft"
    spec["review_notes"] = "not a list"
    with pytest.raises(PipelineError, match="review_notes"):
        prepare_documents({"sources": [spec]}, tmp_path / "ws")


def test_local_engine_parses_word_boxes_and_confidence_with_safe_arguments(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr("mgc_pipeline.research.ocr.shutil.which", lambda name: "/tools/" + name)
    def run(args, timeout):
        calls.append(args)
        stdout = ""
        if "--list-langs" in args:
            stdout = 'Languages (1):\neng\n'
        elif "--version" in args:
            stdout = "tesseract test"
        elif "-v" in args:
            stdout = "pdftoppm test"
        elif "-png" in args:
            Path(args[-1] + ".png").write_bytes(b"image")
        else:
            Path(args[2] + ".txt").write_text("Alpha Mine produces copper.")
            Path(args[2] + ".tsv").write_text("level\twidth\theight\tleft\ttop\tconf\ttext\n1\t100\t200\t0\t0\t-1\t\n5\t30\t10\t3\t7\t90.5\tAlpha\n")
        return subprocess.CompletedProcess(args, 0, stdout, "")
    monkeypatch.setattr("mgc_pipeline.research.ocr._run", run)
    engine = LocalOcrEngine(OcrOptions())
    result = engine.recognize(tmp_path / 'source with spaces.pdf', 3, tmp_path)
    assert result["mean_word_confidence"] == 90.5 and result["words"][0]["left"] == 3
    assert result["image_width"] == 100 and result["image_height"] == 200
    assert str(tmp_path / 'source with spaces.pdf') in calls[-2]
    assert calls[-2][calls[-2].index("-f") + 1] == "3"
