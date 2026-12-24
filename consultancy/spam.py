import hashlib
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.signing import BadSignature, SignatureExpired, Signer

FORM_SIGNER = Signer(salt="consultancy-public-form")


def generate_form_token() -> str:
    """Create a signed token embedding issuance timestamp and random nonce."""
    payload = f"{int(time.time())}:{uuid.uuid4().hex[:12]}"
    return FORM_SIGNER.sign(payload)


def verify_form_token(token: str) -> None:
    """Verify signed form token integrity, age, and minimum human fill time."""
    if not token:
        raise ValidationError("Security verification token missing. Please reload and try again.")
    try:
        raw = FORM_SIGNER.unsign(token)
        issued_str, _nonce = raw.split(":", 1)
        issued_at = int(issued_str)
    except (BadSignature, SignatureExpired, ValueError) as exc:
        raise ValidationError("Form session expired or invalid. Please reload and try again.") from exc

    now = int(time.time())
    age = now - issued_at
    max_age = getattr(settings, "FORM_MAX_SUBMIT_SECONDS", 6 * 60 * 60)
    min_age = getattr(settings, "FORM_MIN_SUBMIT_SECONDS", 2)

    if age > max_age or age < 0:
        raise ValidationError("Form session expired. Please reload the page and submit again.")
    if age < min_age:
        raise ValidationError("Please take a moment to review your details before submitting.")


def get_client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def is_rate_limited(request, scope: str, limit: int = 8, window_seconds: int = 300) -> bool:
    """Simple cache-backed fixed-window rate limiter per IP and form scope."""
    ip = get_client_ip(request)
    ip_hash = hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]
    cache_key = f"rl:{scope}:{ip_hash}"
    count = cache.get(cache_key)
    if count is None:
        cache.set(cache_key, 1, timeout=window_seconds)
        return False
    if count >= limit:
        return True
    try:
        cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, count + 1, timeout=window_seconds)
    return False
