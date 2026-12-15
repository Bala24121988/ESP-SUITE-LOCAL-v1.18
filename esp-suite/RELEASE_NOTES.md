# Release notes

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-008 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The integrated Commercial RC3 runtime uses schema 14. It creates tenant-specific pending domain challenges, verifies DNS TXT ownership and keeps commercial email admissions held. The commercial launch profile uses password sign-in and required MFA. Use the [commercial release guide](docs/COMMERCIAL_RELEASE.md) for a dedicated workspace. [Pilot](docs/PILOT.md) covers the separate staging workflow.

This engineering batch fixes the empty delivery-report display and adds local regression and recovery verification. Preserve a stopped-workspace snapshot before an upgrade. Validate application ID, schema, SQLite integrity, and sign-in after restoring into an unused directory. Pin the correct previous package and compatible snapshot before attempting version rollback.

Track release attribution in the [RC3 integration report](docs/16-engineering-history/2026-12-15-rc3-integration.md) and readiness in [Production readiness](PRODUCTION_READINESS.md).

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
