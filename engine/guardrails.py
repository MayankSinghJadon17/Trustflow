from typing import Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime

@dataclass
class GuardrailConfig:
    max_concentration_pct: float = 0.05
    total_portfolio_exposure: float = 10_000_000
    regional_circuit_breaker_pct: float = 0.25
    probation_days: int = 90

@dataclass
class GuardrailResult:
    blocked: bool
    reason: str
    exposure_limit_override: Optional[float] = None

class StructuralGuardrails:
    def __init__(self, config=None):
        self.config = config or GuardrailConfig()
        self._agency_exposure: Dict[str, float] = {}
        self._region_exposure: Dict[str, float] = {}

    def evaluate(self, event, agency_profile, total_portfolio_exposure=None):
        agency_id = event["agency_id"]
        amount = event.get("amount", 0.0)
        region = event.get("region", "UNKNOWN")
        portfolio = total_portfolio_exposure or self.config.total_portfolio_exposure
        current_exposure = self._agency_exposure.get(agency_id, 0.0)
        proposed_exposure = current_exposure + amount
        max_allowed = portfolio * self.config.max_concentration_pct
        if proposed_exposure > max_allowed:
            return GuardrailResult(blocked=True,
                reason=f"Concentration limit: {agency_id} would reach {proposed_exposure:,.0f} ({proposed_exposure/portfolio*100:.1f}%), exceeding {self.config.max_concentration_pct*100:.0f}% cap.",
                exposure_limit_override=max(0, max_allowed - current_exposure))
        region_exposure = self._region_exposure.get(region, 0.0)
        if region_exposure + amount > portfolio * self.config.regional_circuit_breaker_pct:
            return GuardrailResult(blocked=True, reason=f"Regional circuit breaker triggered for {region}.")
        age_days = (datetime.utcnow() - agency_profile.get("created_at", datetime.utcnow())).days
        if age_days < self.config.probation_days and amount > 10_000:
            return GuardrailResult(blocked=True,
                reason=f"Agency {agency_id} on probation ({age_days}d). Booking {amount:,.0f} exceeds probation limit.",
                exposure_limit_override=10_000.0)
        if event["event_type"] == "BOOK_ATTEMPT":
            self._agency_exposure[agency_id] = proposed_exposure
            self._region_exposure[region] = region_exposure + amount
        return GuardrailResult(blocked=False, reason="OK")

    def get_agency_exposure(self, agency_id):
        return self._agency_exposure.get(agency_id, 0.0)
