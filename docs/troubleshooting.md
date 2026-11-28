# Troubleshooting

- **No Docker or WSL.** Check `Get-Command docker` and `wsl --status`. Follow the [Windows Docker setup](https://docs.docker.com/desktop/setup/install/windows-install/) and use the separate Compose project once Docker runs.
- **Readiness returns 503.** Check database connectivity, verified TLS and the UID 10001 write permissions on the approved data mount. Inspect logs without copying credential-bearing environment outputs.
- **Session fails after a deployment.** Check the exact frontend HTTPS CORS origin, proxy rewrite order, Secure/HttpOnly cookie flags and whether the browser sees an API call to the frontend origin.
- **Upload expires through the proxy.** Reproduce with one synthetic PDF, then check upload size, OCR duration, model cold start and the proxy deadline. A smaller demo limit or an approved same-origin host can keep public uploads within measured bounds.
- **Model is unavailable.** Confirm that image build downloaded the pinned MiniLM revision. Use the image's model cache settings. For local execution, follow the existing cache setup in the README.

## Windows App Control blocks the PyTorch DLL

The local Python 3.12 CPU build of PyTorch failed to load torch_python.dll with WinError 4551. Authenticode reported NotSigned for that DLL. The Windows Code Integrity Operational log recorded an enforced block (3077) and signature-related event (3033) with shared activity IDs. The enforced policy was VerifiedAndReputableDesktop. The OS policy remained in place.

In PowerShell with permission to read the log, use Get-WinEvent with log name Microsoft-Windows-CodeIntegrity/Operational and event IDs 3077, 3033 and 3089. Match the DLL and correlate the activity IDs to check the path and signing details. Use Get-AuthenticodeSignature and Get-FileHash -Algorithm SHA256 to pass the package version and binary identity to the vendor or authorized policy administrator. Use the Linux CI runtime for embeddings while the Windows signing issue is unresolved.

[Microsoft App Control troubleshooting](https://learn.microsoft.com/en-us/windows/security/application-security/application-control/app-control-for-business/operations/appcontrol-debugging-and-troubleshooting)
