# Advanced document tools

A deterministic router uses the current question and explicit controls. The API checks ownership and applies the selected-document scope before any tool or Gemini receives evidence.

| Tool | Approach |
| --- | --- |
| Search and catalog | Hybrid retrieval, exact identifiers, bounded follow-up context, and direct extraction of identifiable lists |
| Summary | Full context when it fits, otherwise bounded batches across the selected documents, pages, or section |
| Comparison | Retrieve per document, interleave evidence, and optionally scope it with comparison criteria |
| Keywords and questions | Rank terms, headings, and table labels locally and link suggestions to source passages |

```mermaid
flowchart LR
    A["Owned documents"] --> B["Document, page or section scope"]
    B --> C["Bounded source batches"]
    C --> D["Section summaries and quotes"]
    D --> E["Verify quotes, values and identifiers"]
    E --> F["Assemble sections and disclose gaps"]
```

Citation checks validate source IDs and quoted text. Generated numbers and identifiers must appear in cited evidence. Comparison values attributed to a specific document must be cited from that document. Ambiguous values may produce a partial assessment. Lexical overlap checks relevance. Deterministic catalogs check coverage and disclose budget clipping. Normal search can retry once for unsupported values before abstaining. These checks cannot prove broader factual entailment.

The stream sends progress and one verified final answer. Cancellation prevents persistence when observed before commit. The current provider request may continue until timeout. Retrying with the same request UUID reuses a committed result. Concurrent retries may both perform provider work before deduplication at commit.

Owner-scoped operation records contain timing, citation counts, support outcomes, and error codes. OCR timing is saved separately by page. The dashboard reports measured aggregates and shows overall accuracy as unevaluated.

## Phase 5 evidence checks

Numeric clauses with distinct document labels can pass when each clause is supported by a quote from its own document. Unlabeled pooled values retain conservative partial assessment. A test exercises swapped attribution and unsupported numbers. See [evaluation results](phase5-report.md).
