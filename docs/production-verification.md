# Production acceptance checklist

All deployed checks are pending approval and actual release URLs. Use two synthetic test accounts and synthetic files only.

| Area | Gate |
| --- | --- |
| Health | HTTPS liveness and readiness, cold and warm starts, model initialization, no sensitive response metadata |
| Browser auth | Signup, rotation, reload, logout, expiry and password change with third-party cookies restricted. Check frontend-origin Secure, HttpOnly and SameSite cookies |
| Ownership | Two test users cannot access one another's previews, documents, stream calls, exports or citations |
| Document lifecycle | Multiple uploads, max-size profile, invalid and duplicate inputs, OCR, citations, delete and restart persistence |
| AI | Bounded Gemini questions for facts, follow-ups, lists, summaries, page scope, comparison, OCR, abstention and injection resistance |
| Frontend | Desktop and mobile, light and dark, upload progress, streaming, route reloads and exports in each format |
| Resource gates | Compare deployed cold/warm mean, median and P95, container and child-process peaks, CPU, storage usage and error rates against the local profile |
| Recovery | Restore PostgreSQL and file backup into a separate environment and verify original page previews and index rebuild |

Record sample count, measured timing, provider call count and actual URLs with the commit digest. Smoke test the proxy path for the largest permitted PDF before releasing it. Release approval follows passing checks.
