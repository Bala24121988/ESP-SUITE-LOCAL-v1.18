# Client plans and Razorpay test billing

## Publish recurring prices from ESP

Use Super Admin ? Plan catalog to create or edit the offer in ESP. Save its monthly and annual prices, recipient allowance and visibility. Publish each paid interval you intend to offer. ESP finds a matching plan in the configured merchant account or asks the gateway to create its billing reference. The server stores that reference in SQLite. An uncertain creation is reconciled on retry. New checkouts verify the published price and interval before starting a subscription. Earlier subscriptions retain their agreed prices. Editing a price requires publishing its new version.

Live Mode accepts an empty plan map. Configure the merchant API credentials, account ID and webhook signing secret privately. Earlier environment-based mappings remain supported until ESP takes over that interval. Publishing a price creates no subscription or charge. Checkout can remain paused while an operator publishes prices.

ENG-031, December 21, 2026 at 17:27 UTC / 22:57 IST. The owner revised Starter Monthly to INR 10. One replacement Razorpay Test Mode plan was verified against the staging catalog (1,000 paise, monthly, interval one). The existing billing-test service loaded the new mapping. A single synthetic staging tenant opened a 12-cycle hosted subscription; the provider returned created and the staging application recorded pending. Authorization and payment evidence are pending. Annual pricing, allowances and earlier subscription snapshots retain their original values.

## ENG-030 paid billing candidate

December 21, 2026, 17:19 UTC / 22:49 IST. Staging Starter Monthly was created and read back from Razorpay Test Mode at INR 999 per month. The billing-test service loaded the plan mapping and returned HTTP 200 at /login. The other five paid catalog intervals have no verified staging mapping.

Schema 17 introduces a separate live subscription mode and pins a clean billing ledger to one merchant. Production remains on ENG-029 schema 16 with delivery held. Live credentials, plan mapping, webhook reconciliation and a controlled delivery through the tenant's Postal route still require production acceptance. An owner-reported active merchant account alone cannot activate sending.

Rollback requires the exact previous application and pre-upgrade SQLite snapshot. Preserve the post-upgrade database separately and reconcile any subsequent billing events before resuming service.


Start the persistent suite with `--pilot`. The public Customer Workspace **Plans** page is at `/plans`. **Plan catalog** in Super Admin manages the listed offers and their thirty-day recipient allowances. A plan can be added, hidden or edited. Each checkout saves the name, interval, price and allowance at the time it starts.

| Default pilot plan | Monthly price | Annual price | Held recipients in 30 days |
| --- | --- | --- | --- |
| Free | ₹0 | ₹0 | 2,500 |
| Starter | ₹10 | ₹9,990 | 10,000 |
| Growth | ₹2,499 | ₹24,990 | 50,000 |
| Business | ₹4,999 | ₹49,990 | 150,000 |

These values are editable starting prices for the pilot. The displayed INR amounts are test totals. Review final prices and billing terms before a paid release.

## Try billing without credentials

1. Start the suite with `python3 suite.py --pilot --data-dir ./esp-pilot-data`.
2. Register and approve a test workspace using **Pilot registrations**.
3. As its owner, choose a paid plan in **Billing**, then confirm the simulated subscription. Review the plan allowance, period and test receipt.
4. Cancel at period end or choose **End simulation now** to return to Free and try another plan. Previously recorded test payments remain visible.

The local simulation records one test payment per checkout. It uses no bank details or gateway and does not renew or collect payment automatically. Plan usage counts recipients admitted to the held queue over a rolling thirty days. Existing recipient consent, campaign approval and delivery controls apply. Downgrading or retiring a plan never changes previously queued messages.

## Configure Razorpay Test Mode

Create matching INR plans in the Razorpay Test Mode dashboard. Use interval `1` with `monthly` or `yearly` and match the configured suite amount in paise. Set the following variables in the server process through your normal secret configuration:

- `RAZORPAY_KEY_ID` with a test key ID.
- `RAZORPAY_KEY_SECRET` with the corresponding API secret.
- `RAZORPAY_WEBHOOK_SECRET` with a separate webhook secret of at least 16 characters.
- `RAZORPAY_ACCOUNT_ID` with the expected merchant account ID for secure staging.
- `ESP_RAZORPAY_PLAN_MAP` with a JSON mapping such as `{"starter.monthly":"plan_yourtestid","growth.annual":"plan_yourannualid"}`. Only mapped plan intervals offer a hosted checkout.

The suite generates references for new plans. When configuring Razorpay, open the operator's plan editor to read its integration reference. Checkout recovery uses a workspace and plan selector for the local record and the subscription reference issued by Razorpay.

Launch with `--pilot --razorpay-test` and your usual pilot data directory options. Live keys are rejected. The suite checks the mapped plan price, interval and currency server-side before creating a hosted test checkout. Payments are entered on Razorpay's hosted page. The suite never handles card details. It asks Razorpay to create a checkout without notifying the customer and caps each test subscription at 12 monthly cycles or one annual cycle. [Razorpay subscriptions API](https://razorpay.com/docs/api/payments/subscriptions/create-subscription)

On the configured HTTPS customer pilot host, register `/billing/razorpay-webhook` in Razorpay Test Mode. Subscribe to `subscription.authenticated`, `subscription.activated`, `subscription.charged`, `subscription.updated`, `subscription.pending`, `subscription.halted`, `subscription.cancelled`, `subscription.completed`, `subscription.paused`, and `subscription.resumed`. Use the configured webhook secret. Start with one test payment and verify the correct tenant, amount, entitlement, receipt, duplicate delivery and cancellation. An owner can also select **Refresh test status** to read the currently linked subscription from Razorpay. [Razorpay webhook verification](https://razorpay.com/docs/webhooks/validate-test)

Also subscribe to `refund.processed`. Matching subscription events and authenticated refund references are stored before the worker reads Razorpay. A refund without a verified charge appears as **Awaiting charge** in **Plan catalog** and becomes eligible for reconciliation when its Test Mode payment and invoice are linked. The paid test allowance requires a verified capture, matching period and invoice, and no recorded or unresolved refund for that payment. Refund receipts show the verified cumulative amount. Inspect or retry failures from **Plan catalog**. Out-of-scope subscription events from a shared merchant are ignored. [Razorpay refund events](https://razorpay.com/docs/webhooks/refunds)

For an unconfirmed checkout creation, use the ESP checkout reference shown in the portal to locate the corresponding Test Mode subscription with the same reference in its Razorpay notes. In Super Admin **Plan catalog**, use **Recover a test checkout** with the local reference and exact Razorpay subscription ID. The suite verifies both the note and plan before it attaches the provider result. Preserve the checkout record during reconciliation to avoid creating a second mandate.

Only one paid checkout or subscription can be open per workspace. Cancel an unpaid checkout before selecting another plan. To change an active Razorpay test plan, schedule cancellation, let Razorpay confirm the end, then select the new plan. Mid-cycle provider changes and proration require separate implementation and acceptance.

## Release readiness

This package enables managed pilot enrollment and test billing. A live charging release still requires verified merchant configuration, live checkout and signed webhook acceptance, reconciliation and refund procedures, approved prices and billing policies, and explicit commercial release approval. The suite does not accept live Razorpay keys or collect real charges in this pilot branch. Production mail remains held.

See [Paid launch staging and release checks](PAID_RELEASE.md) for the required HTTPS and MFA profile, checkout pause and rollback procedure.
