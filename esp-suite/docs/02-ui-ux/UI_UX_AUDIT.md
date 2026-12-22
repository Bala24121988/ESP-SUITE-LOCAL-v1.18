# Portal UI and design-system audit

ENG-023: Firefox/WebKit/Chrome each completed 65 audits of the actual commercial profile using a disposable TLS proxy. Required MFA setup/recovery, owner/viewer journeys, administration, keyboard-accessible state and held API evidence passed locally. This does not replace actual screen-reader speech or deployed commercial acceptance. [Reports and limits](../16-engineering-history/2026-12-18-commercial-browser.md)

ENG-022: Firefox 162.0.1 and Playwright WebKit 27.2 each passed 91 page/state checks at 1366/320 pixels, including password steps, native mobile menu and skip-link behavior, keyboard table scrolling and selected computed-contrast reviews. Six findings are fixed. Reports preserve undecided axe cases and their explicit resolution; no full WCAG or screen-reader certification. [Initial failures, fixes and final reports](../16-engineering-history/2026-12-18-security-accessibility.md)

ENG-021 extends automated rendering to 320 CSS pixels and makes findings fail the process. Initial Chrome pilot overview overflow (3 px) is fixed by wrapping panel code/address text. Chrome and Edge each passed 124 captures with no findings, console errors or missing fonts. Extended keyboard results, failures and remaining screen-reader/full WCAG/independent-engine limits are in [ENG-021](../16-engineering-history/2026-12-18-local-commercial-readiness.md).

## ENG-017 open sign-up screens · 2026-12-16

New screens: **Create your workspace** (`/signup`), the exploring overview with **Request approval**, **In review** after submission, the exploring **Billing** page with plans locked, and the Super Admin **Awaiting review** cards. [Chrome report](../09-testing/evidence/ui-matrix/open-signup/report.json): 104 captures, no automated findings and no console errors. The interactions confirm the review card shows details and approve actions, and the explorer submits the request in the browser.

| ID | Defect found during the sweep | Fix | Status |
| --- | --- | --- | --- |
| UI-0022 | Request details opened inside a narrow table cell and were clipped at the right edge | Submitted requests became full-width review cards above **All registrations**. The table links to each card with **Review**. | FIXED · [after](../09-testing/evidence/ui-matrix/open-signup/pilot-admin-pilot-desktop.png) |
| UI-0023 | The approval form filled half the panel because `.operation` did not stretch `.form-grid`. The heading row used table-panel padding, and the panel touched the metrics row. | `.operation > .form-grid` spans the row, `.section-head` replaces table-panel padding, and `.panel + .metrics` adds spacing | FIXED · [desktop](../09-testing/evidence/ui-matrix/open-signup/pilot-customer-overview-exploring-desktop.png) · [mobile](../09-testing/evidence/ui-matrix/open-signup/pilot-customer-overview-exploring-mobile.png) |

## ENG-016 ENG-015 open items · 2026-12-15

ENG-016 closes the items ENG-015 left open: the favicon 404, uncached static assets, and the routes and checks missing from the sweep. Routes, operations, tenant scope, the CSP and the delivery hold are unchanged. Pages still send `Cache-Control: no-store`.

**Method.** [verify_ui_matrix.mjs](../../verify_ui_matrix.mjs) now runs a second phase against [verify_ui_pilot.py](../../verify_ui_pilot.py). The launcher starts held pilot portals over a temporary workspace with one approved organization, one pending organization and one open invitation. Payments use the offline Razorpay Test Mode fixture from `verify_client_billing.py`. It raises on any route it does not model and opens no network connection. No campaign scheduler runs. The sweep covers registrations, the plan catalog, public plans, workspace registration, and client billing before and after starting a test checkout. It does not open the hosted checkout link. Each capture also reads Chrome's computed accessibility tree for unnamed buttons, links, form controls, meters and progress bars, a single `main` landmark, and skipped heading levels.

