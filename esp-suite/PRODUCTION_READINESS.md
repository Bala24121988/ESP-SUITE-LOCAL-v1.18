# Production readiness

## Current candidate and release gates

Commercial RC3 schema 15 passed isolated Windows and WSL regression, source verification, populated local restore and Chrome smoke. The candidate is ready for further controlled acceptance testing. Production approval remains **BLOCKED**.

- Validate the approved production proxy, trusted HTTPS origin, DNS and operational limits under the restricted service identity. Preserve the delivery holds.
- Obtain the exact pinned Postal image and run the isolated Ruby verifier. Confirm final DKIM coverage, deployed opt-out, and authenticated bounce and complaint evidence for A06.
- Complete hosted Razorpay Test Mode with the authorized merchant and approval scope. Live billing has its own acceptance.
- Rehearse schema 15 migration and rollback with the pinned pre-upgrade schema 14 archive and snapshot. Complete A11 replacement-host recovery with measured RTO/RPO and monitoring.
- Complete the role/tenant and WCAG 2.2 AA checks and representative sustained load and backpressure testing. Obtain written A12 approval for the exact app, configuration and rollback artifacts. [Current evidence](docs/09-testing/REMEDIATION_VERIFICATION.md)

## Historical acceptance criteria

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-010 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

**Acceptance status BLOCKED.** [RC3 integration verification](docs/16-engineering-history/2026-12-15-rc3-integration.md) uses synthetic workspaces and simulated DNS. The [commercial runbook](docs/COMMERCIAL_RELEASE.md) covers approved deployment and rollback.

| Quality gate | Status and evidence required |
| --- | --- |
| Build and provenance | The supplied RC3 archive hash and its 69-file upstream manifest were verified. Pin the integrated application and approved deployment configuration and rollback before launch. |
| Tenant isolation, identity and authorization | Source review, local sign-in and two-tenant contact and report checks passed. Require the full role, session, worker, file and API scope matrix for each supported profile and the deployed topology. |
| Sending, suppression and unsubscribe | Held local admission, replay, suppression, signed feedback simulation and HTTPS one-click passed. Require deployed one-click, signing, bounce and complaint evidence. A06 is open in the available history. |
| Billing and workflows | Local checkout replay produced one payment. Two local requests competed for one remaining plan recipient and exactly one was admitted. Hosted Test Mode reconciliation, refunds, cancellations and entitlement evidence remain pending. |
| UI and accessibility | Local HTTP smoke, three Chrome public screens and one reporting regression passed. Full browser coverage and WCAG 2.2 AA verification are pending. |
| Performance and coverage | Current contact-query and mixed HTTPS baselines are recorded. Sustained stress, backpressure, agreed targets and coverage evidence are pending. |
| Recovery, rollback and monitoring | Local CLI copy and restored sign-in passed. Require A11 replacement-host recovery with RTO/RPO, a pinned rollback rehearsal, and verified alerts. |
| Vulnerabilities and release | Open audit coverage and external evidence dependencies prevent a release decision. A12 requires owner approval for the pinned package and rollback artifact. |

[Engineering scorecard](ENGINEERING_SCORECARD.md) · [Paid staging runbook](docs/PAID_RELEASE.md) · [Defect register](docs/13-defects/MASTER_DEFECT_REGISTER.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
