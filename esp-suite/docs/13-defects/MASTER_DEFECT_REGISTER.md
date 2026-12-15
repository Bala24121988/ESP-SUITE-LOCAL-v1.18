# Master defect register

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-012 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

| Field | UI-0001 | DOC-0001 |
| --- | --- | --- |
| Discovered | 2026-12-15 | 2026-12-15 |
| Scope and module | Both integrated portals, all tenants with no admissions in the period, delivery reporting | Source export and release attribution |
| Severity | P3 | P2 |
| Business and technical impact | A workspace with no activity sees a filled table of zero counts, obscuring its empty state | A release or rollback could be associated with the wrong artifact or schema |
| Reproduction | Open Analytics in a fresh synthetic workspace with no submissions and select seven days | Compare the outer folder label, maintained architecture header and `suite.SCHEMA_VERSION` |
| Expected and actual | Expected empty-state message. Received seven zero rows in HTML. | Expected an attributable source version. Export label, historical docs and runtime schema differ and Git metadata is absent. |
| Root cause | `summarize()` always returns every date. The HTML table only treats an empty argument as empty. | Historical guides cover v1.17 and were delivered inside the later-labeled export. Package identity has no verified tag in this workspace. |
| Source | [Shared report view](../../customer_views.py#L589), [report data](../../suite_reports.py#L15) | [Runtime schema](../../suite.py#L46), [Architecture](../ARCHITECTURE.md) |
| Remediation | Render the empty state when the total admissions are zero. Retain all dates once there is activity. | Record discrepancy and obtain the canonical artifact, tag or history. |
| Implementation and regression | UI-TC-002 checks HTML and seven CSV dates. The existing report suite covers nonempty exports. | Source pins and schema migration check recorded under ENG-001. Verify a canonical archive before deployment. |
| Status and acceptance | IMPLEMENTED, TEST PASSED locally, owner acceptance pending | DOCUMENTED, provenance unresolved |

[Execution evidence](../16-engineering-history/2026-12-15-baseline.md)

## ENG-015 portal UI defects

UI-0002 through UI-0012, UI-0019, A11Y-0001 through A11Y-0003, CSS-0001, RESP-0001 and TEST-0002 are recorded with before and after evidence in the [UI audit](../02-ui-ux/UI_UX_AUDIT.md#eng-015-design-system-consolidation--2026-12-15). All are fixed. UI-0019 was fixed in ENG-016, which also recorded PERF-UI-0001, UI-0020, UI-0021 and A11Y-0004 as fixed in the [same audit](../02-ui-ux/UI_UX_AUDIT.md#eng-016-eng-015-open-items--2026-12-15).

## RC3 integration regressions

| ID | Priority | Confirmed issue | Record |
| --- | --- | --- | --- |
| ESP-EMAIL-001 | P1 | Welcome automation omits both one-click headers | [Defect](ESP-EMAIL-001.md) |
| ESP-BILLING-001 | P2 | Refund intake loses events ahead of charge reconciliation | [Defect](ESP-BILLING-001.md) |
| ESP-AI-001 | P2 | Expired draft retry rolls back the refund it reports | [Defect](ESP-AI-001.md) |
| ESP-DB-001 | P2 | Tenant quota queries scan the usage ledger under the SQLite write lock | [Defect](ESP-DB-001.md) |
| ESP-BILLING-002 | P2 | Malformed provider snapshot can stop the Test Mode worker | [Defect](ESP-BILLING-002.md) |

All five records have local verification. The release gates track hosted merchant, Postal/DKIM, deployment, capacity and owner acceptance. [Execution evidence](../09-testing/REMEDIATION_VERIFICATION.md)

| ID | Severity and scope | Finding and resolution | Evidence |
| --- | --- | --- | --- |
| TEST-0001 | P2 · release verification | Legacy migration fixtures retained the schema 14 commercial table when modeling old schemas. Restored the intended fixture shape without changing application migration. | Original legacy assertions and the 19-check package now pass. |
| AUTH-0001 | P2 · optional MFA account view | RC3 re-displayed the pending setup key on a normal account visit, changing the v1.18 one-time behavior. The setup screen can be reopened during required enrollment. Optional enrollment again returns the key only when initiated. | Existing optional MFA assertion and RC3 enrollment fixture both pass. |

Both issues were identified and fixed on 2026-12-15. Deployment acceptance is pending. [RC3 evidence](../16-engineering-history/2026-12-15-rc3-integration.md)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
