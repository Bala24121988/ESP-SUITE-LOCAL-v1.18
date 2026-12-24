# MS Sketch ESP Customer Workspace

See the [schema 15 remediation and local release evidence](docs/09-testing/REMEDIATION_VERIFICATION.md). The commercial app remains Commercial RC3.

This working copy integrates Commercial RC3 and uses SQLite schema 16. Schema 16 (ENG-017) adds open sign-up to the registration table. Run `py -3 -B verify_local_baseline.py` on Windows or `python3 -B verify_local_baseline.py` on Linux for the portable checks. Run `python3 -B verify_commercial.py` with OpenSSL on `PATH` for the commercial configuration and workflow fixture. The [commercial guide](docs/COMMERCIAL_RELEASE.md) covers dedicated workspace setup, HTTPS and MFA. See the [engineering index](DOCUMENTATION_INDEX.md) and [checkpoint](CURRENT_CHECKPOINT.md) for the integration record.

Run the isolated Phase 3 preview from the folder containing `customer.py`.

| Platform | Command |
| --- | --- |
| Windows PowerShell | `py -3 customer.py` |
| Linux | `python3 customer.py` |

Open the address printed in the terminal, usually `http://127.0.0.1:8766/`. The terminal prints access codes for the Northstar owner and viewer and the Papertrail owner. Use separate browser profiles if you want to compare sessions side by side. Use `--port 8767` if the default is busy. Python 3.10 or later is required. Ctrl+C stops the app, and each launch starts with fresh synthetic records.

## Workspace walkthrough

1. Check workspace setup on **Overview**. Verify a `.test` domain and activate a local demo API key under **Sending**.
2. Under **Contacts**, record synthetic consent or import up to 50 CSV rows into a contact list. Use the header `email,status,source`. Each row requires a distinct `.test` address, a `granted` or `withdrawn` status, and a consent source. An invalid import is rolled back as a unit.
3. Under **Templates**, save and preview heading, plain-text and action-label blocks. Choose an existing template by name to save a revision.
4. Under **Campaigns**, create a draft for one eligible recipient or a contact list. The draft pins the template revision and audience. Schedule a future UTC rehearsal or simulate an eligible draft with the API key. Scheduled rehearsals run only when you select **Simulate campaign** after their due time. Consent, suppression and quota are checked when the rehearsal runs. The simulation records usage once.
5. Under **Automation**, configure a Welcome or Confirmation rule, or submit an isolated transactional simulation. The form allocates an event reference and reuses it if the same submission is retried.
6. **Analytics** reports demo usage outcomes and eligible contacts. **Billing** displays invoices for the signed-in tenant. **Team** supports viewer creation, suspension and restoration. **Account** has optional authenticator setup and one-time recovery codes.

The Customer preview initializes its own temporary SQLite file with its own browser cookie. The Super Admin module and core policy are reusable source. The preview implements local workflows for evaluation. It has no live SMTP delivery, production API endpoint, payment processor, or background scheduling service.

## Isolated verification

```bash
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_customer.py'
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_customer.py --without-unix-server'
```

The checks cover tenant boundaries, roles, required consent, late suppression, campaign usage, workflow retry, fixture billing and the absence of new submission rows. `SOURCE_SHA256SUMS` pins the reused policy files.

## Run the integrated suite

### Reduce repeat approvals

Commercial contacts accept valid email addresses for single entry and CSV import. Download the blank CSV template from Contacts. Record permission before adding recipients. Admin suppression accepts the same mailbox format. Commercial billing uses the plan catalog. Phone rehearsals, demonstration subscriber forms and manual automation simulations are excluded from commercial navigation. The queue, message list and reports retain actual delivery states. A held job is distinct from a global dispatch setting.

Open Campaign log beneath a commercial campaign to see its 20 most recent send and scheduling events in browser time. The current delivery summary counts recorded submissions and dispatch attempts. Accepted means the provider accepted a message. Delivery requires a separate result. Failure reasons use known diagnostics, with a fallback when no detail is available. Earlier failed attempts cannot be reconstructed beyond the retained pause reason and dispatch records.

