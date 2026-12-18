"""Multi-tier LLM inference cost reconciliation, cache savings, and anomaly detection."""
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


class LedgerError(ValueError):
    """Raised when rate cards or usage records are missing or malformed."""


@dataclass(frozen=True)
class ModelRateCard:
    """Provider pricing in USD per 1,000,000 tokens across 5 inference tiers."""

    model: str
    input_per_1m: float
    cache_read_per_1m: float
    cache_write_per_1m: float
    reasoning_per_1m: float
    output_per_1m: float

    def __post_init__(self) -> None:
        if not self.model:
            raise LedgerError("model must be non-empty")
        for val in (
            self.input_per_1m,
            self.cache_read_per_1m,
            self.cache_write_per_1m,
            self.reasoning_per_1m,
            self.output_per_1m,
        ):
            if val < 0:
                raise LedgerError(f"Negative rate for model {self.model}")


@dataclass(frozen=True)
class UsageRecord:
    """Single LLM gateway request usage log with optional billed cost for reconciliation."""

    request_id: str
    model: str
    tenant: str = "default"
    uncached_input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0
    output_tokens: int = 0
    billed_cost_usd: Optional[float] = None


@dataclass(frozen=True)
class CostBreakdown:
    """Expected 5-tier cost and counterfactual cache savings for one request."""

    request_id: str
    model: str
    tenant: str
    expected_cost_usd: float
    billed_cost_usd: Optional[float]
    delta_usd: float
    cache_savings_usd: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "model": self.model,
            "tenant": self.tenant,
            "expected_cost_usd": round(self.expected_cost_usd, 6),
            "billed_cost_usd": round(self.billed_cost_usd, 6) if self.billed_cost_usd is not None else None,
            "delta_usd": round(self.delta_usd, 6),
            "cache_savings_usd": round(self.cache_savings_usd, 6),
        }


@dataclass(frozen=True)
class BillingAnomaly:
    """Detected billing mismatch or token accounting anomaly."""

    request_id: str
    code: str
    severity: str
    detail: str
    delta_usd: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "code": self.code,
            "severity": self.severity,
            "detail": self.detail,
            "delta_usd": round(self.delta_usd, 6),
        }


@dataclass(frozen=True)
class ReconciliationReport:
    """Aggregate FinOps reconciliation summary across models and tenants."""

    total_requests: int
    expected_total_usd: float
    billed_total_usd: float
    net_delta_usd: float
    cache_savings_usd: float
    cache_hit_rate: float
    by_model_usd: Dict[str, float]
    by_tenant_usd: Dict[str, float]
    anomalies: Tuple[BillingAnomaly, ...]
    items: Tuple[CostBreakdown, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_requests": self.total_requests,
            "expected_total_usd": round(self.expected_total_usd, 6),
            "billed_total_usd": round(self.billed_total_usd, 6),
            "net_delta_usd": round(self.net_delta_usd, 6),
            "cache_savings_usd": round(self.cache_savings_usd, 6),
            "cache_hit_rate": round(self.cache_hit_rate, 4),
            "by_model_usd": {k: round(v, 6) for k, v in self.by_model_usd.items()},
            "by_tenant_usd": {k: round(v, 6) for k, v in self.by_tenant_usd.items()},
            "anomalies": [a.to_dict() for a in self.anomalies],
            "items": [i.to_dict() for i in self.items],
        }


