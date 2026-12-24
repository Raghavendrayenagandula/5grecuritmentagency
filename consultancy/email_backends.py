import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

BREVO_EMAIL_API_URL = "https://api.brevo.com/v3/smtp/email"


def _format_recipient(address: str) -> dict:
    name, email = parseaddr(address)
    entry = {"email": email or address.strip()}
    if name:
        entry["name"] = name
    return entry


class BrevoEmailBackend(BaseEmailBackend):
    """Django email backend that sends transactional emails via Brevo HTTPS API v3."""

    def __init__(self, fail_silently=False, api_key=None, timeout=15, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = (api_key if api_key is not None else getattr(settings, "BREVO_API_KEY", "")).strip()
        self.sender_name = getattr(settings, "BREVO_SENDER_NAME", "5G RECRUITMENT AGENCY").strip()
        self.timeout = timeout

    def _build_payload(self, message) -> dict:
        from_raw = message.from_email or settings.DEFAULT_FROM_EMAIL
        parsed_name, parsed_email = parseaddr(from_raw)
        sender_email = (parsed_email or from_raw).strip()
        sender = {"email": sender_email}
        sender_name = parsed_name or self.sender_name
        if sender_name:
            sender["name"] = sender_name

        payload = {
            "sender": sender,
            "to": [_format_recipient(addr) for addr in message.to],
            "subject": message.subject,
        }

        if message.cc:
            payload["cc"] = [_format_recipient(addr) for addr in message.cc]
        if message.bcc:
            payload["bcc"] = [_format_recipient(addr) for addr in message.bcc]
        if message.reply_to:
            payload["replyTo"] = _format_recipient(message.reply_to[0])

        html_content = None
        if getattr(message, "alternatives", None):
            for content, mimetype in message.alternatives:
                if mimetype == "text/html":
                    html_content = content
                    break

        if getattr(message, "content_subtype", "plain") == "html":
            payload["htmlContent"] = message.body
        else:
            payload["textContent"] = message.body
            if html_content:
                payload["htmlContent"] = html_content

        return payload

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        if not self.api_key:
            error = ImproperlyConfigured("BREVO_API_KEY is not configured.")
            if self.fail_silently:
                logger.error("Brevo email send skipped: %s", error)
                return 0
            raise error

        sent_count = 0
        for message in email_messages:
            if not message.to:
                continue
            payload = self._build_payload(message)
            data = json.dumps(payload).encode("utf-8")
            request = urllib.request.Request(
                BREVO_EMAIL_API_URL,
                data=data,
                method="POST",
                headers={
                    "accept": "application/json",
                    "content-type": "application/json",
                    "api-key": self.api_key,
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    status = response.getcode()
                    if 200 <= status < 300:
                        sent_count += 1
                        logger.info("Brevo email sent successfully (status=%s).", status)
                    else:
                        body = response.read().decode("utf-8", errors="replace")
                        raise RuntimeError(f"Brevo API returned unexpected status {status}: {body}")
            except urllib.error.HTTPError as exc:
                error_body = exc.read().decode("utf-8", errors="replace")
                logger.error("Brevo API HTTP error (status=%s): %s", exc.code, error_body)
                if not self.fail_silently:
                    raise RuntimeError(f"Brevo API error ({exc.code}): {error_body}") from exc
            except Exception as exc:
                logger.exception("Brevo email send failed: %s", exc)
                if not self.fail_silently:
                    raise

        return sent_count