Signed-in commercial workspace managers queue and schedule campaigns with their existing session. Campaign actions appear beneath each editable campaign. Drafts and paused campaigns offer Send now and Send later. Scheduled campaigns offer Reschedule and Pause schedule. Send later and Reschedule default to the browser time zone when available, with a dropdown for other server-supported zones and a UTC fallback. The server stores an absolute instant. The campaign list shows one time. This browser remembers the scheduling zone per account, workspace and campaign while the saved local time matches the schedule. Older schedules and other browsers use browser time. Without JavaScript the page uses UTC. For repeated or skipped daylight saving times, choose an unambiguous time or enter UTC. The scheduler rechecks the manager's membership and account revision when a campaign is due. External APIs require their own credentials.

Commercial workspaces automatically record the campaign decision when the customer queues or schedules a draft. This applies to first sends, repeat campaigns and previously pending requests. There is no manual submission or review timer. Rejected campaigns require revision. Sender verification, consent, suppression, credential checks and quotas still apply at reservation and dispatch. Saving a draft alone never sends it.

#### Pilot review controls

In **Super Admin → Tenants → select a workspace → Campaign review**, choose **Required** for a workspace that should screen campaigns. Inspect the pinned email and audience, then select **Approve** or **Reject**. Approval applies to the submitted campaign. Rejection requires a revised draft or a new campaign before resubmission. Rejecting a scheduled campaign pauses it.

Existing repeat approvals retain their original 30-day expiry and 15-minute automatic review. Select **Withdraw template reuse** on a previously granted approval to stop future use.

The reusable-template checks require a labeled HTTPS unsubscribe URL in the plain-text version and a labeled clickable link in HTML. English labels supported by automatic review are **Unsubscribe** and **Opt out**. Reply and forward subject prefixes need individual review. The reviewer checks that the link works, the sender identity and postal address are accurate, claims and disclosures fit the message, and permission covers the purpose and recipient jurisdictions. Changed revisions and wider audiences get a fresh review. This policy covers the campaign workflow. API submissions and event automations have separate admission paths.

