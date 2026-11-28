# Phase 5 checkpoint

| Automated measurement | Phase 4 baseline | Phase 5 |
| --- | ---: | ---: |
| Mocked strict fact matching, 50 cases | 90% | 90% |
| Mocked partial credit | 92.33% | 92.33% |
| Live strict fact matching, 10 cases | 70% | 60% |
| Live partial credit | 70% | 60% |
| Live citation correctness and provenance | 100% | 100% |
| Live citation completeness | 53.85% | 46.15% |
| Live correct abstention, 2 cases | 100% | 100% |
| Hybrid Precision@5, 50 case suite | 28.70% | 28.70% |
| Hybrid Recall@5, 50 case suite | 100% | 100% |
| Hybrid MRR@5, 50 case suite | 0.989 | 0.989 |

Each successful live run used eight provider attempts. Two zero-call abstentions account for the remaining cases. The live sample missed the 90% answer target and is too small to estimate production accuracy. A numeric question passed only at baseline. The same list, summary and OCR questions failed both runs. The list returned an unavailable generation result. The evidence check improvement addresses correctly attributed comparison clauses with independent values. It does not resolve ambiguous, unlabeled comparisons or establish semantic claim support. A supported label is not a human-reviewed factual verdict.

The retained retrieval change reuses token counts and document lengths during lexical scoring. Follow-ups with one explicit identifier in the last user question preserve that identifier when the new question omits it. Focused tests pass, but the mock suite did not show improved end-to-end accuracy. No embedding, Gemini model, credentials, storage or schema change was required.

Unsupported-claim rate, independently reviewed groundedness, production memory footprint and external dependency vulnerability audit remain unmeasured. This checkpoint does not validate production capacity or certify security. See the [methodology](evaluation.md) and [performance measurements](performance.md).

### Manual claim spot check

Reviewed the four Phase 5 live answers with substantive text against their synthetic sources. Q03 contained one supported MQTT claim. Q18 contained two supported claims about North Bank and daytime measurement. Q36 contained two supported claims about weekend hours and closing time. Q42 contained one supported closing-time claim. Observed unsupported claims were 0 of 6 in this spot check. The six other sampled outputs were fallbacks and contributed no substantive claims. No second reviewer audited these labels, so the dashboard leaves the benchmark-wide unsupported-claim rate unavailable.

### Verification

The final run passed 67 backend tests at 90% app statement coverage, 13 frontend tests, and the production build. PostgreSQL revision 0003 matched the schema. Existing test coverage includes two-user authorization, refresh replay, export ownership, rate limiting, PDF and conversation persistence after restart, and concurrent index updates. The actual Project Recommendations PDF returned 17/17 exact code/name pairs for both list questions with four page 1 citations and thirteen page 2 citations in each result. P4 evidence, both exact fallbacks and the five-page summary plan passed locally. No private PDF content was sent to Gemini.
