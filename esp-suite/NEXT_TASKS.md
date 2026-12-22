# Next engineering tasks

ENG-036 supersedes the December 18 staging and deployment status below. See [current checkpoint](CURRENT_CHECKPOINT.md) and [operator handoff](HANDOFF.md). Remaining acceptance includes the hosted payment and signed webhook, merchant and Google settings, an approved tenant and broker identity, production feedback and one-click evidence, assistive technology assessment, operational load and recovery evidence, and the final A12 release decision.

Current at 2026-12-18 09:43 UTC / 15:13 IST. The [checkpoint](CURRENT_CHECKPOINT.md) retains the accepted ENG-021 through ENG-024 history, including the three commercial browser journeys and bounded capacity measurement.

| Open task | Evidence needed for closure |
| --- | --- |
| ENG-003 accessibility | Execute the [assistive technology protocol](docs/09-testing/ASSISTIVE_TECH_ACCEPTANCE.md) with an actual reader and complete the WCAG assessment. |
| ENG-003 security | Assess the applicable controls in the [ASVS matrix](docs/06-security/ASVS_5_0_MATRIX.csv), including controls specific to deployment. |
| ENG-005 operations | Approved workload, soak duration and topology, deployed monitoring, backup and release-specific rollback evidence. Carry the A11 recovery exception into A12. |
| ENG-006 commercial deployment | Approved staging HTTPS/proxy, restricted service account, real DNS ownership and hosted merchant Test Mode evidence against the candidate. |
| ENG-007 commissioning | A06 requires authenticated asynchronous DSN, complaint and Yahoo routing confirmation, deployed one-click and delivered MIME evidence. Await Yahoo. A12 requires release/configuration pins and written owner acceptance. Preserve delivery holds. |
| SIGNUP-0001 public registration | ENG-026 implements the mailbox check locally. Verify delivery from the approved sender and complete a signup on the authorized staging hostname. |

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
