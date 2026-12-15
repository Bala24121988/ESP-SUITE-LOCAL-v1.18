# Commercial RC3 engineering remediation · 2026-12-15 IST

The local branch `V1.9` began clean at `34481a43da3da0d846a0300c6162ba660d801342`. This is the integration checkout of the Commercial RC3 schema 14 export. [Upstream provenance](2026-12-15-rc3-integration.md) identifies the source archive. The deployed package and operational custody remain independently attributed.

| Batch | Work and result |
| --- | --- |
| A | Read the engineering, architecture, commercial and acceptance records. Confirmed the 13 historical pins. Reproduced the missing MIME header, missing refund row, stale AI balance and ledger scan before changing runtime. |
| B | Routed Welcome through one-click opt-out and expanded commercial MIME and HTTPS tests. Confirmation and standalone events retain their transactional profile. |
| C | Made test refund intake and AI credit expiry durable. Added concurrency and interrupted-processing coverage. Hardened the provider state parser and report retryable storage errors to the editor. |
| D | Advanced SQLite to schema 15, restored and migrated a populated schema 14 fixture, and measured 1K through 1M rows with even and skewed tenant distributions. |
| E | Reviewed authorization, tenant ownership, handler and proxy trust, editor rendering, signed intake, state transitions and delivery holds. [Security audit](../06-security/REMEDIATION_SECURITY_AUDIT.md) |
| F | Ran Windows checks and Chrome baseline/candidate smoke. Docker, the installed Postal DKIM library and pinned image digest were unavailable. |
| G | Verified 65 source pins and 20 packaged checks, including nine remediation cases in isolated WSL. Local evidence supports further controlled acceptance testing. [Verification](../09-testing/REMEDIATION_VERIFICATION.md) |

## Changed files by work item

| Work item | Files |
| --- | --- |
| ESP-EMAIL-001 | `customer.py`, `suite_messages.py`, `verify_commercial.py`, `verify_suite_unsubscribe.py`, commercial guide and defect record |
| ESP-BILLING-001 and ESP-BILLING-002 | `suite_payment_inbox.py`, `suite_plans.py`, `suite_pricing_views.py`, `suite_razorpay.py`, `verify_remediation.py`, billing guide and defect records |
| ESP-AI-001 | `suite_ai.py`, `suite.py`, `static/template-editor.js`, `verify_remediation.py` and defect record |
| ESP-DB-001 | `suite.py`, `suite_payment_inbox.py`, `verify_remediation.py`, `measure_usage_ledger.py`, schema and benchmark records |
| ENG-010 release assurance | `.gitattributes`, `SOURCE_SHA256SUMS`, `verify_release.py`, `verify_browser.mjs`, root project continuity records, assurance indexes and `docs/09-testing/evidence` |

## Source and rollback decision

Schema 15 follows the existing SQLite migration mechanism. It rebuilds the test inbox transactionally and installs the usage index. The two-port architecture and Commercial RC3 release identity carry forward. Before an approved staging upgrade, stop the application and create a verified schema 14 snapshot. Retain the exact pre-upgrade package and configuration. Rehearse the migration and restore in a fresh directory. To revert to schema 14, restore that snapshot with the pre-upgrade app and preserve later records separately for reconciliation. [Database and recovery](../07-database/DATABASE_SCHEMA.md)

The initial 13 pin digests were retained. The candidate extends the manifest to 65 source and asset entries. Its SHA-256 is `75746a25f4d7437c8f98af1c7a67462fdc043a055796bdf235cca60f74b0a461`. Git attributes keep pinned text files byte-stable on Windows and Linux. Original pins are available via `git show 34481a4:esp-suite/SOURCE_SHA256SUMS`. [Candidate manifest](../../SOURCE_SHA256SUMS)

Owner acceptance remains pending. Broader route, browser accessibility, rollback and stress work can continue on isolated fixtures. The pinned Postal image, hosted merchant, approved proxy/DNS, authenticated feedback (A06), replacement-host recovery (A11) and written approval (A12) remain external dependencies. [Readiness](../../PRODUCTION_READINESS.md)
