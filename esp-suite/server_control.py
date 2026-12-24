"""ESP server health and allow-listed unit control for the Super Admin "ESP server" section.

Only the units below can be started or restarted, only with the verbs listed, and only through systemd's
own authorization: the host must install deploy/esp-server-control.rules (a polkit rule that grants exactly
these unit/verb pairs to the workspace service user). Without that rule the page still shows status and
every action is refused by systemd. There is no stop, no reboot and no free-form command on purpose.
"""
import subprocess
import time

# (unit, label, what it does, group, critical, actions)
UNITS = (
    ('esp-commercial-v18-api.service', 'Transport edge', 'Admits campaign messages to the sending queue (port 18764).', 'pipeline', True, ('restart',)),
    ('esp-v18-f2-queue.service', 'Queue authority', 'Owns the encrypted sending queue.', 'pipeline', True, ('restart',)),
    ('esp-v18-f2-spool.service', 'Spool authority', 'Serves queued message ciphertext to the dispatcher.', 'pipeline', True, ('restart',)),
    ('esp-campaign-bridge.service', 'Campaign bridge', 'Copies approved campaign messages from workspaces to the queue every 20 seconds.', 'pipeline', True, ('start',)),
    ('esp-campaign-bridge.timer', 'Bridge schedule', 'Runs the campaign bridge every 20 seconds.', 'pipeline', True, ('start',)),
    ('esp-campaign-promote.service', 'Release check', 'Releases queued messages that pass every policy check.', 'pipeline', True, ('start',)),
    ('esp-campaign-promote.timer', 'Release schedule', 'Runs the release check about every 15 seconds.', 'pipeline', True, ('start',)),
    ('esp-campaign-dispatch.service', 'Dispatcher', 'Hands released messages to the Postal adapter.', 'pipeline', True, ('restart',)),
    ('esp-campaign-adapter.service', 'Postal adapter', 'Sends messages through Postal.', 'pipeline', True, ('restart',)),
    ('esp-commercial-v18-smtp.service', 'SMTP gateway', 'Accepts mail from customer SMTP clients.', 'gateways', False, ('restart',)),
    ('esp-v18-reporting.service', 'Reporting API', 'Serves delivery reports.', 'gateways', False, ('restart',)),
    ('esp-v18-a05-ingress.service', 'Recipient ingress', 'Receives inbound recipient events.', 'gateways', False, ('restart',)),
    ('esp-v18-a05-relay.service', 'Recipient relay', 'Relays inbound recipient events.', 'gateways', False, ('restart',)),
    ('esp-v18-e5-broker.service', 'E5 broker', 'Brokers isolated worker requests.', 'gateways', False, ('restart',)),
    ('esp-v18-e5-io.service', 'E5 io', 'Isolated file access for workers.', 'gateways', False, ('restart',)),
    ('esp-v18-e5-policy.service', 'E5 policy', 'Isolated policy decisions for workers.', 'gateways', False, ('restart',)),
    ('esp-sending-dns.timer', 'Sending DNS checks', 'Refreshes customer SPF and DKIM results every two minutes.', 'platform', False, ('start',)),
    ('esp-autodeploy.timer', 'Autodeploy', 'Deploys new releases from Main. Status only.', 'platform', False, ()),
    ('esp-commercial-workspace.service', 'Workspace portals', 'Serves this admin center and the customer workspace. Status only; restart it from the server.', 'platform', False, ()),
)
GROUPS = (('pipeline', 'Delivery pipeline'), ('gateways', 'Gateways and workers'), ('platform', 'Platform'))
BY_UNIT = {unit[0]: unit for unit in UNITS}
VERBS = {'server-restart': 'restart', 'server-start': 'start'}
PROPERTIES = 'Id,LoadState,ActiveState,SubState,Result,StateChangeTimestampMonotonic,StateChangeTimestamp'
COOLDOWN = 30


def parse(output):
    """Split `systemctl show` output (blank-line separated blocks) into {unit: properties}."""
    states, block = {}, {}
    for line in output.splitlines() + ['']:
        if not line.strip():
            if block.get('Id'):
                states[block['Id']] = block
            block = {}
            continue
        key, _, value = line.partition('=')
        block[key] = value
    return states


