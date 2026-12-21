# Next engineering tasks

The next local work extends ENG-003 tenant-role and accessibility coverage, then covers representative stress and startup migration behavior. External work includes formal Postal release-pin approval, deployed HTTPS and real DNS verification, and hosted Razorpay Test Mode. A06 and A12 remain open. A11 is **CLOSED — OWNER-APPROVED RECOVERY EXCEPTION**. [Production handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md) · [Readiness](PRODUCTION_READINESS.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-004 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

1. ENG-003. Expand rendered browser and accessibility checks and complete the tenant-role and resource matrix alongside the passing packaged results.
2. ENG-005. Extend the passing 960-request mixed HTTPS workload to sustained reporting and held queue load, including backpressure and release rollback. Agree capacity acceptance targets.
3. ENG-006 and ENG-007. Verify RC3 against the approved commercial HTTPS proxy, restricted operating account and DNS resolver. Use the separate hosted merchant sandbox and obtain the outstanding production records for A06 and A12. [Dependency order and acceptance evidence](docs/00-project-management/TASK_TRACKER.md)
4. Public registration. Complete mailbox ownership verification using an approved verification-mail path before including public sign-up in commercial acceptance. [Known issue SIGNUP-0001](KNOWN_ISSUES.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
