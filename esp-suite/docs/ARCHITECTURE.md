# MS Sketch ESP Suite architecture and implementation plan

This plan documents the v1.17 architecture and earlier acceptance. The current working copy integrates Commercial RC3 and schema 16. See the [current checkpoint](../CURRENT_CHECKPOINT.md), [commercial guide](COMMERCIAL_RELEASE.md) and [production server handoff](00-project-management/PRODUCTION_SERVER_HANDOFF.md) for verified changes and commissioning scope.

| Record | Value |
| --- | --- |
| Maintained by | ESP engineering |
| Product development branch | `phase3-customer` |
| Local release documented here | `esp-suite-local-v1.17` |
| Previous integrated baseline accepted | v1.8 commit `9a1395c` at 2026-12-14 11:24:25 UTC and 16:54:25 IST |
| Production baseline | Existing private V1.8 E6 services and scoped Postal integration |
| Production release | V1.8 has nine accepted gates. A11 is CLOSED — OWNER-APPROVED RECOVERY EXCEPTION. A06 and A12 remain open. |

The suite provides Super Admin and Customer Workspace for a tenant-scoped ESP. The local build validates onboarding, sending policy, scheduling, held intake, delivery feedback, suppression, reporting and sandbox billing. The production system uses its existing E6 and Postal service boundaries. The two environments have distinct release evidence and use separate databases, credentials and network scopes.

## System context and trust boundaries

```mermaid
flowchart LR
    subgraph Local["Local suite and synthetic data"]
        O["Platform admin or auditor"] --> A["Super Admin<br/>127.0.0.1:8770"]
        U["Customer owner or viewer"] --> C["Customer Workspace<br/>127.0.0.1:8771"]
        API["Tenant API client"] --> C
        A --> DB[("Shared suite SQLite workspace")]
        C --> DB
        S["Campaign scheduler"] --> DB
        L["Optional demo delivery lab<br/>In-process Postal fixture and temporary signer"] --> DB
    end
    subgraph Live["Production ESP on srv2260280"]
        P["Existing private API and SMTP admission"] --> E["E6 policy, encrypted reservation and dispatch"]
        E --> H["Production delivery holds"]
        H -. "Previously authorized handoff scope" .-> PO["Postal"]
        PO --> F["Scoped signed feedback ingress"]
        F --> E
    end
```

Local ports are configurable and loopback-only. For local HTTPS, clients verify a supplied certificate. Browser sessions use distinct portal cookies and exact request origins. The optional MFA policy limits access to enrollment until the authenticator is confirmed. Existing production identities, key material and backup archives stay in their approved custody.

The production architecture and gate evidence are maintained in `/opt/esp-commercial-v18/ROADMAP.md`, `TASK_REGISTER.md`, `V1.8_FINAL_ACCEPTANCE.md`, and `docs/MS_Sketch_ESP_CODEX_HANDOFF.md`. This document owns the application design and engineering plan. The task register owns gate status, the handoff owns historical evidence and the latest checkpoint records the active baseline.

## Modules and responsibilities

