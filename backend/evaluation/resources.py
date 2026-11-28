"""Measure single-process Windows working set during synthetic backend operations."""
import argparse
from ctypes import Structure, WinDLL, byref, c_size_t, c_void_p, get_last_error, sizeof
from ctypes.wintypes import DWORD, HANDLE
import json
from pathlib import Path
from time import perf_counter, process_time


class MemoryCounters(Structure):
    _fields_ = [("size", DWORD), ("faults", DWORD),
                *((field, c_size_t) for field in ("peak", "current", "peak_paged", "paged",
                                                   "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile"))]


def working_set():
    kernel = WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = HANDLE
    psapi = WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = (HANDLE, c_void_p, DWORD)
    counters = MemoryCounters()
    counters.size = sizeof(counters)
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), byref(counters), counters.size):
        raise OSError(get_last_error(), "GetProcessMemoryInfo failed")
    return dict(working_set_bytes=counters.current, cumulative_peak_bytes=counters.peak)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    results = []

    def record(stage, operation):
        start, cpu = perf_counter(), process_time()
        output = operation()
        results.append(dict(stage=stage, wall_seconds=perf_counter() - start,
                            cpu_seconds=process_time() - cpu, **working_set()))
        return output

    def initialize():
        from app.core.config import Settings
        from app.main import create_app
        from app.rag.index import SentenceEncoder
        settings = Settings()
        encoder = SentenceEncoder(settings.embedding_model)
        return settings, encoder, create_app(settings, encoder=encoder)

    settings, encoder, app = record("app creation and imports", initialize)
    from app.rag.index import VectorIndex, split_structured_pages
    from app.rag.tools import summary_batches
    from app.services.layout import extract_structured_pages
    from evaluation.fixtures import pdf_bytes
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        response = record("idle after startup and health", lambda: client.get("/health"))
        response.raise_for_status()

    data = pdf_bytes("mixed")
    extracted = record("structured extraction and OCR", lambda: extract_structured_pages(
        data, 100, ocr_settings=settings))
    chunks = split_structured_pages(extracted, settings.chunk_size, settings.chunk_overlap)
    texts = [chunk.text for chunk in chunks]
    matrix = record("cold embeddings", lambda: encoder.encode(texts))
    record("warm embeddings", lambda: encoder.encode(texts))
    index = record("FAISS build", lambda: VectorIndex(chunks, matrix))
    record("summary planning", lambda: summary_batches(settings, [(SimpleNamespace(id="fixture"), c)
                                                                  for c in index.chunks]))

    def concurrent_embeddings():
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(encoder.encode, [texts, texts]))

    record("two concurrent embedding calls", concurrent_embeddings)
    args.out.write_text(json.dumps({"stages": results, "pdf_bytes": len(data),
                                    "vector_payload_bytes": matrix.nbytes,
                                    "chunks": len(chunks)}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
