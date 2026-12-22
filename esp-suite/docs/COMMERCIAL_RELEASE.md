# ESP Customer Workspace commercial release candidate

Commercial self-signup opens the workspace after identity and MFA setup. Sending eligibility is checked automatically when the domain or paid subscription changes and when an existing customer returns to the dashboard. Captured live payment, a verified domain, mailbox verification, enrolled owner, recorded terms and a company mailing address qualify an eligible public registration. Pilot invitations, explicit suspensions, campaign reviews, recipient consent checks and delivery commissioning retain their own controls.

US commercial email requirements cover sender identity, subject, advertising disclosures where applicable, a physical postal address and a working opt-out honored within ten business days. ESP requires recipient permission as a service policy. [FTC guidance](https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business)

India's DPDP Act has phased commencement, including the main processing, notice and consent provisions eighteen months after the November 2025 notification. Indian commercial SMS and voice have separate telecom requirements. Workspace activation applies to email and grants no telecom registration. [Official commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) and [TRAI sender guidance](https://www.trai.gov.in/advice-to-senders).

## ENG-030 paid billing candidate

December 21, 2026, 17:19 UTC / 22:49 IST. Staging Starter Monthly was created and read back from Razorpay Test Mode at INR 999 per month. The billing-test service loaded the plan mapping and returned HTTP 200 at /login. The other five paid catalog intervals have no verified staging mapping.

Schema 17 introduces a separate live subscription mode and pins a clean billing ledger to one merchant. Production remains on ENG-029 schema 16 with delivery held. Live credentials, plan mapping, webhook reconciliation and a controlled delivery through the tenant's Postal route still require production acceptance. An owner-reported active merchant account alone cannot activate sending.

Rollback requires the exact previous application and pre-upgrade SQLite snapshot. Preserve the post-upgrade database separately and reconcile any subsequent billing events before resuming service.


Set ESP_ADMIN_HOSTNAME to the exact private DNS hostname covered by the admin TLS certificate when using a named SSH tunnel endpoint. Map it to loopback on the operator PC and forward the configured admin port. Admin retains its loopback listener. Cookie and form origin checks apply to the named HTTPS origin.

## Verification email for hosted public signup

ENG-026 requires mailbox verification for new public signups on commercial, TLS or proxy-origin portals. Configure the operator-approved transactional relay with ESP_SIGNUP_SMTP_HOST, ESP_SIGNUP_SMTP_FROM, ESP_SIGNUP_SMTP_USER and ESP_SIGNUP_SMTP_PASSWORD in the service environment. ESP_SIGNUP_SMTP_PORT defaults to 465 (implicit TLS). The configuration check validates local settings without sending mail. Test on the approved staging hostname with a controlled mailbox before publishing.

Visitors request a code, enter it with their signup details, then sign in to choose a plan. A code expires after ten minutes. Duplicate requests during its lifetime reuse the outstanding message. Restarting the service expires pending codes. Existing accounts retain their current status. The plain loopback pilot supports synthetic signup without a relay. Verification mail uses a dedicated sender configured by the operator. Campaign delivery remains held.


December 18 local release tooling: `python3 -B build_candidate.py OUTPUT.zip` packages checksum-reviewed source/assets and Markdown, excluding workspace data. The ZIP has PACKAGE_SHA256SUMS, BUILD_INFO.json and an archive SHA-256 sidecar. Rehearse exact previous/candidate archives with `verify_release_recovery.py` in the isolated environment. Local schema 15-to-16 upgrade/rollback passed. Keep public sign-up disabled for commercial launch until mailbox ownership verification has an approved mail path. [Release evidence and open gates](16-engineering-history/2026-12-18-local-commercial-readiness.md)

This candidate provides Super Admin and Customer Workspace with separate email, password, and authenticator screens. The dedicated commercial profile requires MFA enrollment. Organizations can register by invitation or use the public sign-up flow when enabled. A self-registered owner must complete a paid plan checkout before submitting their workspace for Super Admin approval. The organization supplies its own sender domains, contacts and templates.

The application queues email in the held workspace. Commercial delivery requires the approved private production transport integration. To exercise the public purchase and approval flow in a separate test workspace, add `--open-signup --razorpay-test` to the commercial start command and configure the test merchant account, mapped plans and webhook credentials described in [Billing](BILLING.md). Use `--check-commercial` to validate the configuration. Without `--razorpay-test`, online checkout is unavailable. This release candidate accepts Test Mode keys only.

## Verify a sending domain and queue a message

After approval, open **Sending** and create a TXT challenge for your sender domain. Publish the displayed name and value in your DNS. Enter that value in the verification form within 24 hours. The app queries the configured resolver and checks that the published value matches the current workspace challenge. Pending challenges belong to individual workspaces. The domain is assigned to one workspace when it verifies.

Install `dig` on the application host and ensure the service can reach its configured DNS resolver. The pinned VPS service permits loopback networking and uses the host resolver on `127.0.0.53`. Validate an actual TXT lookup under the service restrictions before accepting the deployment.

