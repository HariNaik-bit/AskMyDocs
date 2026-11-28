# Monitoring

Use `/health` as a liveness check and `/ready` as a readiness check. Readiness runs a database query and a bounded temporary write in each storage directory. It reports a public version and whether MiniLM has initialized. The model is lazy, and the readiness endpoint never triggers inference or Gemini requests.

Production writes structured request logs with a generated ID, route template, response status and time to response headers. Stream header time excludes downstream generation and streamed body duration. Uvicorn's raw access log is disabled in the container. Upload stages and AI operation statistics are available to authenticated users. Inspect provider logs or run `docker compose logs --tail 100 backend` locally. Review space, memory, Gemini quotas, error rates and readiness before traffic is increased.

Set alerts using the selected provider's included tools once approved. Monitor health at a cadence suited to Neon compute usage, since readiness queries reach the database. Production alert configuration and verification are pending.
