# Engineering handoff

ENG-023/024 final combined local archive passed 24 extracted-package checks / 79 pins and exact archive recovery. Current source remains Commercial RC3/schema 16 with unchanged runtime implementation. [Final checkpoint](CURRENT_CHECKPOINT.md) records the artifact checksum and remaining acceptance boundaries.

Continue from ENG-023 local commercial browser verification and ENG-024 bounded capacity characterization. The new fixture uses disposable TLS/proxy routing, no providers, and validates zero dispatch. Runtime/core bytes retain ENG-022 security-review identity. An actual assistive-technology pass remains unexecuted; use the prepared protocol when supported tooling exists. [Latest evidence](docs/16-engineering-history/2026-12-18-commercial-browser.md)

Continue from ENG-022 security/accessibility assurance. Independent Firefox/WebKit scans and keyboard checks passed, with six shared rendering fixes. New QA tools are isolated outside application dependencies; use the pinned reproduction instructions. Preserve ENG-021 historical artifact evidence. [Latest increment and remaining work](docs/16-engineering-history/2026-12-18-security-accessibility.md)

December 18 ENG-021 adds a data-excluding local release package and pinned schema 15/16 recovery rehearsal. Expanded verification passed 24 invocations and 73 pins. Read [ENG-021](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md) before continuing. Keep production delivery held; Yahoo is pending and local evidence does not close A06/A12.

The active checkpoint is Commercial RC3 schema 16. Keep the matching pre-upgrade package and snapshot for any rollback. The schema 15 remediation batch retains its 20 packaged invocations, nine targeted cases, 65 source pins and Windows and Chrome evidence. [Current checkpoint](CURRENT_CHECKPOINT.md) · [Production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md) · [Historical verification](docs/09-testing/REMEDIATION_VERIFICATION.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-007 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Start with the [checkpoint](CURRENT_CHECKPOINT.md) and [documentation index](DOCUMENTATION_INDEX.md). The source export lives in `esp-suite`; its parent folder is a delivery wrapper. Use `suite.py` for the integrated app and `app.py` or `customer.py` for the older disposable previews. Keep synthetic suites in a fresh data directory.

On Windows use `py -3 -B verify_local_baseline.py`, or the installed Python executable directly if the launcher is unavailable. Use the isolated Linux command in [README](README.md) for packaged release verification. The portable runner checks a smaller set of local behaviors. Test status and execution context are in the [dated report](docs/16-engineering-history/2026-12-15-baseline.md).

Keep the v1.17 and v1.18 evidence as historical references. This workspace integrates RC3. Schema 14 adds the commercial domain challenge table. Use a dedicated commercial workspace, and preserve the old schema 13 snapshot for any rollback to v1.18, RC1 or RC2. The archive hash, upstream manifest and merge details are in the [RC3 integration report](docs/16-engineering-history/2026-12-15-rc3-integration.md). Production records identified by [Architecture](docs/ARCHITECTURE.md) remain in their approved custody.

Resume with [ENG-003 and ENG-005](docs/00-project-management/TASK_TRACKER.md). Live sending, billing and public release are gated as described in [Production readiness](PRODUCTION_READINESS.md).

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
