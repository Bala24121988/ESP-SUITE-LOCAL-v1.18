"""Correlate a signed Postal delivery failure with a V1.8 reservation."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import re
import sys
import subprocess
import tempfile

import admission
import compliance

OPENSSL = "openssl.exe" if sys.platform == "win32" else "/usr/bin/openssl"
PERMANENT_RECIPIENT_FAILURE = re.compile(r"550[ -]5\.1\.1(?:[ \t][^\r\n]{1,1000})?")


def authenticate_event(raw, signature, key_id, expected_key_id, public_key):
    if (not isinstance(raw, bytes) or not 0 < len(raw) <= 65536
            or not isinstance(signature, str) or not 0 < len(signature) <= 8192
            or not isinstance(key_id, str) or not key_id.isascii()
            or not hmac.compare_digest(key_id, expected_key_id)):
        raise PermissionError("Postal event authentication failed")
    try:
        with tempfile.TemporaryDirectory(prefix="esp-postal-signature-") as temp:
            detached = Path(temp) / "signature"
            detached.write_bytes(base64.b64decode(signature, validate=True))
            checked = subprocess.run(
                [OPENSSL, "dgst", "-sha256", "-verify", str(public_key), "-signature", str(detached)],
                input=raw, capture_output=True, timeout=5, check=False,
            )
        if checked.returncode != 0:
            raise PermissionError("Postal event authentication failed")
    except (ValueError, OSError, subprocess.TimeoutExpired):
        raise PermissionError("Postal event authentication failed") from None

    event = json.loads(raw)
    if not isinstance(event, dict):
        raise ValueError("Invalid Postal event")
    return event


def ingest(db, raw, signature, key_id, expected_key_id, public_key):
    event = authenticate_event(raw, signature, key_id, expected_key_id, public_key)
    if event.get("event") != "MessageDeliveryFailed":
        return {"status": "ignored"}
    payload = event["payload"]
    output = payload.get("output")
    if payload.get("status") != "HardFail" or not isinstance(output, str):
        return {"status": "ignored"}
    if not PERMANENT_RECIPIENT_FAILURE.fullmatch(output.strip()):
        return {"status": "ignored"}
    message = payload["message"]
    mid, token = str(message["id"]), message["token"]
    if (message.get("direction") != "outgoing" or not re.fullmatch(r"[0-9]{1,20}", mid)
            or not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", token)):
        raise ValueError("Invalid Postal event correlation")
    sender = admission.mailbox(message["from"])
    recipient = admission.mailbox(message["to"])
    matched = db.execute("""
        SELECT tenant FROM v18_submissions
        WHERE postal_id=? AND postal_token=? AND sender=? AND recipient=?
          AND state IN ('accepted','delivered','failed')
    """, (mid, token, sender, recipient)).fetchall()
    if len(matched) != 1:
        raise ValueError("Unmatched Postal event")
    event_id = hashlib.sha256(json.dumps([mid, token, sender, recipient],
                                         separators=(",", ":")).encode()).hexdigest()
    return compliance.complaint(db, matched[0]["tenant"], event_id, recipient, "permanent_recipient_failure")
