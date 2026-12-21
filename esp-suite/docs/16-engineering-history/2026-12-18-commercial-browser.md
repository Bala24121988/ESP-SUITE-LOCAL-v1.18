# ENG-023 commercial TLS browser journeys

Started 2026-12-18 at 05:48 UTC / 11:18 IST. Continue ENG-022, whose final local artifact passed at 05:45 UTC / 11:15 IST. Application remains Commercial RC3, SQLite schema 16, branch `V2.0`, base commit `164fac0817e57e2cd74210e1faccfb8177804b66` with existing working-tree/staged changes. No architecture, runtime dependency or version change.

## Scope

Complete the local commercial profile's rendered browser journey rather than transfer demo/pilot evidence to that profile. Use synthetic accounts and a temporary workspace, private admin TLS, a customer HTTPS reverse proxy, real application enrollment/review/consent/credential/admission paths and held delivery. No public DNS, live merchant/provider, production service or actual recipient is contacted. Yahoo remains pending and A06/A12 remain open; A11 retains its approved recovery exception.

## Files and fixture design

- `verify_ui_commercial.py` creates disposable certificates and a new schema 16 workspace, enables the actual commercial/password/required-MFA flags and starts both application handlers. Its TLS reverse proxy preserves the customer Host/Origin. An allowlisted CONNECT proxy maps only the fixed test customer hostname and the fixture's private admin endpoint to loopback ports. It cannot forward to arbitrary hosts. DNS verification uses the current challenge captured in memory, with the production verification/hash path retained and the resolver replaced by a fixture.
- Only the fixture's browser context accepts its disposable self-signed certificate. Trusted certificate/hostname rejection remains covered separately by the existing TLS verifier. This local proxy does not establish acceptance of a deployed proxy, certificate or DNS resolver.
- `verify_commercial_browser.mjs` exercises registration, mandatory MFA, approval, domain proof, credentials, consent, held API admission/replay, both portals, a viewer and recovery-code replay. Reports redact transient fixture secrets and omit input/HTML values. Standard-input EOF closes the fixture; the workspace and temporary keys are removed.
- `qa_browser_audit.mjs` extracts ENG-022's existing axe/flat-color review into one shared QA helper. Both the original independent-engine verifier and the new commercial verifier reuse it. Runtime rendering/security code is unchanged by this extraction.
- Expected browser peer disconnects are counted/handled inside the disposable fixture; other tracebacks fail the browser check. SQL integrity, foreign keys, zero dispatch attempts and both unsubscribe MIME headers are checked before teardown.

## Actual checks and initial failures

The initial Firefox journey completed both MFA enrollments, registration and approval. It stopped on an overly exact `Channel` select-label lookup; the harness now selects the existing named channel control. A first WebKit attempt sampled challenge text before the new document was ready; a waiting locator now reads the proof. These are fixture corrections, not application fixes.

An expanded run reached 57 clean audits but timed out locating an exact viewer cell name at 320 pixels. Stacked cells include the visible column label in the accessible name. A diagnostic desktop run returned team-create 303, one table/eight cells and the new viewer; it passed the complete short workflow. The full harness now matches the meaningful name within that cell. Firefox/Chrome diagnostics confirm an exact name mismatch and one correctly labeled matching cell. Immediate post-redirect diagnostics can precede WebKit's new DOM; the actual assertion waits for the matching cell.

Firefox and Chrome subsequently passed the complete expanded workflow and 65 audits each. WebKit also completed the workflow and 65 clean audits, but its strict fixture-error gate initially exited 1 on a normal TLS peer reset during shutdown. The fixture now counts these connection cancellations separately while retaining unexpected errors. The final WebKit acceptance is recorded below after rerun. Initial failed reports remain in `docs/09-testing/evidence/eng023/`.

The successful expanded workflow covers:

1. Admin, owner and viewer password sign-in, mandatory authenticator enrollment and eight one-time recovery codes each.
2. MFA setup/recovery text present in the accessibility tree; no secrets are retained in the report. This is not actual screen-reader speech acceptance.
3. Invitation registration, waiting state and Super Admin approval before active workspace access.
4. Scoped domain proof using only the fixture resolver, credential creation/activation and recorded synthetic consent.
5. One held API admission, stable replay and both one-click headers in retained MIME; zero dispatch attempts.
6. Desktop/320-pixel routes across both real commercial portals, including messages, reports, billing-unavailable state, editor, access and audit.
7. Viewer MFA and a denied consent mutation that preserves the owner's granted consent.
8. The separate authenticator screen, successful recovery-code sign-in and a 401/announced error on recovery-code replay.

Raw evidence: [Firefox](../09-testing/evidence/eng023/firefox-final/report.json), [Chrome](../09-testing/evidence/eng023/chrome-final/report.json). Final WebKit, source pin, package and any subsequent capacity evidence are linked at completion.

## Commands and limits

Use ENG-022's pinned Playwright 1.66.1 and axe-core 4.14.1 packages outside the repository. On this host, OpenSSL is supplied by Ubuntu 24.04 WSL; only generated temporary certificate paths cross that boundary.

