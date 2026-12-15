# Portal UI and design-system audit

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