| Set | Captures | Automated findings | Interactions | Evidence |
| --- | ---: | --- | --- | --- |
| Final, Chrome 159.0.8154.58 | 95 | None. No console errors. | ENG-015 checks, plus pilot **Decline** behind confirmation and a pending test checkout offering **Open Razorpay test checkout** | [final/](../09-testing/evidence/ui-matrix/final/) · [report](../09-testing/evidence/ui-matrix/final/report.json) |
| Final, Edge 159.0.4402.55 | 95 | None. No console errors. | Same | [report](../09-testing/evidence/ui-matrix/final-edge/report.json). Screens kept out of the repository because they duplicate the Chrome set. |

| ID | Page and component | Defect | Fix | Status |
| --- | --- | --- | --- | --- |
| UI-0019 | Both portals | `/favicon.ico` returned 404 and logged a console error on every page | Answers 204 No Content with a one-day cache. No icon is published, because one would need `img-src` in the CSP. | FIXED · 0 console errors |
| PERF-UI-0001 | Both portals · `/static/admin.css`, `/static/inter.woff2` | Every response used `no-store`, so the 55 KB stylesheet was downloaded on every page | The shell links `admin.css?v=<content hash>`. A matching version is served `public, max-age=31536000, immutable`. Requests without the version get `no-cache` with an ETag and receive 304 when unchanged. The version is recomputed when the file changes. | FIXED · `verify.py` asserts each header |
| UI-0020 | Public **Plans** | ENG-015's `.quick-actions` link rule overrode the primary button's white text, leaving dark text on purple. Both links stretched across the page. | Links moved to a wrapping `.action-row`. The unused `.quick-actions a.button` rule was removed. | FIXED · regression from ENG-015 · [after](../09-testing/evidence/ui-matrix/final/pilot-customer-plans-desktop.png) |
| UI-0021 | Client billing, Plan catalog | Subscription actions were stacked one per line. Plan rows used a default ▶ disclosure. | Subscription actions sit in one `.action-row`. Plan editing uses the **Edit** row disclosure from Staff access, with the plan name for screen readers. | FIXED · [billing](../09-testing/evidence/ui-matrix/final/pilot-customer-billing-checkout-pending-desktop.png) · [catalog](../09-testing/evidence/ui-matrix/final/pilot-admin-client-plans-desktop.png) |
| A11Y-0004 | Queue filter at 390 px | ENG-015 hid the **Dispatch state** label with `display: none` under 600 px, which removed the select's accessible name. Found by the new accessibility-tree check. | The label is visually hidden but stays in the accessibility tree | FIXED · regression from ENG-015 |

| Check | Environment | Result | Log |
| --- | --- | --- | --- |
| Packaged release | Ubuntu 24.04.4 WSL, Python 3.12.3, `unshare --user --map-root-user --net` | Exit 0 in 64 s. 67 source pins and all verifier invocations passed, including the new cache and favicon assertions in `verify.py` and `verify_customer.py`. | [wsl-release.log](../09-testing/evidence/ui-matrix/final/wsl-release.log) |
| Windows baseline | Python 3.15.2, `verify_local_baseline.py` | Exit 0 | [windows-baseline.log](../09-testing/evidence/ui-matrix/final/windows-baseline.log) |
| Browser smoke | Chrome 159.0.8154.58, `verify_browser.mjs … design-system` | Exit 0. 10 screenshots refreshed. | [screens](../09-testing/evidence/design-system/) |
| Route matrix | Chrome 159 and Edge 159, `verify_ui_matrix.mjs` | 95 captures each, zero findings, all interactions true | See the table above |

**Still not covered.** Firefox and WebKit are not installed, and Edge uses the same Blink engine as Chrome. The accessibility-tree check is not a screen-reader pass; no assistive technology was run. Commercial mode needs admin TLS and an HTTPS reverse proxy for the customer origin, so it was not swept. Its copy differences remain covered by `verify_commercial.py`. Owner design acceptance is pending.

