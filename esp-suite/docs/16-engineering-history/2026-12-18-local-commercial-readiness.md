# ENG-021 local commercial release assurance

Started 2026-12-18 at 04:59 UTC / 10:29 IST. Previous verified engineering checkpoint: ENG-005, December 17 at 12:25 UTC (17:55 IST). Historical records contain inconsistent IST labels; their original evidence is preserved. Yahoo remained unanswered at the owner's December 18 update.

## Scope and release decision

Continue Commercial RC3, schema 16, Python, SQLite and the two existing portals. Complete the independent local authorization, resilience, performance and release recovery increment. Fixtures are synthetic, delivery stays held and Linux checks run with only loopback networking. No production, provider, DNS, live payment or customer changes were made.

The artifact is a **local commercial release candidate**, not a production launch approval. A06 and A12 remain open; A11 retains the owner-approved recovery exception. Public sign-up mailbox verification needs an approved verification-mail path: keep public sign-up disabled on a commercial deployment until that gate is satisfied. Hosted merchant, deployed proxy/DNS/one-click and operational acceptance remain external gates. No Yahoo attempt or contact was made.

## Modified implementation

| Files | Purpose |
| --- | --- |
| `suite.py`, `suite_messages.py` | Safe API 503 responses for SQLite failures; 1,000 ms API busy wait; explicit bounded pending connection queue of 32. Retry with the same request ID. Schema and tenant quotas are unchanged. |
| `static/admin.css` | Wrap long inline addresses in panels on narrow screens. |
| `verify_authorization.py` | Real HTTP foreign tenant reads/exports, supplied tenant fields, template/workflow/team IDs, images and editor blocks; logical database equality after rejected writes; viewer/guest writes and session invalidation. |
| `verify_resilience.py` | Real SQLite writer contention, safe status failure, concurrent quota/replay, bounded scheduled batches and durable progress. |
| `verify_commercial_portals.py` | 25 real commercial routes with trusted private admin TLS and a customer proxy-facing backend: password/MFA, review, security headers, Host/Origin and portal separation. No sample domains, contacts or submissions. |
| `measure_suite.py` | Bounded CLI parameters, repeated mixed HTTPS rounds, cumulative reservations and final database integrity/FK checks. |
| `verify_ui_matrix.mjs` | Add 320 CSS pixel layouts and document language/title checks; fail the process on findings, console errors or missing fonts. Extend keyboard skip-link/mobile menu checks. |
| `build_candidate.py`, `verify_release_recovery.py` | Data-excluding source/Markdown package, per-file checksums and archive sidecar; verify exact archives, interrupted migration, upgrade and snapshot rollback. Reject traversal, symlinks and unreviewed candidate files. |
| `verify_release.py`, `SOURCE_SHA256SUMS`, `.gitignore` | Three new verifier invocations, five new source pins (73 total); ignore generated archives. |

Checkpoint, status, handoff, task, defect, API, database, UI, security, performance, testing, operations and release records are updated for this increment. No user data or existing staged changes were committed or reset.

## Actual verification

Linux checks use the existing loopback-only prerequisite:

```text
wsl -d Ubuntu-24.04 --exec unshare --user --map-root-user --net sh -c 'ip link set lo up && cd /mnt/d/ESP/ESP-SUITE-LOCAL-v1.18/esp-suite && ...'
```

| Command / case | Actual result |
| --- | --- |
| Initial `python3 -B verify_release.py` | Exit 0; 68 pins and 21 invocations before this increment. |
| `python3 -B verify_authorization.py` | Exit 0. Corrected new fixture assumptions (`trigger`, block-library return contract, guest channel redirect). No application authorization defect found by this matrix. |
| `python3 -B verify_resilience.py` | Exit 0, three cases. A held writer yields 503, then one reservation and stable replay. Of 48 concurrent unique admissions, exactly seven succeed; 21 replays add nothing. Scheduler persists progress in batches of 16, 16 and three with no dispatch. |
| `python3 -B verify_commercial_portals.py` | Exit 0; 25 authenticated routes, actual admin TLS, MFA, headers, proxy-facing Host/Origin, approval and separated sessions. |
| `python3 -B measure_suite.py --rounds 12 --clients 8 --contacts 10000 --portal-reads 480 --admin-reads 240 --submissions 120` | Exit 0; 12 tenants, 120,000 contacts, 11,520 HTTPS requests over 96.305 seconds; 1,440 held reservations and matching replays; zero failures or dispatch. Integrity `ok`, zero FK violations. Per-round throughput 109.8-130.9 requests/s. Worst per-round p95: customer 125.00 ms, admin 23.89 ms, API 141.30 ms. [Raw log](../09-testing/evidence/commercial-readiness/sustained-load.log). |
| `py -3 -B verify_local_baseline.py` | Exit 0 on Windows; migrations, 13 portal pages, empty report, snapshot/restore, tenant scope, admission/replay/suppression and last-plan-recipient contention. CLI snapshot/restore took 1.953 seconds for the fixture. |
| In-memory `compile()`; `node --check` | Exit 0; 65 Python files and four JavaScript files parsed, no bytecode written. |
| Expanded `python3 -B verify_release.py` | Exit 0; 73 checksums and 24 invocations, including three resilience cases and 11 remediation cases. [Raw log](../09-testing/evidence/commercial-readiness/release.log). Final artifact verification has its own archive pin. |
| Chrome/Edge matrix after overflow fix | Both exit 0; 124 captures each, no findings/console errors/missing fonts. [Chrome](../09-testing/evidence/ui-matrix/commercial-readiness-chrome-fixed/report.json), [Edge](../09-testing/evidence/ui-matrix/commercial-readiness-edge/report.json). Extended keyboard results are recorded below after completion. |
| `python3 -B verify_release_recovery.py PREVIOUS.zip CANDIDATE.zip --report REPORT.json` | Preflight exit 0; exact schema 15 source, post-DDL interruption rollback, normal schema 16 upgrade, preserved newer snapshot, exact previous logical restore, both portal sign-ins and old app rejection of a newer database. [Archive hashes and timings](../09-testing/evidence/commercial-readiness/recovery-preflight.json). |
| `git diff --check` | Exit 0 at implementation checkpoint; LF/CRLF warnings only. Final documentation validation is recorded at release completion. |

