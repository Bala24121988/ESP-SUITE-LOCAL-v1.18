# ENG-022 security scan and independent browser accessibility

Started 2026-12-18 at 05:28 UTC / 10:58 IST. Previous verified checkpoint: ENG-021 final artifact, 05:19 UTC / 10:49 IST. Local branch is `V2.0`; base commit remains `164fac0817e57e2cd74210e1faccfb8177804b66`. Branch naming does not change the Commercial RC3 application or schema 16. Existing staged changes were preserved.

## Objective and boundaries

Continue ENG-003's local security/accessibility gaps: specialized Python static analysis, contextual review, independent Firefox and WebKit rendering, automated WCAG-tagged checks, keyboard navigation and undecided scanner cases. Use disposable synthetic demo/pilot workspaces and offline payment fixtures. Browser contexts block all non-loopback requests. Runtime dependencies, architecture, schema, production and delivery holds remain unchanged. Yahoo remains pending; no provider contact, external message or production change was made.

## Implementation and confirmed defects

| ID / file | Finding and fix |
| --- | --- |
| A11Y-0005 / `views.py` | The brand's overriding accessible name did not match concatenated visible text. Use the visible brand/product text as its name and separate the words. |
| A11Y-0006 / `views.py`, `customer_views.py` | Some horizontally scrolling tables could not receive keyboard focus. A shared `table_region` wrapper supplies a named region and `tabindex=0` across platform/customer tables. ArrowRight scrolling is verified in both new engines. |
| A11Y-0007 / `static/admin.css` | A standalone sign-in link had a 17-pixel target with insufficient nearby space. Give sign-in paragraph links a 24-pixel minimum height. |
| A11Y-0008 / `views.py` | WebKit's default link focus behavior skipped the skip link. Explicit `tabindex=0` restores the first-Tab path; activation, visible focus and main-content target pass in both engines. |
| A11Y-0009 / `customer_views.py` | Two labeled editor containers lacked a role permitting the name. Add `role=group` to Editor actions and Add content blocks. |
| A11Y-0010 / `views.py` | The password-manager username field on the password step was visually hidden but unnamed in the accessibility tree. Add its Work email label, retaining its autocomplete and read-only behavior. |

`verify_accessibility.mjs` runs Playwright with isolated Firefox/WebKit and axe-core. It audits demo navigation, tenant creation/detail, public pilot registration/plans/sign-up, admin registration/billing, approved/exploring customer states and the password step. Checks run at 1366 and 320 CSS pixels, plus mobile menus. It verifies skip-link focus/activation, native menu Space activation/closure and keyboard horizontal scrolling. Reports omit HTML/input values; screenshots are captured for failures. Existing report files cannot be overwritten by another invocation.

`verify_security_scan.py` executes isolated Bandit tooling over all 34 application/core Python files (8,496 lines). `docs/06-security/BANDIT_REVIEW.json` records exact source hashes and per-finding rationale. Changed source, a changed file inventory, unreviewed findings, stale dispositions or scanner errors fail the review check. No Bandit rules are globally disabled and no `nosec` annotations were added. These tools add no application runtime dependency.

## Verification and preserved failures