| Category | Weight | ENG-015 | ENG-016 | Basis |
| --- | ---: | ---: | ---: | --- |
| Accessibility | 10% | 72 | 74 | Accessibility-tree check on every capture. One regression fixed. Still no screen-reader pass. |
| Frontend performance | 5% | 78 | 85 | Stylesheet cached by version. Font revalidates by ETag. Pages stay `no-store`. |
| Testing and documentation | 5% | 85 | 88 | Pilot and offline-payment coverage, a second Chromium browser |
| **Weighted total** (other categories unchanged) | 100% | **76.7** | **77.4** | |

## ENG-015 design-system consolidation · 2026-12-15

ENG-015 audited both portals in Chrome, then rebuilt the shared stylesheet and components around one token set. Routes, form fields, operations, tenant scope, CSP and the delivery hold are unchanged. The component and token reference is in [Design system](DESIGN_SYSTEM.md).

**Method.** [verify_ui_matrix.mjs](../../verify_ui_matrix.mjs) starts a disposable `suite.py --demo` on loopback ports and signs in to both portals. It renders every navigation route at 1366 px, and key routes at 1920, 768 and 390 px. It records control labels, button names, duplicate IDs, header scope, the H1 count, 24 px target size, page overflow, webfont load and console errors. It then runs interaction checks. The same script produced the before and after sets. Each set has 61 captures and a `report.json`.

| Set | Automated findings | Interactions | Evidence |
| --- | --- | --- | --- |
| Before (HEAD `5cfbe93`) | 9 pages with table headers lacking `scope`. 4 editor captures with sub-24 px targets. 1 console 404. | Not available | [before/](../09-testing/evidence/ui-matrix/before/) · [report](../09-testing/evidence/ui-matrix/before/report.json) |
| After | None. 1 console 404 remains (UI-0019). | First Tab reaches the skip link. Destructive action hidden until revealed. `Confirm: Cancel held job` cancelled one synthetic held job. Access **Manage** reveals 3 forms. Editor rail expands. | [after/](../09-testing/evidence/ui-matrix/after/) · [report](../09-testing/evidence/ui-matrix/after/report.json) |

The automated checks do not replace a manual screen-reader pass. Visual findings below were confirmed by reviewing the captured screens.

