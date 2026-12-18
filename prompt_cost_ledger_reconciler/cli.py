"""CLI entrypoint for prompt-cost-ledger-reconciler."""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import LedgerError, parse_ledger_payload, reconcile_usage_ledger


def _demo_payload() -> Dict[str, Any]:
    return {
        "rate_cards": [
            {
                "model": "sonnet-4",
                "input_per_1m": 3.0,
                "cache_read_per_1m": 0.30,
                "cache_write_per_1m": 3.75,
                "reasoning_per_1m": 15.0,
                "output_per_1m": 15.0,
            },
            {
                "model": "flash-lite",
                "input_per_1m": 0.15,
                "cache_read_per_1m": 0.0375,
                "cache_write_per_1m": 0.20,
                "reasoning_per_1m": 0.60,
                "output_per_1m": 0.60,
            },
        ],
        "records": [
            {
                "request_id": "req-ok-cache",
                "model": "sonnet-4",
                "tenant": "coding-agent",
                "uncached_input_tokens": 1000,
                "cache_read_tokens": 50000,
                "cache_write_tokens": 0,
                "reasoning_tokens": 500,
                "output_tokens": 500,
                "billed_cost_usd": 0.033,
            },
            {
                "request_id": "req-missed-discount",
                "model": "sonnet-4",
                "tenant": "coding-agent",
                "uncached_input_tokens": 1000,
                "cache_read_tokens": 50000,
                "cache_write_tokens": 0,
                "reasoning_tokens": 0,
                "output_tokens": 500,
                "billed_cost_usd": 0.1605,
            },
        ],
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prompt-cost-ledger-reconciler",
        description="Reconcile 5-tier LLM gateway usage logs against provider rate cards.",
    )
    parser.add_argument("--demo", action="store_true", help="Run built-in ledger reconciliation demo")
    parser.add_argument("--input", type=str, help="Path to JSON file {rate_cards, records}")
    args = parser.parse_args(argv)

    if args.demo:
        rates, recs = parse_ledger_payload(_demo_payload())
        rep = reconcile_usage_ledger(recs, rates)
        print(json.dumps({"demo": True, "report": rep.to_dict()}, indent=2))
        return 0

    if not args.input:
        parser.error("Provide --input <file.json> or --demo")

    try:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        rates, recs = parse_ledger_payload(raw)
        rep = reconcile_usage_ledger(recs, rates)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError, LedgerError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(rep.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
