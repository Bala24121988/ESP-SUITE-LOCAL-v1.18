# Known issues

ENG-010 locally verified fixes for the four reported findings and one provider parsing defect. Outstanding concerns include previously stored Welcome MIME, the unavailable pinned Postal image, hosted merchant and proxy evidence, WCAG coverage and deployed stress and recovery. [Defect register](docs/13-defects/MASTER_DEFECT_REGISTER.md) · [Verification](docs/09-testing/REMEDIATION_VERIFICATION.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-005 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

- **DOC-0001**. The outer directory carries the old v1.18 label. The local checkout began at a single RC3 import commit and the candidate uses schema 15. The deployed release and its maintained Git history remain separately attributed. [Source provenance](docs/16-engineering-history/2026-12-15-remediation.md)
- **UI-0001**. An empty report presented zero counts as a daily table in both portal views. The current patch displays the empty state. The CSV retains its seven or thirty daily rows. [Defect and regression evidence](docs/13-defects/MASTER_DEFECT_REGISTER.md)
- **Verification gaps**. Full browser coverage, hosted billing, production provider feedback and measured replacement-host recovery remain open. [Production readiness](PRODUCTION_READINESS.md)
- **UI-COVERAGE**. UI-0019 was fixed in ENG-016. Rendered UI checks run in Chrome and Edge, both Blink. Firefox and WebKit are not installed. The accessibility-tree check does not replace a screen-reader pass. Commercial mode needs admin TLS and an HTTPS proxy, so it was not swept. Owner design acceptance is pending. [UI audit](docs/02-ui-ux/UI_UX_AUDIT.md)
- **TEST-0001**. Two upstream legacy fixtures simulated older schemas while retaining the schema 14 table. Both fixture setups now remove the new table before reopening the synthetic database. [RC3 test evidence](docs/16-engineering-history/2026-12-15-rc3-integration.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
