"""Razorpay hosted subscription checkout with explicit test and live key separation."""

from base64 import b64encode
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import hmac
import json
import os
import re
from urllib.parse import urlsplit


PLAN_ID = re.compile(r'plan_[A-Za-z0-9]{6,40}')
SUBSCRIPTION_ID = re.compile(r'sub_[A-Za-z0-9]{6,40}')
PAYMENT_ID = re.compile(r'pay_[A-Za-z0-9]{6,40}')
EVENT_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')
ACCOUNT_ID = re.compile(r'acc_[A-Za-z0-9]{6,40}')
INVOICE_ID = re.compile(r'inv_[A-Za-z0-9]{6,40}')


class ProviderError(ValueError):
    def __init__(self, message, *, rejected=False):
        super().__init__(message)
        self.rejected = rejected


class RazorpayProvider:
    def __init__(self, key, secret, webhook_secret, mapping, *, account_id='', previous_webhook_secret=''):
        if not re.fullmatch(self.key_pattern, key):
            raise ValueError('Configure a Razorpay key matching the selected billing mode.')
        if not secret or len(webhook_secret) < 16:
            raise ValueError('Configure the API secret and a separate webhook secret of at least 16 characters.')
        if hmac.compare_digest(secret.encode(), webhook_secret.encode()):
            raise ValueError('Use a webhook secret distinct from the API secret.')
        if account_id and not ACCOUNT_ID.fullmatch(account_id):
            raise ValueError('Provide the exact Razorpay merchant account ID.')
        if previous_webhook_secret and (len(previous_webhook_secret) < 16 or
                previous_webhook_secret in {secret, webhook_secret}):
            raise ValueError('The previous webhook secret must be separate from the current secrets.')
        if (not isinstance(mapping, dict) or (not mapping and self.mode != 'razorpay-live') or
                any(not re.fullmatch(r'[a-z0-9-]{3,33}\.(monthly|annual)', key)
                    or not isinstance(value, str) or not PLAN_ID.fullmatch(value)
                    for key, value in mapping.items())):
            raise ValueError('Provide an INR plan ID for each enabled plan and cadence.')
        self.authorization = 'Basic ' + b64encode(f'{key}:{secret}'.encode()).decode()
        self.webhook_secrets = tuple(value.encode() for value in (webhook_secret, previous_webhook_secret) if value)
        self.api_port = int(os.environ.get('ESP_RAZORPAY_API_PORT','443'))
        if not 1 <= self.api_port <= 65535:
            raise ValueError('Invalid payment gateway TLS port.')
        self.account_id = account_id
        self.mapping = mapping

    def request(self, method, route, data=None):
        headers = {'Authorization': self.authorization, 'Accept': 'application/json'}
        body = None
        if data is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(data)
        try:
            with closing(HTTPSConnection('api.razorpay.com', port=self.api_port, timeout=8)) as client:
                client.request(method, '/v1' + route, body, headers)
                with client.getresponse() as response:
                    if response.status not in (200, 201):
                        raise ProviderError('Razorpay could not process the request.',
                                            rejected=response.status in {400, 401, 403, 404, 422})
                    result = json.loads(response.read(65536))
        except (OSError, HTTPException, UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise ProviderError('Razorpay did not return a usable response.') from error
        if not isinstance(result, dict):
            raise ProviderError('Razorpay returned an unexpected response.')
        return result

    def checked_plan(self, plan, cadence, amount, *, ident=None):
        ident = ident or self.mapping.get(f'{plan}.{cadence}')
        if not ident:
            raise ValueError('Checkout is unavailable for this plan and billing interval.')
        item = self.request('GET', '/plans/' + ident)
        expected = 'monthly' if cadence == 'monthly' else 'yearly'
        price = item.get('item')
        if (item.get('id') != ident or item.get('period') != expected or item.get('interval') != 1
                or not isinstance(price, dict) or price.get('currency') != 'INR' or price.get('amount') != amount):
            raise ValueError('The Razorpay plan price, currency or interval does not match the catalog.')
        return ident

    def create(self, plan, reference, cadence, expires_at):
        return self.request('POST', '/subscriptions', {
            'plan_id': plan, 'quantity': 1, 'total_count': 12 if cadence == 'monthly' else 1,
            'customer_notify': False, 'expire_by': expires_at, 'notes': {'esp_reference': reference},
        })

    def read(self, ident):
        if not SUBSCRIPTION_ID.fullmatch(ident):
            raise ValueError('Enter a valid Razorpay subscription ID.')
        return self.request('GET', '/subscriptions/' + ident)

    def cancel(self, ident, *, at_end):
        if not SUBSCRIPTION_ID.fullmatch(ident):
            raise ValueError('Enter a valid Razorpay subscription ID.')
        return self.request('POST', '/subscriptions/' + ident + '/cancel', {'cancel_at_cycle_end': int(at_end)})

    def payment(self, ident):
        if not PAYMENT_ID.fullmatch(ident):
            raise ValueError('Invalid Razorpay payment ID.')
        return self.request('GET', '/payments/' + ident)

    def subscription_invoice(self, subscription, payment):
        if not SUBSCRIPTION_ID.fullmatch(subscription) or not PAYMENT_ID.fullmatch(payment):
            raise ValueError('Invalid subscription invoice reference.')
        result = self.request('GET', '/invoices?subscription_id=' + subscription + '&payment_id=' + payment)
        items = result.get('items', [])
        if not isinstance(items, list):
            raise ProviderError('The Razorpay invoice search returned an unexpected response.')
        matches = [item for item in items if isinstance(item, dict) and item.get('payment_id') == payment]
        if not matches:
            raise ProviderError('The matching subscription invoice is not available yet.')
        if len(matches) != 1 or not isinstance(matches[0].get('id'), str) or not INVOICE_ID.fullmatch(matches[0]['id']):
            raise ValueError('The payment has an ambiguous subscription invoice.')
        return matches[0]

    def signed(self, raw, signature):
        if not re.fullmatch(r'[a-f0-9]{64}', signature):
            return False
        return any(hmac.compare_digest(hmac.new(key, raw, sha256).hexdigest(), signature)
                   for key in self.webhook_secrets)


class RazorpayTest(RazorpayProvider):
    mode = 'razorpay-test'
    key_pattern = r'rzp_test_[A-Za-z0-9]{6,80}'


class RazorpayLive(RazorpayProvider):
    mode = 'razorpay-live'
    key_pattern = r'rzp_live_[A-Za-z0-9]{6,80}'

    def __init__(self, *args, account_id='', **kwargs):
        if not ACCOUNT_ID.fullmatch(account_id):
            raise ValueError('Live billing requires a pinned Razorpay merchant account ID.')
        super().__init__(*args, account_id=account_id, **kwargs)


def checkout_url(value):
    if not isinstance(value, str):
        return ''
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ''
    if (parsed.scheme == 'https' and parsed.netloc in {'rzp.io', 'rzp.link'}
            and re.fullmatch(r'/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+', parsed.path)
            and not parsed.query and not parsed.fragment):
        return value
    return ''