```powershell
$qaToolRoot = Join-Path $env:TEMP 'esp-eng022-tools'
$env:ESP_QA_TOOLS = $qaToolRoot
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $qaToolRoot 'browsers'
$env:ESP_BROWSER_PYTHON = (py -3 -c 'import sys; print(sys.executable)')
node verify_commercial_browser.mjs . NEW_EVIDENCE_DIRECTORY firefox
node verify_commercial_browser.mjs . ANOTHER_EVIDENCE_DIRECTORY webkit
$env:ESP_BROWSER_CHROME = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
node verify_commercial_browser.mjs . CHROME_EVIDENCE_DIRECTORY chromium
```

`ESP_COMMERCIAL_FAST=1` intentionally skips route sweeps for fixture diagnosis. Fast-mode results are not full-journey route acceptance. Each invocation refuses an existing report destination.

An actual screen-reader pass cannot be performed through this session's supported tools: there is no exposed `node_repl` desktop-control runtime. The bundled computer-use skill requires that runtime for Windows UI actions. No unsupported alternative desktop-input method was used. A concrete [assistive-technology protocol](../09-testing/ASSISTIVE_TECH_ACCEPTANCE.md) records every unexecuted scenario. No screen-reader, full WCAG/ASVS or deployed/commercial acceptance is inferred from browser trees or this lab.

Hosted merchant checkout remains disabled in this fixture; existing isolated billing evidence stays credited and hosted Test Mode remains external. Deployed proxy/DNS, actual signed delivered MIME/feedback, production operational controls and A12 approval remain open. Local sending stays held and the Yahoo wait remains unchanged.

The WebKit recheck additionally exposed same-URL form synchronization: a test API request could race the preceding consent POST and correctly receive 400 before consent committed. All harness form submissions now wait for a fresh DOMContentLoaded/load event, rather than trusting the old document's complete state. The corrected short WebKit diagnostic exited 0 with 19 audits and the complete workflow; it remains marked fastMode and is not the route-sweep acceptance. Full runs under the final harness are retained separately.

ENG-023 changes only QA modules and documentation. All 34 runtime/core Python files match the existing accepted security-review hashes byte for byte. No runtime SAST or load result is relabeled as a new run. Source/asset manifest grows to 79 entries for the new fixture, browser journey and shared audit helper.

Full final browser acceptance by 2026-12-18 06:17 UTC: Firefox 162.0.1, Playwright WebKit 27.2 and Chrome 159.0.8154.108 each exited 0 with 65 audits and 11 workflow assertions, no violations, page overflow, unresolved automated cases, external requests or JavaScript errors. All three fixtures closed with integrity/FK checks passed, exactly one held reservation, both one-click headers verified and zero dispatch. WebKit counted one expected peer disconnect; no unexpected fixture errors remained. [Final Firefox](../09-testing/evidence/eng023/firefox-accepted/report.json), [final WebKit](../09-testing/evidence/eng023/webkit-accepted-final/report.json), [final Chrome](../09-testing/evidence/eng023/chrome-accepted/report.json).

Additional MFA coverage is verified in targeted fast-mode checks after the full route sweeps: each account's named QR canvas must be visible and contain drawn opaque black/white modules, with the temporary URI dataset removed. This checks rendering, not QR decoding or actual screen-reader speech. These targeted results are recorded separately and do not replace the full route reports.

Targeted QR-rendering checks passed with exit 0 in all three engines (19 diagnostic audits each, all three accounts' QR canvases rendered). These checks are additive to the 65-audit full sweeps. [Firefox QR](../09-testing/evidence/eng023/firefox-qr/report.json), [WebKit QR](../09-testing/evidence/eng023/webkit-qr/report.json), [Chrome QR](../09-testing/evidence/eng023/chrome-qr/report.json). The final harness omits route-sweep success messages in fast mode to avoid implying skipped coverage.

Final combined candidate: `release-artifacts/2026-12-18/esp-commercial-rc3-schema16-eng024.zip` with its SHA-256 sidecar. The checksum-matched [final artifact report](../09-testing/evidence/eng024/final-artifact.json) and [extracted-package log](../09-testing/evidence/eng024/final-package.log) are retained separately from the frozen ZIP. Run the existing loopback `verify_release_recovery.py PREVIOUS.zip CANDIDATE.zip --report REPORT.json --package-log PACKAGE.log` for exact-source migration/rollback and all 24 packaged invocations. This record's final acceptance annotation follows the frozen artifact check.

Final artifact verification by 2026-12-18 06:25 UTC / 11:55 IST: **PASS**, SHA-256 `9c5b04bc9e93b2946d23de1f78543847df2b6bed097ff67b8cfa2bd14329064b`. All 24 extracted-package invocations and 79 reviewed pins passed in 59.363 s; exact source/snapshot upgrade, interrupted migration and rollback exited 0. Package manifest, data/key/QA-dependency exclusions, current source pins and evidence links verified. These final acceptance annotations postdate the frozen ZIP; application and test source bytes are unchanged. No production deployment or commercial launch acceptance.
