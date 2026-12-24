"""Customer and operator views for subscription plans."""

from urllib.parse import urlencode

from customer_views import controls, form, hidden, input_field, table
from views import badge, date, esc, notice, operation_button


def rupees(paise):
    return f'₹{paise // 100:,}' + (f'.{paise % 100:02}' if paise % 100 else '')


def cards(plans, *, session=None, checkout=None, provider=None, paused=False, enabled=None, current=None):
    items = []
    for plan in plans:
        actions = ''
        if session and session.can_manage and plan['id'] != 'free' and not checkout and not paused:
            options = []
            for cadence, label in (('monthly', 'Choose monthly'), ('annual', 'Choose annual')):
                if not provider or f'{plan["id"]}.{cadence}' in (provider.mapping if enabled is None else enabled):
                    options.append(form('/billing', session, hidden('plan', plan['id']) + hidden('cadence', cadence),
                                        operation_button('choose-plan', label, 'primary' if cadence == 'monthly' else 'quiet')))
            actions = '<div class="plan-actions">' + ''.join(options) + '</div>'
        period = '/ month' if plan['monthly'] else ''
        annual = f'{rupees(plan["annual"])} / year' if plan['annual'] else 'No payment required'
        mark = ' is-current' if current and plan['id'] == current else ''
        label = ' <span class="badge good">Current plan</span>' if mark else ''
        items.append(f'''<article class="panel plan-card{mark}"><h2>{esc(plan["name"])}{label}</h2><p class="plan-summary">{esc(plan["description"])}</p>
<div class="plan-price"><strong>{rupees(plan["monthly"])}</strong> <span>{period}</span></div>
<p class="plan-annual">{annual}</p>
<p class="plan-allowance"><strong>{plan['recipients']:,}</strong> recipients per 30 days</p>{actions}</article>''')
    return '<div class="pricing-grid">' + ''.join(items) + '</div>'


def public_plans(plans, *, commercial=False, open_signup=False, test_checkout=False, live_checkout=False):
    if live_checkout:
        description = 'Razorpay checkout collects real subscription payments in INR.'
    elif test_checkout:
        description = 'Checkout uses Razorpay Test Mode. No live payments are collected.'
    elif commercial:
        description = 'Online billing is currently unavailable.'
    else:
        description = 'Pilot prices are for testing. Email delivery stays held and this catalog takes no live payments.'
    signup = '<a class="button primary" href="/signup">Create a workspace</a>\n' if open_signup else (
        '<a class="button primary" href="/request-workspace">Register with an invitation</a>')
    return (f'''<div class="page-title plans-hero"><div><h1>Plans</h1><p class="muted">Prices in INR. Compare recipient allowances,
then choose a plan from Billing after you sign in.</p></div></div><p class="notice info">{description}</p>'''
            + cards(plans) + f'''<div class="action-row plans-actions">{signup}
<a class="button quiet" href="/login">Sign in</a></div>''')


