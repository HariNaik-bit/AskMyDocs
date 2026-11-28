# Development plan

1. Establish the FastAPI health endpoint, React and Tailwind workspace, local environment examples, and smoke tests.
2. Implement the PDF-to-answer flow, page-aware chunks, Sentence Transformers, FAISS, Gemini, citation verification, and the interactive chat workspace. Verify locally and request approval.
3. Complete and verify PostgreSQL migrations, per-user document and conversation storage, JWT authentication, profile management, persistent indexes, semantic search, and the private dashboard. Preserve the Phase 2 process during the local transition.
4. Add OCR, summarization, comparison, controlled tool routing, keyword and question generation, conversation export, progress streaming, and stronger grounding checks. Record local regressions separately from live provider smoke tests.
5. Build a 50-question benchmark, run real-model evaluation, report latency and coverage, and harden the application.
6. Add Docker, GitHub Actions, deployment configuration, and the final documentation and portfolio material. GitHub pushes and external deployment require approval.

### Phase 5 checkpoint

The synthetic benchmark, bounded local PostgreSQL workload and operation-level regression tests are implemented. The live accuracy target remains open. Prioritize the recurring list, summary and OCR failures and repeat the same holdout before interpreting changes in live accuracy.

### Phase 5.1

Verified the four failed regression cases and scored the separate 20-question holdout. Remaining items include evidence checks for model-emitted source markers, broader OCR validation and target deployment profiling. Phase 6 requires explicit approval.

### Phase 6 local checkpoint

The release candidate is prepared locally. Next, run Linux CI after GitHub approval or use Docker Desktop for the local rehearsal. Cloud database, backend, frontend, and publication each require explicit approval and verification.
