"""Opt-in, bounded in-process benchmark against the isolated PostgreSQL fixture."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter, process_time

import pytest

from evaluation.metrics import latency
from test_phase3_postgres import app, client, login, settings, signup, test_url, upload


@pytest.mark.skipif(not os.getenv("ASKMYDOCS_LOAD_REPORT"), reason="opt-in benchmark")
def test_local_load(client, generator):
    email, registered = signup(client)
    assert registered.status_code == 201
    auth = login(client, email)
    uploaded = upload(client, auth)
    assert uploaded.status_code == 201
    document_id = uploaded.json()["id"]
    work = [
        ("GET", "/health", None),
        ("GET", "/api/auth/me", None),
        ("GET", "/api/documents", None),
        ("GET", "/api/conversations", None),
        ("POST", "/api/documents/search", {"query": "observatory", "document_ids": [document_id]}),
        ("GET", f"/api/documents/{document_id}/preview?page=2", None),
        ("POST", "/api/chat/ask", {"question": "When does the observatory open?", "document_ids": [document_id]}),
    ]

    def request(index):
        method, path, payload = work[index % len(work)]
        start = perf_counter()
        result = client.request(method, path, headers=auth, json=payload)
        return path, result.status_code, (perf_counter() - start) * 1000

    runs = []
    for concurrency in (1, 5, 10, 20):
        start, cpu_start = perf_counter(), process_time()
        with ThreadPoolExecutor(max_workers=concurrency) as workers:
            results = list(workers.map(request, range(42)))
        elapsed = perf_counter() - start
        runs.append(dict(concurrency=concurrency, requests=len(results),
                         errors=sum(status != 200 for _, status, _ in results),
                         cpu_seconds=process_time() - cpu_start,
                         requests_per_second=len(results) / elapsed,
                         latency_ms=latency([elapsed_ms for _, _, elapsed_ms in results]),
                         endpoints={path: latency([ms for endpoint, _, ms in results if endpoint == path])
                                    for _, path, _ in work}))
    Path(os.environ["ASKMYDOCS_LOAD_REPORT"]).write_text(json.dumps(runs, indent=2), encoding="utf-8")
    assert all(run["errors"] == 0 for run in runs)