| Check | Actual result |
| --- | --- |
| Bandit 1.9.4, initial and final scans | Scanner exit 1: zero high, seven medium and 40 low findings; no parse errors. The raw finding count remains visible. All 47 findings received contextual source review. |
| Contextual security gate | Exit 0 over 34 files; no unreviewed findings or stale entries. The seven medium results are parameterized SQL/fixed migration identifiers or an HTML `select` false positive. Low results include selftest assertions, non-secret regex/DDL strings and reviewed argument-list subprocess calls. See the machine-readable rationale. This is not a claim that the raw scanner exited cleanly. |
| Stale-review negative check | Expected exit 1 after `views.py` changed: the gate refused the old source hash before scanning. After review/update, the final gate exited 0. |
| Firefox initial harness | First run stopped at an incorrect fixture route (`/tenants/new`); corrected to existing `/tenants?create=1`. Complete baseline: exit 1, 86 pages, 93 rule violations, zero overflow/errors/external requests. Reports preserved. |
| WebKit baseline | Exit 1 at skip-link focus. The partial 23-page report records the observed failures. Explicit skip-link tabindex fixed the first-Tab behavior. |
| First fixed browser sweeps | Both exit 0, 86 checks, zero violations. Their remaining undecided rules prompted further review rather than being credited as full acceptance. |
| Expanded password/editor sweeps | Both exit 1, 91 checks, five unnamed-field violations. Fixed the password-step hidden username label. Editor grouping issues from undecided checks were also fixed. |
| Final Firefox 162.0.1 | Exit 0, 91 page/state checks; zero violations, overflow, JavaScript errors, external requests or unresolved automated reviews. [Report](../09-testing/evidence/eng022/firefox-accepted/report.json). |
| Final Playwright WebKit 27.2 | Exit 0 with the same 91 checks and zero failures. [Report](../09-testing/evidence/eng022/webkit-accepted/report.json). This is WebKit engine coverage, not an actual Safari/iOS device acceptance. |
| Undecided contrast results | Original axe `incomplete` results remain in each report (15 rule occurrences per engine). Explicit review resolves only decorative aria-hidden artwork and simple opaque/computed color pairs. Each engine recorded 97 such node observations; minimum measured text ratio 5.5579:1. Unknown effects/backgrounds or insufficient contrast would fail. Table clipping is additionally exercised by keyboard scrolling. No full WCAG or screen-reader certification is claimed. |
| Windows `py -3 -B verify_local_baseline.py` | Exit 0 after the final application fixes: migrations, 13 portal pages, empty report, snapshot/restore (0.871 s for this fixture), tenant scope, held admission, replay, suppression and quota contention. |
| Syntax | 66 Python files compiled in memory, no bytecode. Changed browser scripts parsed with Node. |
| Intermediate WSL packaged suite | Exit 0, 76 pins / 24 invocations. The final username-label change followed this run; the frozen candidate receives separate fresh artifact verification below. |

Raw [security assessment](../09-testing/evidence/eng022/security-accepted/assessment.json), [unfiltered scan](../09-testing/evidence/eng022/security-accepted/bandit.json), [review rationale](../06-security/BANDIT_REVIEW.json), [tool versions](../09-testing/evidence/eng022/tool-versions.json) and [intermediate release log](../09-testing/evidence/eng022/release.log) preserve the actual scope and outcomes. Browser tests use only disposable data; no persistent workspace was restarted.

## Reproduction

QA tooling was installed outside the repository in `%TEMP%/esp-eng022-tools`. Pin the recorded versions when recreating it:

```powershell
$qaToolRoot = Join-Path $env:TEMP 'esp-eng022-tools'
py -3 -m venv (Join-Path $qaToolRoot 'python')
& (Join-Path $qaToolRoot 'python/Scripts/python.exe') -m pip install bandit==1.9.4
npm install --prefix $qaToolRoot --no-audit --no-fund --ignore-scripts playwright@1.66.1 axe-core@4.14.1
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $qaToolRoot 'browsers'
node (Join-Path $qaToolRoot 'node_modules/playwright/cli.js') install firefox webkit
$env:ESP_QA_TOOLS = $qaToolRoot
$env:ESP_BROWSER_PYTHON = (py -3 -c 'import sys; print(sys.executable)')
node verify_accessibility.mjs . NEW_EVIDENCE_DIRECTORY firefox
node verify_accessibility.mjs . ANOTHER_NEW_EVIDENCE_DIRECTORY webkit
py -3 -B verify_security_scan.py --bandit-python (Join-Path $qaToolRoot 'python/Scripts/python.exe') --evidence NEW_SCAN_DIRECTORY
```

Bandit dependency versions and the npm lock checksum are retained in tool-versions.json. One initial pip metadata download timed out; pip retried successfully. Browser tool installation used public package/CDN endpoints; application test contexts allowed loopback only. Tool downloads did not call a production service or provider account.

