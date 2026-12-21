# ESP Suite pilot

Invited participants register using a work email and a one-time invitation. Open signup is also available when enabled. In Super Admin, a coordinator can preauthorize an email and enter its reviewed sending purpose when issuing an invitation. A held pilot invitation then activates on valid redemption. A public signup qualifies automatically after mailbox verification, active paid checkout, and a request for the exact approved purpose and lowest volume tier (under 10,000/month). The matching authorization must be unexpired, unused and issued by a current platform admin. The commercial flow requires provider-verified payment in its configured test environment. Ordinary invitations and unmatched public requests retain individual review. Automatic activation turns on required campaign review. The default persistent launcher exposes the campaign controls; registration controls appear in the pilot and commercial profiles.

## Start a persistent local pilot

Open a terminal in the extracted `esp-suite` folder.

| Platform | Command |
| --- | --- |
| Windows PowerShell | `py -3 suite.py --pilot --data-dir .\esp-pilot-data` |
| Linux | `python3 suite.py --pilot --data-dir ./esp-pilot-data` |

The first launch prints separate Super Admin and auditor access codes. Store them securely. The same data directory keeps invitations, organizations, accounts and other pilot state across restarts. Take a local snapshot with the suite stopped before upgrading an existing workspace. Release v1.15 migrates the database to schema 10.

## Password sign-in for the hosted pilot

Use the `--password-auth` flag with pilot mode, HTTPS and required MFA. The two hosted portals use an email address and password. An organization invitation is still required to register and can be used only once. The invited participant chooses a password at registration and signs in with it thereafter. The account page supports password changes and signs out existing sessions when the password changes.

To enroll an existing operator or restore access, stop the suite and run the following from an interactive SSH terminal against the existing workspace. The command prompts for the password without echoing it. Use a password of 15–128 characters.

```bash
python3 suite.py --data-dir /path/to/workspace --set-login workspace-admin --login-email operator@example.com
```

Existing staff IDs, roles, memberships and MFA remain in the workspace. A password-enabled portal authenticates only accounts with a password set. Existing pilot accounts can be assigned passwords through the same private procedure. The local preview continues to support its original bootstrap codes when the hosted password option is omitted.

## Invite people and review requests

1. Open Super Admin at `http://127.0.0.1:8770/`, sign in, and select **Pilot registrations**.
2. Enter the participant's work email and select **Create invitation**. The code is shown once, expires after seven days, and works only with the invited email. Share the link and code with that person through your existing private channel.
3. The participant opens **Register your organization**, enters their organization and display name, and chooses a password in the hosted pilot. They can sign in to see the pending status. The application issues no registration email.
4. In **Pilot registrations**, review the pending organization and select **Approve workspace** or **Decline**. You can also revoke an unused invitation. The approved participant can refresh their workspace page and select **Queue sample email**.
5. The participant sees the held sample in **Messages**. They can design templates and use the synthetic sender and contact shown on the overview. Keep real mailing lists, payment details and personal content out of this pilot.

## Let organizations sign up without an invitation

Add `--open-signup` to a `--pilot` or `--commercial` start command, for example `py -3 suite.py --pilot --open-signup --data-dir .\esp-pilot-data`. Without the switch, registration stays invitation-only.

1. A visitor selects **Create a workspace** on the sign-in or **Plans** page and enters their name, email address and password. Individuals can leave the organization name blank to use their own name for the workspace. Organizations can enter their organization name. Returning customers use **Existing customer sign-in**. The pilot asks new customers to confirm they will use sample data.
2. The owner signs in to the inactive workspace and chooses a paid plan in **Billing**. Local pilot checkout is simulated unless Razorpay Test Mode is configured. The commercial profile requires a verified Razorpay Test Mode payment to test the approval flow. See [Commercial release candidate](COMMERCIAL_RELEASE.md).
3. After payment is confirmed, the owner submits **Request approval** from the overview with what they plan to send, expected monthly volume and an optional website. They can prepare contacts, templates and campaign drafts while waiting. Sending and API keys require approval.
4. Super Admin reviews the organization under **Registrations**. The app checks for a current verified plan payment again before approving. A customer whose request was declined can still view receipts and cancel an existing subscription.
5. After approval, the organization uses its purchased plan. If the plan ends or its current payment is refunded, the organization needs a valid paid plan to queue more email. Delivery stays held in this build.

The application sends no email, so the work email is not verified automatically. Confirm the organization through your own channel before approving. Sign-up attempts are limited to 20 per portal every 10 minutes.

If a participant loses their access code after approval, use the verified contact channel established when issuing their invitation. In their tenant's **Customer workspace** panel, select **Reset owner access** and share the new code privately. Resetting access invalidates previous browser sessions.

## Give invited participants an HTTPS address

The local URLs are reachable from the machine running the suite. For an external pilot, use a dedicated HTTPS hostname that you control and a reverse proxy on the same machine. Put pilot data in a separate persistent directory from the local demo and production services. The app continues to bind both ports to loopback.

For example, launch the instance on ports 8870 and 8871 once the pilot hostname is available:

```bash
python3 suite.py --pilot --data-dir ./esp-pilot-data \
  --admin-port 8870 --customer-port 8871 \
  --pilot-origin https://pilot.example.com
```

Use the following location inside the existing TLS virtual host for the pilot hostname. The sample assumes NGINX and a valid certificate for that hostname. Confirm the final configuration with your proxy's validation command before loading it.

```nginx
location / {
    client_max_body_size 128k;
    proxy_set_header Host $host;
    proxy_pass http://127.0.0.1:8871;
}
```

Publish only the customer portal. Reach Super Admin on port 8870 through a private connection such as an SSH local port forward. The backend accepts the configured customer hostname and exact HTTPS origin and uses a Secure, host-only customer session cookie. Configure proxy rate limits for public sign-in and enrollment traffic and preserve the browser Origin header. Test the final URL with a pilot invitation before sharing it. [NGINX proxy documentation](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header) · [NGINX rate limits](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)

Pilot email delivery remains held. Billing is sandbox-only, and SMS and WhatsApp use local rehearsals. Public pilot ingress, participant invites, and the live commercial release are separate operational steps.
