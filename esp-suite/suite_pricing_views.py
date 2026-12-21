"""Customer and operator views for subscription plans."""

from urllib.parse import urlencode

from customer_views import controls, form, hidden, input_field, table
from views import date, esc, notice, operation_button


def rupees(paise):
    return f'₹{paise // 100:,}' + (f'.{paise % 100:02}' if paise % 100 else '')


def cards(plans, *, session=None, checkout=None, provider=None, paused=False):
    items = []
    for plan in plans:
        actions = ''
        if session and session.can_manage and plan['id'] != 'free' and not checkout and not paused:
            options = []
            for cadence, label in (('monthly', 'Choose monthly'), ('annual', 'Choose annual')):
                if not provider or f'{plan["id"]}.{cadence}' in provider.mapping:
                    options.append(form('/billing', session, hidden('plan', plan['id']) + hidden('cadence', cadence),
                                        operation_button('choose-plan', label, 'primary' if cadence == 'monthly' else 'quiet')))
            actions = '<div class="plan-actions">' + ''.join(options) + '</div>'
        period = '/ month' if plan['monthly'] else ''
        annual = f'{rupees(plan["annual"])} / year' if plan['annual'] else 'No payment required'
        items.append(f'''<article class="panel plan-card"><h2>{esc(plan["name"])}</h2><p>{esc(plan["description"])}</p>
<div class="plan-price"><strong>{rupees(plan["monthly"])}</strong> <span>{period}</span></div>
<p class="plan-annual">{annual}</p>
<p><strong>{plan['recipients']:,}</strong> held recipients per 30 days</p>{actions}</article>''')
    return '<div class="pricing-grid">' + ''.join(items) + '</div>'


def public_plans(plans, *, commercial=False, open_signup=False, test_checkout=False):
    if test_checkout:
        description = 'Checkout uses Razorpay Test Mode. No live payments are collected.'
    elif commercial:
        description = 'Online billing is currently unavailable.'
    else:
        description = 'Pilot prices are for testing. Email delivery stays held and this catalog takes no live payments.'
    invitation = 'quiet' if open_signup else 'primary'
    signup = '<a class="button primary" href="/signup">Create a workspace</a>\n' if open_signup else ''
    return (f'''<div class="page-title"><h1>Plans</h1></div><p class="notice info">{description}</p>'''
            + cards(plans) + f'''<div class="action-row">{signup}<a class="button {invitation}" href="/request-workspace">Register with an invitation</a>
<a class="button quiet" href="/login">Sign in</a></div>''')


def workspace_billing(plans, data, session, provider, message='', *, paused=False, awaiting_approval=False, declined=False):
    plan, checkout, payments, used = data
    percent = min(100, round(used * 100 / plan['recipients']))
    period = f'<p>Current test period ends {date(plan["period_end"])}.</p>' if plan['period_end'] else ''
    basis = 'Razorpay Test Mode is enabled.' if provider else 'Checkout is simulated. No payment details are collected.'
    title = 'Payment required' if awaiting_approval and plan['mode'] == 'free' else f'{plan["name"]} plan'
    content = f'''<div class="page-title"><div><h1>Billing</h1><p class="muted">{basis}</p></div></div>{notice(message)}
<section class="panel form-panel subscription-summary"><h2>{esc(title)}</h2>
<p>{used:,} of {plan['recipients']:,} held recipients in the last 30 days</p>
<progress value="{percent}" max="100" aria-label="Plan allowance used">{percent}%</progress>{period}</section>'''
    if awaiting_approval:
        if plan['mode'] == 'free':
            content += '<p>Purchase a paid plan before requesting approval.</p>'
        else:
            content += '<p>Payment confirmed. <a href="/#approval">Review your approval request</a>.</p>'
        plans = [item for item in plans if item['id'] != 'free']
    if provider:
        content += '<p class="muted">Razorpay test checkout runs for up to 12 monthly cycles or one annual cycle.</p>'
    if declined:
        content += notice('Your workspace request was declined. You can view receipts and manage your existing subscription here.', 'warning')
    elif paused:
        content += notice('New checkouts are paused. Existing subscriptions remain available.', 'warning')
    if checkout:
        state = checkout['state']
        amount = f'{rupees(checkout["amount"])} · {checkout["cadence"]}'
        status = {'starting': 'Checkout needs reconciliation', 'pending': 'Awaiting test authorization',
                  'active': 'Test subscription active', 'past_due': 'Test payment pending', 'paused': 'Test subscription paused'}[state]
        if state == 'active' and checkout['mode'] == 'razorpay-test' and plan['mode'] == 'free':
            status = 'Awaiting verified test payment for this period'
        current = f'<p><strong>{esc(checkout["name"])}</strong> · {esc(amount)}</p><p>{status}</p>'
        if checkout['mode'] == 'simulation':
            current += '<p>Local simulation</p>'
        if checkout['cancel_at_end']:
            current += '<p>Cancellation is scheduled for the end of the current test period.</p>'
        if state == 'starting':
            current += f'<p>Give this reference to the pilot coordinator <code>{esc(checkout["id"])}</code></p>'
        if session.can_manage:
            fields = hidden('subscription', checkout['id'])
            actions = ''
            if checkout['mode'] == 'simulation' and state == 'pending' and not declined:
                actions += form('/billing', session, fields, operation_button('confirm-subscription', 'Confirm test subscription', 'primary'))
            elif checkout['mode'] == 'razorpay-test':
                if provider and checkout['checkout_url'] and state == 'pending' and not declined:
                    actions += f'<a class="button primary" href="{esc(checkout["checkout_url"])}" rel="noreferrer noopener">Open Razorpay test checkout</a>'
                if provider and checkout['provider_id']:
                    actions += form('/billing', session, fields, operation_button('refresh-subscription', 'Refresh test status'))
            if state != 'starting' and not checkout['cancel_at_end'] and (checkout['mode'] == 'simulation' or provider):
                cancel = 'Cancel at period end' if state == 'active' else 'Cancel test subscription'
                actions += form('/billing', session, fields, operation_button('cancel-subscription', cancel))
            if checkout['mode'] == 'simulation' and state == 'active':
                actions += form('/billing', session, fields, operation_button('end-simulation', 'End simulation now'))
            if actions:
                current += f'<div class="action-row">{actions}</div>'
        content += controls('Subscription', current)
    if not declined:
        content += '<div class="page-title"><h2>Compare plans</h2></div>' + cards(plans, session=session, checkout=checkout, provider=provider, paused=paused)
    ledger = [(esc(row['name']), esc(row['cadence']), rupees(row['amount']),
               'Razorpay test' if row['mode'] == 'razorpay-test' else 'Simulation',
               date(row['recorded_at']), esc(row['id']), rupees(row['amount_refunded']),
               f'<a href="/billing/receipt?{esc(urlencode({"id":row["id"]}))}">View receipt</a>') for row in payments]
    return content + controls('Test payment history', table(('Plan', 'Interval', 'Amount', 'Source', 'Recorded', 'Reference', 'Refunded', 'Receipt'),
                                                            ledger, 'No test payments recorded.'))


