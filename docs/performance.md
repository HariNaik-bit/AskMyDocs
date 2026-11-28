# Phase 5 performance

The measured runs used Windows, Python 3.12.10, cached MiniLM, CPU inference and synthetic PDFs. The test server used in-process requests and isolated local PostgreSQL. Network, browser rendering and production contention are outside that load measurement.

| Measurement | Phase 4 | Phase 5 |
| --- | ---: | ---: |
| Mocked response mean | 8.24 ms | 6.25 ms |
| Mocked response median | 9.86 ms | 7.48 ms |
| Mocked response P95 | 17.46 ms | 13.09 ms |
| Mean retrieval, 50 cases | 8.85 ms | 5.77 ms |
| Live response mean | 1.884 s | 2.072 s |
| Live response median | 2.030 s | 2.311 s |
| Live response P95 | 3.108 s | 3.432 s |
| Live generation mean | 2.341 s | 2.579 s |
| Live verification mean | 0.32 ms | 0.27 ms |

Cold first embedding and model initialization took 9.42 s in the Phase 5 live run, with median per-document embedding of 17 ms. Embedded OCR took approximately 920 ms per OCR fixture across two fixtures. The paired runs are single samples and the cold times include process- and machine-dependent costs. No memory high-water mark or production capacity was established.

The bounded load check ran 42 mixed requests at each of 1, 5, 10 and 20 concurrent workers. All 168 completed successfully. Approximate throughput was 71, 51, 61 and 63 requests/s. P95 was 29, 217, 335 and 545 ms. The workload covered health, profile, listing, preview, search and chat with a mocked provider. It did not measure concurrent provider requests or streaming throughput. To rerun, set `ASKMYDOCS_TEST_DATABASE_URL` to an isolated PostgreSQL database and `ASKMYDOCS_LOAD_REPORT` to an absolute output path, then run `pytest tests/test_phase5_load.py` from the backend directory with the project virtual environment.

The final-suite repeat also finished 168/168 requests. P95 at 1, 5, 10 and 20 workers was 47, 159, 413 and 480 ms respectively. Variation between the two runs is visible at each concurrency.

## Phase 5.1

See the measured [Windows process resource profile](resource-profile.md) and [paired live response timings](phase5.1-report.md).
