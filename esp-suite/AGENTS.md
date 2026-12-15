# ESP Suite engineering instructions

The active Commercial RC3 remediation uses SQLite schema 15. Use the [current checkpoint](CURRENT_CHECKPOINT.md) and [ENG-010 engineering record](docs/16-engineering-history/2026-12-15-remediation.md) for active source, dependencies and release gates.

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-001 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

- Begin with [current checkpoint](CURRENT_CHECKPOINT.md), [handoff](HANDOFF.md), [status](PROJECT_STATUS.md), [open issues](KNOWN_ISSUES.md), [next tasks](NEXT_TASKS.md), and the [documentation index](DOCUMENTATION_INDEX.md). Historical acceptance remains in its original records.
- Confirm the source artifact and Git metadata before changing release attribution. In an export, use the available source pins and record the missing commit.
- Keep the existing Python, SQLite and two-portal architecture unless the owner approves a change. Preserve tenant scope and the delivery hold.
- Use disposable workspaces, synthetic recipients, held delivery and provider fixtures for local checks. Follow the packaged verifier's loopback-only prerequisite.
- Link each change to a task or defect and record fresh test and acceptance evidence. Use [the task register](docs/00-project-management/TASK_TRACKER.md) and [engineering history](docs/16-engineering-history/DAILY_ENGINEERING_LOG.md).
- Obtain explicit owner approval before changing production infrastructure, using live providers, contacting customers, releasing holds, committing to a major architectural change, or granting commercial acceptance. Keep secrets and customer data out of evidence.

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
