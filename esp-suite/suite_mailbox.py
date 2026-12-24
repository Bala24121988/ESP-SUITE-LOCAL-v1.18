"""Short-lived proof of mailbox access for hosted public workspace registration."""

from collections import deque
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from hashlib import sha256
import secrets
import smtplib
import ssl
from threading import Lock
import time

from suite_pilot import work_email


class MailboxVerification:
    lifetime = 600
    send_limit = 20

    def __init__(self, deliver, clock=time.monotonic):
        self.deliver = deliver
        self.clock = clock
        self.pending = {}
        self.sends = deque()
        self.lock = Lock()

    def request(self, email):
        email = work_email(email)
        with self.lock:
            now = self.clock()
            self.pending = {key: item for key, item in self.pending.items() if item[0] > now}
            while self.sends and self.sends[0] <= now - self.lifetime:
                self.sends.popleft()
            if email in self.pending:
                return
            if len(self.sends) >= self.send_limit:
                raise ValueError('Verification requests are busy. Try again in ten minutes.')
            code = secrets.token_hex(16)
            entry = (now + self.lifetime, sha256(code.encode()).digest())
            self.sends.append(now)
            self.pending[email] = entry
        try:
            self.deliver(email, code)
        except (OSError, smtplib.SMTPException):
            with self.lock:
                if self.pending.get(email) == entry:
                    del self.pending[email]
            raise ValueError('Verification email is temporarily unavailable. Try again later.') from None

    def check(self, email, code):
        with self.lock:
            entry = self.pending.get(work_email(email))
            if (entry is None or entry[0] <= self.clock() or len(code) != 32
                    or not secrets.compare_digest(entry[1], sha256(code.encode()).digest())):
                raise ValueError('Enter the current verification code sent to this email address.')

    def consume(self, email):
        with self.lock:
            self.pending.pop(work_email(email), None)


def configured(env):
    host, sender, username, password = (env.get('ESP_SIGNUP_SMTP_' + key, '')
                                        for key in ('HOST', 'FROM', 'USER', 'PASSWORD'))
    if not all((host, sender, username, password)):
        raise ValueError('Hosted open signup requires verification SMTP host, sender, username and password.')
    sender = work_email(sender)
    try:
        port = int(env.get('ESP_SIGNUP_SMTP_PORT', '465'))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise ValueError('Choose a valid verification SMTP port.') from None

    def deliver(email, code):
        message = EmailMessage()
        message['To'], message['From'] = email, sender
        message['Subject'] = 'Verify your email for workspace signup'
        message['Date'] = formatdate(usegmt=True)
        message['Message-ID'] = make_msgid(domain=sender.rsplit('@', 1)[-1])
        message.set_content(f'Enter this code on the workspace signup page within ten minutes:\n\n{code}\n')
        with smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context()) as smtp:
            smtp.login(username, password)
            smtp.send_message(message, from_addr=sender, to_addrs=[email])

    return MailboxVerification(deliver)
