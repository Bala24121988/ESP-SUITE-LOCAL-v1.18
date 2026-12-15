# Master task register

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-011 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

| ID | Work and owner role | Dependencies | Status | Acceptance evidence |
| --- | --- | --- | --- | --- |
| ENG-001 | Source discovery and Windows checkpoint · Release engineering | Source export | TEST PASSED for local baseline | [Batch](../16-engineering-history/2026-12-15-baseline.md). Derive release attribution when provenance arrives. |
| ENG-002 | Isolated package suite · QA | WSL Linux loopback-only namespace, OpenSSL | TEST PASSED | All 18 runner invocations passed. [Evidence](../09-testing/TEST_EVIDENCE_INDEX.md) |
| ENG-003 | Tenant scope, formal security and rendered UI · Security/QA/UI | Two synthetic tenants, browser environment, isolated checks | IN PROGRESS | Tenant authorization matrix and rendered desktop/mobile and keyboard evidence. [Threat model](../06-security/THREAT_MODEL.md) |
| ENG-004 | Delivery report empty state · UI engineering | Confirm behavior on empty data | TEST PASSED | UI-TC-002, [UI-0001](../13-defects/MASTER_DEFECT_REGISTER.md). |
| ENG-005 | Capacity, contention and recovery · Performance/SRE | Representative synthetic data and workload approvals for acceptance targets | TEST PENDING | Per-journey latency, queue throughput, coverage, and local and deployed recovery measurements. |
| ENG-006 | Hosted pilot and merchant sandbox · Integration engineering | Approved staging, certificates, Test Mode account and plans | BLOCKED | Password/MFA, trusted proxy, test capture/refund/cancellation, replay, quota and alerts. |
| ENG-007 | A06, A11 and A12 evidence · Release/SRE | Authorized production scopes and approval, pinned release + rollback | OWNER APPROVAL REQUIRED | Signed provider feedback, replacement-host recovery and owner acceptance. |
| ENG-008 | Compliance and benchmark gap analysis · Product/compliance | Source-backed controls and jurisdiction decisions | DOCUMENTED initial gaps | [Compliance register](../12-compliance/COMPLIANCE_GAP_REPORT.md). Owner/legal review pending. |
| ENG-009 | Integrate Commercial RC3 · Release engineering | RC3 ZIP, reference v1.18 ZIP and existing local changes | TEST PASSED locally | [Archive provenance, merge and verification](../16-engineering-history/2026-12-15-rc3-integration.md). |

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
