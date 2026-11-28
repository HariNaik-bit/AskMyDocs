# Phase 5.1 resource profile

Windows, one Python process, cached MiniLM, native FAISS and embedded Tesseract, using a synthetic two-page mixed PDF. The Windows working set measures resident process memory. Its cumulative peak excludes the OCR child and PostgreSQL.

| Stage | Working set | Wall time |
| --- | ---: | ---: |
| App imports and initialization | 148 MiB | 1.94 s |
| Idle after startup and health | 149 MiB | 24 ms health request |
| Structured extraction and OCR | 172 MiB | 746 ms |
| Cold embeddings | 583 MiB | 19.22 s |
| Warm embeddings | 584 MiB | 150 ms |
| FAISS index construction | 584 MiB | 0.21 ms |
| Summary planning | 584 MiB | 0.05 ms |
| Two concurrent warm embeddings | 589 MiB | 445 ms |

The process peaked at 600 MiB. Cold embedding consumed 15.72 process CPU seconds. The synthetic PDF totaled 6.23 MiB. Its two 384-dimension float32 vectors used 3,072 bytes before index metadata. Persisted PDFs scale with uploaded bytes. Vectors scale at 1,536 bytes per chunk before FAISS metadata, with chunk text stored separately in PostgreSQL.

Start capacity validation with one worker, two vCPUs and at least 2 GiB RAM. The memory budget allows room for OCR subprocesses, the operating system, concurrent indexing, and document sizes larger than this fixture. Use a persistent volume for PDFs and indexes and size it from document quotas plus operational headroom. A 512 MiB container is below the measured warm Python working set. Multiworker, in-container peaks, OCR child memory, disk high-water marks and production throughput remain unmeasured.

```powershell
$env:PYTHONPATH = 'backend'
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m evaluation.resources --out .tools/phase51-resources.json
```
