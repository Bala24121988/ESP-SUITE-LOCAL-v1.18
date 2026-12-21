# Operational readiness and local recovery runbook

ENG-021 adds `build_candidate.py OUTPUT.zip` and `verify_release_recovery.py PREVIOUS.zip CANDIDATE.zip --report REPORT.json`. Use the documented loopback-only environment for recovery. Exact source and synthetic snapshot rollback passed locally; retain actual deployed artifacts, protected pre-upgrade snapshots and reconcile newer records for a real release. Generate a previous Git tree archive from the wrapper with `git -c core.autocrlf=false archive` to preserve historical source checksums. [Commands, pins and scope](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-046 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The source export contains two loopback listeners and one shared SQLite workspace. The application's production topology is documented separately. The workspace lock is per data directory. The pilot reverse proxy, TLS configuration and admin isolation are described in [Pilot](../PILOT.md) and [Paid staging](../PAID_RELEASE.md).

## Rehearse local recovery

1. Stop the suite and identify its approved local synthetic data directory. Record its version, data timestamp, intended destination and the pre-restore expected rows.
2. Run `suite.py --data-dir <source> --backup <new-snapshot>`, then `suite.py --data-dir <unused-workspace> --restore <snapshot>` using the team's Python launcher.
3. Check the SQLite application ID and schema, integrity and foreign-key consistency. Reopen the recovered workspace and verify sign-in and representative data scope. Record elapsed time and what rows or events were recoverable. The [portable verifier](../../verify_local_baseline.py) automates this for a synthetic fixture.

## Production disaster recovery exception

**A11 status: CLOSED — OWNER-APPROVED RECOVERY EXCEPTION.** The project owner confirmed administrative closure on 2026-12-17 at 12:36 UTC / 18:06 IST. The basis is owner-confirmed Hostinger VPS backup availability, existing encrypted application backups, Google Drive offsite backups, offline recovery keys and previously accepted isolated restoration evidence. Continue using the existing backup and custody arrangements. The historical replacement-host runbook and its acceptance criteria remain available if a future owner reopens the exercise. [Production handoff](../00-project-management/PRODUCTION_SERVER_HANDOFF.md#commissioning-evidence)

**Residual recovery risk.** An actual replacement-server restoration has not been completed, and production recovery time and recoverable data loss have not been measured. In a host-loss event, downtime depends on the availability and age of a usable backup, access to the offline keys, and successful startup of the application and services on the replacement host. The recovered state may omit changes made after the last usable recovery point. The isolated recovery evidence covers its documented scope.

**Commercial release.** Include this exception and residual risk in the written A12 launch decision. Maintain the release-specific backup and pinned rollback rehearsal, operational monitoring and remaining acceptance checks. The exception removes the replacement-host drill from the current release criteria. No backup infrastructure rebuild or repeat exercise is part of this decision. [Production readiness](../../PRODUCTION_READINESS.md#a11-exception-in-the-a12-decision)

## Investigate operational issues

Inspect queue age and count by state, blocked schedules, reconciliation backlog and repeated failures. Quarantine unknown provider delivery outcomes for reconciliation. In the pilot, pause new checkout if billing state is uncertain, keep the event reconciler available, and verify merchant records before attempting recovery. [Paid staging incident procedure](../PAID_RELEASE.md)

The approved deployment should supply service-health, certificate, queue-age, database, feedback, access and provider alerts. Deployed dashboards, alert routing and rollback require operational evidence. [Readiness gates](../../PRODUCTION_READINESS.md)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
