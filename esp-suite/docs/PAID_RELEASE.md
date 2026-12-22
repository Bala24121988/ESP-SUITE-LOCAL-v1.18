# Paid launch staging and release checks

## ENG-030 paid billing candidate

December 21, 2026, 17:19 UTC / 22:49 IST. Staging Starter Monthly was created and read back from Razorpay Test Mode at INR 999 per month. The billing-test service loaded the plan mapping and returned HTTP 200 at /login. The other five paid catalog intervals have no verified staging mapping.

Schema 17 introduces a separate live subscription mode and pins a clean billing ledger to one merchant. Production remains on ENG-029 schema 16 with delivery held. Live credentials, plan mapping, webhook reconciliation and a controlled delivery through the tenant's Postal route still require production acceptance. An owner-reported active merchant account alone cannot activate sending.

Rollback requires the exact previous application and pre-upgrade SQLite snapshot. Preserve the post-upgrade database separately and reconcile any subsequent billing events before resuming service.


Use v1.17 for the invite-only staging exercise. This release uses Razorpay Test Mode and the existing held email path. Live payment keys remain disabled. These checks feed the existing V1.8 commercial gate and later product acceptance.

## Prepare the staging instance

1. Select an approved customer HTTPS hostname and a separate, persistent workspace directory. Run the control panel privately over loopback HTTPS with a certificate trusted by the operator. Use a dedicated staging data directory on protected storage, a restricted service account, and an approved encrypted backup location. Keep the service's secret configuration and private keys readable only by the authorized operator and service.
2. Configure the Razorpay **test** key, API secret, distinct webhook secret, plans and `RAZORPAY_ACCOUNT_ID` as described in [Billing](BILLING.md). Use a secret store or process-level private configuration. Test artifacts and console output should contain references and results only. Razorpay documents separate Test and Live keys. [Razorpay API keys](https://razorpay.com/docs/payments/dashboard/account-settings/api-keys)
3. Validate the staging command before starting the service. Use the approved instance paths and origin in place of these examples. The command loads the private admin TLS credentials and checks the staging flags. It stops before binding ports, opening the workspace, or contacting Razorpay.

```bash
python3 suite.py --pilot --data-dir /srv/esp-test/workspace \
  --admin-port 8870 --customer-port 8871 \
  --pilot-origin https://pilot.example.com \
  --tls-cert /srv/esp-test/private/admin-cert.pem --tls-key /srv/esp-test/private/admin-key.pem \
  --require-mfa --razorpay-test --secure-staging --check-staging
```

Remove `--check-staging` to start, after ingress and service access are approved. The profile allows only the configured public Host and exact HTTPS Origin for customer browser mutations. Both portals require authenticator enrollment. The customer HTTPS host also advertises Strict Transport Security. Super Admin stays on loopback and should be reached over a private channel such as SSH forwarding.

## Configure the staging proxy

Use the following example limits in the existing NGINX `http` context. They set a per-client request rate and a lower rate for sign-in and enrollment. If another proxy sits in front, configure real-client IP handling using only the trusted proxy's addresses before relying on these rates. [NGINX request limiting](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)

```nginx
map $uri $esp_staging_auth_key {
    default "";
    /login $binary_remote_addr;
    /request-workspace $binary_remote_addr;
}
limit_req_zone $binary_remote_addr zone=esp_staging_general:10m rate=15r/s;
limit_req_zone $esp_staging_auth_key zone=esp_staging_auth:10m rate=12r/m;
```

Inside the authorized HTTPS customer virtual host, forward only the customer port. Leave the incoming browser Origin intact so the application can validate it. Buffer request bodies at the edge and disable proxy caching for this route. [NGINX proxy settings](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header)

```nginx
limit_req_status 429;
location / {
    limit_req zone=esp_staging_general burst=25 nodelay;
    limit_req zone=esp_staging_auth burst=6 nodelay;
    client_max_body_size 128k;
    proxy_request_buffering on;
    proxy_cache off;
    proxy_set_header Host $host;
    proxy_pass http://127.0.0.1:8871;
}
```

## Verify merchant behavior before requesting launch approval

| Check | Required evidence |
| --- | --- |
| Access boundary | Trusted HTTPS on the deployed hostname, operator-only access to Super Admin, MFA on both portals, and a second organization unable to read the first one's billing or receipts. |
| Test charge | Razorpay's hosted test checkout shows the agreed INR amount. The signed event appears under **Super Admin → Plan catalog → Razorpay test webhooks** and the charge is matched to its captured payment, subscription invoice and billing period. |
| Recovery and replay | Verify duplicate events create one receipt. Verify a transient provider failure retries and a failed reconciliation remains visible for the operator. Record processing latency and confirm the deployed receiver responds within the provider's window. [Razorpay webhook guidance](https://razorpay.com/docs/webhooks/validate-test) |
| Refund and cancellation | Complete a Test Mode refund from Razorpay's dashboard and send the signed event. Confirm the receipt shows the refund and the test paid allowance for that period is withdrawn. Verify end-of-period cancellation and that no later collection is scheduled for the test subscription. |
| Operational controls | Run with `--pause-checkout` and confirm new subscriptions are blocked while the reconciler remains running. Verify the currently approved encrypted backup, recovery runbook and release rollback. |
| Production acceptance | Complete A06 production feedback and A11 measured replacement-host recovery. Pin the final release, rollback and fresh backup for A12. Obtain explicit approval for public launch, commercial sending and live payment activation. |

## Respond to a billing incident

Pause new checkout creation with `--pause-checkout`. Keep the signed callback receiver and reconciler online for existing subscriptions. Check provider status and the operator event list. Retry a failed event only after correcting its underlying issue. An unknown create result is recovered using the local checkout reference and the existing provider subscription. Do not issue another mandate before reconciling the first.

For webhook rotation, put the new secret in `RAZORPAY_WEBHOOK_SECRET` and the previous secret in `RAZORPAY_PREVIOUS_WEBHOOK_SECRET` during the provider retry window. Remove the previous secret after that window. Keep the merchant account pin in place. [Razorpay webhook validation and rotation](https://razorpay.com/docs/webhooks/validate-test)

Preserve the post-change database and event evidence if a release needs to be rolled back. A v1.16 binary requires a schema 11 snapshot. Restore such a snapshot into an unused workspace. Reconcile later payment records before restoring service so transactions are not counted twice. Prefer pausing checkout over discarding verified billing events.

Live checkout activation, production approval, the merchant's approved refund and dispute policy, and tax invoice acceptance remain separate. The sandbox receipt carries no tax invoice claim.