| Component | Responsibility | Main source |
| --- | --- | --- |
| Runtime | Two portals, process ownership of one workspace, schema upgrades, TLS, snapshot and restore | [suite.py](../suite.py), [app.py](../app.py) |
| Platform operations | Tenant approval, role and credential controls, queue actions, audit and billing | [suite.py](../suite.py), [model.py](../model.py), [views.py](../views.py) |
| Customer operations | Workspace scope, contact consent, imports, template revisions, campaign drafts, workflow and transactional actions | [customer.py](../customer.py), [customer_views.py](../customer_views.py) |
| Template rendering | Revision-bound content blocks and merge-field policy, sample and recipient rendering, safe HTML and plain-text alternative | [suite_templates.py](../suite_templates.py) |
| Audience and approvals | Search, contact tags, reusable filters, pinned campaign recipients, review decisions and audit history | [suite_campaigns.py](../suite_campaigns.py) |
| Signup forms | Publish a synthetic form, snapshot its consent statement and confirm consent and list membership atomically | [suite_signup.py](../suite_signup.py) |
| Identity | Access-code hashes, MFA enrollment, recovery code consumption, role and session revision | [identity.py](../identity.py) |
| Admission | Sender domain, tenant key, consent, suppression and quota checks, held reservation and idempotency | [suite_messages.py](../suite_messages.py), [core/admission.py](../core/admission.py) |
| Scheduler | Persisted authorization for a campaign, bounded due-job processing, retry-safe admission and blocked-job reasons | [suite_scheduler.py](../suite_scheduler.py) |
| Feedback | Match exact Postal receipt and signed event, record outcome, suppress a permanent failure | [suite_delivery_lab.py](../suite_delivery_lab.py), [core/postal_receipt.py](../core/postal_receipt.py), [core/postal_delivery.py](../core/postal_delivery.py), [core/postal_events.py](../core/postal_events.py) |
| Billing | Plans, periods and invoice snapshots, tenant sandbox checkout and one payment per invoice | [billing.py](../billing.py), [suite_billing.py](../suite_billing.py) |
| Reporting | Tenant-scoped and platform UTC delivery summaries, CSV export | [suite_reports.py](../suite_reports.py) |

## Data and transaction design

| Aggregate | Identity and ownership | Consistency rule |
| --- | --- | --- |
| Tenant and staff | Tenant ID, portal-specific staff ID, customer membership foreign key | Every customer action derives tenant scope from the authenticated account. Staff revocation increments the session revision. |
| Contact and consent | Tenant and recipient | Suppression takes precedence over consent. Imports and consent updates are transactional. |
| Template and campaign | Tenant, template and revision. Tenant and campaign | A draft pins the revision and recipient snapshot. Saving a revision voids prior approval and scheduling authorization. Scheduled admission checks the current review policy. |
| Signup form and consent request | Tenant, form and random public reference. Token digest and stated consent | A pending request grants no consent. Confirmation is scoped to the originating tenant, checks the current suppression state and records optional list membership with consent. |
| Scheduler authorization | Tenant and campaign with API credential ID and owner revision | The worker rechecks current authority and policy. It stores no API key. A failed recipient rolls back all writes for that campaign, then the campaign pauses with a reason. |
| Message and reservation | Tenant-scoped request ID mapped to a stable submission ID | Reservation, held dispatch row, usage and stored payload commit together. Matching retries return the existing submission, and conflicting payloads fail. |
| Provider receipt | Submission, attempt, provider message ID and token, exact sender and recipient | Bind the current claim once. An ambiguous outcome remains unknown and requires reconciliation. |
| Invoice and payment | Tenant and invoice period. One payment per invoice | Amount comes from the invoice snapshot. A repeat confirmation cannot create a second payment. |
| Audit and reports | Tenant and scoped system actor | Store decisions and UTC timestamps. Preserve tenant boundaries in queries and CSV. |

The workspace schema uses SQLite foreign keys and explicit transactions around multi-record state changes. The suite serializes mutations that span the two portals and schedules bounded batches. Migration is additive for existing workspace versions. Take a verified snapshot before a persistent upgrade that must be reversible. Restore into an empty workspace, then verify the version, row consistency and authentication before opening the portals. Local snapshots are for synthetic data. Production recovery uses the existing encrypted archive and separate custody process.

## Message lifecycle and recipient controls

```mermaid
stateDiagram-v2
    [*] --> Held: Policy passes and reservation commits
    Held --> Cancelled: Operator cancels an unattempted job
    Held --> Processing: Authorized local delivery rehearsal
    Processing --> Held: Late eligibility check denies handoff
    Processing --> Unknown: Receipt ambiguous
    Processing --> Accepted: Exact receipt bound
    Accepted --> Delivered: Signed matching delivery event
    Accepted --> Failed: Signed permanent recipient failure
```

