"""Header and form contract from the accepted V1.8 one-click endpoint."""
from email import policy
from email.parser import BytesParser
import re
from urllib.parse import parse_qsl, urlsplit

TOKEN = r"[A-Za-z0-9_-]{43}"
ROUTE = re.compile(r"/unsubscribe/(" + TOKEN + r")")
VALUE = ("List-Unsubscribe", "One-Click")
MAX_BODY = 4096


def unsubscribe_headers(base, token):
    parsed = urlsplit(base)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or not re.fullmatch(r"[A-Za-z0-9.:-]+", parsed.netloc)
            or not re.fullmatch(TOKEN, token)):
        raise ValueError("Invalid unsubscribe origin or token")
    return {
        "List-Unsubscribe": f"<https://{parsed.netloc}/unsubscribe/{token}>",
        "List-Unsubscribe-Post": "=".join(VALUE),
    }


def parse_form(content_type, body):
    if not 0 < len(body) <= MAX_BODY or "\r" in content_type or "\n" in content_type:
        raise ValueError("Invalid unsubscribe form")
    if content_type == "application/x-www-form-urlencoded":
        return parse_qsl(body.decode("ascii"), strict_parsing=True, keep_blank_values=True,
                         max_num_fields=1) == [VALUE]
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body)
    if message.get_content_type() != "multipart/form-data" or not message.is_multipart() or message.defects:
        return False
    parts = list(message.iter_parts())
    if len(parts) != 1:
        return False
    part = parts[0]
    return (
        part.get_content_disposition() == "form-data"
        and part.get_param("name", header="Content-Disposition") == VALUE[0]
        and part.get_filename() is None
        and part["Content-Transfer-Encoding"] is None
        and not part.defects
        and part.get_payload(decode=True) == VALUE[1].encode()
    )
