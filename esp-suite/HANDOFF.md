# Engineering handoff

ENG-038, 2026-12-22 04:18 UTC / 09:48 IST. Google callback errors now distinguish a missing or expired attempt, an unverified provider response, identity mismatch, and mailbox failures, with links to restart or register by email. Only fixed messages are exposed. The installed SDK and its certificate transport returned HTTP 200 under the service user and mount namespace. The production response from the earlier attempt did not retain a cause. verify_open_signup.py passed the regression for session mismatch and replay plus the existing signup flow. ENG-038 is live on the customer service using the existing database. The public Google route passed the post-restart check. Account-level acceptance needs a fresh real sign-in. Roll back by removing only zzz-eng038-google.conf, reloading systemd and restarting the workspace service.

ENG-037, 2026-12-22 04:16 UTC / 09:46 IST. Fixed the Google sign-in button on the live customer portal. Only the Google button page permits Google's injected styles, embedded logo and cross-origin origin referrer. The existing signup regression passed. The live 421px broken widget now has a 40px button at 375px and 1280px viewport widths in Edge. Clicking it opened accounts.google.com. Firefox desktop showed a 40px button without the original styling or origin errors. Its automated popup wait timed out. Customer authentication after account selection was not exercised. Production uses /opt/esp-workspace/eng037 with the ENG-036 database. Archive SHA-256 fa0e51d07521d569264842c7e6085eb390f93f92d75675049fbfbb906161bf5c. To roll back this UI release, remove only zzz-eng037-ui.conf from the customer service drop-ins, reload systemd and restart esp-commercial-workspace.service. Staging remains on ENG-036.

ENG-036 runs on the customer service and Razorpay Test Mode staging. Each zz-eng036.conf uses a separate versioned state directory under /var/lib. Rollback requires stopping the affected unit, retaining the schema-20 database, reconciling post-cutover writes, removing only its zz-eng036.conf, reloading systemd and restarting with the preserved prior database. Retain the prior data and both pinned packages.

The staging hosted checkout displayed Test Mode and INR 10 monthly. The provider requires payer contact details before payment selection. The subscription remains pending. To reinstall the backup helper, install docs/00-project-management/deployment/esp-workspace-snapshot.py as root mode 0700 into /usr/local/sbin, and call python3 /usr/local/sbin/esp-workspace-snapshot.py "$WORK" immediately after the v18 snapshot and before backup checksums.

The private operator settings are /etc/esp-razorpay-live/merchant.env and /etc/esp-commercial-workspace/google.env. Register https://workspace.mssketch.com as the Google Web client's JavaScript origin. The inactive /etc/esp-razorpay-live/publish-service.conf points at ENG-036. Once the four live values are provided, verify the merchant, apply that template after zz-eng036.conf with checkout paused, and publish Starter Monthly from ESP at 1,000 paise. Verify the provider plan and webhook before enabling paid checkout. Never copy Test Mode credentials into these files.

The installed /usr/local/sbin/esp-workspace-snapshot.py resolves the running customer workspace and snapshots SQLite and the pinned application into the existing encrypted backup. A restored database passed integrity and foreign-key checks. Both esp-backup.service and esp-gdrive-backup.service completed after cutover. The original backup script is /usr/local/sbin/esp-backup.before-eng036. Independent offline decryption and replacement-host recovery remain pending.

ENG-035, 2026-12-21 18:10 UTC / 23:40 IST. ESP owns the plan catalog. Super Admin can save plans and publish each paid interval to the configured gateway. The schema-19 client_plan_publications table keys each price by merchant, mode, plan, interval and amount. ESP verifies or creates the recurring reference, recovers a lost response without blindly repeating the write, and verifies the price before checkout. Live Mode accepts an empty ESP_RAZORPAY_PLAN_MAP. Existing subscription snapshots are preserved.

