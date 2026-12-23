# Deploying ESP from Main

Push the application changes to your working branch and merge the pull request into `Main`. The Hostinger VPS checks `origin/Main` about once a minute. It uses a dedicated checkout under `/var/lib/esp-autodeploy/source`. The operator checkout at `/opt/esp-suite-source` can stay on a development branch. Direct updates to Main also trigger the timer.

For application changes, include the updated `esp-suite/SOURCE_SHA256SUMS` entries and any new runtime assets. The packager includes the files in that manifest and checks their contents. A Git push can succeed even when the package checks then fail.

The service builds the candidate, checks its manifest and runs the packaged acceptance suite under an isolated build account. Before switching the workspace service, it takes a verified SQLite and release snapshot. It checks the live customer login and CSS against the package and checks the private admin login. Failed activation triggers restoration of the previous service configuration. Failed candidates can be retried after 15 minutes. Deployment history and snapshots are stored on the server.

Inspect from the VPS:

```sh
systemctl list-timers esp-autodeploy.timer
journalctl -u esp-autodeploy.service -n 40 --no-pager
cat /var/lib/esp-autodeploy/status.json
```

To revert a deployed change, merge a revert commit into Main. To pause future releases, run `systemctl disable --now esp-autodeploy.timer`. A deployment already in progress finishes independently. To resume, run `systemctl enable --now esp-autodeploy.timer`. The separate manual deploy script should not run concurrently with this timer.

The host-installed deployment helper and systemd units are managed separately from application releases. Updating these three files in Git requires an operator to install the reviewed versions on the VPS and reload systemd. The host also needs the existing workspace snapshot helper, the dedicated system user `esp-release-build`, and a root-only backups directory.
## Commercial campaign workers

The VPS runs the F2 queue and spool authorities. The campaign bridge timer scans credentials under `/etc/esp-campaign-workers/tenants/<tenant>.key` and maps paid workspace campaigns to that same tenant in the transport ledger. Each credential must be root-owned, mode 0600, and belong to an active API identity for the same tenant on the edge. Provision the tenant, verified domain, quota and consent in the transport policy before admission. The bridge reuses the packaged workspace broker and its receipt reconciliation. It takes the shared application deployment lock and resolves the running application's release and data paths on each pass.

The promotion timer and private adapter ask the workspace policy socket about the exact campaign, tenant, sender, recipient, content digest, domain proof, approval, paid period and suppression state. Transport policy and the existing global interlocks are also enforced. The dispatcher consumes ready claims through the existing encrypted spool and passes MIME to the private Postal adapter. A lost acknowledgement leaves reconciliation to the queue authority. The adapter requires a restricted commercial Postal raw API credential, provisioned at `/etc/esp-campaign-workers/postal-api.key`. The dispatch worker requires the existing custody-managed identity at `/var/lib/esp-v18-key-custody/generations/20261213T171540Z/identity.agekey`.

The operator installs the Python files from `deploy/campaign-workers/` plus `esp-suite/workspace_broker.py` under `/usr/local/lib/esp-campaign-workers/` and the systemd units under `/etc/systemd/system/`. These units use the installed Hostinger F2 library, jail, socket locations and peer UIDs; verify the identities when restoring to a replacement host. After authorized credential provisioning start the dispatch service and verify its socket before commissioning delivery. Enablement at boot and a successful idle timer run do not establish a delivered message. Native Postal event ingestion, sender DNS authentication, and receipt correlation must be verified for the live tenant.

Inspect status using `systemctl list-timers 'esp-campaign-*'`, `systemctl status esp-campaign-dispatch esp-campaign-adapter` and `journalctl -u esp-campaign-bridge.service`. Pause new work by stopping the bridge and promotion timers and any active bridge/promotion job, followed by dispatch and adapter. Reconcile outstanding transport claims before restarting.

Customer Sending reads public TXT instructions from the esp-sending-dns timer. Install sending_dns.py and sending_dns.rb into /usr/local/lib/esp-campaign-workers and install esp-sending-dns.{service,timer} in /etc/systemd/system. Reload systemd and enable the timer with --now. Override ESP_POSTAL_SERVER in the service if the live Postal server name changes. The timer uses the active workspace StateDirectory, verifies Postal DNS ownership and refreshes SPF/DKIM results every two minutes after each run. Check the service journal for failures. To roll back, revert the workspace release and disable the timer. Customer DNS records stay under the control of the domain owner.
### Provider-hosted approval for sending records

The sending DNS worker can prepare a signed Domain Connect link for an active, verified sending domain. A workspace manager opens it on the Sending page, authenticates with the authoritative DNS provider and approves the template. ESP never receives the provider password. The existing timer checks the resulting DNS records independently. Manual records remain available for unsupported providers, conflicting aliases, occupied DKIM selectors, or an SPF policy that the provider could weaken.

Before enabling a provider, onboard `campaign-workers/mssketch.com.esp-sending.json` with that provider, obtain its confirmed synchronous consent URL and test against a delegated test zone. The service operator provisions a dedicated RSA signing key at `/etc/esp-campaign-workers/domain-connect/signing.pem` readable only by root, publishes its Domain Connect public key at `<key_label>.domainconnect.mssketch.com`, and verifies that the worker has `dig` and `openssl`. Application or DKIM private keys must not be reused.

Configure the worker with root-managed `/etc/esp-campaign-workers/domain-connect/providers.json`. Its shape is `{"key_label":"_dcpubkeyv1","providers":[{"name":"Provider display name","ns_suffix":"ns.provider.example","sync_url":"https://consent.provider.example/domainconnect"}]}`. Replace example values with provider-confirmed settings only after template activation. The suffix matches authoritative nameservers below that domain. No provider is enabled by default. Removing the configuration and refreshing the worker removes the offered links. Revert the workspace release and worker together for rollback.
