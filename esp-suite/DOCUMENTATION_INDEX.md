# Engineering documentation index

- [ENG-024 sixteen-client / 1.2-million-contact local capacity characterization](docs/16-engineering-history/2026-12-18-capacity.md)

- [ENG-023 commercial TLS browser journeys, failures, local/deployed boundaries](docs/16-engineering-history/2026-12-18-commercial-browser.md)
- [Actual assistive-technology acceptance protocol and unexecuted scenarios](docs/09-testing/ASSISTIVE_TECH_ACCEPTANCE.md)

- [ENG-022 security scan, contextual review, Firefox/WebKit accessibility and remaining acceptance](docs/16-engineering-history/2026-12-18-security-accessibility.md)

- [December 18 local commercial assurance: ENG-021, failures, evidence and release limits](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md)

## Commercial RC3 remediation

- [Engineering record, baseline, release decision and handoff](docs/16-engineering-history/2026-12-15-remediation.md)
- [Canonical defect register and individual root causes](docs/13-defects/MASTER_DEFECT_REGISTER.md) · [Implementation tracker](docs/13-defects/IMPLEMENTATION_TRACKER.md)
- [Security, tenant, state and transaction review](docs/06-security/REMEDIATION_SECURITY_AUDIT.md)
- [SQLite schema and rollback](docs/07-database/DATABASE_SCHEMA.md) · [Usage ledger benchmark](docs/10-performance/USAGE_LEDGER_OPTIMIZATION.md)
- [Test traceability, browser and Postal scope, and raw evidence](docs/09-testing/REMEDIATION_VERIFICATION.md)
- [Production gates and approvals](PRODUCTION_READINESS.md) · [Production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md) · [Engineering scorecard](ENGINEERING_SCORECARD.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-020 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Start with [project status](PROJECT_STATUS.md), [current checkpoint](CURRENT_CHECKPOINT.md), [handoff](HANDOFF.md), [master plan](MASTER_DEVELOPMENT_PLAN.md), [known issues](KNOWN_ISSUES.md), [next tasks](NEXT_TASKS.md) and [release notes](RELEASE_NOTES.md). [Repository instructions](AGENTS.md) · [Changelog](CHANGELOG.md)

Existing guides remain the main source for their subject. This table maps the requested subject areas to those guides and this audit's evidence. Expanded topics remain pending where the table identifies a verification gap.

| Area | Maintained record | Pending depth |
| --- | --- | --- |
| 00 Project management | [Inventory](docs/00-project-management/APPLICATION_INVENTORY.md), [task tracker](docs/00-project-management/TASK_TRACKER.md) | Approved product and nonfunctional release targets. |
| 01 Architecture | [Architecture and implementation plan](docs/ARCHITECTURE.md) | Confirm production service topology from approved records. |
| 02 UI and UX | [UI audit](docs/02-ui-ux/UI_UX_AUDIT.md), [design system](docs/02-ui-ux/DESIGN_SYSTEM.md) | Firefox and WebKit runs, screen-reader pass, and pilot and commercial page sweep. |
| 03 Functional modules | [Feature and route inventory](docs/00-project-management/APPLICATION_INVENTORY.md), [README](README.md) | Per-feature acceptance and regression outcomes. |
| 04 Email engine | [Architecture and lifecycle](docs/ARCHITECTURE.md), [assurance report](docs/04-email-engine/EMAIL_ENGINE_ACCEPTANCE.md) | Provider feedback, DSNs, real DNS, and durable queue capacity. |
| 05 Code assurance | [Code quality audit](docs/05-code-assurance/CODE_QUALITY_AUDIT.md) | Dependency/runtime security scans and cross-module review. |
| 06 Security | [Threat model and verification scope](docs/06-security/THREAT_MODEL.md) | Full ASVS evidence and deployed controls. |
| 07 Database | [Schema inventory](docs/07-database/DATABASE_SCHEMA.md) | Full migrations, query plans, retention and backed-up data policy. |
| 08 API | [API specification](docs/08-api/API_SPECIFICATION.md), [route inventory](docs/00-project-management/APPLICATION_INVENTORY.md), [API walkthrough](README.md#local-api) | Contract automation and parsed error coverage. |
| 09 Testing | [Evidence index](docs/09-testing/TEST_EVIDENCE_INDEX.md) | Isolated full package, cross-browser, tenant-scope and recovery suites. |
| 10 Performance | [Performance baseline](docs/10-performance/PERFORMANCE_BASELINE.md) | Representative concurrent workflows, queue and stress targets. |
| 11 DevOps | [Operational runbook](docs/11-devops/OPERATIONAL_RUNBOOK.md), [pilot runbook](docs/PILOT.md), [paid staging and rollback](docs/PAID_RELEASE.md) | Deployed topology, monitoring, replacement-host rehearsal. |
| 12 Compliance | [Compliance gap report](docs/12-compliance/COMPLIANCE_GAP_REPORT.md) | Legal applicability, policies and deployed evidence. |
| 13 Defects | [Master defect register](docs/13-defects/MASTER_DEFECT_REGISTER.md) | Additional confirmed findings as tests run. |
| 14 Release | [Commercial RC3 guide](docs/COMMERCIAL_RELEASE.md), [RC3 integration evidence](docs/16-engineering-history/2026-12-15-rc3-integration.md), [production readiness](PRODUCTION_READINESS.md), [engineering scorecard](ENGINEERING_SCORECARD.md) | Approved release, rollback and post-release monitoring evidence. |
| 15 User guides | [Customer and platform walkthroughs](README.md), [pilot coordinator guide](docs/PILOT.md), [billing guide](docs/BILLING.md) | Role-specific acceptance walkthroughs for hosted pilot. |
| 16 Engineering history | [Daily log](docs/16-engineering-history/DAILY_ENGINEERING_LOG.md), [handoff](HANDOFF.md) | Canonical Git and operations history when supplied. |

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