Production is running /opt/esp-workspace/eng035 against /var/lib/esp-commercial-workspace-eng035. Starter Monthly is 1,000 paise. Public signup and plans and private admin login passed. The fixed TLS socket esp-razorpay-api.socket forwards only to api.razorpay.com:443; the unauthenticated request returned HTTP 401. The unit uses port 14651 via the service-specific hosts file and retains the signup SMTP route. No live merchant settings were populated in the saved file. No gateway plan or charge was created. After the four merchant fields are saved, verify live credentials, enable the prepared /etc/esp-razorpay-live/publish-service.conf as a drop-in ordered after 99-eng035.conf, and verify publication with checkout paused. Check for a matching existing Starter Monthly before creating one. Enabling live mode pins the workspace to its merchant; retain those credentials on later starts.

Commands: build_candidate.py, verify_release_recovery.py on ENG-034 and ENG-035 packages, verify_security_scan.py and the server-side publication regression. The 66.019-second packaged suite, previous-source/snapshot recovery and interrupted migration passed. Bandit found zero unreviewed findings in 38 modules. Archive SHA256 5c31281ee1887fd272f725be0212b7c688187ddad818b287eeeb859b8b7c95aa. Rollback: stop the workspace, preserve the schema-19 data and reconcile post-cutover writes including provider records, remove the new 99-eng035.conf and any subsequent payment activation override, reload systemd and restart the preserved ENG-034 workspace. Retain both source and snapshots.

ENG-034, 2026-12-21 17:49 UTC / 23:19 IST. Production now serves invitation-free registration at /signup, /terms and /privacy. After mailbox verification, customers enter their profile and agreement, marketing channels, first goal, company details, contact range and preferred catalog plan. Optional steps can be skipped. A website favicon provides a brand preview. Choosing a plan records interest; billing authorization remains separate. Two survey invitation starters were added to the existing block editor. The optional Google first factor uses a verified ID token, single-use browser nonce and stable subject; existing customers retain platform MFA. Google activation requires a Google Web client ID, the registered HTTPS JavaScript origin and access to Google's certificate endpoint from the restricted service.

The 84-pin ENG-034 package (SHA256 5376a41b10bda5640d91ca57fccb8e831377395ca4de2f0e331a84c8c81895ce) passed the extracted suite in 68.371 s, schema-17 to 18 upgrade and exact rollback. The Bandit review covered 37 modules with no new findings. A Firefox mobile-viewport fixture passed forward, back, skip, choice and plan selection. Public HTTPS routes were verified. An initial production SMTP request timed out under the loopback-only egress rule. A fixed-destination systemd socket now forwards loopback port 14650 to smtp.gmail.com:465 with end-to-end TLS. The public code request returned HTTP 200 after SMTP acceptance for the owner's mailbox; inbox receipt is unconfirmed.

Production runs /opt/esp-workspace/eng034 with /var/lib/esp-commercial-workspace-eng034, drop-ins 97-eng034.conf and 98-signup-smtp.conf. Credentials remain in root-only /etc/esp-commercial-workspace/signup.env. Rollback: stop the workspace, snapshot the current DB and reconcile new registrations and consents; remove those two drop-ins, reload systemd, restart the prior ENG-031 workspace, and disable esp-signup-smtp.socket once no service uses it. Verify both portal URLs. Checkout and campaign sending remain held.

ENG-032, 2026-12-21 17:32 UTC / 23:02 IST. The owner requested production activation. On the VPS the ENG-031 ZIP matched SHA256 d1715ccd528941c4848f6a85e0c230c72cbeccf49976428622602062798ab139 and every package pin passed. The service was stopped, SQLite backup copied the quiescent schema-16 database to /var/lib/esp-commercial-workspace-eng031, and startup upgraded the copy to schema 17. The service now runs from /opt/esp-workspace/eng031 with 96-eng031.conf. Public customer login, plans and private admin TLS requests succeeded. Foreign key checks passed and the production Starter catalog contains 1,000 paise monthly. The previous workspace remains under /var/lib/esp-commercial-workspace-eng028. To roll back, stop the service, preserve the new database and reconcile post-cutover writes, remove only 96-eng031.conf, daemon-reload, then start and verify both portals. Production lacks live merchant credentials, webhook secret and plan mapping. The root-only /etc/esp-razorpay-live/merchant.env template was prepared for private owner input. Checkout and delivery remain held pending commercial commissioning.

