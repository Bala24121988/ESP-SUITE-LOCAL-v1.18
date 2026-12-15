# Threat model and defensive assessment

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-025 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Scope covers the available two-portal source. Security acceptance is TEST PENDING. Use the [OWASP Top 10 2025](https://top10.owasp.org/) and [ASVS 5.0](https://owasp.org/projects/asvs) for the control matrix.

| Assets and boundary | Threat | Current source control | Residual verification |
| --- | --- | --- | --- |
| Sessions and service configuration between public or local origin and a portal | Session misuse or untrusted proxy input | Host checks, origin checks, CSRF, role/revision check, separate cookies, pilot MFA and login controls | Runtime session scope, TLS and proxy trust, abuse limits, application logs and invalidation. |
| Tenant contacts, images, campaign and receipts between portal and SQLite | Cross-tenant disclosure or writes | Membership-derived tenant scope, scoped lookups, owner/viewer permissions and selected composite constraints | Verify each export, media file, ID, search, role, concurrent request and scheduled job for two synthetic tenants. |
| Stored editor content, XML feed, media and imported data | Unsafe rendering or resource exhaustion | Bounded typed raster images, typed blocks with validation, local feed file parsing, scoped owner mutation | Browser content policy, output handling, file decoding and accessibility acceptance. |
| Tenant bearer key or one-click scope at API | Wrong tenant, unauthorized reuse or excessive admission | Credential hashes, transactional admission, idempotency and tenant-scoped hashed unsubscribe token | Stale credential behavior, suppression, quota contention and audit linkage in isolated QA. |
| Billing service to provider | Untrusted callback or inconsistent entitlements | Signed raw-body verification, account pin option, event replay ledger, verified provider payment and invoice | Hosted Test Mode receipt and retry evidence, operations, secrets rotation and refund state consistency. |
| Operations, database and backups | Unauthorized read, log disclosure or failed restore | SQLite integrity checks, snapshot validation, staged non-replacing restore | Protected storage, privileged access, centralized retention/log alerts, encryption and actual measured A11 recovery. |

```mermaid
flowchart LR
    Operator --> Admin[Platform portal]
    Browser --> Customer[Customer portal]
    Client --> Customer
    Sandbox[Razorpay Test Mode] --> Customer
    Admin --> Workspace[(Suite SQLite)]
    Customer --> Workspace
    Scheduler --> Workspace
    Inbox[Optional reconciler] --> Workspace
    Inbox --> Sandbox
```

The isolated release verifier passed local TLS, MFA, session invalidation, origin and CSRF controls, and selected tenant-scope regressions. The ASVS matrix, deployed topology and residual risk review remain pending. No verified security vulnerability was entered in this batch.

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