| ID | Page and component | Defect (before) | Fix | Status |
| --- | --- | --- | --- | --- |
| UI-0002 | Both portals · destructive actions | Revoke key, Suspend, Cancel held job, Cancel subscription, Disable domain, Reset access and Decline submitted on one click | Two-step `<details>` confirmation with the consequence stated. No script, so the CSP is unchanged. | FIXED · browser-verified |
| A11Y-0001 | All forms · `notice()` | Errors and other messages shared one amber style and `role="status"`, so failures were not announced assertively. The inactive-workspace warning was hidden whenever another message showed. | Tones: error (`role="alert"`), warning, success and info, each with an icon. The workspace status renders separately. | FIXED |
| UI-0003 | Audit, queue, invites, contacts, billing · `date()` | Dates had no year ("15 Dec, 13:31 UTC") | `<time datetime>` with `15 Dec 2026, 13:31 UTC` | FIXED |
| UI-0004 | Audit, Staff access · panels | H2 flush against the panel border, and two audit panels touching | `panel-head` wrappers and stacked spacing | FIXED · [before](../09-testing/evidence/ui-matrix/before/admin-audit-desktop.png) / [after](../09-testing/evidence/ui-matrix/after/admin-audit-desktop.png) |
| UI-0005 | Staff access · account row | Role, suspend, reset and password fields filled one table cell | **Manage** disclosure with three separate forms. The server already reads only the fields each operation needs. | FIXED · [before](../09-testing/evidence/ui-matrix/before/admin-access-desktop.png) / [after](../09-testing/evidence/ui-matrix/after/admin-access-desktop.png) |
| UI-0006 | Shell · navigation and metric icons | Unicode glyphs rendered from mixed fonts (⊘ ⊕ oversized, ⑂ tiny). Contacts and Team, Tenants and Signup forms, and Billing and Plans shared glyphs. Metric icons were assigned by position. | One inline SVG set, one icon per route, metric icons by meaning | FIXED |
| UI-0007 | Audit · event names | Raw key `suite_ai_credit_grant` displayed | Label added, plus a readable fallback for unknown keys | FIXED |
| CSS-0001 | Shared stylesheet | Three layered generations: green-theme rules overridden later, duplicated selectors, 12 media queries across 10 breakpoints | Single tokenized stylesheet. 8 media queries: layout widths 600, 900 and 1200 px, 760 px for the sign-in illustration, plus reduced-motion and print. | FIXED |
| UI-0008 | Status displays | Only green and grey badges. Pending, unverified, revoked and unknown looked identical. Queue outcomes were plain text. | Five tones. Simulated outcomes keep `Simulation ·` with the info tone. | FIXED |
| UI-0009 | Dashboards · hero | Tight −0.045em tracking merged words. The gradient banner used about 150 px without content. | Standard page header and compact KPI row | FIXED |
| UI-0010 | Queue | 32-character IDs dominated rows. Filter button wrapped below the select. Headers had no `scope`. | Truncated identifier with the full value retained. Inline toolbar and job count. Scoped headers. Same fixes for Suppression and Billing. | FIXED |
| RESP-0001 | Customer tables at 390 px | Columns clipped inside horizontal scroll | Rows stack as label/value pairs under 600 px. Billing keeps its exact table markup. | FIXED · [after](../09-testing/evidence/ui-matrix/after/customer-contacts-mobile.png) |
| UI-0011 | Email editor | About 16 rem palette at 1366 px, AI copy wrapped two or three words per line, unstyled "Review generated copy" heading, no delivery-held indicator | Palette 240–300 px, styled AI result, header with breadcrumb and delivery state | FIXED · [before](../09-testing/evidence/commercial-copy/commercial-copy-customer-editor.png) / [after](../09-testing/evidence/design-system/design-system-customer-editor.png) |
| TEST-0002 | `verify_browser.mjs` screenshots | Captured before Inter loaded. The commercial-copy customer billing image shows the fallback font. | Screenshot waits for `document.fonts` and asserts Inter loaded | FIXED |
| A11Y-0002 | Form controls | Input boundary 1.66:1, placeholder 3.74:1 | `--input-border` 3.28:1, placeholder 4.85:1 | FIXED |
| A11Y-0003 | Editor · More blocks, Saved blocks, Settings | Disclosure targets under 24 px tall | 28 px summaries | FIXED · matrix reports 0 |
| UI-0012 | Form panels | H2 touched the first label. Contacts stacked eight full-width panels. | Heading spacing, two-column tool grids and a table toolbar with pagination | FIXED |
| UI-0019 | Both portals | Chrome requests `/favicon.ico` and receives 404 | Needs a static route, which is a backend change | FIXED in ENG-016 |

### Verification

