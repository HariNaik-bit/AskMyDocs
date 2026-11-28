# Troubleshooting

- **No Docker or WSL.** Check `Get-Command docker` and `wsl --status`. Follow the [Windows Docker setup](https://docs.docker.com/desktop/setup/install/windows-install/) and use the separate Compose project once Docker runs.
- **Readiness returns 503.** Check database connectivity, verified TLS and the UID 10001 write permissions on the approved data mount. Inspect logs without copying credential-bearing environment outputs.
- **Session fails after a deployment.** Check the exact frontend HTTPS CORS origin, proxy rewrite order, Secure/HttpOnly cookie flags and whether the browser sees an API call to the frontend origin.
- **Upload expires through the proxy.** Reproduce with one synthetic PDF, then check upload size, OCR duration, model cold start and the proxy deadline. A smaller demo limit or an approved same-origin host can keep public uploads within measured bounds.
- **Model is unavailable.** Confirm that image build downloaded the pinned MiniLM revision. Use the image's model cache settings. For local execution, follow the existing cache setup in the README.
