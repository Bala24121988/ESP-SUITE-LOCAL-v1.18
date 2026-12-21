# Local API and integration contracts

ENG-021: admission and status return HTTP 503 with safe JSON error text on SQLite failure; API busy waits are bounded to 1,000 ms. After an uncertain submission response, retry the identical payload with the same request_id so idempotency determines whether it was already admitted. Real lock/retry/replay verification passed. [Evidence](../16-engineering-history/2026-12-18-local-commercial-readiness.md)

| Record | Value |
| --- | --- |
| Document ID and revision | ESP-ENG-045 · rev. 1 |
| Application | v1.18 export label · SQLite schema 13 |
| Created / updated | 2026-12-15 / 2026-12-15T14:22+05:30 |
| Responsible role | ESP engineering |

| Surface | Contract | Evidence |
| --- | --- | --- |
| `POST /api/v1/messages` | Customer listener. Direct bearer authentication, JSON up to 16,384 bytes, exactly five string fields. Request ID is 1–80 letters, digits, underscores or hyphens. Validate synthetic sender, recipient, content, consent, suppression and both applicable quota layers. | New request 202 with a held receipt. Identical replay 200 with the same ID, conflict 409, malformed or policy-rejected input 400 and unavailable authority 401. | 
| `GET /api/v1/messages/{id}` | Authorized tenant key and a lowercase hexadecimal submission ID. | 200 for owned status, 404 for unavailable records. Lab results carry a simulation flag. |
| `POST /unsubscribe/{token}` | HTTPS customer origin, token and one-click form. The token supplies scope. | Valid and repeated confirmation return 204. GET does not withdraw consent. Provider signing and routing require deployment evidence. |
| `POST /billing/razorpay-webhook` | Raw request signature, event identity and configured Test Mode provider. Merchant pin in secure staging, then durable reference storage. | Signature and correlation precede reconciliation. The worker applies verified account, subscription, payment, invoice and period evidence. |

JSON status errors for the tenant API use an `error` field. Successful message receipts expose `id`, `state` and, for lab evidence, `simulation`. A held receipt records local admission. The outbound transport status requires provider evidence. [Message contract implementation](../../suite_messages.py) · [Handlers](../../suite.py#L804) · [Test register](../09-testing/TEST_EVIDENCE_INDEX.md) · [Billing integration](../BILLING.md)

[Scope, findings, dependencies, verification and revision record](../../docs/16-engineering-history/2026-12-15-baseline.md) · [Pending tasks](../../docs/00-project-management/TASK_TRACKER.md)