def receipt(row):
    mode = 'Razorpay Test Mode' if row['mode'] == 'razorpay-test' else 'Local simulation'
    return f'''<p><a href="/billing">Back to billing</a></p><div class="page-title"><h1>Test payment receipt</h1></div>
<section class="panel form-panel"><dl class="queue-list">
<div><dt>Organization</dt><dd>{esc(row['organization'])}</dd></div>
<div><dt>Plan</dt><dd>{esc(row['name'])} · {esc(row['cadence'])}</dd></div>
<div><dt>Amount</dt><dd>{rupees(row['amount'])} INR</dd></div>
<div><dt>Refunded</dt><dd>{rupees(row['amount_refunded'])} INR</dd></div>
<div><dt>Recorded</dt><dd>{date(row['recorded_at'])}</dd></div>
<div><dt>Reference</dt><dd>{esc(row['id'])}</dd></div>
<div><dt>Mode</dt><dd>{mode}</dd></div></dl><p>This receipt records a test transaction.</p></section>'''


def operator(plans, subscriptions, session, *, provider=False, message='', events=(), awaiting_link=()):
    content = '<div class="page-title"><h1>Plan catalog</h1></div>' + notice(message)
    content += '<p>Pricing in INR. Existing subscriptions keep their recorded price and allowance.</p>'
    rows = []
    for plan in plans:
        action = ''
        if session.can_manage:
            action = (f'''<details class="row-manage"><summary class="button quiet">Edit<span class="sr-only"> {esc(plan["name"])}</span></summary>'''
                      + '<div class="row-manage-body">' + edit_plan(session, plan, show_reference=provider) + '</div></details>')
        rows.append((esc(plan['name']), rupees(plan['monthly']), rupees(plan['annual']), f"{plan['recipients']:,}",
                    'Listed' if plan['listed'] else 'Hidden', action))
    content += controls('Available plans', table(('Plan', 'Monthly', 'Annual', 'Recipients per 30 days', 'Visibility', 'Actions'),
                                                 rows, 'No plans configured.'))
    if session.can_manage:
        content += controls('Add a plan', edit_plan(session))
    if session.can_manage and provider:
        checkouts = {row['id']: row for row in (*awaiting_link, *subscriptions) if row['mode'] == 'razorpay-test'}
        options = ''.join(f'<option value="{esc(row["id"])}">{esc(row["organization"])} · {esc(row["name"])} · {esc(row["state"])}</option>'
                          for row in checkouts.values())
        if options:
            fields = f'<label>Checkout<select name="reference" required>{options}</select></label>'
            fields += input_field('Subscription reference from Razorpay', 'provider_id', 48)
            content += controls('Recover a test checkout', form('/client-plans', session, fields,
                                                                operation_button('recover', 'Reconcile checkout')))
    rows = [(esc(row['organization']), esc(row['name']), esc(row['cadence']), rupees(row['amount']),
             esc(row['mode']), esc(row['state']), esc(row['id'])) for row in subscriptions]
    content += controls('Client subscriptions', table(('Organization', 'Plan', 'Interval', 'Amount', 'Mode', 'Status', 'ESP reference'),
                                                      rows, 'No paid test subscriptions.'))
    if provider or events:
        rows = []
        for item in events:
            retry = ''
            if provider and session.can_manage and item['state'] == 'failed':
                retry = form('/client-plans', session, hidden('event', item['id']), operation_button('retry-event', 'Retry webhook'))
            state = 'Awaiting charge' if item['state'] == 'pending' and not item['reference'] else item['state'].capitalize()
            rows.append((esc(item['id']), esc(item['reference'] or 'Unlinked'), esc(state), item['attempts'],
                         date(item['received_at']), esc(item['last_error']), retry))
        content += controls('Razorpay test webhooks', table(('Event', 'Checkout', 'State', 'Attempts', 'Received', 'Last error', 'Actions'),
                                                          rows, 'No Razorpay test webhooks received.'))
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
