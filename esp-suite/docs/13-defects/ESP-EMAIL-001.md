# ESP-EMAIL-001 · Missing automation one-click headers

**P1 · Locally verified · Production DKIM and provider acceptance pending.** Discovered 2026-12-15 IST against Commercial RC3 schema 14 at `34481a43da3da0d846a0300c6162ba660d801342`. The expanded `python -B verify_commercial.py` failed at the Welcome MIME assertion on that baseline. API and campaign headers were present.

Template admission inferred compliance from the `campaign:` request-ID prefix. Welcome automation uses an `event:` ID. [Workflow routing](../../customer.py#L383) · [Template admission](../../suite_messages.py#L126)

Marketing Welcome events now explicitly request the same one-click policy as manually queued campaigns. Scheduled campaigns provide the existing configured HTTPS origin directly. Commercial API submissions retain their established behavior. Confirmation workflows and standalone transactional events retain transactional treatment. All applicable messages use the shared token generator, token digest store and POST handler. Admissions, their idempotency references, and their stored MIME commit together. Existing held MIME continues to be returned on replay. [Commercial contract](../COMMERCIAL_RELEASE.md) · [RFC 8058](https://www.rfc-editor.org/rfc/rfc8058.html)

Missing headers impede a recipient's one-click opt-out for a marketing message and leave the product outside its documented behavior. Scope is the sending tenant and recipient. The patch does not change consent grants, tokens or DKIM signing infrastructure. Historic held messages require separate inventory and owner disposition before any authorized transport exercise. There is no scheduled workflow-event queue in this application.

The commercial verifier checked both headers exactly once for API, campaign and Welcome; neither for confirmation or standalone receipt; and one stored message per repeated event. The isolated HTTPS verifier covered direct and scheduled campaigns, Welcome callbacks, repeated POST, GET safety, invalid token shape, foreign-tenant consent, form encodings and admission after suppression. Delivery attempts remained zero. [Execution and timestamp](../09-testing/REMEDIATION_VERIFICATION.md)
