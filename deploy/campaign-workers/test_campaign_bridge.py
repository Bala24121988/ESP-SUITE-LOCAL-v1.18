"""Offline regression for the campaign bridge: one bad message must not block a tenant, and an unreachable
transport edge must stop the pass with a clear reason instead of a silent failure."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import socket
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / 'esp-suite'),
                str(Path(__file__).resolve().parents[2] / 'esp-suite' / 'core')]
# campaign_bridge puts the installed worker directory first on sys.path when imported. Load the checkout's
# copies first so these tests check the files about to be installed, not the ones already on the host.
import workspace_broker  # noqa: F401
import campaign_bridge_launcher  # noqa: F401
import campaign_bridge as bridge
assert Path(bridge.broker.__file__).resolve().parents[1] == Path(__file__).resolve().parents[2], bridge.broker.__file__

IDS = ['0' * 31 + str(index) for index in range(1, 4)]


def ledger():
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.executescript('''CREATE TABLE v18_submissions (id TEXT, sender TEXT, recipient TEXT, tenant TEXT, content_hash TEXT, state TEXT);
                        CREATE TABLE customer_campaign_recipients (tenant TEXT, submission TEXT);''')
    for ident in IDS:
        db.execute("INSERT INTO v18_submissions VALUES (?,'news@example.com','reader@example.net','org-a','h','reserved')", (ident,))
        db.execute("INSERT INTO customer_campaign_recipients VALUES ('org-a',?)", (ident,))
    return db


class Unclosable:
    """closing() calls close(); keep the in-memory ledger alive across the pass."""
    def __init__(self, db):
        self.db = db

    def execute(self, *args):
        return self.db.execute(*args)

    def close(self):
        pass


class BridgePass(unittest.TestCase):
    def setUp(self):
        workspace = Unclosable(ledger())
        transport = Unclosable(sqlite3.connect(':memory:'))
        transport.execute('CREATE TABLE v18_submissions (id TEXT)')
        self.patches = [patch.object(bridge.broker, 'readonly',
                                     lambda path: transport if path.name == 'policy.sqlite' else workspace),
                        patch.object(bridge.broker.admin, 'authenticate', lambda *args: {'tenant': 'org-a'}),
                        patch.object(bridge.broker, 'sync_receipt', lambda *args: 'no confirmed receipt'),
                        patch.object(bridge.campaign_policy, 'eligible', lambda *args: True)]
        for item in self.patches:
            item.start()
        self.addCleanup(lambda: [item.stop() for item in self.patches])

    def test_bad_message_is_skipped_and_the_rest_are_admitted(self):
        admitted = []

        def admit(workspace, policy, tenant, ident, key):
            if ident == IDS[0]:
                raise ValueError('Stored message digest does not match.')
            admitted.append(ident)
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as stop:
            bridge.run('org-a', 'key', admit=admit)
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(admitted, IDS[1:])
        self.assertIn('skipped ' + IDS[0][:12] + ': Stored message digest does not match.', errors.getvalue())
        self.assertIn('2 admitted, 1 skipped', errors.getvalue())
        self.assertNotIn('key', errors.getvalue().replace('org-a', ''))

    def test_unreachable_edge_stops_the_pass_once(self):
        calls = []

        def admit(*args):
            calls.append(args[3])
            raise socket.timeout('timed out')
        with self.assertRaises(bridge.EdgeUnavailable) as stop:
            bridge.run('org-a', 'key', admit=admit)
        self.assertEqual(calls, IDS[:1])
        self.assertIn('timed out', str(stop.exception))

    def test_busy_transport_defers_the_pass_without_skipping(self):
        calls = []

        def admit(*args):
            calls.append(args[3])
            raise bridge.broker.TransportDeferred('HTTP 503: Admission or scanner unavailable')
        with self.assertRaises(bridge.Deferred) as stop:
            bridge.run('org-a', 'key', admit=admit)
        self.assertEqual(calls, IDS[:1])
        self.assertIn('scanner unavailable', str(stop.exception))

    def test_clean_pass_exits_normally(self):
        admitted = []
        with redirect_stderr(StringIO()):
            bridge.run('org-a', 'key', admit=lambda *args: admitted.append(args[3]))
        self.assertEqual(admitted, IDS)


class EdgeReplies(unittest.TestCase):
    """edge_request maps transport-wide replies to a deferral and message replies to a per-message error."""

    def reply(self, status, body):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import threading

        class Edge(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        server = HTTPServer(('127.0.0.1', 0), Edge)
        threading.Thread(target=server.handle_request, daemon=True).start()
        real = bridge.broker.HTTPConnection
        with patch.object(bridge.broker, 'HTTPConnection', lambda host, port, timeout: real(host, server.server_port, timeout=timeout)):
            try:
                bridge.broker.edge_request('key', {'id': IDS[0]})
            finally:
                server.server_close()

    def test_scanner_unavailable_is_deferred(self):
        with self.assertRaises(bridge.broker.TransportDeferred) as error:
            self.reply(503, b'{"error":"Admission or scanner unavailable"}')
        self.assertEqual(str(error.exception), 'HTTP 503: Admission or scanner unavailable')

    def test_message_rejection_names_the_reason(self):
        with self.assertRaises(ValueError) as error:
            self.reply(422, b'{"error":"Recipient suppressed <script>"}')
        self.assertIn('HTTP 422 (Recipient suppressed script)', str(error.exception))

    def test_wait_covers_a_cold_virus_scan(self):
        self.assertGreaterEqual(bridge.broker.EDGE_TIMEOUT, 90)


class LauncherRelay(unittest.TestCase):
    def test_bridge_output_reaches_the_journal(self):
        import campaign_bridge_launcher as launcher
        errors = StringIO()
        with redirect_stderr(errors):
            code = launcher.relay([sys.executable, '-c', 'import sys; print("skipped abc: reason", file=sys.stderr); sys.exit(3)'])
        self.assertEqual(code, 3)
        self.assertIn('skipped abc: reason', errors.getvalue())
        self.assertIn('deferred', launcher.EXIT_MEANINGS[3])


if __name__ == '__main__':
    unittest.main()
