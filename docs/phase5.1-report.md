# Phase 5.1 verification checkpoint

The four originally failed cases were replayed before the fix. The diagnostic replay scored 1/4 and used four Gemini calls. See the [case-by-case diagnosis](accuracy-improvements.md). The numbers below preserve the existing rubric and keep the previously inspected regression set separate from the fresh holdout.

| Metric | Phase 5 live regression | Phase 5.1 live regression | Phase 5.1 fresh holdout |
| --- | ---: | ---: | ---: |
| Evaluated | 10/10 | 10/10 | 20/20 |
| Strict fact matching | 60% | 100% | 90% |
| Partial credit | 60% | 100% | 93.33% |
| Citation correctness | 100% | 92.31% | 100% |
| Citation completeness | 46.15% | 100% | 91.30% |
| Citation provenance | 100% | 100% | 100% |
| Correct abstention | 2/2 | 2/2 | 3/3 |
| Hybrid Precision@5 | 30.00% | 30.00% | 25.88% |
| Hybrid Recall@5 | 100% | 100% | 100% |
| Hybrid MRR@5 | 1.000 | 1.000 | 1.000 |
| Mean / median / P95 | 2.07 / 2.31 / 3.43 s | 2.13 / 2.55 / 4.75 s | 2.60 / 2.88 / 4.31 s |
| Provider calls | 8 | 7 | 15 |

The 50-case mocked suite stayed at 90% strict and 92.33% partial credit. Its hybrid Precision@5 was 28.70%, Recall@5 was 100% and MRR@5 was 0.989. The mean factual response time on the fresh holdout was 3.33 seconds across four factual cases.

Q12, Q24, Q30 and Q39 all passed the paired regression. Q36 returned a verified title quote in addition to two gold evidence excerpts. The title quote supported the title in the response but was outside the frozen answer rubric, so it reduced measured citation correctness to 92.31%. The regression citation correctness target remains unmet.

Fresh Q104 was marked partial because the exact rubric accepts `drain` and Gemini wrote the supported inflection `draining`. The recorded score remains unchanged. For Q111, Gemini included bracketed source markers in its answer. The markers look like numeric claims to the current verifier, which rejected the response despite the two supporting passages. The holdout was left frozen and was not rerun after inspecting these cases.

On the two audited scanned pages, whitespace-normalized character and word error rates were 0%. The mixed scanned page took 1.01 seconds and returned correct answers for Q30 and Q39. The fresh scanned manifest took 883 ms and returned all three correct answers for a decimal, date and identifier. These small clean fixtures do not estimate OCR accuracy on noisy scans or handwritten input. The benchmark-wide unsupported claim rate remains unmeasured.

Both backend model runs use `gemini-3.5-flash-lite`. No private documents were sent for live evaluation. See the [dependency audit](dependency-audit.md), [resource profile](resource-profile.md) and [exact rerun commands](evaluation.md). Production capacity and cloud readiness remain unverified.

The automated suite passed 72 backend tests at 90% statement coverage and 13 frontend tests. The production build succeeded. PostgreSQL remains at revision 0003 with no migration drift. The bounded in-process PostgreSQL load check completed all 168 requests. P95 at 1, 5, 10 and 20 workers was 155, 427, 860 and 1,542 ms during this run. These measurements include local test-process contention and a mocked provider.

The original private PDF returned exactly 17 code/name pairs for both catalog prompts, with four page 1 citations and thirteen page 2 citations each. Local retrieval checks covered P4, P12, P4 technologies, CSE, SAP, P11 for cybersecurity, and project presentation. Summary planning covered all five pages. P18 and the unrelated capital question returned the exact fallback. Only the catalog and fallback prompts were exercised end to end on the private file. PostgreSQL integration tests also verified existing conversation and citation persistence and user isolation.
