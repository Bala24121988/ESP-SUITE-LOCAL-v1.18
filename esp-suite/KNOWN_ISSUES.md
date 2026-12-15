# Known issues

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-005 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

- **DOC-0001**. The outer directory carries the old v1.18 label. The working code now integrates the verified RC3 archive and declares schema 14. Git history remains unavailable in the export. [RC3 source provenance](docs/16-engineering-history/2026-12-15-rc3-integration.md)
- **UI-0001**. An empty report presented zero counts as a daily table in both portal views. The current patch displays the empty state. The CSV retains its seven or thirty daily rows. [Defect and regression evidence](docs/13-defects/MASTER_DEFECT_REGISTER.md)
- **Verification gaps**. Full browser coverage, hosted billing, production provider feedback and measured replacement-host recovery remain open. [Production readiness](PRODUCTION_READINESS.md)
- **TEST-0001**. Two upstream legacy fixtures simulated older schemas while retaining the schema 14 table. Both fixture setups now remove the new table before reopening the synthetic database. [RC3 test evidence](docs/16-engineering-history/2026-12-15-rc3-integration.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
