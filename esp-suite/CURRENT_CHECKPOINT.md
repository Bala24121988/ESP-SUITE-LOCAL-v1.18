# Current checkpoint

ENG-007 status update, 2026-12-18 at 04:58 UTC / 10:28 IST: the owner reports no further Yahoo response and instructs waiting. A06 remains open pending provider confirmation and the required production feedback evidence. Preserve delivery holds; independent ENG-003 and ENG-005 local work remains next. This documentation update adds no implementation, test, deployment or acceptance evidence.

On 2026-12-17 by 12:23 UTC / 18:23 IST, ENG-005 optimized Contacts pagination on Commercial RC3 schema 16. The same million-contact fixture reduced median last-page time from 523.79 ms to 98.98 ms. All five query comparisons matched, and the loopback campaign review and contact-filter regression passed. Yahoo's SMTP-focused reply leaves current complaint enrollment and report routing pending. [Performance evidence](docs/10-performance/PERFORMANCE_BASELINE.md#contacts-pagination-optimization) · [Production handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md)

On 2026-12-17 at 12:36 UTC / 18:06 IST, the owner confirmed A11 as **CLOSED — OWNER-APPROVED RECOVERY EXCEPTION**. The basis is Hostinger VPS backup availability, existing encrypted application and Google Drive offsite backups, offline recovery keys and accepted isolated restoration evidence. Replacement-host recovery and measured production RTO/RPO remain unverified. The register records nine accepted gates, one administrative closure and two open gates, A06 and A12. Earlier that day at 12:16:18 UTC / 17:46:18 IST, ENG-020 verified both one-click DKIM headers using the observed Postal 3.5.0 digest in isolation. The isolated A06 DSN and Yahoo enrollment evidence remain credited. [Production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md)

ENG-003 extended the local role/tenant matrix for API and SMTP credentials, campaign cancellation and viewer consent updates. Both suite variants passed with disposable data in a loopback-only namespace on 2026-12-17 by 12:38 UTC / 18:08 IST. [Test evidence](docs/09-testing/TEST_EVIDENCE_INDEX.md)

ENG-019 added a dedicated Super Admin Create tenant form. Validation, tenant creation and two local portal probes passed on December 16. [Engineering log](docs/16-engineering-history/DAILY_ENGINEERING_LOG.md)

ENG-018 moves paid plan checkout ahead of self-service approval. The server checks the current payment at submission and when Super Admin approves. Returning customers use **Existing customer sign-in**. Commercial mode can exercise the flow with a pinned Razorpay Test Mode account. Existing persistent local instances were left running on their original code. [Signup runbook](docs/PILOT.md#let-organizations-sign-up-without-an-invitation) · [Commercial profile](docs/COMMERCIAL_RELEASE.md)

ENG-017 adds owner-approved open sign-up behind `--open-signup`, for pilot and commercial starts. Organizations create a workspace without an invitation and explore it while inactive. Sending, keys, billing, AI and SMS stay locked, and admission still requires an active tenant. Owners submit an approval request with intended use, volume and preferred plan, and Super Admin approves or declines it under Registrations. Schema 16 rebuilds `suite_pilot_requests` with a `source` column and a `registered` state, and keeps existing invitations. `verify_open_signup.py` joins the release checks. Isolated WSL release verification passed 68 pins and every invocation. The Chrome matrix passed 104 captures with no findings. Owner acceptance is pending, especially before enabling it on a commercial deployment. [Runbook](docs/PILOT.md#let-organizations-sign-up-without-an-invitation) · [Evidence](docs/02-ui-ux/UI_UX_AUDIT.md)

ENG-016 closed ENG-015's open items. `/favicon.ico` now returns 204. The stylesheet is served at a content-hashed URL with long-lived caching, and the font revalidates by ETag. Pages remain `no-store`. The route matrix adds held pilot portals with an offline Razorpay fixture, checks Chrome's accessibility tree, and runs in Chrome and Edge, with 95 captures each and no findings. The sweep found and fixed two ENG-015 regressions: the Plans button contrast and the hidden queue filter label. Isolated WSL release verification passed 67 pins and every verifier invocation. Nothing was listening on ports 8772 and 8773 when checked. The persistent instance was not restarted, because its data directory is not readable by the engineering account. [Audit and evidence](docs/02-ui-ux/UI_UX_AUDIT.md)

ENG-015 moved both portals onto one token-based stylesheet, SVG icon set and shared components. It adds script-free confirmation for destructive actions, toned and announced notices, dated `<time>` values, and phone-stacked tables. Isolated WSL release verification passed 66 pins and 20 invocations. The new Chrome route matrix reports no automated findings. The persistent instance on ports 8772 and 8773 was not restarted. [Audit and evidence](docs/02-ui-ux/UI_UX_AUDIT.md) · [Design system](docs/02-ui-ux/DESIGN_SYSTEM.md)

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
| Application version | Commercial RC3 with SQLite schema 16 (ENG-017 open sign-up). [Remediation and manifest](docs/16-engineering-history/2026-12-15-remediation.md) |
| Git branch and baseline commit | Local branch `V1.9`, baseline `34481a43da3da0d846a0300c6162ba660d801342`. Production provenance remains separate. |
| Last accepted historical baseline | v1.8 `9a1395c`, 14 December 2026 at 16:54:25 IST, recorded by the maintained architecture guide. |
| Last completed task | ENG-005 Contacts pagination increment and local regression. ENG-020 isolated Postal signing remains credited. |
| Last verified checkpoint | 17 December 2026 by 12:25 UTC / 18:25 IST. Contacts query equivalence, campaign review and a 960-request mixed HTTPS workload passed locally. |
| Completed implementation | Welcome opt-out, durable early refunds, committed AI credit recovery, provider validation and the migration-backed usage covering index. |
| Completed testing | [Evidence register](docs/09-testing/TEST_EVIDENCE_INDEX.md). |
| Accepted functionality | Historical production and integrated acceptance is recorded in [Architecture](docs/ARCHITECTURE.md). This batch records local verification. |
| Pending functionality and defects | [Known issues](KNOWN_ISSUES.md) and [feature inventory](docs/00-project-management/APPLICATION_INVENTORY.md). |
| Current blockers | Formal Postal digest release sign-off, deployed one-click and production feedback evidence, hosted merchant sandbox, deployed configuration, and remaining accessibility and isolation coverage. |
| Pending owner approvals | A06 controlled production feedback scope and A12 commercial acceptance. |
| Next authorized task | ENG-003 broader rendered UI, security and tenant-scope review, and ENG-005 performance and recovery coverage. |
| Expected result | Identify regression and acceptance status for each suite, route and control using current evidence. |

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
