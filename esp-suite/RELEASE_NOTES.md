# Release notes

ENG-028, 2026-12-21 08:23 UTC / 13:53 IST. From ENG-027, the owner retained human review for first-time content and set a 15-minute minimum for eligible repeat campaign approvals. The existing scheduler evaluates persisted deadlines before queue processing; changing evidence refers the campaign back to individual review. Targeted campaign verifier and Bandit assessment passed. [Operator instructions](README.md#reduce-repeat-approvals).

ENG-027 adds single-use onboarding preauthorization and 30-day reuse of a reviewed campaign template revision. Revocation, sender-domain status and audience consent are checked before a repeat campaign enters the held queue. Operators can use the existing [tenant review controls](README.md#reduce-repeat-approvals).

ENG-023 adds reproducible rendered commercial-profile acceptance across three engines, with local TLS/proxy and required MFA; no runtime behavior/schema change. ENG-024 extends local capacity measurements. Release remains a held local candidate, subject to actual assistive-technology and deployed/external gates. [Evidence](docs/16-engineering-history/2026-12-18-commercial-browser.md)

ENG-022 retains Commercial RC3/schema 16 and fixes shared brand naming, keyboard table access, public link sizing, skip-link focus, editor grouping and hidden email labels. Adds isolated Firefox/WebKit axe/keyboard checks and a source-pinned Bandit review gate. No runtime dependency, provider or production change. [Evidence](docs/16-engineering-history/2026-12-18-security-accessibility.md)

December 18 ENG-021, Commercial RC3 schema 16 local candidate: safe retryable API database failures, bounded pending connection backlog, narrow-screen address wrapping, expanded tenant/commercial/resilience verification and reproducible data-excluding packages with local upgrade/rollback rehearsal. This is not a deployment or commercial release approval. [Evidence](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md)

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
