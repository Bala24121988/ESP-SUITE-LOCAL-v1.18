# ESP Suite engineering instructions

## 1. Active project baseline

The active Commercial RC3 remediation uses SQLite schema 16 after ENG-017 open sign-up. Use the [current checkpoint](CURRENT_CHECKPOINT.md) and [ENG-010 engineering record](docs/16-engineering-history/2026-12-15-remediation.md) for active source, dependencies and release gates. Verify any subsequent changes against the current checkout.

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-001 · proposed rev. 2 |
| Application | v1.18 export label · active SQLite schema 16 (reported after ENG-017) |
| Historical baseline | Revision 1 recorded SQLite schema 13 |
| Original creation / update | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Proposed revision date | 2026-12-17 |
| Responsible role | ESP engineering |

## 2. Mandatory project continuity

- Begin with [current checkpoint](CURRENT_CHECKPOINT.md), [production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md), [local handoff](HANDOFF.md), [status](PROJECT_STATUS.md), [open issues](KNOWN_ISSUES.md), [next tasks](NEXT_TASKS.md), and the [documentation index](DOCUMENTATION_INDEX.md). Historical acceptance remains in its original records.
- Confirm the source artifact and Git metadata before changing release attribution. In an export, use available source pins and record the missing commit.
- Keep the existing Python, SQLite and two-portal architecture unless the owner approves a change. Preserve tenant scope and the delivery hold.
- Identify completed, pending, failed and blocked tasks before implementation. Follow the owner-approved roadmap and continue from the latest verified checkpoint.
- Reuse existing code, infrastructure, schemas, interfaces and acceptance evidence. Do not repeat completed work unless a specific regression or changed dependency requires targeted verification.
- Distinguish implementation, isolated testing, deployment, production acceptance and commercial release. A failed recheck does not invalidate unrelated accepted work.
- Reconcile conflicting records explicitly; do not silently replace historical evidence or infer successful execution.
- Continue independent authorized tasks when external dependencies are blocked.

## 3. Engineering standards

Act as a senior software engineer, solution architect, database engineer, DevSecOps engineer, QA engineer and UI/UX engineer. Deliver maintainable commercial software using the existing architecture.

- Inspect relevant implementation and dependencies before writing code. Avoid duplicate modules, broad refactors and unnecessary dependencies.
- Preserve tenant-scoped authorization. Treat users as authenticated individuals and tenants as customer workspaces; use the existing membership and permission model. Verify ENG-017 open sign-up rather than rebuilding it.
- Separate registration and dashboard access from sending authorization. Enforce tenant-level quotas, credentials, billing, consent and suppression. Never trust an unverified client-supplied tenant ID.
- Preserve both portals and enforce separation of Super Admin and customer privileges. Maintain accessible, responsive, functional interfaces, including loading, empty and error states.
- Use versioned, reversible migrations where applicable. Validate database integrity, transactions, concurrency and indexes with measured evidence before proposing architectural changes.
- Protect authentication, sessions, secrets, tenant isolation, webhooks, replay handling and input validation. Preserve existing security controls.
- Verify required unsubscribe behavior consistently across applicable API, campaign and automation messages. Do not assume historical acceptance applies to modified code.

## 4. Testing and release boundaries

- Use disposable workspaces, synthetic recipients, held delivery and provider fixtures for local checks. Follow the packaged verifier's loopback-only prerequisite.
- Link each change to a task or defect and record fresh test and acceptance evidence. Use [the task register](docs/00-project-management/TASK_TRACKER.md) and [engineering history](docs/16-engineering-history/DAILY_ENGINEERING_LOG.md).
- Run targeted unit, integration, regression, tenant-isolation and security tests for affected behavior. Run comprehensive suites at appropriate integration or release checkpoints.
- Record actual commands, exit codes and results. Investigate the exact cause of failures; never claim a test passed without execution evidence.
- Obtain explicit owner approval before changing production infrastructure, using live providers, contacting customers, releasing holds, committing to a major architectural change, or granting commercial acceptance. Keep secrets and customer data out of evidence.
- No unapproved production deployments, destructive migrations, additional infrastructure purchases or version changes.

## 5. Production server reconciliation

The local ESP Suite checkout and Hostinger production server have separate implementation and acceptance records. Reuse production evidence only when source, schema, image, interfaces, configuration and acceptance scope are compatible.

