# Operational readiness and local recovery runbook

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
4. For production replacement-host recovery, use the custody process and evidence owner documented under A11. Record the source recovery point, restored point, service recovery time, protection of the recovered credentials and representative journey checks in the approved environment.

## Investigate operational issues

Inspect queue age and count by state, blocked schedules, reconciliation backlog and repeated failures. Quarantine unknown provider delivery outcomes for reconciliation. In the pilot, pause new checkout if billing state is uncertain, keep the event reconciler available, and verify merchant records before attempting recovery. [Paid staging incident procedure](../PAID_RELEASE.md)

The approved deployment should supply service-health, certificate, queue-age, database, feedback, access and provider alerts. Deployed dashboards, alert routing and rollback require operational evidence. [Readiness gates](../../PRODUCTION_READINESS.md)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