The scheduler authorizes admission into the held queue. It does not grant transport permission. The delivery lab uses a temporary signer and an in-process simulated provider. It reuses the staged Postal receipt and feedback contracts. Local delivery reports identify simulated outcomes. Live A06 asynchronous DSN and complaint acceptance remains a production evidence requirement.

A05 owns the accepted production one-click unsubscribe endpoint. The local HTTPS suite reuses its token format and form handling for campaign messages. It creates each token in the reservation transaction. It stores the digest in the opt-out table and embeds the opaque URL in the stored MIME. The HTTPS endpoint handles token-authorized POST without browser credentials, withdraws consent for the sending tenant and treats a replay as a successful no-op. The local policy suppresses the recipient across that tenant. Final MIME bytes have a separate integrity digest from the content used to compare submission retries. Live signing of both headers and production routing compatibility remain production work. [RFC 8058](https://www.rfc-editor.org/rfc/rfc8058.html)

## Interface and deployment decisions

| Contract | Owner and caller | Required behavior |
| --- | --- | --- |
| `POST /api/v1/messages` | Customer API client and suite admission | Tenant inferred from the API credential. Validate canonical sender and recipient, then return the stable submission reference after commit. |
| `GET /api/v1/messages/{id}` | Customer API client and suite status | Return the owning tenant's outcome, with simulation identified. A missing or foreign submission returns the same unavailable result. |
| `POST /unsubscribe/{token}` | Email client and recipient controls | HTTPS POST with the one-click form. The opaque token supplies scope. GET leaves consent untouched. Do not redirect a one-click POST. |
| Private receipt and signed feedback | E6, Postal and approved feedback ingress | Reconcile against one current claim and its exact envelope, then record the signed outcome. Do not initiate a new delivery on an ambiguous result. |
| Sandbox checkout | Customer owner and shared invoice ledger | Use the stored invoice amount and verify tenant ownership. Confirmation is replay-safe. Live collection needs approved provider contracts and reconciliation. |

| Decision | Rationale | Revisit when |
| --- | --- | --- |
| One local database for both portals | Shared transactions make local enrollment, queue, reporting and billing reproducible on Windows and Linux. | An approved deployed topology and measured load justify an application store or change in the writer model. |
| Separate browser sessions and API credentials | Portal roles and tenant-scoped programmatic credentials have independent lifecycles. Revocation prevents continued use of prior authority. | The production identity provider and privileged account model are selected. |
| Hold at admission, authorize transport independently | Approval to schedule or accept a reservation never authorizes sending. The production holds remain enforceable outside the portal. | The scoped production transport verification is approved and provider contracts have acceptance evidence. |
| Reuse the accepted recipient and Postal contracts | Header/token handling and receipt replay behavior have existing service evidence. The suite verifies its own use of those paths in isolation. | An accepted provider release, signing change, receipt contract or security control changes. |

For production integration, the proposed application boundary terminates public TLS at the approved proxy and calls reviewed private ESP interfaces. The browser application and reporting queries should have no direct write access to E6 policy or the encrypted spool. Only the authorized private paths can change production queue state. Endpoint hostnames, proxy peer identity, private credentials, approved permissions, log redaction and rollback must be pinned before a cutover. The plan keeps those details explicit acceptance inputs until the deployment scope is approved.

## Customer feature benchmark

The suite uses Mailchimp as a reference for email marketing workflows. Ship the essential customer journeys first. Prioritize features from the existing roadmap and measure the result against the suite's consent and delivery controls. [Mailchimp feature catalog](https://mailchimp.com/features/)

| Customer workflow | Implemented in the local suite | Remaining product depth |
| --- | --- | --- |
| Audience and segmentation | Consent CSV import, list membership, contact search, tags, and saved rules that combine list, domain and tag. Queueing uses a pinned draft audience. | Custom contact fields, more segment operators, cross-list inclusion and exclusion, and retention controls. [Mailchimp saved segment workflow](https://mailchimp.com/help/create-and-send-to-a-segment/) |
| Signup and consent | Published demo forms, explicit consent statement, tokenized confirmation and active scoped list enrollment. | Approved public origin, provider-backed confirmation delivery, abuse controls, and verification of inbox ownership. |
| Pilot organization registration | One-time invitation tied to a work email, pending workspace review, pilot sample data and an idempotent held sample email. Optional externally configured HTTPS customer origin. | Configure and verify the intended pilot hostname. Open public enrollment and automatic identity verification remain separate scopes. |
| Pilot subscriptions | Configurable INR catalog, monthly and annual prices, Free fallback, entitlement limits, test receipts, and optional Razorpay Test Mode subscriptions and cancellation. | Merchant credentials and hosted Test Mode acceptance, then a separately approved live-billing release. Refund and tax invoice workflows remain open. |
| Campaigns | Visual block editor with six starter layouts, nineteen block types, embedded images, workspace media and block libraries, RSS/Atom file import, scoped personalization, HTML with plain-text fallback, pinned revisions, audience snapshots, review, scheduling, held queue, and opt-out. | Test variants, email-client rendering and scheduled feed integrations. |
| AI drafting | Explicit brief and tone, server-side Responses API option, workspace draft credit grants, idempotent generation, failure refunds and manual insertion. | Live provider acceptance and payment reconciliation for credit purchases. |
| SMS and WhatsApp | Tenant-scoped fictional numbers, separate channel consent, draft, held queue and cancellation. | Provider accounts, approved sender identities, template approval, signed callbacks, inbound opt-out, rate limits and commercial delivery acceptance. |
| Automation and transactional email | Welcome and confirmation event fixtures, transactional API, idempotent held admission. | Visual conditions, delays, provider callbacks, durable workflow execution and integration acceptance. |
| Reporting and billing | UTC delivery reports, CSV export, and sandbox invoices and checkout. | Provider measurements and reconciliation, consented engagement tracking, attribution and reporting at target load. |

The demo confirmation link is displayed in the disposable local browser. It validates the state transitions and consent ledger. Production inbox verification will use the approved delivery channel. Marketing eligibility remains subject to current consent, suppression and quota at admission.

## Portal and email editor design

Both portals use a shared responsive shell with grouped navigation, current-page markers and a collapsible mobile menu. The customer dashboard links directly to common tasks. Inter is served from the suite alongside its license, so fonts work in an offline preview. The distribution pins the font asset in `SOURCE_SHA256SUMS`. [Inter project](https://github.com/rsms/inter)

The email editor opens with a compact workspace navigation rail and three desktop panes. The left pane uses keyboard-operable Blocks, Layouts and Tools tabs, the center contains editable cards, and the right pane shows the live preview. The rail expands on demand. Tablet and phone layouts reflow the panes and expose shortcuts between them. A new design starts empty and offers layout selection or drag-in blocks. The canvas shows one open card at a time. Before saving, the editor reveals any collapsed card with invalid fields and focuses the field requiring attention. New and saved blocks share the same insert path, including drops before a card and a drop area at the end. Workspace schema 9 and the stored design model support the prior releases' records.

The integrated editor at `/templates/edit` is restricted to active customer owners. The page's Content Security Policy permits its fixed local script and same-origin library requests. The editor includes three starter layouts, four accent colors, desktop and mobile previews, pointer and keyboard block ordering, and undo and redo. Uncommitted design changes live in the browser and trigger a warning on exit. The server validates block fields, limits and synthetic HTTPS links, then commits the layout, accent and new revision together. A stale base revision fails without saving. Campaigns retain the version selected when drafted.

Workspace schema 7 adds the accent column to existing visual layouts with an Indigo default and adds a tenant-scoped reusable block library. Library saves and removals require an active owner, same-origin requests and the session's CSRF token. Each saved block is a validated copy. Removing it leaves copies in existing designs intact. The offline suite keeps its prior send hold and SMTP boundaries.

Workspace schema 8 adds tenant-scoped, content-addressed PNG and JPEG storage. Same-origin owner uploads are CSRF-protected. The workspace serves images only to signed-in members of the active tenant, and the browser resizes large source files before uploading bounded raster data. A saved revision stores immutable references to the uploaded bytes. Held email uses content-ID images in a `multipart/related` HTML part and a plain-text alternative containing image descriptions. MIME boundaries remain stable across retries. Paired blocks use wrapping columns and the browser preview has a stacked mobile mode. Actual client rendering and inbox placement require separate delivery evidence.

Workspace schema 9 adds image labels for search, an AI credit balance and request ledger, and separate phone-channel consent and queue state. Older image IDs and revisions survive migration. Feed imports parse bounded local files in the browser and add normal, server-validated article blocks with text summaries. Profile links are limited to the supported social hosts. Templates remain in the established editor and rendering path.

The AI writer uses an explicit provider choice. Demo environments generate sample copy locally unless OpenAI is explicitly enabled. The server reserves a credit and persists an idempotency key before provider work, then commits the validated draft or refunds its credit. The fixed provider endpoint only receives the owner's writing brief and tone. The returned copy enters the browser as text and needs an explicit insert and save. Phone-channel rehearsals store per-channel synthetic consent and independent draft, held and cancelled states. They have no provider transport.

Schema 10 adds the pilot invitation and review ledger. It stores invitation hashes, intended work emails, review state and links to the existing tenant and owner tables. Registration uses a single SQLite transaction to consume the invitation and create an inactive organization and owner. The coordinator's approval atomically activates the tenant with a generated `.test` sender and sample content. The held sample uses the normal message admission path and a credential retired within the same transaction. A fixed request identity keeps retries idempotent. For hosted pilots, the customer application stays bound to loopback and validates one configured HTTPS hostname and form Origin behind a separate TLS reverse proxy. Super Admin stays private. [Pilot runbook](PILOT.md)

Schema 11 adds the pilot plan catalog, test subscription state, payment receipts and webhook replay ledger. It retains the legacy sandbox invoice path for existing previews. Subscriptions pin the plan price and allowance at checkout and allow one open paid subscription per workspace. Admission checks the current tier against the rolling thirty-day recipient usage before charging the existing held queue. Razorpay uses the fixed HTTPS API host in Test Mode and keeps payment entry on Razorpay's hosted checkout. The server verifies callback signatures over the raw body, reconciles against the known subscription and captured payment, and deduplicates event and payment IDs. Ambiguous create outcomes require operator reconciliation by the recorded checkout reference. [Billing guide](BILLING.md)

Schema 12 adds durable webhook intake and authenticated payment, invoice, period and refund links. The inbound route verifies the raw-body signature and optional merchant pin before storing only the necessary references. The worker retries transient errors and the operator can review or retry failed items. A paid test entitlement requires a verified, unrefunded charge for the current period. Existing receipts remain readable. The secure staging profile requires an HTTPS customer proxy, a private admin TLS listener, MFA, and a pinned Razorpay test account. Operators can pause new checkouts while the reconciler continues. [Paid launch staging](PAID_RELEASE.md)

## Implementation plan and acceptance boundaries

| Priority | Work item | Current evidence | Completion check |
| --- | --- | --- | --- |
| 1 | Local campaign recipient controls | v1.6 local HTTPS one-click passed for direct and scheduled campaigns, tenant scope, replay and later admission denial. | Validate the deployed HTTPS opt-out origin and DKIM coverage of both headers in the authorized provider path. |
| 2 | Production identity, TLS and boundary integration | Loopback TLS and MFA passed, with separate browser sessions and tenant-role tests. | Establish the approved production identity and authorization model, endpoint mapping and proxy trust. Verify session lifecycle, secrets, logging, and tenant isolation on the deployed topology. |
| 3 | Real transport and billing compatibility | Held local admissions, signed simulated receipt/failure, and single synthetic checkout passed. | Use the approved private E6 and Postal interfaces. Reconcile provider receipts and feedback. Verify provider sandbox credentials, signatures, retries, reconciliation and rollback before any live payments. |
| 4 | Capacity and continuity | Bounded synthetic HTTPS run with 12 tenants, 3,600 contacts and 480 requests passed. Local snapshot restore passed. The owner waived the A11 replacement-host drill. | Define representative load and acceptance targets, measure throughput, latency, backlog and backpressure, then rehearse local failure and rollback. |
| 5 | Release readiness | A10 remains closed with the accepted controlled delivery. A11 is closed under the owner-approved recovery exception. A06 and A12 remain open. | Obtain the remaining A06 production feedback, pin the candidate and rollback artifacts, and include the A11 residual risk in written A12 commercial release approval. |

Production topology changes, real provider credentials, public DNS or routing changes, paid infrastructure and further external messages need their applicable approved scope. Production delivery holds and offline custody are preserved.

## Security, operability and verification

- Keep production and development database paths, keys, fixtures, listeners and backups separate. For application credentials use the current portal and tenant scope. Use local test data and synthetic domain names in the preview.
- Enforce authorization in handlers and transactions. Store credential hashes, bind sessions to role and revision, verify HTTPS origins for browser actions and consume recovery tokens once. Provider callbacks use their own signature and correlation checks.
- Review jobs by held, processing, accepted, failed, cancelled and unknown outcome. Unknown outcomes stay quarantined from automatic retries. Monitor reconciliation failures, schedule blocks, queue age and backlog before production load increases.
- Preserve replay safety for message IDs, opt-out tokens, receipts and invoices. Store only the data needed to resolve the original event. Exclude credential material, action tokens and message bodies from logs and support output.
- Run the source checksum and acceptance scripts from the extracted release archive in a loopback-only test environment. The [README](../README.md) documents the suite runner and [packaged release verifier](../verify_release.py). Tests include [visual editor](../verify_visual_editor.py), [personalized MIME](../verify_template_rendering.py), [audience and review](../verify_campaign_reviews.py), [signup forms](../verify_signup_forms.py), [HTTPS opt-out](../verify_suite_unsubscribe.py), [integrated journeys](../verify_suite.py), [scheduling](../verify_scheduling.py), [TLS and MFA](../verify_suite_tls.py), [delivery lab](../verify_delivery_lab.py) and [reports](../verify_onboarding_reports.py).

## Release verification and rollback

1. Confirm the task and approval scope, the expected source tag, policy pins and compatibility of the current database schema. On production, use the established E6 checkpoint and the held-state preflight.
2. Build a source-only archive. Extract it into a clean workspace and run the release verifier. Record the archive SHA-256, UTC and IST result, and the evidence source for each accepted workflow.
3. For a persistent upgrade, retain the previously accepted application package and snapshot. After migration, verify schema identity, referential integrity, session behavior and idempotency of a representative retry. Rehearse restoring the snapshot into an empty directory. Preserve the post-upgrade data for reconciliation when rolling back.
4. For a live cutover, use the existing encrypted backup and custody controls and the approved rollback runbook. Verify the expected service boundaries, hold markers and private health before and after each approved change. A local snapshot rehearsal never closes A11.
5. Record the remaining capacity or recovery measurements and gate approvals before changing release status in the task register.

## Keep this design current

Update this file in the same development change when a component boundary, durable state, interface, trust assumption, migration, scheduling decision, or release dependency changes. Record what was decided, why, what alternatives materially affect the decision, how it was verified, and how to recover. Update the evidence and task registers when the work is tested. Keep credentials, signing keys and tenant data out of Git, the architecture record and release archives.

For each release retain the source commit, tag, artifact SHA-256, schema version, migration and rollback compatibility, isolated test evidence, known operational limits and the next unfinished acceptance item. Where a decision depends on provider or deployment configuration, record the dependency and accepted evidence before updating its status. Link to the existing historical records rather than copying completed gate narratives.
