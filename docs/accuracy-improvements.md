# Phase 5.1 failure diagnosis

The Phase 5 evaluator saved final answers and measured passage recall. It did not save the provider's intermediate response. A bounded four-call replay captured the full synthetic model payload and schema-valid reply in `.tools/phase51-diagnostic.json`. These traces contain synthetic data only. Original scores and rubrics are preserved.

| Case | Expected evidence | Original result | Unchanged-pipeline replay | Finding and fix |
| --- | --- | --- | --- | --- |
| Q12, “What is the recorded total for F2?” | Finance p1, F2 and 70 tons | Phase 4 passed; Phase 5 abstained | Gemini answered “The recorded total for F2 is 70 tons.” It quoted only `Total: 70 tons` from the F2 row. | The verifier required F2 in the cited excerpt. Preserve the actual keyed row when a valid quote contains only one cell and the claim names that row. Swapped keys still fail. |
| Q24, “List all three accounts.” | Finance p1, F1, F2, F3 | Generation unavailable | All three rows reached Gemini. The wrapper returned no schema-valid answer. | The catalog matcher accepted a heading match only in the second column. Here the requested values were in the first column. The list now renders locally, with one citation per row. The upstream response was unavailable, so the exact provider-side failure is unknown. |
| Q30, “Summarize page 2 of the exhibit report.” | Mixed PDF p2, basalt sample and Cedar Valley | Insufficient | Correct summary with a verified p2 quote. | OCR, page scoping and model context were intact. The original raw reply was not saved, so generation variability or a response-specific verification failure remains unresolved. Summary prompts request evidence for each section, and detailed summaries disclose uncited pages. |
| Q39, “What rock sample is displayed?” | Mixed PDF p2, basalt sample | Insufficient | Gemini stated basalt and added M42. Its exact quote ended before M42. | The same cited chunk contains the accession code in the following sentence. The verifier can extend that verified span to the immediate identifier statement. The prompt also asks the model to omit unnecessary details. The OCR engine was not changed. |

The Q30/Q39 indexed OCR text preserved both target facts, the code and page number. The OCR engine emitted line breaks within sentences. Whitespace-normalized quotation matching already handled those breaks. Aggressive image preprocessing had no diagnosed failure to address.

A supported result still means the verifier found checkable source evidence. It does not establish that every paraphrase, unit conversion or implied relationship is logically entailed. The verifier never searches other sources to rescue a mismatched citation.