def workspace_billing(plans, data, session, provider, message='', *, paused=False, awaiting_approval=False, declined=False, enabled=None):
    plan, checkout, payments, used = data
    percent = min(100, round(used * 100 / plan['recipients']))
    period = f'<p>Current billing period ends {date(plan["period_end"])}.</p>' if plan['period_end'] else ''
    basis = 'Razorpay Test Mode is enabled.' if provider else 'Checkout is simulated. No payment details are collected.'
    live = provider and provider.mode == 'razorpay-live'
    if live:
        basis = 'Live billing. Razorpay collects real subscription payments in INR.'
    title = 'Payment required' if awaiting_approval and not live and plan['mode'] == 'free' else f'{plan["name"]} plan'
    content = f'''<div class="page-title"><div><h1>Billing</h1><p class="muted">{basis}</p></div></div>{notice(message)}
<section class="panel form-panel subscription-summary"><h2>{esc(title)}</h2>
<p>{used:,} of {plan['recipients']:,} {'recipients' if live else 'held recipients'} in the last 30 days</p>
<progress value="{percent}" max="100" aria-label="Plan allowance used">{percent}%</progress>{period}</section>'''
    if awaiting_approval:
        if plan['mode'] == 'free':
            content += ('<p>Free sending is included. Complete your <a href="/">workspace setup</a> to use it.</p>' if live else '<p>Purchase a paid plan before requesting approval.</p>')
        else:
            content += '<p>Payment confirmed. <a href="/#approval">Review your approval request</a>.</p>'
        plans = [item for item in plans if item['id'] != 'free']
    if provider:
        content += '<p class="muted">Razorpay checkout runs for up to 12 monthly cycles or one annual cycle.</p>'
    if declined:
        content += notice('Your workspace request was declined. You can view receipts and manage your existing subscription here.', 'warning')
    elif paused:
        content += notice('New checkouts are paused. Existing subscriptions remain available.', 'warning')
    if checkout:
        state = checkout['state']
        amount = f'{rupees(checkout["amount"])} · {checkout["cadence"]}'
        status = {'starting': 'Checkout needs reconciliation', 'pending': 'Awaiting test authorization',
                  'active': 'Test subscription active', 'past_due': 'Test payment pending', 'paused': 'Test subscription paused'}[state]
        if live:
            status = {'starting': 'Checkout needs reconciliation', 'pending': 'Awaiting authorization',
                      'active': 'Subscription active', 'past_due': 'Payment pending', 'paused': 'Subscription paused'}[state]
        if state == 'active' and checkout['mode'] != 'simulation' and plan['mode'] == 'free':
            status = 'Awaiting captured payment for this period' if live else 'Awaiting verified test payment for this period'
        current = f'<p><strong>{esc(checkout["name"])}</strong> · {esc(amount)}</p><p>{status}</p>'
        if checkout['mode'] == 'simulation':
            current += '<p>Local simulation</p>'
        if checkout['cancel_at_end']:
            current += '<p>Cancellation is scheduled for the end of the current billing period.</p>'
        if state == 'starting':
            current += f'<p>Share this reference with support <code>{esc(checkout["id"])}</code></p>'
        if session.can_manage:
            fields = hidden('subscription', checkout['id'])
            actions = ''
            if checkout['mode'] == 'simulation' and state == 'pending' and not declined:
                actions += form('/billing', session, fields, operation_button('confirm-subscription', 'Confirm test subscription', 'primary'))
            elif provider and checkout['mode'] == provider.mode:
                if provider and checkout['checkout_url'] and state == 'pending' and not declined:
                    label = 'Open Razorpay checkout' if live else 'Open Razorpay test checkout'
                    actions += f'<a class="button primary" href="{esc(checkout["checkout_url"])}" rel="noreferrer noopener">{label}</a>'
                if provider and checkout['provider_id']:
                    actions += form('/billing', session, fields, operation_button('refresh-subscription', 'Refresh billing status'))
            if state != 'starting' and not checkout['cancel_at_end'] and (checkout['mode'] == 'simulation' or provider):
                cancel = 'Cancel at period end' if state == 'active' else 'Cancel subscription'
                actions += form('/billing', session, fields, operation_button('cancel-subscription', cancel))
            if checkout['mode'] == 'simulation' and state == 'active':
                actions += form('/billing', session, fields, operation_button('end-simulation', 'End simulation now'))
            if actions:
                current += f'<div class="action-row">{actions}</div>'
        content += controls('Subscription', current)
    if not declined:
        # Mark the plan whose allowance is in effect: Free until a paid period is confirmed.
        current = 'free' if plan['mode'] == 'free' else (checkout['plan'] if checkout else None)
        content += '<div class="page-title"><h2>Compare plans</h2></div>' + cards(plans, session=session, checkout=checkout, provider=provider, paused=paused, enabled=enabled, current=current)
    ledger = [(esc(row['name']), esc(row['cadence']), rupees(row['amount']),
               MODE_LABELS[row['mode']],
               date(row['recorded_at']), esc(row['id']), rupees(row['amount_refunded']),
               f'<a href="/billing/receipt?{esc(urlencode({"id":row["id"]}))}">View receipt</a>') for row in payments]
    return content + controls('Payment history', table(('Plan', 'Interval', 'Amount', 'Source', 'Recorded', 'Reference', 'Refunded', 'Receipt'),
                                                            ledger, 'No payments recorded.'))


MODE_LABELS = {'razorpay-live': 'Razorpay Live Mode', 'razorpay-test': 'Razorpay Test Mode', 'simulation': 'Local simulation'}
SUBSCRIPTION_TONES = {'active': 'good', 'pending': 'info', 'starting': 'warning', 'past_due': 'warning',
                      'paused': 'neutral', 'ended': 'neutral', 'failed': 'danger'}


def receipt(row):
    mode = MODE_LABELS[row['mode']]
    title = 'Payment receipt' if row['mode'] == 'razorpay-live' else 'Test payment receipt'
    return f'''<p><a href="/billing">Back to billing</a></p><div class="page-title"><h1>{title}</h1></div>
<section class="panel form-panel"><dl class="queue-list">
<div><dt>Organization</dt><dd>{esc(row['organization'])}</dd></div>
<div><dt>Plan</dt><dd>{esc(row['name'])} · {esc(row['cadence'])}</dd></div>
<div><dt>Amount</dt><dd>{rupees(row['amount'])} INR</dd></div>
<div><dt>Refunded</dt><dd>{rupees(row['amount_refunded'])} INR</dd></div>
<div><dt>Recorded</dt><dd>{date(row['recorded_at'])}</dd></div>
<div><dt>Reference</dt><dd>{esc(row['id'])}</dd></div>
<div><dt>Mode</dt><dd>{mode}</dd></div></dl></section>'''


