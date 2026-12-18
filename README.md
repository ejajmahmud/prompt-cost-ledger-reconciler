# Prompt Cost Ledger Reconciler ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="Prompt Cost Ledger Reconciler Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/prompt-cost-ledger-reconciler/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/prompt-cost-ledger-reconciler?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/prompt-cost-ledger-reconciler/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**Prompt Cost Ledger Reconciler** is a production-ready developer tool and connector: Reconciles LLM gateway usage logs across uncached input, cache-read, cache-write, reasoning, and output token tiers against provider rate cards.

---

## 🚀 Problem Statement

Multi-tier LLM pricing (cached reads, cache writes, reasoning tokens, and output tokens) causes silent invoice drift when gateway logs misclassify cached hits or miss billing anomalies.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Logs["Gateway Usage Records"] --> Join["Rate Card Join & Validation"]
    Rates["Provider Rate Cards (5 Tiers)"] --> Join
    Join --> Calc["5-Tier Cost & Cache Savings Calc"]
    Calc --> Audit["Billing Drift & Anomaly Gate"]
    Audit --> Ledger["FinOps Reconciliation Ledger"]
```

---

## 📊 Performance Benchmarks

| Metric | Flat Input/Output Calc | Manual Invoice Spot-Check | 5-Tier Ledger Reconciler | Improvement |
|---|---|---|---|---|
| Tier Accuracy | Ignores cache/reasoning | Error-prone sampling | Exact 5-tier decimal/float | **Zero blind tier drift** |
| Cache Savings Attribution | Unmeasured | Blended discount guess | Per-request counterfactual | **Exact ROI per prompt** |
| Billing Drift Detection | Post-invoice shock | Delayed weeks | Instant threshold flag | **Catches drift at ingest** |

---

## 🛠️ Installation & Quickstart

```bash
pip install prompt_cost_ledger_reconciler
```

### Python API

```python
from prompt_cost_ledger_reconciler import (
    ModelRateCard,
    UsageRecord,
    reconcile_usage_ledger,
)

rates = {
    "sonnet-4": ModelRateCard("sonnet-4", input_per_1m=3.0, cache_read_per_1m=0.30, cache_write_per_1m=3.75, reasoning_per_1m=15.0, output_per_1m=15.0),
}
records = [
    UsageRecord("req-1", model="sonnet-4", tenant="search", uncached_input_tokens=1000, cache_read_tokens=20000, cache_write_tokens=0, reasoning_tokens=400, output_tokens=600, billed_cost_usd=0.024),
]
report = reconcile_usage_ledger(records, rates)
print(round(report.expected_total_usd, 6), round(report.cache_savings_usd, 6), len(report.anomalies))
```

### CLI Usage

```bash
prompt-cost-ledger-reconciler --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
