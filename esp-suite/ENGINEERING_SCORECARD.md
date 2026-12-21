# Engineering scorecard

ENG-023/024 add actual commercial-mode TLS/proxy browser verification in three engines and a passing 16-client/1.2M-contact workload (19,200 requests, no failures/dispatch). These close local execution gaps; actual AT/full conformance, production capacity targets and external/deployed acceptance remain open. [Browser](docs/16-engineering-history/2026-12-18-commercial-browser.md) / [capacity](docs/16-engineering-history/2026-12-18-capacity.md) evidence.

ENG-022 adds 34-file Python SAST/context review and Firefox/WebKit automated accessibility (91 checks each, zero violations/unresolved automated cases). All 47 raw scanner findings remain visible with review rationale. This does not grant full WCAG/ASVS or deployed acceptance. [Evidence and remaining gaps](docs/16-engineering-history/2026-12-18-security-accessibility.md)

December 18 ENG-021 supersedes the local counts below: 73 pins, 24 packaged invocations, 25 real commercial routes, broader resource/role denial tests, three resilience cases, 11,520 HTTPS requests and pinned local recovery passed. Chrome/Edge each passed 124 captures. A11 is closed under its existing owner exception; A06/A12 remain open. No aggregate commercial-readiness percentage is assigned. [Evidence and limits](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md)

## Commercial RC3 schema 15 evidence

| Category | Weight | Observed evidence and remaining coverage |
| --- | ---: | --- |
| Functional correctness | 10% | Four supplied defects verified locally. Hosted end-to-end journeys remain open. |
| Cybersecurity | 15% | Local controls reviewed and package fixtures passed. Deployment and full security assessment unverified. |
| Multi-tenant isolation | 15% | Scope and roles passed selected synthetic fixtures. Full resource matrix and deployed isolation unverified. |
| Email compliance and infrastructure | 15% | Stored MIME, opt-out and signed feedback simulations passed. Postal/DKIM and live feedback blocked. |
| Financial and transaction integrity | 10% | Unordered refunds, AI ledger concurrency and injected rollback passed. Hosted merchant acceptance unverified. |
| Database integrity and performance | 10% | Migration integrity and measurable workload gains verified locally. Sustained deployed capacity unverified. |
| Automated testing | 10% | 20 packaged invocations passed, including nine targeted cases. Full coverage measurement unverified. |
| Reliability and recovery | 5% | Local copy, restart and interrupt recovery passed. A11 and operational alerting open. |
| Code maintainability | 5% | Existing component boundaries retained and 65 pins verified. Specialized SAST and deeper maintainability metrics unverified. |
| UI/UX and accessibility | 3% | Chrome desktop/mobile smoke passed. WCAG 2.2 AA unverified. |
| Documentation | 2% | Defect, checkpoint, assurance and evidence records maintained. |

No aggregate score is assigned while external and incomplete categories remain open. [Evidence](docs/09-testing/REMEDIATION_VERIFICATION.md)

## Historical schema 13 scorecard

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-044 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The weights are retained from the engineering brief. Each scored category has five evidence criteria worth 20 points each. The table lists criteria supported by this batch or the checked-in implementation. Scores measure evidence for that defined local criterion set. A category marked UNVERIFIED still requires evidence for the overall assessment, so an aggregate score is withheld.

| Category | Weight | Score | Evidence and unresolved criteria |
| --- | ---: | ---: | --- |
| Software architecture | 8% | 60 | Separate portal composition, module boundaries and durable workers observed. Deployed topology and tested fault boundaries pending. [Architecture](docs/ARCHITECTURE.md) |
| Multi-tenant isolation | 12% | 60 | Packaged customer scope, message API scope and two-tenant export checks passed. Full resource/role coverage and deployed isolation pending. [Threat model](docs/06-security/THREAT_MODEL.md) |
| UI/UX architecture | 10% | 60 | Shared design tokens, responsive component styles and initial rendered desktop smoke. Broader browser and accessibility verification pending. [UI audit](docs/02-ui-ux/UI_UX_AUDIT.md) |
| Functional completeness | 10% | UNVERIFIED | Inventory recorded. Workflow acceptance and approved requirements pending. [Inventory](docs/00-project-management/APPLICATION_INVENTORY.md) |
| Code quality | 8% | 40 | Python syntax and JavaScript parsing passed. Maintainability, tooling and dependency assurance pending. [Code audit](docs/05-code-assurance/CODE_QUALITY_AUDIT.md) |
| Cybersecurity | 12% | UNVERIFIED | Threat model and control inventory recorded. Full control verification and residual review pending. [Threat model](docs/06-security/THREAT_MODEL.md) |
| Email infrastructure | 12% | 60 | Held admission, one-click opt-out and signed provider-fixture results passed locally. Deployed sender authentication and real feedback remain open. [Email acceptance](docs/04-email-engine/EMAIL_ENGINE_ACCEPTANCE.md) |
| Database engineering | 5% | 60 | Schema inventory, schema 12-to-13 fixture, integrity and referential checks. Comprehensive migrations and deployed query plans pending. [Database](docs/07-database/DATABASE_SCHEMA.md) |
| API engineering | 4% | 60 | Source-backed route inventory, published admission/replay contract and loopback contract tests. Hosted provider and deployed service contract checks pending. [API specification](docs/08-api/API_SPECIFICATION.md) |
| Testing and QA | 8% | 60 | Packaged suite, portable checks and dated evidence passed. Complete browser coverage and measured code coverage pending. [Test register](docs/09-testing/TEST_EVIDENCE_INDEX.md) |
| Performance | 4% | 40 | Audience query measured to 1M contacts and mixed concurrent HTTPS measured locally. Approved targets, sustained queue performance and stress evidence pending. [Performance baseline](docs/10-performance/PERFORMANCE_BASELINE.md) |
| DevOps and recovery | 4% | 40 | Local CLI snapshot/restore and restored sign-in verified. Deployed monitoring, rollback and A11 pending. [Readiness](PRODUCTION_READINESS.md) |
| Documentation | 3% | 60 | Maintained architecture, central index and local handoff evidence. Full product/testing documents and canonical release attribution pending. [Index](DOCUMENTATION_INDEX.md) |
| **Total** | **100%** | **UNVERIFIED** | [Production-readiness gates](PRODUCTION_READINESS.md) determine acceptance. |

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