ENG-031, December 21, 2026 at 17:27 UTC / 22:57 IST. The owner revised Starter Monthly to INR 10. One replacement Razorpay Test Mode plan was verified against the staging catalog (1,000 paise, monthly, interval one). The existing billing-test service loaded the new mapping. A single synthetic staging tenant opened a 12-cycle hosted subscription; the provider returned created and the staging application recorded pending. Authorization and payment evidence are pending. Annual pricing, allowances and earlier subscription snapshots retain their original values.

ENG-030 local acceptance, 2026-12-21 17:21 UTC / 22:51 IST. The schema-17 candidate passed the full extracted release suite in 64.690 seconds, forced migration interruption, schema-16 upgrade with prior payment data and exact previous-source/snapshot rollback. Bandit reviewed 35 modules with zero unreviewed findings. Commands were build_candidate.py, verify_release_recovery.py with ENG-029/ENG-030 archives and verify_security_scan.py. Billing changes are in suite.py, suite_plans.py, suite_razorpay.py, suite_payment_inbox.py and suite_pricing_views.py. The hosted checkout and production delivery remain pending. [Artifact report](docs/09-testing/evidence/eng030/final-artifact.json).

ENG-029 is now active on the server. For the private admin URL, certificate renewal, tested release identity and rollback, see the [server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md) and [artifact report](docs/09-testing/evidence/eng029/final-artifact.json).

## CLI Codex takeover — ENG-028

Updated 2026-12-21 12:08 UTC / 17:38 IST. Start from branch `12212026`. Implementation and acceptance records are in commit `59298482a62b1e58a958abf314537f6437a5b259`. The handoff commit adds the exact tested [ENG-028 ZIP](release-artifacts/2026-12-21/esp-commercial-rc3-schema16-eng028.zip) and its [checksum](release-artifacts/2026-12-21/esp-commercial-rc3-schema16-eng028.zip.sha256). Local acceptance covers Commercial RC3, SQLite schema 16, 80 verified pins, the full extracted suite, and a synthetic schema 15 upgrade and previous-source/snapshot rollback. See the [artifact report](docs/09-testing/evidence/eng028/final-artifact.json), [security assessment](docs/09-testing/evidence/eng028/security/assessment.json) and [current checkpoint](CURRENT_CHECKPOINT.md).

### Transfer and verify

1. From the development checkout, the owner can publish the handoff commit with `git push origin 12212026`. This publishes Git history. The repository already tracks `esp-suite/esp-pilot-data/esp-suite.sqlite`; use the release ZIP for server transfer. Keep the server's existing workspace, keys, and configuration in their own locations.
2. Transfer the ZIP, its checksum and this handoff to an approved staging directory. On Linux, run the commands below from that directory. They verify the pinned archive and files and extract into a new directory. The archive contains the operator guides current at build time; use this handoff alongside it.

   ```bash
   set -eu
   archive=esp-commercial-rc3-schema16-eng028.zip
   printf '%s  %s\n' cfb287f7aa1bf0613b7fee1c2cb17c1c76b374d39db18cec90904c7408144ac0 "$archive" | sha256sum -c -
   sha256sum -c "$archive.sha256"
   mkdir eng028-candidate
   python3 -m zipfile -e "$archive" eng028-candidate
   (cd eng028-candidate && sha256sum -c PACKAGE_SHA256SUMS && sha256sum -c SOURCE_SHA256SUMS)
   ```

### First server session

Read [AGENTS.md](AGENTS.md) and the [production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md). Begin with read-only inventory of the Hostinger environment previously recorded under `/opt/esp-commercial-v18`. Identify the actual application, version, database/schema, service account, startup configuration, proxy routes, backup and delivery-hold state. Record differences from ENG-028 with secrets redacted. Historical staging SSH authentication was blocked. Resolve access through the operator's existing private credential mechanism.

Use the [commercial release guide](docs/COMMERCIAL_RELEASE.md) to run `--check-commercial` with the approved hostname and actual certificate paths before starting services. Coordinate a consistent pre-change snapshot and retain the matching previous application/configuration. Rollback uses that previous source and matching snapshot in a separate recovery directory. The included recovery result covers a disposable local rehearsal. Keep Super Admin private and the customer HTTPS portal behind the configured proxy.