| Check | Environment | Result | Log |
| --- | --- | --- | --- |
| Packaged release | Ubuntu 24.04.4 WSL, Python 3.12.3, `unshare --user --map-root-user --net` | Exit 0 in 55 s. 66 source pins and all 20 verifier invocations passed. | [wsl-release.log](../09-testing/evidence/design-system/wsl-release.log) |
| Windows baseline | Python 3.15.2, `verify_local_baseline.py` | Exit 0 | [windows-baseline.log](../09-testing/evidence/design-system/windows-baseline.log) |
| Browser smoke | Chrome 159.0.8154.58, `verify_browser.mjs … design-system` | Exit 0. 10 screenshots with Inter confirmed. 390 px automation and editor documents equal the viewport. | [screens](../09-testing/evidence/design-system/) |
| Route matrix | Chrome 159.0.8154.58, `verify_ui_matrix.mjs … after` | 61 captures, zero automated findings, all interaction assertions true | [report](../09-testing/evidence/ui-matrix/after/report.json) |
| Contrast | WCAG relative luminance on token pairs | Text and status pairs 5.0–15.9:1. Input boundary 3.28:1. Focus 6.29:1. | [Tokens](DESIGN_SYSTEM.md#tokens) |

Two verifier assertions initially failed on wording: the delivery lab's `Simulation · Delivered` and the overview's `Delivered` label. Both strings are hold-safety evidence, so the UI was corrected to keep them. No verifier assertion was relaxed. `verify_browser.mjs` gained the `design-system` label and the font-load check, and its pin was refreshed.

**Performance.** The stylesheet grew from 36,271 to 54,844 bytes, because the editor rules were expanded and tokenized. The signed-in shell grew from 3,453 to 8,122 bytes, of which 4,616 bytes are inline SVG. Navigation renders once for desktop and once for the mobile menu. All responses use `Cache-Control: no-store` (existing policy), so the stylesheet is fetched on every page. Allowing caching of `/static/*` is the larger win and is a backend change.

**Not covered.** Firefox and WebKit are not installed. Pilot, commercial and Razorpay pages were not in the demo sweep. No screen-reader pass was made. Charts, sortable tables, a campaign wizard, notifications and an automation canvas need new functionality and are listed in the [design system](DESIGN_SYSTEM.md#not-implemented).

### UI/UX scorecard

Assessor judgment against the brief's weighted criteria, based on the evidence above. The same criteria were applied before and after.

| Category | Weight | Before | After | Basis |
| --- | ---: | ---: | ---: | --- |
| Visual design quality | 20% | 62 | 80 | Consistent icons, compact headers and KPIs, five status tones |
| Design system consistency | 15% | 50 | 85 | Single token set and no dead theme. Some editor preview colors stay literal because they mirror email output. |
| User experience | 15% | 55 | 72 | Confirmations, error tones, setup progress and grouped contact tools. No sorting, bulk actions or campaign wizard. |
| Component architecture | 10% | 55 | 75 | Shared `badge`, `notice`, `icon`, `empty_row`, confirmation and stacking table helper. Admin tables are still hand-written. |
| Information architecture | 10% | 60 | 65 | Breadcrumb and page descriptions. Navigation groups unchanged. |
| Responsive design | 10% | 60 | 78 | Three layout breakpoints, stacked phone tables, no page overflow at 390 px. Admin tables still scroll inside cards. |
| Accessibility | 10% | 55 | 72 | Alert roles, header scope, 24 px targets and contrast fixes. No screen-reader pass. |
| Frontend performance | 5% | 80 | 78 | Larger stylesheet and shell. Caching blocked by existing `no-store`. |
| Testing and documentation | 5% | 65 | 85 | Repeatable route matrix, interaction checks and font-safe evidence |
| **Weighted total** | 100% | **58.4** | **76.7** | |

## Commercial RC3 wording

System-generated portal copy uses commercial terms for plans, subscriptions, invoices, credentials and consent. Billing describes its actual behavior with **Payments are simulated in this workspace** and **Record test payment**. Legacy built-in plan names and consent-source labels are translated at display time. Stored invoice snapshots, plan IDs, prices and payment behavior retain their existing semantics. Chrome checked the rendered portal copy and captured [Super Admin billing](../09-testing/evidence/commercial-copy/commercial-copy-admin-billing.png) and [Customer Workspace billing](../09-testing/evidence/commercial-copy/commercial-copy-customer-billing.png).

## Automatic record identifiers

Creation forms generate tenant, staff, owner, viewer, list, template, segment, campaign, workflow, signup form, channel draft, automation event and billing plan IDs. Existing lists and templates can be picked by name for imports and revisions. Tenant reports use a named workspace selector. External provider references and API idempotency keys remain part of their contracts. Existing database IDs and links require no migration. The verification covers same-name tenant creation, contact re-imports, template revision identity, segment links and replay-safe automation. Chrome created a tenant and a visual template without entering an ID. [Browser evidence](../09-testing/evidence/automatic-ids/automatic-ids-generated-tenant.png)

## Staged sign-in · 2026-12-15

The integrated app uses an email page, then a password page, then a separate authenticator or recovery-code page for enrolled users. The local profile goes directly to the portal after a valid password for accounts without an authenticator. The dedicated commercial profile retains required enrollment. Intermediate states use a short-lived browser cookie and a portal-scoped server challenge. They do not create a signed-in session.

Chrome 159 checked entry without MFA, optional enrollment, and a separate third screen followed by successful recovery-code sign-in. Trusted loopback TLS tests checked unenrolled mandatory enrollment, incorrect factor, consumed challenge replay, password rotation and both portals. Screenshots were captured with synthetic data. [Email](../09-testing/evidence/staged-sign-in/staged-sign-in-admin-sign-in.png) · [Password](../09-testing/evidence/staged-sign-in/staged-sign-in-password.png) · [Authenticator](../09-testing/evidence/staged-sign-in/staged-sign-in-authenticator.png)

## 2026-12-15 interface refresh

ENG-011 updated the shared portal shell, sign-in screen, dashboards, navigation, tables, forms, controls and editor chrome. The visual system uses the bundled Inter font, a light navigation rail, violet actions, and a visible held-delivery status in the shared workspace header. Authenticated and public forms retain their existing routes and controls. Email templates retain their existing delivery and rendering workflow.

Chrome 159 rendered 26 route and viewport combinations in a disposable workspace. The browser smoke checked the named sign-in action, AI validation focus and the committed balance, active navigation in the expanded mobile menu, and the editor and automation layouts at 390 px without page overflow. Screenshots cover [sign-in](../09-testing/evidence/ui-refresh/ui-refresh-admin-sign-in.png), [Super Admin](../09-testing/evidence/ui-refresh/ui-refresh-admin-overview.png), [Customer Workspace](../09-testing/evidence/ui-refresh/ui-refresh-customer-overview.png), and the [mobile editor](../09-testing/evidence/ui-refresh/ui-refresh-mobile-editor.png). The smoke does not establish complete accessibility conformance or cross-browser coverage.

The Windows baseline and all 20 packaged invocations passed. The WSL release check verified all 65 source pins. The running persistent instance returned HTTP 200 and the redesigned HTML from both login URLs.

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-022 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The shared stylesheet defines Inter, light surfaces, ink, muted text, indigo actions, navigation rail, border and shadow tokens. The server-rendered shells provide navigation and current-page states. The CSS provides focus treatments, a skip link, scrollable table wrappers and responsive layouts. The editor has editable block cards, keyboard ordering, device previews and a three-pane desktop layout that reflows at narrower widths. [Shared CSS](../../static/admin.css) · [Editor JavaScript](../../static/template-editor.js) · [Architecture](../ARCHITECTURE.md)

The Windows runner verified 13 signed-in HTML responses across both portals. UI-0001 restores the shared delivery-report empty state. CSV dates and counts are preserved. Desktop Chrome exposed labeled controls on Customer Workspace sign-in, demo registration and Super Admin sign-in. Keyboard traversal, validation error announcements, touch drag-and-drop, zoom, contrast and the broader rendered browser matrix remain TEST PENDING. [Local report](../16-engineering-history/2026-12-15-baseline.md) · [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/)

Start the rendered review with sign-in, registration, contacts import, campaign composition and review, the editor, billing, and operator queue moderation. Each check should record viewport, role, state, input method and observed outcome. The [route inventory](../00-project-management/APPLICATION_INVENTORY.md) defines the coverage boundary.

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)

ENG-053 placed the message canvas between the block palette and email settings. Staff can edit text in the message, reorder blocks with drag or keyboard-accessible menu actions and toggle a clean preview. Verified starter selection, canvas editing, drag/drop, undo, clean preview and responsive layout in Chromium.
