import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.risk_policy_fixtures import fixture_risk_payload
from trade_platform.policy_registry import PolicyDocument, PolicyRegistryError, SQLitePolicyRegistry


class PolicyRegistryTests(unittest.TestCase):
    def test_documents_are_immutable_content_addressed_and_persistent(self) -> None:
        document = PolicyDocument("risk", "2026-01", fixture_risk_payload(maximum_order_notional="1000"), "risk-committee", datetime(2026, 1, 1, tzinfo=timezone.utc))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "policies.sqlite"
            registry = SQLitePolicyRegistry(path); registry.append(document)
            self.assertEqual(registry.resolve_risk_policy("2026-01").maximum_order_notional, Decimal("1000"))
            self.assertEqual(registry.get("risk", "2026-01").digest, document.digest)
            with self.assertRaisesRegex(PolicyRegistryError, "duplicate"):
                registry.append(document)
            registry._connection.execute("UPDATE policy_documents SET payload_json = ? WHERE policy_type = ? AND version = ?", ('{"maximum_order_notional":"1"}', "risk", "2026-01"))
            registry._connection.commit()
            with self.assertRaisesRegex(PolicyRegistryError, "digest_mismatch"):
                registry.get("risk", "2026-01")
            registry.close()
            reopened = SQLitePolicyRegistry(path)
            with self.assertRaisesRegex(PolicyRegistryError, "digest_mismatch"):
                reopened.get("risk", "2026-01")
            with self.assertRaisesRegex(PolicyRegistryError, "unknown"):
                reopened.get("portfolio", "2026-01")
            reopened.close()

    def test_portfolio_policy_decoding_requires_complete_typed_limits(self) -> None:
        registry = SQLitePolicyRegistry()
        registry.append(PolicyDocument("portfolio", "2026-01", {
            "maximum_gross_notional": "10000",
            "maximum_single_weight": "0.2",
            "maximum_scenario_loss": "500",
            "maximum_group_notionals": {"country:US": "7500"},
            "maximum_factor_notionals": {"market": "6000"},
            "stress_scenarios": {"risk_off": {"ETF": "-0.1"}},
        }, "risk-committee", datetime(2026, 1, 1, tzinfo=timezone.utc)))
        policy = registry.resolve_portfolio_policy("2026-01")
        self.assertEqual(policy.maximum_gross_notional, Decimal("10000"))
        self.assertEqual(policy.maximum_group_notionals, {"country:US": Decimal("7500")})
        self.assertEqual(registry.resolve_portfolio_scenarios("2026-01")[0].shocks, {"ETF": Decimal("-0.1")})
        registry.append(PolicyDocument("portfolio", "history-without-minimum", {"maximum_gross_notional": "10000", "maximum_single_weight": "1", "maximum_scenario_loss": "500", "maximum_var_loss": "0.1", "tail_probability": "0.05", "minimum_historical_observations": 1}, "risk-committee", datetime(2026, 1, 1, tzinfo=timezone.utc)))
        with self.assertRaisesRegex(PolicyRegistryError, "invalid_portfolio"):
            registry.resolve_portfolio_policy("history-without-minimum")
        registry.append(PolicyDocument("portfolio", "incomplete", {"maximum_gross_notional": "10000"}, "risk-committee", datetime(2026, 1, 1, tzinfo=timezone.utc)))
        with self.assertRaisesRegex(PolicyRegistryError, "invalid_portfolio"):
            registry.resolve_portfolio_policy("incomplete")
        registry.close()

    def test_a_tail_limit_without_its_tail_probability_stays_readable_but_is_refused(self) -> None:
        registry = SQLitePolicyRegistry()
        approved_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        history = {"minimum_historical_observations": 1, "return_history_window_observations": 1, "maximum_return_history_age_seconds": 60}
        base = {"maximum_gross_notional": "10000", "maximum_single_weight": "1", "maximum_scenario_loss": "500", **history}
        for limit in ("maximum_var_loss", "maximum_cvar_loss"):
            registry.append(PolicyDocument("portfolio", limit, {**base, limit: "0.1"}, "risk-committee", approved_at))
            self.assertNotIn("tail_probability", registry.get("portfolio", limit).payload)
            with self.assertRaisesRegex(PolicyRegistryError, "^portfolio_policy_field_missing:tail_probability$"):
                registry.resolve_portfolio_policy(limit)
        registry.append(PolicyDocument("portfolio", "stated", {**base, "maximum_var_loss": "0.1", "tail_probability": "0.01"}, "risk-committee", approved_at))
        self.assertEqual(registry.resolve_portfolio_policy("stated").tail_probability, Decimal("0.01"))
        registry.append(PolicyDocument("portfolio", "out-of-range", {**base, "maximum_var_loss": "0.1", "tail_probability": "1"}, "risk-committee", approved_at))
        with self.assertRaisesRegex(PolicyRegistryError, "invalid_portfolio"):
            registry.resolve_portfolio_policy("out-of-range")
        registry.close()

    def test_a_stored_risk_document_never_gains_a_value(self) -> None:
        registry = SQLitePolicyRegistry()
        approved_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        registry.append(PolicyDocument("risk", "no-stop-control", fixture_risk_payload(), "risk-committee", approved_at))
        policy = registry.resolve_risk_policy("no-stop-control")
        self.assertEqual((None, None, None), (policy.maximum_per_trade_loss, policy.maximum_stop_distance_fraction, policy.stop_gap_buffer_fraction))
        partial = fixture_risk_payload()
        del partial["maximum_event_risk"]
        registry.append(PolicyDocument("risk", "partial", partial, "risk-committee", approved_at))
        self.assertEqual(partial, registry.get("risk", "partial").payload)
        with self.assertRaisesRegex(PolicyRegistryError, "^risk_policy_field_missing:maximum_event_risk$"):
            registry.resolve_risk_policy("partial")
        registry.close()

    def test_per_trade_risk_controls_are_atomic_and_typed(self) -> None:
        registry = SQLitePolicyRegistry()
        approved_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        registry.append(PolicyDocument("risk", "complete", fixture_risk_payload(maximum_per_trade_loss="100", maximum_stop_distance_fraction="0.05", stop_gap_buffer_fraction="0.02"), "risk-committee", approved_at))
        policy = registry.resolve_risk_policy("complete")
        self.assertTrue(policy.per_trade_controls_configured)
        registry.append(PolicyDocument("risk", "incomplete", fixture_risk_payload(maximum_per_trade_loss="100"), "risk-committee", approved_at))
        with self.assertRaisesRegex(PolicyRegistryError, "invalid_risk_policy_payload"):
            registry.resolve_risk_policy("incomplete")
        registry.append(PolicyDocument("risk", "invalid", fixture_risk_payload(maximum_per_trade_loss="100", maximum_stop_distance_fraction="1.1", stop_gap_buffer_fraction="0.02"), "risk-committee", approved_at))
        with self.assertRaisesRegex(PolicyRegistryError, "invalid_risk_policy_payload"):
            registry.resolve_risk_policy("invalid")
        registry.append(PolicyDocument("risk", "invalid-gap", fixture_risk_payload(maximum_per_trade_loss="100", maximum_stop_distance_fraction="0.05", stop_gap_buffer_fraction="1"), "risk-committee", approved_at))
        with self.assertRaisesRegex(PolicyRegistryError, "invalid_risk_policy_payload"):
            registry.resolve_risk_policy("invalid-gap")
        registry.close()


if __name__ == "__main__":
    unittest.main()
