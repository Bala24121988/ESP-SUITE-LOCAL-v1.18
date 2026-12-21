# Threat model and defensive assessment

The [ASVS requirement matrix](ASVS_5_0_MATRIX.csv) indexes all 345 requirements and their minimum levels from the [OWASP ASVS 5.0.0 English release](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.csv). Use the requirement ID to look up the normative text. Eight rows link selected local observations, and 337 await assessment. No row has a full conformance verdict. Evidence paths resolve from the application root. Official CSV SHA-256 is `98c8fe911b9edb403af8ee05d3ce8201ecac2659e313b053890a62847cdcf680`.


ENG-022 adds specialized Bandit scanning and contextual review over all 34 runtime/core Python files (8,496 lines). Zero high; seven medium and 40 low findings retained with per-finding rationale and source hashes. Source or finding changes invalidate the review gate. Full ASVS, deployed vulnerability assessment and restricted service PATH/patch verification remain open. [Assessment and reproduction](../16-engineering-history/2026-12-18-security-accessibility.md)

ENG-021 added real HTTP checks for foreign reads/IDs/media/exports, forged tenant fields, viewer/guest writes, stored editor resources, suspended workspaces and invalidated sessions. Denied mutations retained the exact logical database. Real commercial TLS/MFA, proxy-facing Host/Origin, secure headers and portal session separation passed. Full ASVS, specialized SAST and deployed controls remain unverified. [Evidence](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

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
