# Commercial RC3 integration evidence

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-047 · rev. 1 |
| Application | Commercial RC3 working integration · SQLite schema 14 |
| Created / updated | 2026-12-15 / 2026-12-15T15:32+05:30 |
| Responsible role | Release engineering |

## Source and scope

ENG-009 integrates the commercial application from `D:/ESP/ESP-SUITE-COMMERCIAL-RC3.zip` into the current working directory. The sibling RC3 source folder matched all 70 archive files. The archive SHA-256 measured locally was `c274f59dcce5d1093a0401448665b93cfed398e540644b3d0a9ee0ec8ad10933`. All 69 upstream release-manifest entries and all 13 source pins matched the archive. The [upstream manifest](RC3_UPSTREAM_SHA256SUMS) records the vendor archive bytes. The integration includes local differences listed below. Both source exports lack Git metadata.

The original `ESP-SUITE-LOCAL-v1.18.zip` supplied the common base. The imported release updates the runtime, admin and customer handlers/views, identity, audience and template logic, held API admission, billing presentation, and pilot enrollment. It adds the authenticator QR script, commercial guide and commercial test. Final comparison with the upstream manifest found 64 byte-identical files and five deliberate merge or regression changes. The older engineering documentation remains in the workspace.

## Integration changes

| File or area | Decision and evidence |
| --- | --- |
| `README.md`, `customer_views.py` | Three-way merge kept the engineering links and UI-0001 empty-report behavior alongside the RC3 guide and portal changes. |
| `app.py` | Restores the previous one-time setup key display for optional MFA. Mandatory enrollment can resume the pending setup and still shows the QR and manual key. The upstream behavior caused an assertion failure in the prior optional-enrollment check. The original assertion passes with this fix. |
| `verify_scheduling.py`, `verify_pilot_password.py` | The legacy test fixtures drop the RC3-only table when reconstructing schema 1 or 12. This corrects the fixture state. The migration code and assertions are unchanged. |
| `verify_local_baseline.py` | Covers schema 12-to-14 and 13-to-14 fixture upgrades in addition to previous local checks. |
| `suite.py`, `model.py`, other imported source | Direct RC3 changes establish the dedicated commercial profile, schema 14 domain challenge table, DNS verification and held messaging. |

## Verification

| Case | Result |
| --- | --- |
| REL-TC-002 · 15:31:27 IST | All 19 packaged checks passed in an unprivileged Ubuntu 24.04 WSL namespace with only loopback enabled. This includes the new commercial workflow and the existing preview, pilot, billing, TLS and unsubscribe checks. |
| Windows portable and RC3 fixture · 15:27:51 IST | Portable smoke, both migration fixtures, snapshot restore, tenant reports, held admission and pilot entitlement checks passed. The commercial fixture passed for startup validation, mandatory MFA, invitation approval, mocked DNS TXT ownership, held API/campaign/automation admissions and scoped reporting. Both JavaScript files passed `node --check`. |
| DB-TC-002 · 15:28:06 IST | Created a populated schema 13 workspace with the original v1.18 ZIP, included a synthetic password, copied a snapshot, and restored it to a fresh directory. RC3 upgraded the restore to schema 14. All 56 old tables matched row for row. Integrity and foreign-key checks passed and the new commercial domain challenge table was empty. |
| COMMERCIAL-TC-002 · 15:31:49 IST | Started `suite.py --commercial` against a dedicated temporary Windows workspace. The Super Admin HTTPS listener used a trusted disposable TLS server certificate and redirected password sign-in to MFA enrollment. The customer listener served registration and showed billing unavailable for the configured Host with HSTS. The first custom Windows smoke attempt used a Git/OpenSSL test certificate that failed server-purpose verification. The passing run used an explicit TLS server certificate profile with certificate validation enabled. |

## Release status and next work

Commercial RC3 is integrated and locally verified. The source guide calls for a separate commercial database, trusted admin TLS and a customer HTTPS proxy. Live transport and online billing remain outside the verified local workflow. Confirm the approved proxy, runtime DNS resolver, real feedback (A06), measured recovery (A11), and launch approval (A12) through existing release owners. Preserve the schema 13 snapshot for rollback to a schema 13 application. [Commercial guide](../COMMERCIAL_RELEASE.md) · [Production readiness](../../PRODUCTION_READINESS.md) · [Task register](../00-project-management/TASK_TRACKER.md)

**Revision history:** Rev. 1 records the integration and local verification.
