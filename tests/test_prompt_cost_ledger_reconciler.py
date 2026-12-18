"""Unit tests for prompt-cost-ledger-reconciler."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from prompt_cost_ledger_reconciler import (
    LedgerError,
    ModelRateCard,
    UsageRecord,
    reconcile_usage_ledger,
)
from prompt_cost_ledger_reconciler.cli import main as cli_main


class TestPromptCostLedgerReconciler(unittest.TestCase):
    def _rates(self) -> dict:
        return {
            "pro": ModelRateCard("pro", input_per_1m=2.0, cache_read_per_1m=0.2, cache_write_per_1m=2.5, reasoning_per_1m=10.0, output_per_1m=8.0)
        }

    def test_five_tier_cost_and_cache_savings(self) -> None:
        recs = [
            UsageRecord(
                "r1",
                model="pro",
                tenant="t1",
                uncached_input_tokens=1_000_000,
                cache_read_tokens=1_000_000,
                cache_write_tokens=1_000_000,
                reasoning_tokens=500_000,
                output_tokens=500_000,
                billed_cost_usd=13.7,
            )
        ]
        rep = reconcile_usage_ledger(recs, self._rates())
        # 2.0 + 0.2 + 2.5 + 5.0 + 4.0 = 13.7
        self.assertAlmostEqual(rep.expected_total_usd, 13.7, places=6)
        self.assertAlmostEqual(rep.cache_savings_usd, 1.8, places=6)
        self.assertEqual(len(rep.anomalies), 0)

    def test_detects_cache_discount_missed_anomaly(self) -> None:
        recs = [
            UsageRecord(
                "r-miss",
                model="pro",
                uncached_input_tokens=0,
                cache_read_tokens=1_000_000,
                output_tokens=0,
                billed_cost_usd=2.0,  # billed at uncached rate instead of 0.2
            )
        ]
        rep = reconcile_usage_ledger(recs, self._rates())
        self.assertEqual(rep.anomalies[0].code, "CACHE_DISCOUNT_MISSED")
        self.assertEqual(rep.anomalies[0].severity, "high")

    def test_detects_excessive_cache_write_churn(self) -> None:
        recs = [
            UsageRecord("r-churn", model="pro", cache_read_tokens=100, cache_write_tokens=5000)
        ]
        rep = reconcile_usage_ledger(recs, self._rates())
        self.assertIn("EXCESSIVE_CACHE_WRITE_CHURN", [a.code for a in rep.anomalies])

    def test_rejects_missing_rate_card_and_negative_tokens(self) -> None:
        with self.assertRaises(LedgerError):
            reconcile_usage_ledger([UsageRecord("r1", model="unknown")], self._rates())
        with self.assertRaises(LedgerError):
            reconcile_usage_ledger([UsageRecord("r1", model="pro", output_tokens=-5)], self._rates())
        with self.assertRaises(LedgerError):
            reconcile_usage_ledger([], self._rates())

    def test_aggregates_by_model_and_tenant(self) -> None:
        rates = {
            **self._rates(),
            "mini": ModelRateCard("mini", 0.1, 0.02, 0.1, 0.4, 0.4),
        }
        recs = [
            UsageRecord("a", model="pro", tenant="alpha", uncached_input_tokens=1_000_000),
            UsageRecord("b", model="mini", tenant="beta", output_tokens=1_000_000),
        ]
        rep = reconcile_usage_ledger(recs, rates)
        self.assertAlmostEqual(rep.by_tenant_usd["alpha"], 2.0, places=6)
        self.assertAlmostEqual(rep.by_tenant_usd["beta"], 0.4, places=6)

    def test_cli_demo_and_input_file(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["demo"])
        self.assertEqual(parsed["report"]["total_requests"], 2)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ledger.json"
            p.write_text(
                json.dumps(
                    {
                        "rate_cards": [{"model": "m1", "input_per_1m": 1.0, "output_per_1m": 2.0}],
                        "records": [{"request_id": "x1", "model": "m1", "uncached_input_tokens": 500000, "output_tokens": 250000}],
                    }
                ),
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = cli_main(["--input", str(p)])
            self.assertEqual(rc2, 0)
            self.assertAlmostEqual(json.loads(out.getvalue())["expected_total_usd"], 1.0, places=6)