For staging acceptance, set **Campaign review → Required** for the test tenant. Verify human review for first-time content, blocking before 15 minutes, automatic approval of an eligible repeat after 15 minutes, and referral to manual review when the underlying authorization is withdrawn. Use a held workspace and synthetic recipients. Preserve the existing local test evidence. The running saved-workspace version, hosted signup email, hosted checkout, production feedback/unsubscribe evidence and A12 owner acceptance remain unverified. Obtain owner authorization before production activation, live provider use or any release of delivery holds.

**CLI Codex starting prompt**

> Read the ENG-028 section of HANDOFF.md, AGENTS.md and the production server handoff. Verify the supplied release artifact and reconcile it with the server using read-only inventory. Report the actual running version, prerequisites, rollback point and blockers before proposing activation. Preserve delivery holds.

## Earlier checkpoints

ENG-023/024 final combined local archive passed 24 extracted-package checks / 79 pins and exact archive recovery. Current source remains Commercial RC3/schema 16 with unchanged runtime implementation. [Final checkpoint](CURRENT_CHECKPOINT.md) records the artifact checksum and remaining acceptance boundaries.

Continue from ENG-023 local commercial browser verification and ENG-024 bounded capacity characterization. The new fixture uses disposable TLS/proxy routing, no providers, and validates zero dispatch. Runtime/core bytes retain ENG-022 security-review identity. An actual assistive-technology pass remains unexecuted; use the prepared protocol when supported tooling exists. [Latest evidence](docs/16-engineering-history/2026-12-18-commercial-browser.md)

Continue from ENG-022 security/accessibility assurance. Independent Firefox/WebKit scans and keyboard checks passed, with six shared rendering fixes. New QA tools are isolated outside application dependencies; use the pinned reproduction instructions. Preserve ENG-021 historical artifact evidence. [Latest increment and remaining work](docs/16-engineering-history/2026-12-18-security-accessibility.md)

December 18 ENG-021 adds a data-excluding local release package and pinned schema 15/16 recovery rehearsal. Expanded verification passed 24 invocations and 73 pins. Read [ENG-021](docs/16-engineering-history/2026-12-18-local-commercial-readiness.md) before continuing. Keep production delivery held; Yahoo is pending and local evidence does not close A06/A12.

The active checkpoint is Commercial RC3 schema 16. Keep the matching pre-upgrade package and snapshot for any rollback. The schema 15 remediation batch retains its 20 packaged invocations, nine targeted cases, 65 source pins and Windows and Chrome evidence. [Current checkpoint](CURRENT_CHECKPOINT.md) · [Production server handoff](docs/00-project-management/PRODUCTION_SERVER_HANDOFF.md) · [Historical verification](docs/09-testing/REMEDIATION_VERIFICATION.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-007 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

Start with the [checkpoint](CURRENT_CHECKPOINT.md) and [documentation index](DOCUMENTATION_INDEX.md). The source export lives in `esp-suite`; its parent folder is a delivery wrapper. Use `suite.py` for the integrated app and `app.py` or `customer.py` for the older disposable previews. Keep synthetic suites in a fresh data directory.

On Windows use `py -3 -B verify_local_baseline.py`, or the installed Python executable directly if the launcher is unavailable. Use the isolated Linux command in [README](README.md) for packaged release verification. The portable runner checks a smaller set of local behaviors. Test status and execution context are in the [dated report](docs/16-engineering-history/2026-12-15-baseline.md).

Keep the v1.17 and v1.18 evidence as historical references. This workspace integrates RC3. Schema 14 adds the commercial domain challenge table. Use a dedicated commercial workspace, and preserve the old schema 13 snapshot for any rollback to v1.18, RC1 or RC2. The archive hash, upstream manifest and merge details are in the [RC3 integration report](docs/16-engineering-history/2026-12-15-rc3-integration.md). Production records identified by [Architecture](docs/ARCHITECTURE.md) remain in their approved custody.

Resume with [ENG-003 and ENG-005](docs/00-project-management/TASK_TRACKER.md). Live sending, billing and public release are gated as described in [Production readiness](PRODUCTION_READINESS.md).

[Scope, findings, dependencies, verification and revision record](docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](docs/00-project-management/TASK_TRACKER.md)
