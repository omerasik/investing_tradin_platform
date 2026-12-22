"""Static guard: an INSERT in ``src/`` or the demo seed must name its columns.

A positional INSERT writes values into the wrong columns, or fails, as soon as a migration adds one. The files in
``KNOWN_POSITIONAL`` predate the rule. The numbers may only go down: lower one when its INSERTs are fixed, never
raise one.
"""

import ast
import re
import unittest
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src"
POSITIONAL = re.compile(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+([\w.{}\"]+)\s+(?:VALUES|SELECT)\b", re.IGNORECASE)

KNOWN_POSITIONAL: dict[str, int] = {
    "agent_answer_evaluation.py": 3,
    "agent_research.py": 4,
    "audit.py": 1,
    "broker_sync.py": 3,
    "corporate_actions.py": 1,
    "cross_engine.py": 2,
    "crypto_instruments.py": 3,
    "data_health.py": 2,
    "execution_evidence.py": 3,
    "external_identity.py": 3,
    "feature_authority.py": 1,
    "feature_platform.py": 1,
    "fundamentals.py": 1,
    "futures_contracts.py": 5,
    "futures_term_structure.py": 3,
    "governance_reporting.py": 7,
    "historical_market_data.py": 10,
    "instruments.py": 5,
    "investment_engine_v2.py": 3,
    "investment_providers.py": 2,
    "investments.py": 19,
    "legacy_migration_fixture.py": 18,
    "macro_data.py": 1,
    "market_data.py": 1,
    "market_intelligence.py": 1,
    "model_evaluation.py": 3,
    "model_historical_analogues.py": 5,
    "model_monitoring_evidence.py": 4,
    "model_registry.py": 4,
    "news_event_intelligence.py": 4,
    "observability_sre_v2.py": 10,
    "operational_alerts.py": 2,
    "operational_jobs.py": 4,
    "paper_oms.py": 4,
    "pit_fundamentals.py": 3,
    "pit_macro.py": 2,
    "postgres_audit.py": 1,
    "postgres_backfill.py": 29,
    "postgres_decision_authorities.py": 6,
    "postgres_market_context.py": 3,
    "postgres_market_data.py": 1,
    "postgres_repositories.py": 3,
    "professional_instruments.py": 9,
    "provider_ingestion.py": 1,
    "quant_validation.py": 1,
    "quotes.py": 1,
    "regime_engine_v2.py": 8,
    "research.py": 2,
    "research_retrieval.py": 4,
    "retention_evidence.py": 3,
    "return_history.py": 5,
    "scheduled_agent_workflows.py": 4,
    "signal_engine.py": 2,
    "social_narrative_intelligence.py": 2,
    "strategy_promotion.py": 2,
    "strategy_scorecard_v2.py": 5,
    "strategy_validation.py": 2,
    "trend_research_v2.py": 2,
}


def _text(node: ast.AST) -> str | None:
    """The literal text of a string expression, with ``{}`` for each interpolated part."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(_text(part) or "{}" for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _text(node.left), _text(node.right)
        return None if left is None and right is None else (left or "{}") + (right or "{}")
    return None


def _strings(node: ast.AST) -> Iterator[str]:
    """Each outermost string expression once, so a concatenation is not counted again for its parts."""
    text = _text(node)
    if text is not None:
        yield text
        return
    for child in ast.iter_child_nodes(node):
        yield from _strings(child)


def positional_inserts(source: str) -> list[str]:
    return [match[1] for text in _strings(ast.parse(source)) for match in POSITIONAL.finditer(text)]


class SqlInsertColumnTests(unittest.TestCase):
    def test_the_scanner_sees_every_way_the_sources_build_sql(self) -> None:
        for source, expected in (
            ('q("INSERT INTO a VALUES (1)")', ["a"]),
            ('q("INSERT INTO a "\n  "VALUES (1)")', ["a"]),
            ('q("INSERT INTO a " + "VALUES (1)")', ["a"]),
            ('q(f"INSERT INTO {table} VALUES (1)")', ["{}"]),
            ('q("INSERT OR IGNORE INTO a VALUES (1)")', ["a"]),
            ('q("""insert into a\n select * from b""")', ["a"]),
            ('q("INSERT INTO a (x) VALUES (1)")', []),
            ('q("INSERT INTO a(x) SELECT x FROM b")', []),
        ):
            with self.subTest(source=source):
                self.assertEqual(expected, positional_inserts(source))

    def test_no_new_positional_insert(self) -> None:
        found: Counter[str] = Counter()
        for path in sorted(SOURCE.rglob("*.py")):
            found[path.relative_to(SOURCE / "trade_platform").as_posix()] = len(positional_inserts(path.read_text(encoding="utf-8")))
        new = {name: count for name, count in found.items() if count > KNOWN_POSITIONAL.get(name, 0)}
        self.assertEqual({}, new, "name the columns of these INSERTs (file: positional INSERTs found)")

    def test_the_demo_seed_names_its_columns(self) -> None:
        seed = SOURCE.parent / "scripts" / "seed_demo_evidence.py"
        self.assertEqual([], positional_inserts(seed.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
