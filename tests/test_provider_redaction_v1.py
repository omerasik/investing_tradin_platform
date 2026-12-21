"""Credential redaction regression tests. Every key here is synthetic."""

import logging
import pickle
import unittest

from trade_platform.provider_redaction_v1 import (
    REDACTED,
    RedactingFilter,
    SecretConfigurationError,
    SecretValue,
    contains_secret,
    redact_text,
    redact_url,
    redact_value,
)

KEY = "SYNTHETICKEY0123456789"  # pragma: allowlist secret
OTHER = "DIFFERENTKEYABCDEF99"  # pragma: allowlist secret


class SecretValueTests(unittest.TestCase):
    def test_every_string_form_is_masked(self) -> None:
        secret = SecretValue(KEY)
        for rendered in (str(secret), repr(secret), f"{secret}", f"{secret!r}", "%s" % secret, format(secret, ">40")):  # noqa: UP031
            self.assertNotIn(KEY, rendered)
        self.assertNotIn(KEY, repr({"k": secret}))
        self.assertEqual(secret.reveal(), KEY)

    def test_not_serialisable_not_mutable(self) -> None:
        secret = SecretValue(KEY)
        with self.assertRaises(TypeError):
            pickle.dumps(secret)
        with self.assertRaises(AttributeError):
            secret.extra = "x"  # type: ignore[attr-defined]

    def test_from_env_never_echoes_a_value(self) -> None:
        with self.assertRaises(SecretConfigurationError) as ctx:
            SecretValue.from_env("ALPHAVANTAGE_API_KEY", {})
        self.assertIn("ALPHAVANTAGE_API_KEY", str(ctx.exception))
        with self.assertRaises(SecretConfigurationError) as ctx:
            SecretValue.from_env("not a name " + KEY, {})
        self.assertNotIn(KEY, str(ctx.exception))
        self.assertEqual(SecretValue.from_env("ALPHAVANTAGE_API_KEY", {"ALPHAVANTAGE_API_KEY": f" {KEY} "}).reveal(), KEY)


class RedactTextTests(unittest.TestCase):
    def test_registered_secret_raw_and_url_encoded(self) -> None:
        encoded = "A B/C+D=E&F"  # pragma: allowlist secret
        secret = SecretValue(encoded)
        out = redact_text(f"raw {encoded} enc A%20B%2FC%2BD%3DE%26F end", [secret])
        self.assertNotIn(encoded, out)
        self.assertNotIn("A%20B%2FC%2BD%3DE%26F", out)

    def test_provider_echo_sentence_with_an_unregistered_key(self) -> None:
        msg = f"We have detected your API key as {OTHER} and our standard API rate limit is 25 requests per day."
        out = redact_text(msg)
        self.assertNotIn(OTHER, out)
        self.assertIn("25 requests per day", out)

    def test_url_header_and_bearer_shapes(self) -> None:
        for text in (
            f"GET https://x.example/q?function=A&apikey={OTHER}&symbol=B",
            f"https://x.example/q?symbol=B&api_key={OTHER}#frag",
            f"Authorization: Bearer {OTHER}",
            f"x-api-key: {OTHER}",
            f'{{"token": "{OTHER}"}}',
            f"password={OTHER}",
        ):
            self.assertNotIn(OTHER, redact_text(text), text)

    def test_short_secret_is_not_used_for_exact_masking(self) -> None:
        self.assertEqual(redact_text("a cat sat", ["cat"]), "a cat sat")

    def test_contains_secret(self) -> None:
        self.assertTrue(contains_secret(f'{{"a":"{KEY}"}}'.encode(), [SecretValue(KEY)]))
        self.assertFalse(contains_secret(b"{}", [SecretValue(KEY)]))


class RedactUrlTests(unittest.TestCase):
    def test_query_and_userinfo(self) -> None:
        out = redact_url(f"https://user:{OTHER}@www.example.com:8443/query?function=SPLITS&symbol=AAPL&apikey={KEY}", [SecretValue(KEY)])
        self.assertNotIn(KEY, out)
        self.assertNotIn(OTHER, out)
        self.assertNotIn("user:", out)
        self.assertIn("function=SPLITS", out)
        self.assertIn("symbol=AAPL", out)
        self.assertIn("www.example.com:8443", out)

    def test_unparseable_url_is_still_masked(self) -> None:
        self.assertNotIn(KEY, redact_url(f"https://[bad/q?apikey={KEY}", [SecretValue(KEY)]))


class RedactValueAndLoggingTests(unittest.TestCase):
    def test_nested_structures(self) -> None:
        data = {"apikey": KEY, "nested": {"Authorization": OTHER, "list": [f"x {KEY}", {"token": "t"}]},
                "note": f"saw {KEY}", "secret_obj": SecretValue(KEY), "n": 3}
        out = redact_value(data, [SecretValue(KEY)])
        flat = repr(out)
        self.assertNotIn(KEY, flat)
        self.assertNotIn(OTHER, flat)
        self.assertEqual(out["n"], 3)
        self.assertEqual(out["apikey"], REDACTED)

    def test_logging_filter_masks_message_args_and_exception_text(self) -> None:
        stream: list[str] = []

        class Capture(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                stream.append(self.format(record))

        logger = logging.getLogger("redaction-regression")
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        handler = Capture()
        handler.addFilter(RedactingFilter([SecretValue(KEY)]))
        logger.addHandler(handler)
        try:
            logger.info("fetching %s", f"https://h/q?apikey={KEY}")
            logger.warning("failed with %s", KEY)
            try:
                raise RuntimeError(f"boom {KEY}")
            except RuntimeError:
                logger.exception("trace")
        finally:
            logger.removeHandler(handler)
        self.assertEqual(len(stream), 3)
        for line in stream:
            self.assertNotIn(KEY, line)


if __name__ == "__main__":
    unittest.main()
