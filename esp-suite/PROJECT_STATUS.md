# Project status

ENG-010 passed local remediation verification on Windows and isolated WSL for schema 15. The current Commercial RC3 candidate uses schema 16. Production acceptance remains blocked. [Current checkpoint](CURRENT_CHECKPOINT.md) · [Historical verification](docs/09-testing/REMEDIATION_VERIFICATION.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-002 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The commercial profile requires invitation, password sign-in, authenticator MFA and a dedicated workspace. Demo and pilot retain their existing flags. [Commercial profile guide](docs/COMMERCIAL_RELEASE.md)

The maintained history records v1.8 commit `9a1395c` as the last accepted integrated baseline and nine accepted production gates. On 2026-12-17 at 12:36 UTC / 18:06 IST, the owner confirmed A11 as **CLOSED — OWNER-APPROVED RECOVERY EXCEPTION**. A06 and A12 remain open. [Production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md)

Production acceptance is BLOCKED. [Production readiness](PRODUCTION_READINESS.md)

## Engineering dashboard

| Department | Weight | Current evidence |
| --- | ---: | --- |
| Multi-tenant isolation | 12% | Contacts and reporting verified for two synthetic tenants. |
| Cybersecurity | 12% | Threat model and source controls documented. |
| Email infrastructure | 12% | Held admission, replay and suppression verified locally. |
| UI/UX architecture | 10% | 13 signed-in HTTP pages, three rendered Chrome screens and empty-report regression. |
| Functional completeness | 10% | Route and capability inventory documented, workflow acceptance pending. |
| Software architecture | 8% | Portal, storage, scheduler, integration and policy boundaries mapped. |
| Code assurance | 8% | Python, JavaScript and source pin checks passed. |
| Testing and QA | 8% | RC3 adds the commercial workflow fixture to the packaged release runner. See current results in the integration report. |
| Database engineering | 5% | A snapshot created by v1.18 upgraded from schema 13 to 14 and retained data in all 56 existing tables. |
| API engineering | 4% | Local message admission, status, replay and suppression verified. |
| Performance | 4% | Contacts pagination optimized and compared at one million records. All five query results matched. Representative concurrent HTTP and backpressure acceptance remain open. |
| DevOps and recovery | 4% | CLI snapshot and restored sign-in passed in isolation. A11 is administratively closed. Replacement-host recovery and measured RTO/RPO remain unverified. |
| Documentation | 3% | Central index, current status, handoff and gates recorded. |

[Evidence scores](ENGINEERING_SCORECARD.md) · [Batch evidence](docs/16-engineering-history/2026-12-15-baseline.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
