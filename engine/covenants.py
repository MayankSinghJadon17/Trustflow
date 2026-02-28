from typing import Dict, Tuple
from dataclasses import dataclass
from enum import Enum

class CovenantState(str, Enum):
    PREMIUM="PREMIUM"; NORMAL="NORMAL"; WATCHLIST="WATCHLIST"
    RESTRICTED="RESTRICTED"; BLOCKED="BLOCKED"

@dataclass
class CovenantTerms:
    state: CovenantState
    settlement_days: int
    velocity_cap_per_day: float
    inventory_scope: str
    description: str

TERMS = {
    CovenantState.PREMIUM:    CovenantTerms(CovenantState.PREMIUM,    30, 50000, "ALL",                "Full access, extended settlement."),
    CovenantState.NORMAL:     CovenantTerms(CovenantState.NORMAL,     14, 20000, "ALL",                "Standard access, 14-day settlement."),
    CovenantState.WATCHLIST:  CovenantTerms(CovenantState.WATCHLIST,   7, 10000, "ALL",                "Elevated monitoring, reduced settlement."),
    CovenantState.RESTRICTED: CovenantTerms(CovenantState.RESTRICTED,  3,  2000, "NON_REFUNDABLE_ONLY","Tight settlement, low cap."),
    CovenantState.BLOCKED:    CovenantTerms(CovenantState.BLOCKED,      0,     0, "NONE",              "All bookings blocked."),
}
ORDER = [CovenantState.PREMIUM, CovenantState.NORMAL, CovenantState.WATCHLIST,
         CovenantState.RESTRICTED, CovenantState.BLOCKED]
INTENT_MAP = {
    "Normal":            CovenantState.NORMAL,
    "LiquidityStress":   CovenantState.WATCHLIST,
    "PolicyAbuse":       CovenantState.RESTRICTED,
    "AccountCompromise": CovenantState.WATCHLIST,
    "BustOut":           CovenantState.BLOCKED,
}

class CovenantEngine:
    def __init__(self):
        self._states: Dict[str, CovenantState] = {}
        self._esc:    Dict[str, int] = {}
        self._desc:   Dict[str, int] = {}
        # NEW: track consecutive clean windows per agency for slow de-escalation
        self._clean_streak: Dict[str, int] = {}

    def get_state(self, aid):
        return self._states.get(aid, CovenantState.NORMAL)

    def get_terms(self, aid):
        return TERMS[self.get_state(aid)]

    def update(self, agency_id, dominant_intent, anomaly_score, is_ambiguous, regime, features=None):
        features = features or {}
        old    = self.get_state(agency_id)
        target = INTENT_MAP.get(dominant_intent, CovenantState.NORMAL)

        # Ambiguity → hold at WATCHLIST minimum, don't de-escalate
        if is_ambiguous:
            target = CovenantState.WATCHLIST if old in (CovenantState.PREMIUM, CovenantState.NORMAL) else old

        # Adversarial regime → force RESTRICTED minimum immediately (no hysteresis)
        if regime == "Adversarial" and target not in (CovenantState.RESTRICTED, CovenantState.BLOCKED):
            target = CovenantState.RESTRICTED

        # NEW: Geo velocity flag → immediate RESTRICTED regardless of intent
        if features.get("geo_velocity_flag"):
            target = max_severity(target, CovenantState.RESTRICTED)

        # NEW: Threshold probing → at minimum WATCHLIST
        if features.get("threshold_probe_score", 0) > 0.4:
            target = max_severity(target, CovenantState.WATCHLIST)

        # NEW: Off-hours + high velocity → escalate one extra level
        if features.get("off_hours_ratio", 0) > 0.6 and features.get("booking_frequency", 0) > 0.05:
            target = escalate_one(target)

        # NEW: Steep amount escalation → escalate one extra level
        if features.get("amount_escalation", 0) > 0.3:
            target = escalate_one(target)

        oi, ti = ORDER.index(old), ORDER.index(target)

        if ti > oi:
            # Escalation — requires 2 consecutive signals (hysteresis)
            self._esc[agency_id]   = self._esc.get(agency_id, 0) + 1
            self._desc[agency_id]  = 0
            self._clean_streak[agency_id] = 0
            new = target if self._esc[agency_id] >= 2 else old

        elif ti < oi:
            # De-escalation — now requires 8 clean windows (was 5) to prevent gaming
            # Also: BLOCKED agencies need 12 clean windows to reach RESTRICTED
            self._desc[agency_id]  = self._desc.get(agency_id, 0) + 1
            self._esc[agency_id]   = 0
            required = 12 if old == CovenantState.BLOCKED else 8
            new = target if self._desc[agency_id] >= required else old

        else:
            self._esc[agency_id]  = 0
            self._desc[agency_id] = 0
            new = old

        self._states[agency_id] = new

        direction = ("downgraded" if ORDER.index(new) > ORDER.index(old)
                     else ("upgraded" if ORDER.index(new) < ORDER.index(old) else "maintained"))
        reason = f"Covenant {direction} {old.value}→{new.value}. Intent: {dominant_intent}."
        if is_ambiguous:
            reason += " Ambiguity detected — holding conservative stance."
        if regime != "Normal":
            reason += f" Regime: {regime}."
        if features.get("geo_velocity_flag"):
            reason += " ⚠️ Geo-velocity anomaly detected."
        if features.get("threshold_probe_score", 0) > 0.4:
            reason += " ⚠️ Threshold probing pattern detected."
        if features.get("amount_escalation", 0) > 0.3:
            reason += " ⚠️ Steep amount escalation detected."

        return old, new, reason

    def allows_booking(self, aid, amount):
        t = self.get_terms(aid)
        return t.state != CovenantState.BLOCKED and amount <= t.velocity_cap_per_day


def max_severity(a: CovenantState, b: CovenantState) -> CovenantState:
    """Return whichever covenant state is more restrictive."""
    return a if ORDER.index(a) >= ORDER.index(b) else b

def escalate_one(state: CovenantState) -> CovenantState:
    """Move one step down the severity ladder, capped at BLOCKED."""
    idx = ORDER.index(state)
    return ORDER[min(idx + 1, len(ORDER) - 1)]