## Security control review and limits

| Control area | Local reviewed evidence | Remaining scope |
| --- | --- | --- |
| Passwords, MFA and sessions | Existing scrypt password verification, separate factor challenges, one-time recovery, revision invalidation, expiry and secure-cookie fixtures; added accessible password screen. | Deployed MFA journey, operator custody and service permissions. |
| Request and tenant boundaries | Existing exact Host/Origin, CSRF, role/membership scope, credential/receipt isolation, denied-write equality and commercial TLS/backend checks. | Full deployed proxy/resource limits and independent security assessment. |
| Injection and rendering | Medium SAST SQL findings manually traced to fixed identifiers and bound values; HTML escaping and role/label fixes reviewed. | Complete ASVS/penetration testing and deployed content/security policies. |
| Processes and dependencies | Subprocess call sites use argument lists/timeouts. OpenSSL paths and DNS input validation reviewed; assertions are confined to selftest functions. | Verify restricted service PATH for `dig`, deployed interpreter/OpenSSL/proxy patches and production asset custody. |
| Transactions and recovery | Reuse ENG-021 atomic quota, busy API, bounded scheduler, interrupted migration, exact-source/snapshot rollback and package checksums. | Deployment-specific rollback/alerts and production targets. A11's approved exception remains unchanged. |
| Accessibility | Three rendering engines now have local evidence (Blink from prior work plus this increment's Firefox/WebKit); axe, keyboard and selected contrast evidence is retained. | Actual assistive-technology/screen-reader review, full WCAG conformance, owner design acceptance and final deployed commercial journeys. |

No full ASVS, WCAG, legal or commercial production acceptance is granted by this increment. Public mailbox verification still needs an approved mail path before commercial public sign-up is enabled. Hosted merchant, production feedback/DSN/complaint, deployed one-click/proxy/DNS, operational acceptance and A12 written approval remain open; wait for Yahoo. Next independent work is assistive-technology and final commercial profile journey coverage. Do not repeat passing provider or load tests without a relevant change.

## Final artifact

Preserve ENG-021's ZIP and its historical acceptance. ENG-022's candidate and final checksum-matched package/recovery report are recorded after the current browser and source-review checks complete. Release status remains local candidate; production delivery is held.

Chrome regression: `node verify_ui_matrix.mjs . docs/09-testing/evidence/ui-matrix eng022-chrome-regression` exited 0, 124 captures, no findings/console errors/missing fonts; all existing interactions and keyboard assertions passed. [Report](../09-testing/evidence/ui-matrix/eng022-chrome-regression/report.json). `git diff --check` exited 0.

Frozen candidate: `release-artifacts/2026-12-18/esp-commercial-rc3-schema16-eng022.zip` and SHA-256 sidecar. Its actual acceptance is the checksum-matched [final artifact report](../09-testing/evidence/eng022/final-artifact.json) and [extracted-package log](../09-testing/evidence/eng022/final-package.log), retained separately from the frozen documentation ZIP. Run `verify_release_recovery.py PREVIOUS.zip CANDIDATE.zip --report REPORT.json --package-log PACKAGE.log` in the existing loopback namespace. This reruns exact archive migration/rollback and all 24 packaged invocations. The local schema 15 reference archive and protected rollback guidance remain unchanged.

Final verification by 2026-12-18 05:45 UTC / 11:15 IST: **PASS**. ZIP SHA-256 `82b19458e6d3fda596add2998dbd92f728927a373e6366456fe6bf4662c903b3`; 127 entries, 76 source/asset pins, all 24 extracted-package invocations passed in 61.016 s. Upgrade 0.761 s and rollback 1.253 s passed for disposable fixtures. Archive checksum, data/QA-package exclusions, exact security-review hashes, current source pins and milestone links verified. The frozen ZIP predates this acceptance annotation; application and test source bytes are unchanged. This is local release candidate acceptance only, with the remaining scope above.
