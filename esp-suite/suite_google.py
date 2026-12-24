"""Google identity is an optional first factor for customer accounts."""

import os
import hmac
import re
import secrets
import time

from views import BRAND_MARK, BRAND_WORD, esc, icon


def verify(credential, client_id):
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import verify_oauth2_token
    transport = Request()
    def fetch_certificates(url, **kwargs):
        if url != 'https://www.googleapis.com/oauth2/v1/certs':
            raise ValueError('Unexpected Google certificate endpoint.')
        port = int(os.environ.get('ESP_GOOGLE_CERT_PORT', '443'))
        if not 1 <= port <= 65535:
            raise ValueError('Invalid verification TLS port.')
        kwargs.setdefault('timeout', 8)
        return transport(f'https://www.googleapis.com:{port}/oauth2/v1/certs', **kwargs)
    try:
        return verify_oauth2_token(credential, fetch_certificates, audience=client_id)
    except (ValueError, GoogleAuthError) as error:
        raise ValueError('Google sign-in could not be verified. Try again.') from error


class GoogleSignIn:
    def __init__(self, client_id, verifier=verify):
        if not re.fullmatch(r'[A-Za-z0-9.-]+\.apps\.googleusercontent\.com', client_id):
            raise ValueError('Configure a Google Web client ID.')
        self.client_id = client_id
        self.verifier = verifier
        self.pending = {}

    def issue(self, data):
        now = time.monotonic()
        self.pending = {key: entry for key,entry in self.pending.items() if entry[0] > now}
        if len(self.pending) >= 500:
            raise ValueError('Sign-in is busy. Try again in a few minutes.')
        key = secrets.token_urlsafe(32)
        self.pending[key] = (now + 600, data)
        return key

    def get(self, key):
        expiry, data = self.pending.get(key, (0, {}))
        return data if expiry > time.monotonic() else {}

    def identify(self, key, credential):
        nonce = self.get(key).get('nonce')
        if not nonce or not credential or len(credential) > 12000:
            raise ValueError('Restart Google sign-in.')
        self.pending.pop(key, None)
        claims = self.verifier(credential, self.client_id)
        actual = claims.get('nonce')
        if (claims.get('iss') not in ('accounts.google.com','https://accounts.google.com')
                or claims.get('aud') != self.client_id or not isinstance(actual,str) or not actual.isascii() or not hmac.compare_digest(nonce, actual)
                or claims.get('email_verified') is not True or not re.fullmatch(r'[\x21-\x7e]{1,255}', claims.get('sub',''))):
            raise ValueError('Google could not confirm this identity.')
        return {'sub': claims['sub'], 'email': claims['email'].strip().lower(),
                'first_name': claims.get('given_name',''), 'last_name': claims.get('family_name',''),
                'authoritative': bool(claims.get('hd')) or claims['email'].lower().endswith('@gmail.com')}

    def page(self, nonce):
        return f"""<section class="login panel account-picker" aria-labelledby="account-picker-title">
<header><div class="account-brand">{BRAND_MARK}<span class="workspace-name">{BRAND_WORD}<small>Workspace</small></span></div>
<h1 id="account-picker-title">Continue with Google</h1>
<p>Choose the Google account you use for your workspace.</p></header>
<div id="google-auth" data-client="{esc(self.client_id)}" data-nonce="{esc(nonce)}"></div>
<p id="google-load-status" role="status" hidden></p>
<noscript>Enable JavaScript to continue with Google, or use email below.</noscript>
<form hidden id="google-response" method="post" action="/auth/google"><input type="hidden" name="credential"></form>
<div class="auth-divider" aria-hidden="true">or</div>
<a class="button account-email" href="/signup">{icon('mail')}Use email instead</a></section>"""
