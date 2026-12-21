# Known issues

ENG-023 completed local rendered commercial journeys in three engines; final deployed configuration is still separate. Same-URL navigation and stacked-cell selector failures were corrected in the harness; no application defect was confirmed by those failures. Actual reader execution is blocked by unavailable supported desktop-control tooling. [Evidence/protocol](docs/16-engineering-history/2026-12-18-commercial-browser.md)

ENG-022 fixed A11Y-0005 through A11Y-0010 (brand naming, keyboard table access, link target, skip-link focus, editor grouping, password-step email label). Firefox and WebKit each passed 91 automated checks. Python SAST findings are individually reviewed and source-pinned, with raw findings preserved. Actual screen-reader/full conformance and external launch gates remain open. [Details](docs/16-engineering-history/2026-12-18-security-accessibility.md)

December 18 ENG-021 fixed and locally verified API-0001 (busy database closed API connection), PERF-0002 (eight-client backlog timeout) and UI-0022 (320-pixel address overflow). Remaining gaps include mailbox verification, full accessibility/security conformance and final deployed/commercial acceptance. [Failures and evidence](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md)

ENG-010 locally verified fixes for the four reported findings and one provider parsing defect. The observed Postal digest has since passed isolated signing. Remaining concerns include previously stored Welcome MIME, deployed one-click and production feedback, hosted merchant and proxy evidence, WCAG coverage, and deployed stress and recovery. [Defect register](docs/13-defects/MASTER_DEFECT_REGISTER.md) · [Production handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-005 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

- **DOC-0001**. The outer directory carries the old v1.18 label. The local checkout began at a single RC3 import commit and now uses schema 16. The deployed release and its maintained Git history remain separately attributed. [Current checkpoint](CURRENT_CHECKPOINT.md)
- **UI-0001**. An empty report presented zero counts as a daily table in both portal views. The current patch displays the empty state. The CSV retains its seven or thirty daily rows. [Defect and regression evidence](docs/13-defects/MASTER_DEFECT_REGISTER.md)
- **Verification gaps**. Full browser coverage, hosted billing, current Yahoo complaint enrollment and report routing, production provider feedback and deployed one-click acceptance remain open. Replacement-host recovery measurements remain unverified under the closed A11 exception. [Production readiness](PRODUCTION_READINESS.md)
- **SIGNUP-0001**. With `--open-signup`, the work email is not verified because the application sends no email. Reviewers must confirm an organization through their own channel before approving. The attempt limit is shared per portal, so a burst can delay genuine sign-ups for up to 10 minutes. Declined and unsubmitted sign-ups keep their inactive workspace data until removed by an operator. [Runbook](docs/PILOT.md#let-organizations-sign-up-without-an-invitation)
- **UI-COVERAGE**. Local Blink, Firefox and WebKit now have automated evidence. Actual screen-reader/full WCAG, owner design acceptance and final deployed commercial journeys remain open. [ENG-022 evidence](docs/16-engineering-history/2026-12-18-security-accessibility.md)
- **TEST-0001**. Two upstream legacy fixtures simulated older schemas while retaining the schema 14 table. Both fixture setups now remove the new table before reopening the synthetic database. [RC3 test evidence](docs/16-engineering-history/2026-12-15-rc3-integration.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
