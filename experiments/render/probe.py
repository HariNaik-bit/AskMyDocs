"""Compare embedding retrieval and measure process-tree memory with synthetic PDFs."""
from time import perf_counter

BOOT_STARTED = perf_counter()

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from threading import Event, Lock, Thread

import numpy as np
import pymupdf

from app.core.config import Settings
from app.rag.index import SentenceEncoder, VectorIndex, split_structured_pages
from app.rag.retrieval import retrieve
from app.schemas.workspace import AskRequest
from app.services.layout import extract_structured_pages
from app.services.workspace import RagEngine
from evaluation import holdout51
from evaluation.dataset import CASES, DOCUMENTS
from evaluation.metrics import matched_evidence, retrieval_metrics, score
from evaluation.runner import EvidenceMock, build_indexes, strategy


class OnnxEncoder:
    def __init__(self):
        self.session = None
        self.lock = Lock()

    def encode(self, texts):
        with self.lock:
            if self.session is None:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                self.tokenizer = Tokenizer.from_file("/opt/minilm/tokenizer.json")
                self.tokenizer.enable_truncation(max_length=256)
                self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
                options = ort.SessionOptions()
                options.intra_op_num_threads = options.inter_op_num_threads = 1
                self.session = ort.InferenceSession(os.environ["ONNX_GRAPH"], options,
                                                    providers=["CPUExecutionProvider"])
            vectors = []
            for offset in range(0, len(texts), 16):
                rows = self.tokenizer.encode_batch(texts[offset:offset + 16])
                feed = {
                    "input_ids": np.asarray([row.ids for row in rows], dtype=np.int64),
                    "attention_mask": np.asarray([row.attention_mask for row in rows], dtype=np.int64),
                    "token_type_ids": np.asarray([row.type_ids for row in rows], dtype=np.int64),
                }
                tokens = self.session.run(None, {item.name: feed[item.name] for item in self.session.get_inputs()})[0]
                mask = feed["attention_mask"][..., None]
                pooled = (tokens * mask.astype(np.float32)).sum(axis=1, dtype=np.float32)
                pooled /= mask.sum(axis=1).astype(np.float32)
                lengths = np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
                vectors.append(np.asarray(pooled / lengths, dtype=np.float32))
            return np.concatenate(vectors)


def cgroup(field):
    return round(int(Path("/sys/fs/cgroup", field).read_text()) / 2**20, 2)


def memory_events():
    return {name: int(value) for name, value in (
        line.split() for line in Path("/sys/fs/cgroup/memory.events").read_text().splitlines()
    )}


def ocr_peak(stop, peak):
    while not stop.wait(.025):
        for path in Path("/proc").glob("[0-9]*/status"):
            try:
                lines = path.read_text().splitlines()
                if lines[0].split()[-1] == "tesseract":
                    rss = next(int(line.split()[1]) for line in lines if line.startswith("VmRSS:"))
                    peak[0] = max(peak[0], rss)
            except (OSError, StopIteration):
                continue


def raster_pdf():
    with pymupdf.open() as source, pymupdf.open() as result:
        native = source.new_page()
        for index in range(16):
            native.insert_text((45, 75 + index * 32), "Synthetic OCR memory check. The observatory opens at nine.", fontsize=13)
        png = native.get_pixmap(dpi=180, colorspace=pymupdf.csGRAY).tobytes("png")
        for _ in range(12):
            page = result.new_page()
            page.insert_image(page.rect, stream=png)
        return result.tobytes(deflate=True)


def run_ocr(content, engine):
    settings = engine.settings
    started = perf_counter()
    report = []
    blocks = extract_structured_pages(content, settings.max_pdf_pages, ocr_settings=settings, ocr_report=report)
    ocr_s = perf_counter() - started
    chunks = split_structured_pages(blocks, settings.chunk_size, settings.chunk_overlap)
    index = VectorIndex(chunks, engine.encoder.encode([chunk.text for chunk in chunks])) if chunks else None
    return {"pages": len(blocks), "recognized": sum(item["status"].startswith("recognized") for item in report),
            "statuses": [item["status"] for item in report], "ocr_s": round(ocr_s, 2),
            "indexing_s": round(perf_counter() - started, 2), "indexed_chunks": len(index.chunks) if index else 0}


