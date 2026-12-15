# ESP Customer Workspace commercial release candidate

This candidate provides Super Admin and Customer Workspace with separate email, password, and authenticator screens. The dedicated commercial profile requires MFA enrollment. An administrator invites each organization and approves its workspace. Approval creates an empty workspace. Its sender domains, contacts, and templates come from that organization.

The application queues email in the held workspace. Commercial delivery requires the approved private production transport integration. Customer billing is unavailable in this profile. The existing Razorpay Test Mode workflow runs in a separate staging workspace.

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
- Verify the approved private E6/Postal handoff and receive the missing authenticated production DSN and provider complaint evidence (A06). Complete measured replacement-host recovery (A11).
- Pin the application, infrastructure configuration and exact rollback, verify a fresh encrypted backup, and record the launch window and written approval (A12).
- If initial deployment needs rollback, stop the new service and withdraw only its customer proxy route. Preserve its workspace and audit history under restricted access. If replacing a prior release, pin its files and pre-change encrypted workspace snapshot before activation. Restore that snapshot to a separate directory and reconcile newer records before returning traffic.

### RC3 workspace upgrade

The remediated RC3 startup upgrades schema 14 to 15 for the durable refund inbox and tenant usage index. Snapshot the stopped schema 14 service before any approved upgrade. Local verification restored a populated schema 14 copy, migrated it, and checked the retained records and foreign keys. Rollback to the original schema 14 RC3 app requires its pre-upgrade snapshot. [Database migration and rollback](07-database/DATABASE_SCHEMA.md)

Use the RC3 archive's SHA-256 sidecar and `RELEASE_SHA256SUMS` to verify the ZIP and extracted source. Install the app alongside RC1 or RC2. Before changing the commercial service's `WorkingDirectory`, stop that service and capture its database with the current version's `--backup` command. Keep the backup under protected storage and verify its encrypted copy. Retain the previous effective systemd configuration and confirm the existing TLS paths and customer origin.

RC3 upgrades the database from schema 13 to 14 on startup. After the update, confirm private admin TLS, the customer proxy, and DNS verification for a controlled domain before enrolling any customer. RC1 and RC2 require the pre-upgrade snapshot. For rollback, retain the upgraded database, restore the schema 13 snapshot into a separate empty directory with the previous release, and reconcile newer records before changing the service back to the restored workspace. Leave the Razorpay staging service on its separate release and database for the deferred merchant exercise.