def health(unit, props):
    """Return (state, label) where state is ok, busy, attention or missing."""
    if not props or props.get('LoadState') == 'not-found':
        return 'missing', 'Not installed'
    active, sub, result = props.get('ActiveState', ''), props.get('SubState', ''), props.get('Result', '')
    if active in ('activating', 'reloading', 'deactivating'):
        return 'busy', active.capitalize()
    if unit.endswith('.timer'):
        return ('ok', 'Scheduled') if active == 'active' else ('attention', 'Stopped')
    if BY_UNIT.get(unit, (None,) * 6)[5] == ('start',):
        # Timer-driven one-shot jobs are normally inactive; the last run's result is what matters.
        return ('ok', 'Last run succeeded') if result == 'success' else ('attention', f'Last run failed ({result})')
    if active == 'active':
        return 'ok', 'Running' if sub == 'running' else sub.capitalize()
    return 'attention', 'Failed' if active == 'failed' else active.capitalize() or 'Unknown'


def status(run=None):
    """Live state for every listed unit, or None when systemd is not reachable from this process."""
    run = run or subprocess.run
    try:
        done = run(['systemctl', 'show', '--property=' + PROPERTIES, *BY_UNIT], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 and not done.stdout:
        return None
    states = parse(done.stdout)
    rows = []
    for unit, label, purpose, group, critical, actions in UNITS:
        state, text = health(unit, states.get(unit))
        rows.append({'unit': unit, 'label': label, 'purpose': purpose, 'group': group, 'critical': critical,
                     'actions': actions, 'state': state, 'text': text, 'since': states.get(unit, {}).get('StateChangeTimestamp', '')})
    return rows


def attention(rows):
    return [row for row in rows or () if row['critical'] and row['state'] in ('attention', 'missing')]


def control(operation, unit, *, recent, now=None, run=None):
    """Start or restart one allow-listed unit. Returns a message for the operator; raises ValueError on refusal."""
    run = run or subprocess.run
    verb = VERBS.get(operation)
    spec = BY_UNIT.get(unit)
    if verb is None or spec is None or verb not in spec[5]:
        raise ValueError('That action is not available for this unit.')
    now = time.monotonic() if now is None else now
    if now - recent.get(unit, -COOLDOWN) < COOLDOWN:
        raise ValueError(f'{spec[1]} was changed moments ago. Wait {COOLDOWN} seconds before trying again.')
    try:
        done = run(['systemctl', '--no-ask-password', '--no-block', verb, unit], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f'systemd could not be reached: {type(error).__name__}.') from error
    recent[unit] = now
    if done.returncode:
        detail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ['no details']
        if 'authentication' in detail[0].lower() or 'access denied' in detail[0].lower():
            raise ValueError('The server refused this action. Install the ESP server-control rule '
                             '(deploy/esp-server-control.rules) to allow it.')
        raise ValueError(f'{spec[1]} could not be {verb}ed: {detail[0][:200]}')
    return f'{spec[1]} {"restart" if verb == "restart" else "start"} requested. Status refreshes in a few seconds.'


def polkit_rule(user):
    """polkit rule granting the workspace service user exactly the unit/verb pairs above, nothing else."""
    import json
    import re
    if not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', user):
        raise ValueError('Use the workspace service user name.')
    allowed = {unit: list(actions) for unit, *_, actions in UNITS if actions}
    return ('// Generated by esp-suite/server_control.py. Lets the ESP admin center start or restart only these units.\n'
            'polkit.addRule(function (action, subject) {\n'
            '    if (action.id != "org.freedesktop.systemd1.manage-units" || subject.user != ' + json.dumps(user) + ') {\n'
            '        return polkit.Result.NOT_HANDLED;\n'
            '    }\n'
            '    var allowed = ' + json.dumps(allowed, indent=8, sort_keys=True).replace('\n}', '\n    }') + ';\n'
            '    var verbs = allowed[action.lookup("unit")];\n'
            '    return verbs && verbs.indexOf(action.lookup("verb")) >= 0 ? polkit.Result.YES : polkit.Result.NOT_HANDLED;\n'
            '});\n')


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 3 or sys.argv[1] != '--polkit':
        raise SystemExit('Usage: python3 server_control.py --polkit WORKSPACE_SERVICE_USER')
    sys.stdout.write(polkit_rule(sys.argv[2]))
