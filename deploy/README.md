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
