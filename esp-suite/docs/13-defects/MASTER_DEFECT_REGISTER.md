# Master defect register

## ENG-022 accessibility findings — December 18

| ID | Priority | Confirmed behavior and fix | Acceptance |
| --- | --- | --- | --- |
| A11Y-0005 | P2 | Brand accessible name mismatched visible text; use visible brand/product text with word separation. | Firefox/WebKit axe checks passed. |
| A11Y-0006 | P2 | Horizontal table regions were not keyboard focusable; supply named focusable regions through one shared helper. | Both engines reach and scroll the table using keyboard. |
| A11Y-0007 | P3 | A sign-in link target was 17 pixels tall with insufficient spacing; add a 24-pixel minimum. | Target-size rule passed in both engines. |
| A11Y-0008 | P2 | WebKit skipped the skip link in the initial Tab sequence; explicitly include it with tabindex 0. | First Tab, visible focus and Enter activation passed in Firefox/WebKit/Chrome. |
| A11Y-0009 | P2 | Editor action/palette divs had accessible labels without a valid naming role; add group roles. | Previously undecided ARIA checks resolved and passed. |
| A11Y-0010 | P2 | The visually hidden password-manager username field lacked an accessible label; name it Work email. | Both engines passed all password-step label checks. |

[Initial failure reports, files, commands and final 91-check-per-engine evidence](../16-engineering-history/2026-12-18-security-accessibility.md). No production acceptance is inferred.

## December 18 local assurance findings (ENG-021)

| ID | Severity | Root cause and remediation | Verification |
| --- | --- | --- | --- |
| API-0001 | P2 | SQLite writer contention escaped the admission handler and closed the HTTP connection. Bound API busy waits to 1,000 ms; return safe 503 JSON on admission/status storage errors. | Real lock produces 503 with no partial write; retry creates exactly one held reservation, replay creates none. |
| PERF-0002 | P2 | Eight concurrent HTTPS clients exceeded the inherited five-connection pending queue and one connection timed out. Set an explicit bounded backlog of 32. | Twelve rounds / 11,520 requests passed without failures; production capacity is not inferred. |
| UI-0022 | P3 | Long pilot sample addresses overflowed the overview at 320 pixels. Allow panel code text to wrap. | Chrome and Edge each passed 124 captures after the fix. |

[Initial failures, commands and evidence](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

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