def quality(engine):
    results = {}
    for name, cases, fixtures, raster in (
        ("phase5", CASES, DOCUMENTS, ()), ("holdout51", holdout51.CASES, holdout51.DOCUMENTS, holdout51.RASTER),
    ):
        docs, _ = build_indexes(engine.settings, engine.encoder, fixtures, raster)
        rows = {}
        for case in cases:
            missing = [doc for doc in case.docs if doc not in docs]
            if missing:
                rows[case.id] = {"state": "unavailable_fixture", "missing": missing}
                continue
            selected = [docs[doc] for doc in case.docs]
            request = AskRequest(question=case.question, previous_questions=list(case.previous),
                                 tool="comparison" if case.tool == "comparison" else "auto")
            ranked = strategy(engine, request, selected)
            retrieval_started = perf_counter()
            retrieved = retrieve(engine.settings, engine._embed, request.question, request.previous_questions, selected)
            retrieval_ms = (perf_counter() - retrieval_started) * 1000
            engine.generator.case = case
            answer = engine.answer_for_documents(request, selected)
            row = score(case, answer, {doc.info.id: doc for doc in selected})
            rows[case.id] = {
                "semantic": retrieval_metrics(case, ranked["semantic"], 5),
                "hybrid": retrieval_metrics(case, ranked["hybrid"], 5),
                "covered": sorted(matched_evidence(case, ranked["hybrid"])),
                "classification": row["classification"], "credit": row["credit"],
                "provenance": row["provenance"], "citations": row["cited"],
                "correct_citations": row["correct_citations"], "abstention": answer.support == "insufficient",
                "retrieval_ms": round(retrieval_ms, 3), "search_hits": len(retrieved.hits),
            }
        results[name] = rows
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quality", action="store_true")
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    settings = Settings(_env_file=None)
    encoder = (OnnxEncoder() if os.getenv("ONNX_GRAPH")
               else SentenceEncoder(settings.embedding_model, os.environ["EMBEDDING_REVISION"]))
    engine = RagEngine(settings, EvidenceMock(), encoder)
    from app.main import create_app
    from fastapi.testclient import TestClient
    app = create_app(settings, encoder=encoder, generator=engine.generator)
    with TestClient(app) as client:
        startup = client.get("/health")
    assert startup.status_code == 200
    print(json.dumps({"stage": "app_import_idle", "wall_s": round(perf_counter() - BOOT_STARTED, 2),
                      "memory_max_mib": cgroup("memory.max"), "cpu_max": Path("/sys/fs/cgroup/cpu.max").read_text().strip(),
                      "current_mib": cgroup("memory.current"), "peak_mib": cgroup("memory.peak")}))
    started = perf_counter()
    sample = encoder.encode(["The observatory opens at nine."])
    assert sample.shape == (1, 384) and np.isfinite(sample).all()
    norm = float(np.linalg.norm(sample[0]))
    if os.getenv("ONNX_GRAPH"):
        assert abs(norm - 1) < 1e-5
    print(json.dumps({"stage": "warm_encoder", "wall_s": round(perf_counter() - started, 2),
                      "dimension": sample.shape[1], "vector_norm": norm,
                      "current_mib": cgroup("memory.current"), "peak_mib": cgroup("memory.peak")}))
    data = raster_pdf()
    stop, peak = Event(), [0]
    monitor = Thread(target=ocr_peak, args=(stop, peak), daemon=True)
    monitor.start()
    started = perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(lambda _: run_ocr(data, engine), range(args.workers)))
    finally:
        stop.set()
        monitor.join()
    print(json.dumps({"stage": "warm_ocr", "workers": args.workers, "wall_s": round(perf_counter() - started, 2),
                      "pdf_bytes": len(data), "tesseract_sampled_peak_mib": round(peak[0] / 1024, 2),
                      "current_mib": cgroup("memory.current"), "peak_mib": cgroup("memory.peak"),
                      "events": memory_events(), "incomplete_documents": sum(
                          item["recognized"] != 12 for item in results), "results": results}))
    with TestClient(app) as client:
        statuses = [client.get("/health").status_code for _ in range(3)]
    print(json.dumps({"stage": "http_smoke", "attempts": 4, "failures": sum(
        status != 200 for status in [startup.status_code, *statuses])}))
    if args.quality:
        rows = quality(engine)
        print(json.dumps({"stage": "quality", "peak_mib": cgroup("memory.peak"),
                          "events": memory_events(), "cases": rows}))
    if not all(item["recognized"] == item["pages"] == 12 for item in results):
        raise SystemExit("OCR did not recognize every page")


if __name__ == "__main__":
    main()
