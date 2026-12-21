"""Credential redaction for provider requests, responses, errors and diagnostic output.

Pure and import-light. A provider key must never reach a log line, an exception message, a
stored payload, a receipt or a URL that is persisted. Three layers apply, in this order:

1. exact values: every registered secret (and its URL-encoded form) is replaced wherever it occurs;
2. shape: URL query parameters, ``Authorization``/``Bearer`` values and the sentence forms a provider
   uses to echo a key back ("We have detected your API key as ...") are replaced even when the value
   was not registered, so an echoed key from a *different* run or a typo'd variable is still masked;
3. structure: mapping keys that name a credential have their whole value replaced.

A :class:`SecretValue` wraps a key so that ``str``, ``repr``, ``format`` and logging never show it;
only an explicit :meth:`SecretValue.reveal` returns the value (used once, to build the request).
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable, Mapping
from typing import Any, Final
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

REDACTED: Final = "[REDACTED]"
#: Exact-value masking never applies to a secret shorter than this (it would mask ordinary words).
MIN_SECRET_LENGTH: Final = 8

SENSITIVE_NAMES: Final = frozenset({
    "apikey", "api_key", "api-key", "key", "token", "access_token", "access-token", "secret",
    "client_secret", "password", "passwd", "authorization", "x-api-key", "x_api_key",
})

_QUERY = re.compile(
    r"(?i)([?&;](?:apikey|api_key|api-key|key|token|access_token|secret|password)=)[^&#\s\"'<>]*")
_JSON_PAIR = re.compile(
    r"(?i)(\"(?:apikey|api_key|api-key|key|token|access_token|secret|client_secret|password|authorization)\"\s*:\s*\")[^\"]*")
_BEARER = re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=\-]{6,}")
_HEADER = re.compile(r"(?i)\b(authorization|x-api-key|apikey)\s*[:=]\s*[^\s,;\"']+")
_ECHO = re.compile(
    r"(?i)\b(api[ _-]?key|access[ _-]?token|secret|password)(\s*(?:as|is|=|:)\s*)[\"']?[A-Za-z0-9._~+/=\-]{6,}[\"']?")


class SecretConfigurationError(ValueError):
    """A required credential is not configured. The message never carries a value."""


class SecretValue:
    """A credential whose string forms are always masked."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise SecretConfigurationError("secret_value_empty")
        object.__setattr__(self, "_value", value.strip())

    @classmethod
    def from_env(cls, name: str, environ: Mapping[str, str] | None = None) -> SecretValue:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", name):
            raise SecretConfigurationError("secret_env_name_invalid")
        source = os.environ if environ is None else environ
        value = source.get(name, "")
        if not value.strip():
            raise SecretConfigurationError(f"secret_not_configured:{name}")
        return cls(value)

    def reveal(self) -> str:
        return str(object.__getattribute__(self, "_value"))

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("secret_value_is_immutable")

    def __repr__(self) -> str:
        return f"SecretValue({REDACTED})"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return REDACTED

    def __reduce__(self) -> Any:
        raise TypeError("secret_value_is_not_serialisable")

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SecretValue) and self.reveal() == other.reveal()

    def __hash__(self) -> int:
        return hash(("SecretValue", len(self.reveal())))


def _values(secrets: Iterable[SecretValue | str]) -> list[str]:
    found: set[str] = set()
    for secret in secrets:
        raw = secret.reveal() if isinstance(secret, SecretValue) else str(secret)
        if len(raw) >= MIN_SECRET_LENGTH:
            found.add(raw)
            found.add(quote(raw, safe=""))
    # Longest first so a value that contains another is masked whole.
    return sorted(found, key=len, reverse=True)


def redact_text(text: object, secrets: Iterable[SecretValue | str] = ()) -> str:
    """``text`` with every registered secret and every credential-shaped fragment masked."""
    out = text if isinstance(text, str) else str(text)
    for value in _values(secrets):
        out = out.replace(value, REDACTED)
    out = _QUERY.sub(lambda m: m.group(1) + REDACTED, out)
    out = _JSON_PAIR.sub(lambda m: m.group(1) + REDACTED, out)
    out = _BEARER.sub(lambda m: f"{m.group(1)} {REDACTED}", out)
    out = _HEADER.sub(lambda m: f"{m.group(1)}: {REDACTED}", out)
    return _ECHO.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", out)


def redact_url(url: str, secrets: Iterable[SecretValue | str] = ()) -> str:
    """``url`` with credential query parameters, userinfo and any registered secret masked."""
    try:
        parts = urlsplit(url)
        query = [
            (k, REDACTED if k.lower() in SENSITIVE_NAMES else v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
        ]
        host = parts.hostname or ""
        netloc = host + (f":{parts.port}" if parts.port else "")
        rebuilt = urlunsplit((parts.scheme, netloc, parts.path, urlencode(query, safe="[]"), ""))
    except ValueError:
        rebuilt = url
    return redact_text(rebuilt, secrets)


def redact_value(value: Any, secrets: Iterable[SecretValue | str] = (), *, _key: str = "") -> Any:
    """Recursively redact a JSON-like structure; a credential-named key loses its whole value."""
    secrets = tuple(secrets)
    if _key.lower() in SENSITIVE_NAMES:
        return REDACTED
    if isinstance(value, SecretValue):
        return REDACTED
    if isinstance(value, Mapping):
        return {str(k): redact_value(v, secrets, _key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(v, secrets) for v in value]
    if isinstance(value, str):
        return redact_text(value, secrets)
    return value


def contains_secret(data: str | bytes, secrets: Iterable[SecretValue | str]) -> bool:
    """True if any registered secret (raw or URL-encoded) occurs in ``data``."""
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    return any(value in text for value in _values(secrets))


class RedactingFilter(logging.Filter):
    """Logging filter: masks the formatted message and every argument of every record."""

    def __init__(self, secrets: Iterable[SecretValue | str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(secrets)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(record.getMessage(), self._secrets)
        record.args = ()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        record.exc_info = None
        record.stack_info = redact_text(record.stack_info, self._secrets) if record.stack_info else None
        if record.exc_text:
            record.exc_text = redact_text(record.exc_text, self._secrets)
        return True


__all__ = [
    "MIN_SECRET_LENGTH", "REDACTED", "RedactingFilter", "SecretConfigurationError", "SecretValue",
    "contains_secret", "redact_text", "redact_url", "redact_value",
]
