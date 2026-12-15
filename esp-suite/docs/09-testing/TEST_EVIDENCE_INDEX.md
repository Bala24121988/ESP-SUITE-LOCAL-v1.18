# Test register and evidence index

The current candidate is Commercial RC3 with schema 15. The [remediation verification record](REMEDIATION_VERIFICATION.md) holds 20 packaged results, nine targeted cases, traceability, Windows and Chrome evidence, migration and performance, and the blocked Postal image check.

Commercial RC3 results supersede this v1.18 test run for the integrated checkout. See [RC3 verification](../16-engineering-history/2026-12-15-rc3-integration.md) for the 19 packaged checks, schema 14 upgrade, and commercial listener smoke.

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-040 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Local results are from Windows with Python 3.15.2, SQLite 3.53.4, Node 26.15.0 and OpenSSL 3.5.6, and Ubuntu 24.04 WSL with Python 3.12.3 and OpenSSL 3.0.13 on 15 December 2026. The [portable runner](../../verify_local_baseline.py) creates and removes its own fixtures. The [batch report](../16-engineering-history/2026-12-15-baseline.md) records timing and status. Code coverage remains unmeasured.

| Case | Requirement and objective | Execution and data | Expected / Actual | Status and regression |
| --- | --- | --- | --- | --- |
| DB-TC-001 | ENG-001 and schema 13 migration compatibility | Initialize synthetic data, model schema 12 by removing the v13 table, reopen with the current app, compare tenants and inspect integrity/foreign keys. | v13 table recreated and empty, existing tenant rows and integrity preserved / matched. | TEST PASSED, retain for migration changes. |
| UI-TC-001 | ENG-001 signed-in basic portal availability | Start two individual loopback portal handlers against one disposable demo fixture. Sign in with the local administrator and owner, fetch 13 main pages. | Login form and 13 HTTP 200 responses / matched. | TEST PASSED, retain for routing or identity changes. |
| UI-TC-002 | ENG-004 empty delivery report | Using the same fixture, fetch Analytics and its seven-day CSV before any suite submission. | Empty message in HTML, seven zero-count CSV rows / before patch the message was absent, after patch both checks matched. | TEST PASSED after fix, relates to [UI-0001](../13-defects/MASTER_DEFECT_REGISTER.md). |
| UI-TC-003 | ENG-003 desktop browser smoke | Open both sign-in pages and demo registration in a temporary Chrome tab against the synthetic demo. | Page headings, sign-in labels, registration fields and return link exposed / matched. | TEST PASSED for three public screens. |
| RECOVERY-TC-001 | ENG-001 CLI snapshot and restore | Stop synthetic portal handlers, invoke CLI snapshot and restore into an unused directory, compare dumps and sign in to the recovered workspace. | Identical logical contents, no orphan rows or new suite submissions, sign-in works / matched. | TEST PASSED locally, retain for migration and backup changes. A11 remains open. |
| EMAIL-TC-001 | ENG-003 held admission and suppression | Submit a synthetic consented message, replay it, retrieve the receipt and suppress the recipient before a new attempt. | One held reservation and zero dispatch attempts, matching stable replay and later admission denied / matched. | TEST PASSED locally. |
| TENANT-TC-001 | ENG-003 contact and analytics isolation | Sign in as owners of Northstar and Papertrail, add one Northstar contact and submit one held message. Read the two portals' contact lists and delivery-report exports as each owner. | Contact visible only to its owner, report count one for Northstar and zero for Papertrail / matched. | TEST PASSED for these reads. Other tenant resources pending. |
| BILLING-TC-001 | ENG-003 test entitlement and last-recipient contention | Approve an invited synthetic tenant, confirm simulated paid checkout twice, seed usage to one remaining recipient, and dispatch two concurrent loopback API submissions. | One recorded payment, exactly one accepted submission and one quota denial, final usage equals allowance / matched. | TEST PASSED for local simulation. Hosted merchant acceptance pending. |
| UI-TC-004 | ENG-015 rendered route matrix and interactions | `node verify_ui_matrix.mjs . docs/09-testing/evidence/ui-matrix after` against a disposable demo in Chrome 159. Every navigation route at 1366 px, and key routes at 1920, 768 and 390 px. Then the skip link, destructive confirmation, Access Manage and editor rail. | No labelling, scope, target-size or overflow findings, and every interaction assertion true / matched. One favicon 404 recorded. | TEST PASSED in Chrome only. [Before](evidence/ui-matrix/before/report.json) · [After](evidence/ui-matrix/after/report.json) · [Audit](../02-ui-ux/UI_UX_AUDIT.md) |
| UI-TC-005 | ENG-016 route matrix with pilot, offline payment and accessibility-tree checks | `node verify_ui_matrix.mjs . docs/09-testing/evidence/ui-matrix final` in Chrome 159, repeated in Edge 159. The demo phase is unchanged. A held pilot phase from `verify_ui_pilot.py` covers registrations, the plan catalog, public plans, registration and client billing, including a pending test checkout with the offline fixture. | No findings and no console errors in either browser. Pilot **Decline** requires confirmation, and the pending checkout offers the test checkout link. | TEST PASSED in Chrome and Edge, both Blink. [Chrome](evidence/ui-matrix/final/report.json) · [Edge](evidence/ui-matrix/final-edge/report.json) · [Audit](../02-ui-ux/UI_UX_AUDIT.md) |
| PERF-TC-001 | ENG-005 contact-query baseline | Seed up to 1M synthetic contacts, collect five samples per query at each size and confirm row/count behavior. | Queries return 50 rows and accurate counts / matched. | TEST PASSED for workload assertions. Capacity acceptance pending. [Performance results](../10-performance/PERFORMANCE_BASELINE.md) |
| PERF-TC-002 | ENG-005 mixed HTTPS baseline | Run `measure_suite.py` in isolated WSL with 12 synthetic tenants, four concurrent clients and 480 requests. | Intended workloads complete. Each distinct request reserves one held message and each replay retains the original / matched, zero failures. | TEST PASSED for workload assertions. Capacity acceptance pending. [Performance results](../10-performance/PERFORMANCE_BASELINE.md) |
| PERF-TC-003 | ENG-005 legacy preview baseline | Run `measure_preview.py` in isolated WSL, 400 reads per shallow preview through four clients and 24 concurrent workflow retries. | No failed reads and one event and usage row for concurrent replay, with tested rollback / matched. | TEST PASSED for preview workload assertions. [Performance results](../10-performance/PERFORMANCE_BASELINE.md) |
| REL-TC-001 | ENG-002 packaged release regression | Ran `verify_release.py` in an unprivileged Ubuntu 24.04 WSL network namespace with only loopback enabled. | All 13 source pins and 18 runner invocations pass / matched. | TEST PASSED locally. |

