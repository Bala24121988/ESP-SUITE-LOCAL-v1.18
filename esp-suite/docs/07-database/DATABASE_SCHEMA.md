# Database schema inventory

ENG-021 leaves schema 16 unchanged. Archive-based verification interrupted the v15-to-v16 migration after DDL and verified the original logical database remained intact. Normal migration, integrity/FKs, exact pre-upgrade snapshot restore and previous-source sign-in passed. Candidate-only writes were preserved separately for reconciliation. API database busy waits now use 1,000 ms; other connections retain existing behavior. [Recovery evidence and limits](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

The current Commercial RC3 remediation uses schema 15. It retains schema 14 application data and transactionally rebuilds `client_webhook_inbox` so authenticated refunds can wait for a verified payment link. Pending refunds can have a nullable checkout reference. A partial index supports unresolved refunds by payment ID. The covering index `v18_usage(tenant,ts,recipients)` supports tenant quota windows. [Migration](../../suite.py#L78) · [Query plans and benchmark](../10-performance/USAGE_LEDGER_OPTIMIZATION.md)

A populated schema 14 snapshot was restored into a fresh directory, upgraded, reopened, and compared for retained usage and inbox records. Integrity and foreign-key checks passed. SQLite durability and busy timeout settings follow the existing connection behavior. Preserve the pre-upgrade schema 14 snapshot and app for rollback and retain later records for reconciliation. [Verification](../09-testing/REMEDIATION_VERIFICATION.md)

Commercial RC3 schema 14 adds `suite_commercial_domain_challenges`, keyed by tenant and domain, to the schema 13 inventory below. [RC3 database migration evidence](../16-engineering-history/2026-12-15-rc3-integration.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-026 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The local schema was inspected by initializing disposable SQLite schema 13. It contains 56 application tables and 10 named indexes excluding SQLite's constraint indexes. `PRAGMA integrity_check` and `foreign_key_check` passed for fresh, migration-fixture and recovered files. The password table installs at schema 13. [Migration](../../suite.py#L77) · [Evidence](../16-engineering-history/2026-12-15-baseline.md)

| Group | Tables |
| --- | --- |
| Platform and sending policy | `v18_tenants`, `v18_audit`, `v18_domains`, `v18_domain_challenges`, `v18_credentials`, `v18_usage`, `v18_submissions`, `v18_dispatch`, `v18_consent`, `v18_complaints`, `v18_optout`, `suppressions`, `tenant_approvals` |
| Identities | `staff`, `staff_audit`, `staff_passwords`, `staff_recovery`, `customer_members` |
| Audience and templates | `customer_lists`, `customer_list_members`, `customer_templates`, `suite_contact_profiles`, `suite_contact_tags`, `suite_segments`, `suite_template_images`, `suite_template_layouts`, `suite_template_options`, `suite_block_library` |
| Campaigns, events and delivery | `customer_campaigns`, `customer_campaign_recipients`, `customer_workflows`, `customer_events`, `suite_campaign_history`, `suite_campaign_policy`, `suite_campaign_reviews`, `suite_campaign_segments`, `suite_schedules`, `suite_message_data`, `suite_lab_rehearsals` |
| Pilot and channels | `suite_pilot_requests`, `suite_signup_forms`, `suite_signup_requests`, `suite_phone_consent`, `suite_channel_drafts`, `suite_ai_credits`, `suite_ai_requests` |
| Billing and payments | `demo_invoices`, `demo_payments`, `demo_plans`, `demo_subscriptions`, `suite_checkouts`, `client_payments`, `client_plans`, `client_subscriptions`, `client_webhook_inbox`, `client_webhooks` |

Named indexes are `client_paid_period`, `client_provider_invoice`, `client_subscription_current`, `client_webhook_due`, `suite_campaign_history_scope`, `suite_campaign_pending`, `suite_campaigns_due`, `suite_contact_tags_slug`, `v18_dispatch_due` and `v18_optout_recipient`.

Tenant content uses a mix of explicit tenant foreign keys, composite ownership keys and server-side checks. The campaign relationship uses tenant plus campaign ID. Message content and dispatch rows reference submissions. Contact consent and suppression are keyed by tenant plus recipient. Evaluate foreign-key and uniqueness coverage, complete migration histories and production data retention during ENG-003 and ENG-005.

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)

ENG-051 adds admin_browser_devices for staff-bound invitations, credentials and approval state. admin_browser_grants stores hashed short-lived device sessions and references the device with cascading delete. Revoking an IP removes associated grants. Schema 22 upgrade and snapshot rollback were exercised with the exact release archives.
