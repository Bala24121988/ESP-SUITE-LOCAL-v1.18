# Engineering handoff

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
