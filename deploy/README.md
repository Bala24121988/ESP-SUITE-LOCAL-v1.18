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



### ESP server section in the Super Admin

The Super Admin overview and the **ESP server** page (`/server`, live commercial service only) show the state of the delivery pipeline, gateways and platform timers, and alert when a delivery service needs attention. Admins can **Restart** the listed services and **Run now** or **Start** the bridge and release jobs and their timers; auditors see status only. Each action needs a confirmation, is limited to one per unit every 30 seconds and is recorded in the staff audit log. There is no stop, reboot or free-form command, and the workspace service itself is status-only.

Status works without host changes when the workspace service can reach systemd. Actions need a one-time polkit rule that grants the workspace service user exactly the listed unit and verb pairs. Install it as root after the release is deployed; the rule is generated from the same unit list the page uses:

```sh
U=$(systemctl show esp-commercial-workspace.service -p User --value); [ -n "$U" ] || U=esp-commercial-workspace
python3 /var/lib/esp-autodeploy/source/esp-suite/server_control.py --polkit "$U" > /etc/polkit-1/rules.d/60-esp-server-control.rules
chmod 0644 /etc/polkit-1/rules.d/60-esp-server-control.rules; echo "granted to $U"
```

polkit reloads rules automatically. To withdraw the controls, delete that file. Regenerate it whenever the unit list in `esp-suite/server_control.py` changes.

### When campaign messages stay "Reserved · held"

A held campaign message has passed the workspace checks but has not yet been copied to the transport queue. The Super Admin overview shows **Delivery is stalled** once any message has waited more than 15 minutes, and customers see **Delivery delayed** on the campaign. Messages are never lost; they go out once the bridge succeeds.

1. Read the bridge journal: `journalctl -u esp-campaign-bridge.service -n 40 --no-pager`. Each failure names its tenant and cause. A line saying the **transport edge at 127.0.0.1:18764 is unavailable** means the edge service is down or hung; check `ss -ltnp | grep 18764` and the edge unit's status, and restart that unit. A line starting **skipped** names one message that failed its own checks; the rest of the tenant still goes through. A **transport policy sync failed** line comes from the launcher, before any message is processed.
   The launcher copies the bridge's own lines into this journal. The bridge exit status means: **1** one or more messages were skipped, each with its reason; **2** the edge did not answer within 150 seconds; **3** the edge deferred the pass because the virus scanner or broker was busy or unavailable. Nothing is skipped on status 3, and the pass is retried automatically.
   Every message is virus-scanned during admission. A cold ClamAV scan takes 15 to 60 seconds, so the bridge waits up to 150 seconds per message, and a pass may run for up to 15 minutes. To check the scanner, run `systemctl start esp-v17-selftest.service`. It reports `scanner busy; defer` while another scan is running.
2. After a timeout the outcome of that one submission is unknown. The next pass reconciles it against the transport ledger, so a retry never creates a second reservation.
3. The bridge, launcher and workspace broker are installed by hand and are not updated by the application autodeploy. After merging worker changes, back up and reinstall them from the deployment checkout:

```sh
cp -a /usr/local/lib/esp-campaign-workers /root/esp-campaign-workers.bak-$(date -u +%Y%m%dT%H%M%SZ)
install -m 0644 -o root -g root /var/lib/esp-autodeploy/source/deploy/campaign-workers/esp-campaign-bridge.service /etc/systemd/system/ && systemctl daemon-reload
install -m 0644 -o root -g root /var/lib/esp-autodeploy/source/deploy/campaign-workers/campaign_bridge.py \
  /var/lib/esp-autodeploy/source/deploy/campaign-workers/campaign_bridge_launcher.py \
  /var/lib/esp-autodeploy/source/deploy/campaign-workers/campaign_transport.py \
  /var/lib/esp-autodeploy/source/esp-suite/workspace_broker.py /usr/local/lib/esp-campaign-workers/
```

Run `python3 deploy/campaign-workers/test_campaign_bridge.py` and `python3 deploy/campaign-workers/test_campaign_transport.py` before installing. The first checks that one bad message does not block a tenant and that an unreachable edge stops the pass with a clear reason. The second checks that reviewed re-subscribes are mirrored to the transport.

### Re-subscribe requests and engagement tracking

A suppressed address (unsubscribe link, bounce, spam complaint or manual suppression) can only receive email again after a review. The workspace sends a request with evidence of fresh consent, and an admin approves or declines it under **Re-subscribe requests** on the Super Admin **Suppression** page. Approval lifts the workspace suppression and is recorded in both audit logs. On its next pass the transport sync in `campaign_transport.py` lifts the transport suppression too, unless the transport has recorded a newer complaint or the address was suppressed again. A contact who unsubscribed manually, without a suppression, is restored straight away once the customer records evidence.

Campaign open and click tracking uses public, cookie-free paths on the customer portal origin: `/t/o/<token>.gif` and `/t/c/<token>`. Proxy them the same way as `/unsubscribe/`. Click redirects only go to the destination stored when the message was built.

Customer Sending reads public TXT instructions from the esp-sending-dns timer. Install sending_dns.py and sending_dns.rb into /usr/local/lib/esp-campaign-workers and install esp-sending-dns.{service,timer} in /etc/systemd/system. Reload systemd and enable the timer with --now. Override ESP_POSTAL_SERVER in the service if the live Postal server name changes. The timer uses the active workspace StateDirectory, verifies Postal DNS ownership and refreshes SPF/DKIM results every two minutes after each run. Check the service journal for failures. To roll back, revert the workspace release and disable the timer. Customer DNS records stay under the control of the domain owner.
### Provider-hosted approval for sending records

ENG-SEND-DNS-008 removed the customer provider picker. The Sending page displays copyable DNS names and values and the timer checks published records. The following worker configuration is historical and cannot enable the removed UI.

Before enabling a provider, onboard `campaign-workers/mssketch.com.esp-sending.json` with that provider, obtain its confirmed synchronous consent URL and test against a delegated test zone. The service operator provisions a dedicated RSA signing key at `/etc/esp-campaign-workers/domain-connect/signing.pem` readable only by root, publishes its Domain Connect public key at `<key_label>.domainconnect.mssketch.com`, and verifies that the worker has `dig` and `openssl`. Application or DKIM private keys must not be reused.

Configure the worker with root-managed `/etc/esp-campaign-workers/domain-connect/providers.json`. Its shape is `{"key_label":"_dcpubkeyv1","providers":[{"name":"Provider display name","ns_suffix":"ns.provider.example","sync_url":"https://consent.provider.example/domainconnect"}]}`. Replace example values with provider-confirmed settings only after template activation. The suffix matches authoritative nameservers below that domain. No provider is enabled by default. Removing the configuration and refreshing the worker removes the offered links. Revert the workspace release and worker together for rollback.