## Preserved failures and fixes

- **API-0001, P2:** Writer contention initially exited 1: `database is locked` caused `RemoteDisconnected`. The handler returned no HTTP response. Fixed and covered by a real lock/retry/replay regression. Follow-on fixture count assertions accidentally included demo seed history; the final fixture uses a clean workspace and seeds its verified domain before approval.
- **PERF-0002, P2:** The first eight-client load failed in round two on a connection timeout. The inherited backlog was five. With an explicit backlog of 32, all 12 rounds passed. Eight clients on this host do not establish unlimited capacity.
- **UI-0022, P3:** Initial 320-pixel Chrome run failed on a 3-pixel pilot overview overflow. Report/screenshot remain in `commercial-readiness-chrome`. Long panel addresses now wrap; Chrome and Edge then passed.
- **Archive setup:** The first archive was empty because a tree already scoped to `esp-suite` was archived from that subdirectory. The next archive had Git-transformed CRLF line endings and failed historical source checksums. Archiving from the wrapper with `-c core.autocrlf=false` preserved the reviewed bytes. Neither failed archive was used for the passing recovery result.
- **Keyboard harness:** Initial new mobile menu keyboard assertions failed before a report was written. These failures are not claimed as successful accessibility evidence; final results follow below.

## Artifacts and remaining acceptance

Archives live under `release-artifacts/2026-12-18/`. Previous source: Git `164fac0817e57e2cd74210e1faccfb8177804b66`, archive SHA-256 `7bf969d09a90ac82c71d7bb09d2ebc14f8035068131fd882863454f61192060e`. Use the final candidate's SHA-256 sidecar and `PACKAGE_SHA256SUMS`; preflight archives are not final delivery artifacts. Base Git identity is not a commit for current changes. The candidate excludes SQLite data, workspace logs, certificates, keys and `.git`.

This is local measured load and local release rollback evidence. Production capacity targets, a long-duration soak, deployed source/schema compatibility and production RTO/RPO remain unaccepted. Local fixture snapshots are disposable and removed after the rehearsal; an actual release needs its own protected pre-upgrade snapshot and reconciliation of newer records.

Remaining coverage includes screen-reader verification, full WCAG conformance, independent browser engines and owner design acceptance. The commercial runtime check covers real handlers and the proxy-facing loopback interface; the rendered matrix covers demo/held pilot profiles. Final deployed commercial HTTPS browser journeys, specialized SAST and a full ASVS assessment are not claimed.

Next authorized action: retain and verify the final package and complete independent coverage as tooling permits. External/owner gates remain Yahoo/production DSN and complaint, Postal release pin approval, hosted merchant, deployed origin/DNS/one-click, operational alerts/backup/rollback configuration and A12 written approval. Keep delivery held and carry the A11 exception into that decision.

## Final browser and frozen artifact evidence

At 05:17 UTC / 10:47 IST, Chrome and Edge each passed the final keyboard matrix: 124 captures, no findings, console errors or missing fonts; visible skip-link activation and native mobile menu Space activation/closure passed. The earlier synthetic Enter dispatch did not activate the native summary; the harness now uses raw Space key events and waits for native layout before sampling. No application keyboard workaround was introduced. [Chrome final report](../09-testing/evidence/ui-matrix/commercial-readiness-chrome-keyboard-space/report.json) ? [Edge final report](../09-testing/evidence/ui-matrix/commercial-readiness-edge-keyboard-final/report.json).

Final candidate: `release-artifacts/2026-12-18/esp-commercial-rc3-schema16-local-candidate.zip` with its `.sha256` sidecar. Final acceptance is the checksum-matched [artifact report](../09-testing/evidence/commercial-readiness/final-artifact.json) and [extracted-package log](../09-testing/evidence/commercial-readiness/final-package.log). These reports are retained separately from the frozen source/documentation ZIP and establish the actual outcome when present; preflight evidence does not substitute for them. Run `verify_release_recovery.py PREVIOUS.zip CANDIDATE.zip --report REPORT.json --package-log PACKAGE.log` in the loopback namespace to repeat the recovery rehearsal and all 24 invocations against the extracted artifact. No production compatibility or launch credit is transferred.

Final verification completed by 2026-12-18 05:19 UTC / 2026-12-18 10:49 IST: **PASS**, final artifact SHA-256 `8f5ebf969c534fc33ec3a93f5c120d2fb9a5d8ceb642ab492c5a77f1049bc494`. All 73 pins and 24 invocations passed from the extracted ZIP in 59.3 seconds. Upgrade and rollback phases exited 0 (upgrade 0.765 s; rollback 1.255 s for these fixtures). Final archive checksum, complete package manifest, workspace/key/log exclusions, final syntax and milestone evidence links passed. The frozen ZIP predates this acceptance annotation; its source bytes are unchanged. No deployment or commercial acceptance was performed.
