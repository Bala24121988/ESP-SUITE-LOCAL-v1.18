# Current checkpoint

ENG-014 updated Commercial RC3's user-facing billing, sending and workspace terminology. The persistent local instance was restarted at ports 8772 and 8773. [Copy and browser verification](docs/02-ui-ux/UI_UX_AUDIT.md)

ENG-013 made identifiers automatic in the two portals' creation forms and changed report and billing lookup controls to use named selections. Existing references and the API's caller-supplied request key remain valid. [Verification](docs/02-ui-ux/UI_UX_AUDIT.md)

ENG-012 switched the integrated suite to email-first, password-second sign-in. Enrolled users complete a separate authenticator page. The existing local workspace was restarted on ports 8772 and 8773 with the new flow and a locally initialized Super Admin password. [Sign-in checks](docs/02-ui-ux/UI_UX_AUDIT.md)

ENG-011 refreshed both portal interfaces. The persistent local workspace was restarted with the new views and stylesheet on ports 8772 and 8773. [UI verification and screenshots](docs/02-ui-ux/UI_UX_AUDIT.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-003 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

| Field | Record |
| --- | --- |
| Application version | Commercial RC3 with SQLite schema 15. [Remediation and manifest](docs/16-engineering-history/2026-12-15-remediation.md) |
| Git branch and baseline commit | Local branch `V1.9`, baseline `34481a43da3da0d846a0300c6162ba660d801342`. Production provenance remains separate. |
| Last accepted historical baseline | v1.8 `9a1395c`, 14 December 2026 at 16:54:25 IST, recorded by the maintained architecture guide. |
| Last completed task | ENG-010 Commercial RC3 remediation and local release assurance. |
| Last verified checkpoint | 15 December 2026, around 16:10 IST. Windows, Chrome and 20 isolated WSL checks passed. |
| Completed implementation | Welcome opt-out, durable early refunds, committed AI credit recovery, provider validation and the migration-backed usage covering index. |
| Completed testing | [Current release and verification](docs/09-testing/REMEDIATION_VERIFICATION.md). |
| Accepted functionality | Historical production and integrated acceptance is recorded in [Architecture](docs/ARCHITECTURE.md). This batch records local verification. |
| Pending functionality and defects | [Known issues](KNOWN_ISSUES.md) and [feature inventory](docs/00-project-management/APPLICATION_INVENTORY.md). |
| Current blockers | Docker and the pinned Postal image, hosted merchant sandbox, deployed configuration, accessibility and full isolation matrices, and production gate evidence. |
| Pending owner approvals | A06 controlled production feedback scope, A11 isolated replacement-host recovery scope, and A12 commercial acceptance. |
| Next authorized task | ENG-003 broader rendered UI, security and tenant-scope review, and ENG-005 performance and recovery coverage. |
| Expected result | Identify regression and acceptance status for each suite, route and control using current evidence. |

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
