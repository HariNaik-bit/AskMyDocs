# Phase 5.1 dependency audit

The November 28, 2026 audit used the existing frontend lockfile and 88 installed Python distributions in the workspace virtual environment. The advisory results are point-in-time observations.

| Package | Before | Advisory | Change |
| --- | --- | --- | --- |
| Vitest and its transitive mocker | Vitest 3.2.7 | GHSA-82fw-gwwq-j7x9 and GHSA-qxg6-89mg-rqv8, moderate | Vitest 5.1.2 resolves both findings. |
| tinypool | 1.1.1 | GHSA-5gmw-xhrv-c9v3 and GHSA-85c8-ppgw-ccpr, critical | The patched Vitest dependency graph removes tinypool. |
| setuptools | 78.1.0 | PYSEC-2025-49, PYSEC-2026-3447 and GHSA-xmj3-9gf7-h52w | Upgraded the workspace virtual environment to 84.1.0. The audit output did not assign severity. |

Vitest runs frontend tests. The browser bundle does not use the affected test runner. Setuptools is packaging tooling and the application does not call its package installation features.

The repeat npm audit returned zero findings and the repeat Python audit returned zero findings. Reproduce with `npm.cmd --prefix frontend audit --json` and `python -m pip_audit --local --format json` in the activated environment. To recreate the audited packaging tools, run `python -m pip install setuptools==84.1.0`. The npm lockfile pins the resolved Vitest version. Use Node 22.12+ on the Node 22 line or a supported Node 24 release for frontend development.
