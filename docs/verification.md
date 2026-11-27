# Phase 1 and 2 verification

| Check | Observed result |
| --- | --- |
| Phase 1 FastAPI smoke test | 1 passed |
| Phase 1 React smoke test and production build | 1 passed, build succeeded |
| Phase 2 backend suite with cached MiniLM enabled | 16 passed in 41.05 seconds |
| Phase 2 backend statement coverage | 94% (318 of 337 statements) |
| Phase 2 frontend suite | 4 passed |
| Phase 2 Vite production build | Succeeded |
| Local application | Frontend, health and proxy returned HTTP 200. A synthetic PDF produced two indexed chunks and its second page rendered as PNG. The browser confirmed both layouts, theme switching, suggestions, page navigation and the missing-key message. |

The deterministic backend suite uploads synthetic PDFs through FastAPI. It uses real PyMuPDF extraction and page rendering, real LangChain splitting and real FAISS retrieval. Test doubles provide predictable vectors and Gemini responses. Tests cover uploads, duplicates, invalid files, multiple PDFs, document scope, previews, deletion, insufficient evidence, fabricated sources, and valid page citations. Provider adapter tests cover structured output and a simulated API error. The prompt-injection case checks the untrusted excerpt boundary and the invalid-citation safeguard with a simulated model response.

## Real model smoke test

To run real Sentence Transformers with FAISS and a mocked Gemini response, run this from the repository root:

```powershell
$env:RUN_REAL_EMBEDDINGS = '1'
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q tests/test_real_embeddings.py
Pop-Location
Remove-Item Env:RUN_REAL_EMBEDDINGS
```

The first run downloads the public MiniLM model. The cached smoke case passed with networking disabled for the Hugging Face client. It retrieved and cited page 2 of a two-page synthetic PDF for “When does the observatory open?” The case took 38.97 seconds, including initializing the model in a new process, indexing the PDF and answering with mocked Gemini.

During verification, Windows Application Control intermittently blocked native extensions. The final backend run passed with the workspace virtual environment and the pinned SciPy version.

## Benchmark status

No Gemini API key was available during verification. Live answer accuracy, citation accuracy, groundedness, Recall@K, and average and P95 end-to-end latency remain unmeasured. Code coverage describes the exercised statements. The 50-question dataset and measured model benchmark are scheduled for Phase 5.