def operator(plans, subscriptions, session, *, provider=False, message='', events=(), awaiting_link=(), publication=None):
    content = ('<div class="page-title"><div><h1>Plan catalog</h1><p class="muted">Pricing in INR. Existing subscriptions keep '
               'their recorded price and allowance.</p></div></div>' + notice(message))
    rows = []
    for plan in plans:
        action = ''
        if session.can_manage:
            action = (f'''<details class="row-manage"><summary class="button quiet">Edit<span class="sr-only"> {esc(plan["name"])}</span></summary>'''
                      + '<div class="row-manage-body">' + edit_plan(session, plan, show_reference=provider) + '</div></details>')
        if plan['listed'] and plan['id'] != 'free' and session.can_manage:
            for cadence in ('monthly','annual'):
                if (publication or {}).get(f'{plan["id"]}.{cadence}'):
                    action += f'<p>{badge(cadence.title() + " checkout configured", "good")}</p>'
                if provider and plan[cadence] > 0:
                    fields = hidden('id',plan['id']) + hidden('cadence',cadence) + hidden('amount',plan[cadence])
                    action += form('/client-plans',session,fields,operation_button('publish-price',
                                   f'Publish {cadence} at {rupees(plan[cadence])}', 'quiet'))
            if not provider:
                action += '<p>Configure payment credentials to publish paid checkout.</p>'
        rows.append((esc(plan['name']), rupees(plan['monthly']), rupees(plan['annual']), f"{plan['recipients']:,}",
                    badge('Listed', 'good') if plan['listed'] else badge('Hidden'), f'<div class="catalog-actions">{action}</div>' if action else ''))
    content += controls('Available plans', table(('Plan', 'Monthly', 'Annual', 'Recipients per 30 days', 'Visibility', 'Actions'),
                                                 rows, 'No plans configured.'))
    if session.can_manage:
        content += controls('Add a plan', edit_plan(session))
    if session.can_manage and provider:
        checkouts = {row['id']: row for row in (*awaiting_link, *subscriptions) if row['mode'] != 'simulation'}
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["organization"])} · {esc(row["name"])} · {esc(row["state"])}</option>'
                          for row in checkouts.values())
        if options:
            fields = f'<label>Checkout<select name="reference" required>{options}</select></label>'
            fields += input_field('Subscription reference from Razorpay', 'provider_id', 48)
            content += controls('Recover a checkout', form('/client-plans', session, fields,
                                                                operation_button('recover', 'Reconcile checkout')))
    rows = [(esc(row['organization']), esc(row['name']), esc(row['cadence']).capitalize(), rupees(row['amount']),
             MODE_LABELS.get(row['mode'], esc(row['mode'])),
             badge(row['state'].replace('_', ' ').capitalize(), SUBSCRIPTION_TONES.get(row['state'], 'neutral')),
             f'<code class="identifier" title="{esc(row["id"])}">{esc(row["id"])}</code>') for row in subscriptions]
    content += controls('Client subscriptions', table(('Organization', 'Plan', 'Interval', 'Amount', 'Mode', 'Status', 'ESP reference'),
                                                      rows, 'No paid subscriptions.'))
    if provider or events:
        rows = []
        for item in events:
            retry = ''
            if provider and session.can_manage and item['state'] == 'failed':
                retry = form('/client-plans', session, hidden('event', item['id']), operation_button('retry-event', 'Retry webhook'))
            state = 'Awaiting charge' if item['state'] == 'pending' and not item['reference'] else item['state'].capitalize()
            rows.append((esc(item['id']), esc(item['reference'] or 'Unlinked'), esc(state), item['attempts'],
                         date(item['received_at']), esc(item['last_error']), retry))
        content += controls('Razorpay webhooks', table(('Event', 'Checkout', 'State', 'Attempts', 'Received', 'Last error', 'Actions'),
                                                          rows, 'No Razorpay webhooks received.'))
    return content


def edit_plan(session, plan=None, *, show_reference=False):
    values = dict(plan) if plan else {}
    fields = hidden('id', plan['id']) if plan else ''
    for label, name, limit in (('Name', 'name', 50), ('Description', 'description', 150),
                               ('Monthly price in INR', 'monthly', 11), ('Annual price in INR', 'annual', 11),
                               ('Recipients per 30 days', 'recipients', 7)):
        value = values.get(name, '')
        if name in ('monthly', 'annual') and value != '':
            value = f'{value // 100}.{value % 100:02}'
        fields += f'<label>{label}<input name="{name}" maxlength="{limit}" value="{esc(value)}" required></label>'
    visibility = ' selected' if values and not values['listed'] else ''
    fields += f'<label>Visibility<select name="listed"><option value="yes">Listed</option><option value="no"{visibility}>Hidden</option></select></label>'
    reference = f'<p>Integration reference <code>{esc(plan["id"])}</code></p>' if plan and show_reference else ''
    return reference + form('/client-plans', session, fields, operation_button('save-plan', 'Save plan', 'primary'))