### Observed production environment (2026-12-17)

- Hostinger VPS: `srv2260280`, `200.97.184.194`.
- Server project: `/opt/esp-commercial-v18`.
- Postal: `3.5.0`; SMTP container: `postal-smtp-1`.
- Observed running image ID: `sha256:b49888939e60708a2e0020538bde5dd0799578a93936ce372ae856e59bc4649b`.
- Observed repository reference: `ghcr.io/postalserver/postal@sha256:b49888939e60708a2e0020538bde5dd0799578a93936ce372ae856e59bc4649b`.

The owner supplied Docker inspection results showing matching running and inspected image IDs. This identifies the observed image, not independent formal approval of the release pin. Reconcile against canonical release records before using it for acceptance. Use authorized read-only evidence retrieval only; never embed credentials.

### Historical commissioning checkpoint (2026-12-14, owner-reported)

- Nine of twelve V1.8 gates closed; A06, A11 and A12 remained open. Reconcile newer server records before treating this as current.
- A10 closed: one authorized Gmail delivery, DKIM PASS for mssketch.com, signed Postal delivery matched the V1.8 reservation; webhook retry issues corrected without resending. Do not resend A10.
- A06 isolated asynchronous DSN passed: original SMTP 250 at 08:14:57.745 UTC; separate RFC 3464 DSN 250 at 08:14:57.858 UTC; signed MessageBounced and authenticated lookup matched original receipt and exact reservation at 08:15:02.711 UTC (13:45:02.711 IST). Permanent failure candidate classified; no suppression written. Disposable containers removed. Do not repeat accepted isolated tests unless justified.
- Remaining A06 production requirements: authenticated asynchronous DSN correlation and verified individual provider complaint feedback. The historical Yahoo dashboard entry is retained. Current Complaint Feedback Loop enrollment and report routing await provider confirmation following Yahoo's SMTP-focused reply. Both one-click headers passed isolated DKIM verification. Applicable deployed HTTPS routing and delivered MIME evidence remain open.
- A11 is **CLOSED — OWNER-APPROVED RECOVERY EXCEPTION** as of 2026-12-17 12:36 UTC / 18:06 IST. Preserve the existing Hostinger backup arrangement, encrypted application backups, Google Drive offsite backups, offline recovery keys and accepted isolated restoration evidence. Replacement-host recovery and production RTO/RPO remain unverified.
- A12 requires the remaining mandatory acceptance evidence and written owner approval. Carry the A11 exception and residual recovery risk into the A12 release record. Keep the release-specific rollback rehearsal, backup evidence and monitoring checks in scope.
- Preserve production delivery holds and locked custody. No additional external test messages without explicit authorization.

Canonical server DSN evidence: `/opt/esp-commercial-v18/docs/MS_Sketch_ESP_CODEX_HANDOFF.md#december-14-isolated-asynchronous-smtp-and-dsn-accepted`.

Maintain current commissioning and Postal verification in the [production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md). Require a pinned image and an authorized, network-disabled container when a changed dependency or regression calls for rerunning the signing verifier.

## 6. Documentation and efficient execution

- Maintain existing architecture, task, checkpoint, bug, test, security, deployment, rollback, recovery and release records as indexed by DOCUMENTATION_INDEX.md.
- Record unique task ID, UTC and IST timestamps, previous checkpoint, objective, modified files, executed commands (redacted where necessary), actual exit codes, evidence, defects, blockers, status and next authorized action.
- Preserve historical failures and acceptance scope. Update relevant records after significant milestones; avoid duplicating documentation.
- Use targeted searches and source inspection. Avoid repeatedly analyzing the entire repository or requesting information already available. Minimize token usage without compromising engineering quality.
- Before an executable task, state the latest verified checkpoint, current task and expected outcome. After execution, report changes, actual tests, remaining blockers, production impact and next action. Use an open-only task list for routine progress.

## 7. Immediate continuation instruction

Follow AGENTS.md and read the latest verified project checkpoint. Continue the next authorized incomplete task. Fix defects, implement pending functionality, execute relevant tests and update permanent project documentation. Do not repeat completed work. Continue independent tasks when external dependencies are blocked. Minimize token usage without compromising engineering quality.

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
