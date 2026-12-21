# Application and feature inventory

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-021 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Source and runtime inventory of the local export. Schema ownership is in [Database schema](../07-database/DATABASE_SCHEMA.md).

| Surface | GET routes | POST routes and dependencies |
| --- | --- | --- |
| Super Admin and auditor | `/`, `/login`, `/tenants`, `/tenants/{id}`, `/queue`, `/abuse`, `/audit`, `/billing`, `/access`, `/account`, `/reports`, `/reports/export`, `/pilot`, `/client-plans` | `/login`, `/logout`, `/account`, `/access`, `/tenants`, `/tenants/{id}`, `/queue`, `/abuse`, `/billing`, `/pilot`, `/client-plans`. Trial enrollment, catalog and callback management depend on pilot configuration. [app.py](../../app.py#L167) · [suite.py](../../suite.py#L325) |
| Customer owner and viewer | `/`, `/login`, `/account`, `/team`, `/contacts`, `/templates`, `/campaigns`, `/sending`, `/billing`, `/billing/receipt`, `/developers`, `/automation`, `/analytics`, `/analytics/export`, `/messages`, `/forms`, `/channels`, `/templates/edit`, `/templates/images`, `/templates/images/{id}` | `/login`, `/logout`, `/account`, `/team`, `/contacts`, `/templates`, `/campaigns`, `/sending`, `/automation`, `/forms`, `/billing`, `/channels`, `/pilot-sample`, `/templates/edit`, `/templates/library`, `/templates/images`, `/templates/ai`. Operations dispatch within a page. [customer.py](../../customer.py#L494) · [suite.py](../../suite.py#L712) |
| Public customer routes | `/plans` in pilot, `/request-workspace` in demo or pilot, `/signup` with `--open-signup`, `/subscribe/{reference}` and its confirmation page in demo | `/request-workspace`, `/signup` with the configured pilot or commercial profile, `/subscribe/{reference}` and confirmation, `/unsubscribe/{token}` with local HTTPS. [suite.py](../../suite.py#L748) |
| Assets | `/static/admin.css`, `/static/inter.woff2`, `/static/template-editor.js` | Shared CSS/font and integrated customer editor. |
| Tenant API | `GET /api/v1/messages/{id}` | `POST /api/v1/messages`. Bearer tenant credential, synthetic addresses, sender/recipient policy, stable idempotency key. 202 first receipt, 200 identical replay, 409 changed request. [suite_messages.py](../../suite_messages.py) |
| Provider callback | — | `POST /billing/razorpay-webhook`. Test Mode signature, durable references, account and invoice correlation. [suite_payment_inbox.py](../../suite_payment_inbox.py) |
| Legacy previews | Subsets through `app.py` and `customer.py` | Separate temporary databases and portal cookies. |
| Private reusable policy | Commercial admin operations behind its separate private handler | Domain challenge, activation, credential lifecycle, consent and unsubscribe. The suite uses local policy functions. [core/commercial_admin.py](../../core/commercial_admin.py#L59) |

| Feature | Source-backed implementation | Remaining product or evidence |
| --- | --- | --- |
| Tenant lifecycle and identity | Admin/auditor and owner/viewer roles, revisions, invited and optional public signup, plan catalog, password/MFA pilot, tenant approval/suspension | Mailbox ownership for commercial public signup, tenant data export/deletion, scoped operator privilege review, hosted enrollment and impersonation/super-admin policy. |
| Audience and consent | Contacts, CSV, lists, names, tags, rules and confirmed demo forms | Excel import, generalized custom fields, separate public preference center, complete lifecycle audit and scalable export. |
| Campaign and editor | Revision-pinned layout, images, preview, asset library, feed file import, approval, held enqueue and scheduling | A/B testing, public landing-page builder, email-client grid and production signing. |
| Automation and channels | Welcome/confirmation events, transactional requests, synthetic held SMS/WhatsApp | General workflow graph, inbound callbacks, approved provider channel delivery. |
| Billing | Sandbox invoices and test receipts, Razorpay Test Mode, webhook inbox, plan snapshots, period entitlement and refunds | Hosted provider acceptance, live charging, tax and commercial lifecycle. |
| Reports | Tenant/platform UTC counts, scoped CSV, simulated message results | Real provider reporting, tracking quality and attribution evidence. |

The runtime uses the Python standard library, loopback HTTP/HTTPS, an application-owned SQLite database, CSS and vanilla JavaScript. Assets live in SQLite or the static directory. Process-local sessions and a shared mutation lock underpin the two listeners. There is no separate cache, object store or broker in the source export.

The campaign worker polls every second and processes up to 16 due schedules per transaction. The optional Razorpay reconciler polls the durable inbox, retries bounded transient failures and exposes failed events to operators. A separate demo delivery lab can simulate signed Postal responses. Production E6/Postal services are identified only in the maintained plan. [Scheduler](../../suite_scheduler.py) · [Runtime entry point](../../suite.py#L1289)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