def reconcile_usage_ledger(
    records: Sequence[UsageRecord],
    rate_cards: Mapping[str, ModelRateCard],
    drift_tolerance_usd: float = 0.0005,
    drift_tolerance_pct: float = 0.02,
) -> ReconciliationReport:
    """Price usage records across 5 token tiers and flag billing anomalies."""
    if not records:
        raise LedgerError("records must be non-empty")

    items: List[CostBreakdown] = []
    anomalies: List[BillingAnomaly] = []
    by_model: Dict[str, float] = {}
    by_tenant: Dict[str, float] = {}

    expected_total = 0.0
    billed_total = 0.0
    savings_total = 0.0
    total_prompt_tokens = 0
    total_cache_read_tokens = 0

    for rec in records:
        if rec.model not in rate_cards:
            raise LedgerError(f"Missing rate card for model '{rec.model}'")
        for field_name, tok in (
            ("uncached_input_tokens", rec.uncached_input_tokens),
            ("cache_read_tokens", rec.cache_read_tokens),
            ("cache_write_tokens", rec.cache_write_tokens),
            ("reasoning_tokens", rec.reasoning_tokens),
            ("output_tokens", rec.output_tokens),
        ):
            if tok < 0:
                raise LedgerError(f"Negative {field_name} in request {rec.request_id}")

        rc = rate_cards[rec.model]
        expected = (
            rec.uncached_input_tokens * rc.input_per_1m
            + rec.cache_read_tokens * rc.cache_read_per_1m
            + rec.cache_write_tokens * rc.cache_write_per_1m
            + rec.reasoning_tokens * rc.reasoning_per_1m
            + rec.output_tokens * rc.output_per_1m
        ) / 1_000_000.0

        # Savings vs paying full uncached input price for cache_read tokens
        cache_savings = max(0.0, rec.cache_read_tokens * (rc.input_per_1m - rc.cache_read_per_1m) / 1_000_000.0)
        savings_total += cache_savings

        total_prompt_tokens += rec.uncached_input_tokens + rec.cache_read_tokens + rec.cache_write_tokens
        total_cache_read_tokens += rec.cache_read_tokens

        expected_total += expected
        by_model[rec.model] = by_model.get(rec.model, 0.0) + expected
        by_tenant[rec.tenant] = by_tenant.get(rec.tenant, 0.0) + expected

        delta = 0.0
        if rec.billed_cost_usd is not None:
            billed_total += rec.billed_cost_usd
            delta = rec.billed_cost_usd - expected
            abs_delta = abs(delta)
            rel_delta = abs_delta / max(expected, 1e-9)
            if abs_delta > drift_tolerance_usd and rel_delta > drift_tolerance_pct:
                # Check if provider appears to have ignored cache-read discount
                un_cached_equiv = expected + cache_savings
                if rec.cache_read_tokens > 0 and abs(rec.billed_cost_usd - un_cached_equiv) <= drift_tolerance_usd:
                    code = "CACHE_DISCOUNT_MISSED"
                    sev = "high"
                elif delta > 0:
                    code = "OVERBILLING_DRIFT"
                    sev = "high" if rel_delta > 0.10 else "medium"
                else:
                    code = "UNDERBILLING_DRIFT"
                    sev = "low"
                anomalies.append(
                    BillingAnomaly(
                        request_id=rec.request_id,
                        code=code,
                        severity=sev,
                        detail=f"billed=${rec.billed_cost_usd:.6f} vs expected=${expected:.6f}",
                        delta_usd=delta,
                    )
                )
        else:
            billed_total += expected

        if rec.cache_read_tokens > 0 and rec.cache_write_tokens > rec.cache_read_tokens * 2:
            anomalies.append(
                BillingAnomaly(
                    request_id=rec.request_id,
                    code="EXCESSIVE_CACHE_WRITE_CHURN",
                    severity="medium",
                    detail=f"cache_write={rec.cache_write_tokens} >> cache_read={rec.cache_read_tokens}",
                    delta_usd=0.0,
                )
            )

        items.append(
            CostBreakdown(
                request_id=rec.request_id,
                model=rec.model,
                tenant=rec.tenant,
                expected_cost_usd=expected,
                billed_cost_usd=rec.billed_cost_usd,
                delta_usd=delta,
                cache_savings_usd=cache_savings,
            )
        )

    cache_hit_rate = (total_cache_read_tokens / total_prompt_tokens) if total_prompt_tokens > 0 else 0.0
    return ReconciliationReport(
        total_requests=len(items),
        expected_total_usd=expected_total,
        billed_total_usd=billed_total,
        net_delta_usd=billed_total - expected_total,
        cache_savings_usd=savings_total,
        cache_hit_rate=cache_hit_rate,
        by_model_usd=by_model,
        by_tenant_usd=by_tenant,
        anomalies=tuple(anomalies),
        items=tuple(items),
    )


def parse_ledger_payload(payload: Mapping[str, Any]) -> Tuple[Dict[str, ModelRateCard], List[UsageRecord]]:
    """Parse JSON dict with {rate_cards, records} into typed objects."""
    rates: Dict[str, ModelRateCard] = {}
    for rc in payload["rate_cards"]:
        card = ModelRateCard(
            model=str(rc["model"]),
            input_per_1m=float(rc["input_per_1m"]),
            cache_read_per_1m=float(rc.get("cache_read_per_1m", rc["input_per_1m"])),
            cache_write_per_1m=float(rc.get("cache_write_per_1m", rc["input_per_1m"])),
            reasoning_per_1m=float(rc.get("reasoning_per_1m", rc["output_per_1m"])),
            output_per_1m=float(rc["output_per_1m"]),
        )
        rates[card.model] = card

    records = [
        UsageRecord(
            request_id=str(r["request_id"]),
            model=str(r["model"]),
            tenant=str(r.get("tenant", "default")),
            uncached_input_tokens=int(r.get("uncached_input_tokens", 0)),
            cache_read_tokens=int(r.get("cache_read_tokens", 0)),
            cache_write_tokens=int(r.get("cache_write_tokens", 0)),
            reasoning_tokens=int(r.get("reasoning_tokens", 0)),
            output_tokens=int(r.get("output_tokens", 0)),
            billed_cost_usd=float(r["billed_cost_usd"]) if r.get("billed_cost_usd") is not None else None,
        )
        for r in payload["records"]
    ]
    return rates, records