### Isolated package results, 14:19:15 IST

All commands below exited successfully from [verify_release.py](../../verify_release.py).

| Scripts | Verified scope |
| --- | --- |
| `verify_suite.py` with and without the Unix server class | Integrated roles and tenant scope, idempotent API and campaign holds, billing, scheduler and snapshot behavior. |
| `verify_scheduling.py`, `verify_suite_tls.py`, `verify_suite_unsubscribe.py` | Scheduler durability and pause, HTTPS and MFA, one-click unsubscribe, consent and tenant scope. |
| `verify_campaign_reviews.py`, `verify_signup_forms.py`, `verify_template_rendering.py`, `verify_visual_editor.py`, `verify_creator_suite.py` | Audience snapshots, approval, signup consent, safe rendering, scoped editor data, fixtures for AI and mobile channels. |
| `verify_delivery_lab.py`, `verify_onboarding_reports.py`, `verify_pilot.py`, `verify_pilot_password.py`, `verify_client_billing.py` | Simulated signed delivery outcomes, tenant reports, pilot invitation and password/MFA, test payment correlation and reconciliation. |
| `verify_preview_security.py`, `verify.py`, `verify_customer.py` | Legacy portal and integrated security controls, credential lifecycle, audience records and isolated customer workflows. |

The Ruby Postal helper remains outside the Python package runner. The original Windows invocation stopped at the Linux namespace prerequisite. WSL's sudo invocation required a password. The final WSL run used an unprivileged user and network namespace without changing that prerequisite.

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