Create and activate an API key under **Sending**, then record the recipient's consent under **Contacts**. Submit to `/api/v1/messages` on the configured customer HTTPS origin using the existing JSON format. Successful API, campaign and automation admissions appear as **Held**. Commercial API submissions, manual and scheduled campaigns, and Welcome workflow events add both one-click headers for the configured HTTPS origin. Confirmation workflows and standalone transactional events retain their transactional classification. The scheduler handles campaigns. Workflow events are submitted on demand. The workspace retains admitted MIME for idempotent retries and holds delivery pending production transport acceptance.

## Initialize the release workspace

Use a fresh persistent directory on protected storage. Place the private admin certificate and key outside the source tree. Supply a certificate trusted by the administrator and valid for the loopback address used to access Super Admin.

```bash
python3 -B suite.py --init-workspace --data-dir /srv/esp/workspace
python3 -B suite.py --data-dir /srv/esp/workspace \
  --set-login workspace-admin --login-email operator@example.com
```

Choose a password of 15–128 characters at the private terminal prompt. The first sign-in opens MFA enrollment. Scan the QR code with your authenticator app or enter the displayed setup key manually, then confirm with the app's six-digit code. Use **Organization registrations** to invite and review customers. Each customer chooses a password when registering and enrolls their own authenticator.

## Verify the candidate configuration

Use the authorized customer hostname and deployment paths in the following command. The check validates the local TLS files and customer origin without binding listeners or opening the workspace.

```bash
python3 -B suite.py --commercial --check-commercial \
  --data-dir /srv/esp/workspace --customer-origin https://workspace.example.com \
  --admin-port 8870 --customer-port 8871 \
  --tls-cert /srv/esp/private/admin-cert.pem --tls-key /srv/esp/private/admin-key.pem
```

The deployment command is the same with `--check-commercial` removed. The customer proxy terminates TLS and forwards only to the customer loopback port. Preserve the configured Host and browser Origin, apply the request limits in [Paid launch staging](PAID_RELEASE.md), and keep Super Admin behind a private access path. Run under an appropriately restricted service identity with access to the workspace and supplied TLS files.

## Acceptance and rollback

- Run `python3 -B verify_commercial.py` to check configuration, MFA, organization approval, DNS ownership with simulated resolver responses, held admission, and scoped reporting in a disposable workspace.
- Run `verify_release.py` in the documented loopback-only environment for the full packaged checks. Verify the deployed proxy, MFA enrollment, separate tenant boundaries, and backup restore before accepting the deployment.
- Complete Razorpay merchant Test Mode with the actual merchant before accepting live payment behavior. Live checkout, refunds, billing documents and dispute procedures require commercial acceptance.
- Reuse the recorded V1.8 acceptance and isolated Postal signing, and verify applicable deployed one-click routing and delivered MIME. Obtain authenticated production DSN and Yahoo complaint evidence (A06). Carry **A11 CLOSED — OWNER-APPROVED RECOVERY EXCEPTION** and the unmeasured recovery risk into written A12 approval. Keep the release-specific backup, pinned rollback rehearsal and verified alerts in scope. [Production readiness](../PRODUCTION_READINESS.md#a11-exception-in-the-a12-decision)
- Pin the application, infrastructure configuration and exact rollback, verify a fresh encrypted backup, and record the launch window and written approval (A12).
- If initial deployment needs rollback, stop the new service and withdraw only its customer proxy route. Preserve its workspace and audit history under restricted access. If replacing a prior release, pin its files and pre-change encrypted workspace snapshot before activation. Restore that snapshot to a separate directory and reconcile newer records before returning traffic.

### RC3 workspace upgrade

The current candidate uses schema 16. The local schema 15→16 fixture preserved invitation records and passed integrity and foreign-key checks. Pin the exact deployed source and schema before planning an upgrade. Keep its pre-upgrade snapshot for rollback. [Current checkpoint](../CURRENT_CHECKPOINT.md) · [Migration evidence](09-testing/TEST_EVIDENCE_INDEX.md)

The remediated RC3 startup upgrades schema 14 to 15 for the durable refund inbox and tenant usage index. Snapshot the stopped schema 14 service before any approved upgrade. Local verification restored a populated schema 14 copy, migrated it, and checked the retained records and foreign keys. Rollback to the original schema 14 RC3 app requires its pre-upgrade snapshot. [Database migration and rollback](07-database/DATABASE_SCHEMA.md)

Use the RC3 archive's SHA-256 sidecar and `RELEASE_SHA256SUMS` to verify the ZIP and extracted source. Install the app alongside RC1 or RC2. Before changing the commercial service's `WorkingDirectory`, stop that service and capture its database with the current version's `--backup` command. Keep the backup under protected storage and verify its encrypted copy. Retain the previous effective systemd configuration and confirm the existing TLS paths and customer origin.

RC3 upgrades the database from schema 13 to 14 on startup. After the update, confirm private admin TLS, the customer proxy, and DNS verification for a controlled domain before enrolling any customer. RC1 and RC2 require the pre-upgrade snapshot. For rollback, retain the upgraded database, restore the schema 13 snapshot into a separate empty directory with the previous release, and reconcile newer records before changing the service back to the restored workspace. Leave the Razorpay staging service on its separate release and database for the deferred merchant exercise.
