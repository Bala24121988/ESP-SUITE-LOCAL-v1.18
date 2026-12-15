# Email engine assurance

Commercial RC3 schema 15 verifies held MIME for commercial API, manual and scheduled campaigns, and Welcome automation. The local one-click endpoint passed credential-free HTTPS POST, replay, GET safety, suppression and tenant-scope checks. Confirmation and standalone transactional events retain their classification. The separate Ruby DKIM verifier is blocked by the unavailable pinned Postal image and installed DKIM library. [Current mail verification](../09-testing/REMEDIATION_VERIFICATION.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-023 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

The suite reserves held mail and stores content with usage and a stable submission reference. Current domain, consent, suppression and quota decisions gate admission. Scheduled batches recheck credential and owner revision plus campaign review and recipient policy. The local signed-delivery lab simulates feedback. [Admission](../../suite_messages.py) · [Scheduler](../../suite_scheduler.py) · [Architecture](../ARCHITECTURE.md)

| State or signal | Evidence required |
| --- | --- |
| Submitted / held | Message and held reservation committed, with no transport attempt. |
| Accepted | Exact provider receipt matches the submission and attempt. SMTP acceptance shows handoff. |
| Deferred / unknown | Retryable timing or ambiguous receipt remains visible for authorized reconciliation. |
| Delivered / bounced | Correlated provider event establishes reported receiving-server outcome. Inbox placement requires separate evidence. |
| Complaint / suppressed / unsubscribed | Signed complaint or authorized opt-out and durable, tenant-scoped suppression. Confirm subsequent admissions honor it. |
| Engagement | Any future open/click metric needs an event source, privacy assessment and limitations for proxies, bots and blocked tracking. |

Commercial verification remains open for production DSN and complaint correlation (A06), DKIM and deployed one-click, sender policy, reputation and operational safeguards. The available source uses synthetic data for local testing and a separate production evidence trail. Compare provider event semantics with [Mailgun Events](https://documentation.mailgun.com/docs/mailgun/user-manual/events/events), [SendGrid Event Webhook](https://www.twilio.com/docs/sendgrid/for-developers/tracking-events/event) and [SES event publishing](https://docs.aws.amazon.com/ses/latest/dg/monitor-using-event-publishing.html).

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