The 30-day period and audience restriction are local policy choices. Provider requirements also cover sending infrastructure and message authentication. Teams should use the applicable market rules when reviewing a revision. [Gmail sender requirements](https://support.google.com/a/answer/81126?hl=en) · [RFC 8058 one-click unsubscribe](https://www.rfc-editor.org/rfc/rfc8058) · [US FTC commercial email guidance](https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business) · [Canadian CRTC guidance](https://crtc.gc.ca/eng/com500/faq500.htm)

Launch `py -3 suite.py` in Windows PowerShell, or `python3 suite.py` on Linux. It starts two loopback portals backed by one local SQLite workspace.

For the email/password commercial release profile, see the [commercial release candidate guide](docs/COMMERCIAL_RELEASE.md).

| Portal | Default address |
| --- | --- |
| Super Admin | `http://127.0.0.1:8770/` |
| Customer Workspace | `http://127.0.0.1:8771/` |

The first local launch creates a blank workspace and prints a Super Admin email address and a generated password. Sign in with the email first and password second. If you enroll an authenticator under **Account**, a separate third screen asks for an authenticator or recovery code on later sign-ins. Change the initial password under **Account**. The default data directory is `esp-suite-data` next to your current working directory. Choose a different directory with `--data-dir` or different ports with `--admin-port` and `--customer-port`. Reopening the same directory retains accounts, tenants, messages and invoices.

For a loopback workspace created before email sign-in was introduced, stop the suite and run it once with `--bootstrap-local-login` and the same data directory. This issues a generated password only if the workspace does not yet have an active platform administrator with a password. To set credentials for a specific existing account, use `--set-login ACCOUNT --login-email EMAIL --data-dir DIRECTORY` in a private terminal.

### Open a customer workspace immediately

Run `py -3 suite.py --demo` in Windows PowerShell, or `python3 suite.py --demo` on Linux. The terminal prints the customer owner email and generated password for Northstar Labs. Use them on port 8771. The demo uses temporary data and generates fresh credentials on each launch. Start the regular launcher without `--demo` to return to your saved workspace.

### Open the source in Visual Studio Code

Extract the suite ZIP. In Visual Studio Code, use **File → Open Folder** to open the extracted `esp-suite` folder containing `suite.py`, or run `code .` from that folder in PowerShell if the command is available. Open **Terminal → New Terminal** and run `py -3 suite.py --demo`. To keep your existing local workspace, launch it using the same explicit `--data-dir` as before. The source ZIP and workspace database are separate.

### Run an invited organization pilot

Run `py -3 suite.py --pilot --data-dir .\esp-pilot-data` in PowerShell, or `python3 suite.py --pilot --data-dir ./esp-pilot-data` on Linux. Open **Pilot registrations** in Super Admin to issue invitations and review organization requests. Approved workspaces can queue a held sample email from their overview. See the [pilot runbook](docs/PILOT.md) for the participant flow and HTTPS hosting setup.

### Let organizations sign up and request approval

Add `--open-signup` to a `--pilot` or `--commercial` start command. Visitors can choose **Create a workspace** or **Existing customer sign-in**. New owners choose a paid plan under **Billing** before submitting **Request approval** from the workspace overview. Super Admin reviews the request under **Registrations**. Verified payment and approval are required for a self-registered workspace to queue email. Local checkout can be simulated, and the commercial profile supports Razorpay Test Mode with a configured test merchant. [Let organizations sign up](docs/PILOT.md#let-organizations-sign-up-without-an-invitation)

### Pilot plans and subscription billing

Open **Plan catalog** in Super Admin to manage the listed INR plans and recipient allowances. The customer sign-in page links to **Compare plans**. Approved owners use **Billing** to choose monthly or annual terms, verify usage, review a test receipt and manage cancellation. The default launcher uses local simulation. The optional `--razorpay-test` mode adds hosted test checkout and signed webhook reconciliation. See the [billing guide](docs/BILLING.md) for credentials, matching provider plans and the remaining release steps.

### Walk through onboarding and the held queue

A tenant is one customer's workspace. Enter its display name and the suite assigns its permanent internal tenant ID. The other creation forms also allocate their record IDs. Existing lists, templates, tenants and checkouts can be picked by name where they are used.

1. In Super Admin, create an inactive tenant, then create and verify a demo TXT challenge for a domain such as `river.example.test`. Approve and activate the tenant.
2. In the tenant's **Customer workspace** panel, provision its owner with an email and password. Use those credentials in the customer portal. An authenticator can be enrolled from the owner's **Account** page.
3. In Customer Workspace, record consent for a synthetic recipient, save a template and create and activate an API key under **Sending**.
4. Create a campaign draft and choose **Queue held campaign**, or queue an automation event. The subject and text use the pinned template revision. **Messages** shows each submission. For unattended processing, set a UTC date and time with **Set schedule**, using an active **Scheduling API key**. While the suite runs, due campaigns are queued automatically. The scheduler checks workspace status, the authorizing owner and API key, sending domain, consent, suppression and quota again. If any recipient fails, it rolls back the campaign and shows the reason alongside the paused schedule. Pause or cancel a campaign before its due time to prevent queueing.
5. In Super Admin, open **Queue** to see the same submissions. Cancel an unattempted job there and refresh **Messages** to check the result. Super Admin plan assignments and issued invoices are visible to the corresponding customer. A customer owner can open and confirm a sandbox checkout for an issued invoice. Both portals show the single resulting test payment.
6. To start the demonstration again from an empty workspace, stop the process and specify a different `--data-dir`.

The suite stores only the credential ID and owner revision for an armed schedule. A regular workspace resumes overdue armed campaigns after a restart. Schedules created by older builds require rescheduling with an API key to arm automatic processing. Demo workspaces are temporary.

Both portals use synthetic data. The suite stores held mail locally and has delivery disabled. It uses a demo invoice ledger. The legacy `app.py` and `customer.py` launchers still start their separate disposable previews.

### Local API

Use the Customer Workspace port and the active **API** key from Sending. The API accepts JSON with exactly five string fields. Both addresses must be under `.test`. The sending domain must be verified and the recipient must have recorded consent and be eligible under suppression and quota policy.

```http
POST /api/v1/messages
Authorization: Bearer <local-api-key>
Content-Type: application/json

{
  "request_id": "order-001",
  "sender": "orders@river.example.test",
  "recipient": "reader@recipient.example.test",
  "subject": "Demo order confirmation",
  "body": "This is a held local demonstration."
}
```

The first successful request returns HTTP 202, a submission ID and `held` state. An identical retry returns HTTP 200 with the same ID and current state. Reusing the request ID for different content returns HTTP 409. Use `GET /api/v1/messages/<id>` with the same Authorization header to retrieve the status of a submission belonging to your tenant.

### Snapshot and restore the local suite

Stop both portals with Ctrl+C first. These commands copy the synthetic SQLite workspace to a new local file and restore it into a new directory. Keep snapshots private since they contain the accounts and authenticator configuration for this workspace.

```powershell
py -3 suite.py --data-dir esp-suite-data --backup esp-suite-snapshot.sqlite
py -3 suite.py --data-dir esp-suite-restored --restore esp-suite-snapshot.sqlite
py -3 suite.py --data-dir esp-suite-restored
```

### Verify the integrated workflow

```bash
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_suite.py'
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_suite.py --without-unix-server'
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_scheduling.py'
```

### Run both portals over loopback HTTPS

Pass a PEM certificate chain and its PEM key to the suite. Use a certificate valid for `127.0.0.1` (IP SAN), or `localhost` (DNS SAN) if you open that address, and trusted by your browser. Use a separate local certificate and key for this environment.

```powershell
py -3 suite.py --demo --tls-cert .\loopback-cert.pem --tls-key .\loopback-key.pem --require-mfa
```

Open the two `https://` addresses printed in the terminal. With `--require-mfa`, an email and password sign-in opens the Account page for enrollment. Once enrolled, enter an authenticator or one-time recovery code on the separate third sign-in screen. TLS mode uses Secure, HttpOnly, host-only cookies and checks the full HTTPS origin for browser form submissions. Both ports bind to loopback.

On Linux with OpenSSL installed, verify the HTTPS and MFA workflow inside an isolated loopback namespace. The test creates and removes its own certificate and private key.

```bash
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_suite_tls.py'
```

See the [Python TLS library documentation](https://docs.python.org/3/library/ssl.html) and the [browser cookie prefix reference](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Set-Cookie#cookie_prefixes).


### Verify signed delivery feedback in the disposable lab

Run `py -3 suite.py --demo --delivery-lab` on Windows with OpenSSL on PATH, or `python3 suite.py --demo --delivery-lab` on Linux with OpenSSL installed. Queue a held message from the customer portal. In the Super Admin queue, choose **Simulate delivery** or **Simulate permanent failure** for that message. The latter also suppresses the test recipient. Customer **Messages** labels the resulting state as a simulation. The fixture uses an in-memory Postal-shaped response and a temporary signer. It makes no SMTP or Postal service connection.

```bash
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_delivery_lab.py'
```

### Request a workspace in the demo

On the customer sign-in page, choose **Request a workspace** to create a pending tenant and its owner in one operation. Sign in with the email and password chosen on the form to see the application's status. The platform administrator verifies the synthetic domain, approves the workspace and activates it before the owner can change contacts or queue mail. This signup screen is available only in demo mode.

**Analytics** provides 7-day and 30-day UTC delivery summaries and CSV exports for a signed-in tenant. In Super Admin, open **Delivery report** from the queue to see platform totals or filter by tenant ID. The report counts the current state of submissions admitted on each date. It includes only suite submissions, which may have lab delivery or failure outcomes.

```bash
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_onboarding_reports.py'
```


### Architecture and release verification

Read the [maintained architecture and implementation plan](docs/ARCHITECTURE.md) for boundaries, data consistency, outstanding integrations and evidence ownership.

Campaigns queued by the HTTPS customer portal and its scheduler carry local HTTPS one-click unsubscribe headers. The plain-text and HTML footers also link to a public Unsubscribe button. Opening the link is safe for automated previews. The button or a mailbox one-click POST withdraws consent, removes the recipient from every list in that workspace and retains a suppression record. Existing audience snapshots skip opted-out recipients at queue time. An empty audience stops sending. Transactional mail retains its existing header model. Use a certificate matching `127.0.0.1` when testing the generated links. The local result does not replace production DKIM and provider acceptance.

To run the packaged checks from an extracted archive on a disposable Linux network namespace with OpenSSL installed:

```bash
sudo unshare --net -- sh -c 'ip link set lo up && python3 -B verify_release.py'
```

### Build an audience and approve a campaign

In **Contacts**, filter by address or consent, add a contact tag, and save a segment using a list, recipient domain or tag. Segments include only contacts with current consent and no tenant suppression. Select the segment when creating a draft. The draft retains the resolved recipients and template revision. Later tag or list changes apply to new drafts.

If Super Admin requires approval for the workspace, use **Request approval** on the campaign. The platform reviewer can see the sender, content, audience and review history. A revised campaign requires a fresh decision. Withdrawing approval pauses an armed campaign. Recipient eligibility is checked again at queue time.

To rehearse subscriber consent, use **Signup forms** in `suite.py --demo`. Publish a synthetic form, open its link, enter a `.test` address, and follow the demo confirmation. Consent and optional list membership are recorded only after confirmation. The demo displays the confirmation link in the browser. Production subscriber forms will require the approved confirmation delivery path.


### Preview and personalize an email

Edit the contact's **First name** on **Contacts**. In **Templates**, choose the message format and enable personalization for the revision. Supported merge fields are `{{first_name}}` and `{{email}}`. The fallback first name is `there`. Use **Preview email** to inspect an example. HTML messages include a plain-text alternative, and links in local previews use HTTPS under `.test`.

The campaign uses its pinned template revision and resolves each recipient's current profile inside its tenant. Preview and delivery tests check text and HTML rendering, recipient scope, stable MIME retries, and the absence of transport attempts.


### Design an email visually

Open **Templates → Design an email**. On desktop, **Blocks** is on the left, **Design** is in the center, and **Live preview** is on the right. The main workspace navigation opens in a narrow rail. Select **Menu** whenever you need the full navigation. On small screens, use the **Blocks**, **Design**, and **Preview** links to move between sections.

Begin with **Choose a layout** or add a block. The **Blocks** tab shows common blocks first. Expand **More blocks** for the complete palette. **Layouts** contains starter templates and **Tools** contains the AI writer and feed import. Drag a block, including a saved block, onto **Design**. Drop it on a card to insert it above that card, or use the bottom drop area to append it. Selecting a palette button also appends it.

Select a block's title to edit it. One block opens at a time so the remaining cards show short summaries. Drag a block's grip or use **Move up** and **Move down** from its options menu. The same menu lets you duplicate, remove or save a block under **Saved blocks** in the workspace.

Upload PNG or JPEG photos (up to 10 MB each before browser resizing) and give each one a short description in its alt text field. The workspace stores up to 100 distinct images, each up to 64 KB after resizing. A design can use up to eight distinct images. The held email embeds those images and includes a plain-text version with their descriptions. Preview links use synthetic `.test` domains and the two-column layouts stack in the mobile preview.

Use **Desktop** and **Mobile** to check the preview and **Undo** or **Redo** to adjust your draft. Open **Settings** to choose one of four accent colors, enable merge fields or change the automatically suggested ID for a new template. Choose **Edit layout** on a saved template to revise its design. Saving creates a new revision and leaves prior campaign content intact. Schema 8 adds workspace images and preserves previous templates and blocks.

### Compose with ready-made sections, feeds and AI

Choose from Welcome, Newsletter, Announcement, Product launch, Event invitation and Editorial digest. Drag reusable Brand header, Callout, Article, Social links and Contact footer sections into a design. Social links accept direct HTTPS profiles for Instagram, Facebook, LinkedIn, YouTube and X. A clickable image can use an existing workspace photo via **Choose saved image**. The footer provides editable contact information. Campaign unsubscribe headers continue to come from the suite's unsubscribe configuration.

Open **Import stories from RSS or Atom** and select an exported XML file up to 128 KB. Review the imported titles and add the stories you want. Each article copies the headline, summary and eligible link into the design. The importer operates on the chosen file and does not subscribe to remote feeds or schedule email sends.

Open **AI email writer** and enter a brief and tone. Review the generated subject and copy, then select **Add draft to email**. Demo mode includes 10 credits and generates sample copy locally. Super Admin can add credits from each tenant's **AI draft credits** panel. For live OpenAI drafting, set the server-side `OPENAI_API_KEY` and `ESP_OPENAI_MODEL` environment variables and launch with `--enable-openai`. The selected model must support structured JSON responses. Each successful draft costs one workspace credit. Failed drafts return their credit. Workspace credits allocate internal usage separately from OpenAI API billing. The integration sends the brief and tone only. Keep contact records and private information out of the brief.

### Rehearse SMS and WhatsApp

Open **SMS & WhatsApp** from the workspace menu and use a fictional number in the range `+12025550100`–`+12025550199`. Record consent separately for each channel, then compose, save a draft, queue it on hold, or cancel it. Consent withdrawal is shown on held messages. This workflow uses the isolated workspace ledger. Live provider delivery, inbound messages and provider-approved WhatsApp templates are separate integration work.

The suite includes the self-hosted Inter font with its [OFL license](static/Inter-LICENSE.txt). The [Inter project](https://github.com/rsms/inter) publishes the font source.
