# Changelog

## 2026-12-18 Independent browser accessibility and security scan (ENG-022)

- Fix six shared accessibility findings, including keyboard access to scrolling tables and password-step labeling.
- Add Firefox/WebKit axe and keyboard checks plus isolated Bandit scanning with source-pinned contextual review.
- Keep previous artifact/failure evidence and external launch gates. [Evidence](docs/16-engineering-history/2026-12-18-security-accessibility.md)

## 2026-12-18 Local commercial release assurance (ENG-021)

- Return safe API 503 responses on SQLite failures; bound API busy waits and pending connections.
- Wrap long panel addresses at 320 CSS pixels.
- Add tenant/resource authorization, real commercial TLS/MFA and resilience verification, repeated HTTPS measurement and checksum-reviewed packaging/recovery tooling.
- Local checks passed; A06/A12 and deployed acceptance remain open. [Evidence](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md)

## 2026-12-16 Paid plan required for self-service approval (ENG-018)

- New owners choose and pay for a plan before they can submit a workspace for approval. Super Admin rechecks payment when approving the workspace. Existing customers have a dedicated sign-in entry point.
- The commercial profile supports optional Razorpay Test Mode. Declined applicants can view test receipts and cancel their existing subscription.

## 2026-12-16 Open sign-up with approval requests (ENG-017)

- `--open-signup` (with `--pilot` or `--commercial`) adds **Create a workspace**. New organizations explore an inactive workspace, then submit **Request approval** with website, intended use, monthly volume and preferred plan.
- Super Admin shows the number awaiting approval. **Registrations** lists submitted requests as review cards with **Approve workspace** and **Decline**. Unsubmitted sign-ups can be declined.
- Schema 16 migrates `suite_pilot_requests` and keeps existing invitations. Sign-up attempts are limited to 20 per portal every 10 minutes.
- Added `verify_open_signup.py` to the release checks. The UI matrix covers sign-up, the exploring workspace, the approval request and the review queue.

## 2026-12-15 ENG-015 open items (ENG-016)

- `/favicon.ico` returns 204. The stylesheet URL carries a content hash and is cached as immutable. Unversioned static requests revalidate by ETag. Pages stay `no-store`.
- Fixed the Plans page button contrast and the queue filter's accessible name on phones, both ENG-015 regressions. Grouped billing subscription actions and used the row **Edit** disclosure in the plan catalog.
- Added `verify_ui_pilot.py`, held pilot portals with the offline Razorpay fixture. `verify_ui_matrix.mjs` now sweeps pilot and billing pages and checks the accessibility tree. [Evidence](docs/02-ui-ux/UI_UX_AUDIT.md)

## 2026-12-15 Portal design system (ENG-015)

- Replaced the layered stylesheet with one tokenized design system and three layout breakpoints, and added inline SVG navigation and metric icons.
- Added script-free two-step confirmation for destructive operations, toned notices with `role="alert"` for errors, years on all displayed dates, and five-tone status badges.
- Fixed Audit and Staff access panel layout, the raw audit event label, queue identifiers and filters, editor pane widths, phone table overflow, control contrast and target sizes.
- Added `verify_ui_matrix.mjs` and made `verify_browser.mjs` wait for the bundled font before screenshots. [Evidence](docs/02-ui-ux/UI_UX_AUDIT.md)

## 2026-12-15 Commercial RC3 remediation

- Added shared one-click handling for Welcome automation and verified its held MIME.
- Persisted Test Mode refunds received ahead of charge reconciliation and hardened malformed provider handling.
- Committed AI expiry refunds before returning terminal errors and refreshed the editor balance from committed values.
- Added schema 15 migration and the tenant usage covering index, expanded the manifest and ran final release verification. [Evidence](docs/16-engineering-history/2026-12-15-remediation.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-006 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

## 2026-12-15 Commercial RC3 integration

- Integrated the dedicated commercial profile, password and QR-based authenticator enrollment, commercial domain verification and held messaging with one-click headers.
- Preserved the local report improvement, verified a schema 13 snapshot upgrade and updated migration fixtures for schema 14. [RC3 integration report](docs/16-engineering-history/2026-12-15-rc3-integration.md)

## 2026-12-15 engineering batch for the schema 13 export

- Corrected the shared delivery-report empty state in both portals while preserving dated CSV output (UI-0001).
- Added portable local checks for a schema 12-to-13 migration fixture, portal page responses, empty report behavior, CLI snapshot and restore, two-tenant contact and report scope, held admissions, simulated payment replay and quota contention.
- Recorded source provenance, engineering evidence and open release gates. [Batch report](docs/16-engineering-history/2026-12-15-baseline.md)

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
