# Code assurance baseline

ENG-023 changes only QA tooling/documentation. All 34 application/core Python modules match the accepted ENG-022 review hashes. The shared axe/contrast helper is reused by the independent-engine and commercial verifiers. New fixtures use explicit loopback allowlists and temporary certificates/workspaces. [Verification and package evidence](../16-engineering-history/2026-12-18-commercial-browser.md)

ENG-022 adds reproducible Bandit 1.9.4 SAST: 34 runtime/core Python files, 8,496 lines, zero high, seven medium and 40 low findings, all context-reviewed with raw output preserved and exact source hashes. Changed review scope is rejected. Syntax checked 66 Python files and the changed browser harnesses; QA packages are isolated from application dependencies. [Results and limitations](../16-engineering-history/2026-12-18-security-accessibility.md)

ENG-021: 65 Python and four JavaScript files passed syntax checks; 73 reviewed source/asset pins and 24 packaged invocations passed. No dependencies or architecture were added. API storage-error handling and connection backlog were fixed using reproduced failures. Specialized SAST and full conformance are not claimed. [Evidence](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

The current schema 15 candidate compiled 58 Python files, parsed three JavaScript files including the browser harness, and verified 65 source and asset pins. The transaction and state variant review covered credits, payment event order, message admission, and the tenant usage query. Specialized SAST and deployed dependency assessment remain unexecuted. [Security and assurance record](../06-security/REMEDIATION_SECURITY_AUDIT.md) · [Verification](../09-testing/REMEDIATION_VERIFICATION.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-024 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The export relies on the Python standard library and browser JavaScript. No package manifest or CI/lint/type-check configuration was present in the source inventory. The distribution pins 13 reviewed core and font assets. All 55 Python files compiled without emitting bytecode and the JavaScript parsed with Node. A passing syntax check establishes parseability.

`suite.py` composes the two server surfaces, request handling, migrations, integrations and lifecycle. Dedicated modules own scheduled jobs, admission, message rendering, billing reconciliation, identities and reports. The most valuable follow-up is to review shared transaction boundaries and failure behavior where these modules meet, especially queued admission, worker retry and provider reconciliation. Tenant service authorization and handler routing warrant a matrix across normal and degraded states. [Runtime](../../suite.py) · [Evidence](../16-engineering-history/2026-12-15-baseline.md)

Runtime interpreter, SQLite, reverse proxy, production dependencies and deployed provider integrations need separate version and patch evidence. Repository-wide maintainability, coverage, unused code, dependency vulnerability and resource leak audits remain pending.

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
