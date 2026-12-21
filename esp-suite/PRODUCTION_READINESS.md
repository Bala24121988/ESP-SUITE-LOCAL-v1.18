# Production readiness

ENG-023 provides local rendered commercial-mode TLS/proxy evidence in three engines, including mandatory MFA and held API admission. Reuse it at its exact scope. Actual deployed proxy/certificate/DNS/merchant/feedback/operational acceptance and actual assistive-technology conformance remain open. A06/A12 are not closed; Yahoo remains pending. [Evidence and boundaries](docs/16-engineering-history/2026-12-18-commercial-browser.md)

December 18 ENG-022 closes the local specialized Python SAST and independent rendering-engine execution gaps at their recorded scopes. Six accessibility findings are fixed; Firefox/WebKit each pass 91 checks. Raw Bandit has zero high and 47 context-reviewed findings. Actual screen-reader/full conformance, final deployed commercial journeys and A06/A12 remain open. [Evidence](docs/16-engineering-history/2026-12-18-security-accessibility.md)

December 18 ENG-021 passed expanded local isolation/commercial handlers, real SQLite pressure, bounded scheduler, 11,520-request HTTPS measurement and pinned source/snapshot rollback. Source packaging now excludes workspace data and has per-file/archive checksums. Full conformance, deployed journeys, operational evidence and A06/A12 remain open. [Evidence and limitations](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md)

## Current candidate and release gates

Commercial RC3 now uses schema 16. The schema 15 remediation results remain in the historical test record. The [current checkpoint](CURRENT_CHECKPOINT.md) records subsequent local verification, and the [production handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md) records commissioning scope. Production approval remains **BLOCKED**.

- Validate the approved production proxy, trusted HTTPS origin, DNS and operational limits under the restricted service identity. Preserve the delivery holds.
- The observed Postal 3.5.0 digest passed isolated signing of both unsubscribe headers. Record the formal release-pin approval, verify deployed opt-out and its delivered MIME, and obtain authenticated production DSN and Yahoo complaint evidence for A06.
- Complete hosted Razorpay Test Mode with the authorized merchant and approval scope. Live billing has its own acceptance.
- Rehearse upgrade and rollback with the actual pinned pre-upgrade archive and snapshot. Verify required alerts and record the applicable backup evidence. [Operations runbook](docs/11-devops/OPERATIONAL_RUNBOOK.md)
- Complete the role/tenant and WCAG 2.2 AA checks and representative sustained load and backpressure testing. Obtain written A12 approval for the exact app, configuration and rollback artifacts. [Current evidence](docs/09-testing/REMEDIATION_VERIFICATION.md)

## A11 exception in the A12 decision

A11 is **CLOSED — OWNER-APPROVED RECOVERY EXCEPTION**, confirmed on 2026-12-17 at 12:36 UTC / 18:06 IST. Existing Hostinger VPS backups, encrypted application backups, Google Drive offsite copies, offline recovery keys and accepted isolated restore evidence support the administrative closure. Actual replacement-host recovery and measured production RTO/RPO remain unverified. Carry the exception and its residual risk into the written A12 decision. A12 still requires A06 acceptance, the pinned release and rollback, the release-specific rollback rehearsal, applicable operational evidence and written launch approval. [Disaster recovery and residual risk](docs/11-devops/OPERATIONAL_RUNBOOK.md#production-disaster-recovery-exception)

## A12 evidence still due

| Release area | Outstanding evidence |
| --- | --- |
| Production mail | Authenticated asynchronous production DSN and an authenticated complaint, each joined to its original receipt, tenant reservation and recipient. Confirm the active Yahoo Complaint Feedback Loop and report routing. Verify delivered marketing MIME and the approved deployed one-click route. |
| Release identity | Approve the Postal digest as a release pin. Record the exact application artifact, deployed configuration, schema and compatible rollback artifact. The observed Postal digest already passed isolated signing of both headers. |
| Application acceptance | Complete remaining tenant-role and accessibility coverage and representative load and backpressure checks. Verify mailbox ownership if public registration is in scope and hosted Razorpay Test Mode if checkout is in scope. |
| Operations and sign-off | Verify the deployed HTTPS proxy, DNS, operational safeguards and alerts. Record the release-specific backup and rollback rehearsal, the A11 exception and residual risk, and written owner approval. Keep delivery held pending disposition of the mandatory gates. |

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
| Recovery, rollback and monitoring | Local CLI copy and restored sign-in passed. A11 is closed under the owner-approved recovery exception. A12 retains a pinned rollback rehearsal and verified alerts. |
| Vulnerabilities and release | Open audit coverage and external evidence dependencies prevent a release decision. A12 requires owner approval for the pinned package and rollback artifact. |

[Engineering scorecard](ENGINEERING_SCORECARD.md) · [Paid staging runbook](docs/PAID_RELEASE.md) · [Defect register](docs/13-defects/MASTER_DEFECT_REGISTER.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
