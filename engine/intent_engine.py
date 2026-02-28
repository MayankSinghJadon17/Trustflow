"""
Intent Engine — Layer III
α-smoothed Bayesian intent tracking with calibrated anomaly threshold.

Key changes vs v1:
- α-smoothing (EMA) replaces hard 0.7/0.3 blend — intent memory persists
  correctly across sessions via serialisable state
- Calibrated anomaly threshold: threshold is adaptive per-agency based on
  their historical baseline, not a fixed 0.5 global cutoff
- Regime determination uses calibrated threshold, not raw score
"""
import math
from typing import Dict, List, Tuple
from dataclasses import dataclass, field
from engine.risk_head import RiskHead

INTENT_STATES = ["Normal", "LiquidityStress", "PolicyAbuse", "AccountCompromise", "BustOut"]
N = len(INTENT_STATES)

# α controls how much new evidence shifts intent vs historical memory.
# Lower α = more memory / harder to manipulate with a few clean bookings.
ALPHA_NORMAL     = 0.30   # default: fairly responsive
ALPHA_WATCHLIST  = 0.20   # less responsive once on watchlist
ALPHA_RESTRICTED = 0.12   # very sticky — hard to escape once restricted
ALPHA_BLOCKED    = 0.05   # near-frozen — almost no new evidence accepted

ALPHA_BY_COVENANT = {
    "PREMIUM":    ALPHA_NORMAL,
    "NORMAL":     ALPHA_NORMAL,
    "WATCHLIST":  ALPHA_WATCHLIST,
    "RESTRICTED": ALPHA_RESTRICTED,
    "BLOCKED":    ALPHA_BLOCKED,
}

@dataclass
class IntentState:
    agency_id:    str
    probabilities: List[float] = field(default_factory=lambda: [0.70, 0.10, 0.05, 0.05, 0.10])
    regime:       str = "Normal"
    # Calibrated anomaly baseline per agency (running EMA of their own scores)
    anomaly_baseline: float = 0.15
    anomaly_n:        int   = 0
    covenant:         str   = "NORMAL"


def _softmax(s):
    m = max(s)
    e = [math.exp(x - m) for x in s]
    t = sum(e)
    return [x / t for x in e]


def _rule_scores(f, nr):
    freq = f.get("booking_frequency", 0)
    av   = f.get("avg_booking_value", 1200)
    lc   = f.get("lead_time_contraction", 0)
    rr   = f.get("refund_ratio", 0.3)
    cr   = f.get("cancel_ratio", 0.05)
    dc   = f.get("device_churn", 0.05)
    vv   = f.get("velocity_of_velocity", 0)
    alt  = f.get("avg_lead_time", 21)
    n_b  = f.get("n_books_in_window", 0)
    ohr  = f.get("off_hours_ratio", 0.0)
    rar  = f.get("round_amount_ratio", 0.0)
    geo  = float(f.get("geo_velocity_flag", False))
    tps  = f.get("threshold_probe_score", 0.0)
    esc  = f.get("amount_escalation", 0.0)

    s_n = (- 5 * max(0, freq - 0.05)
           - 3 * lc
           - 4 * max(0, rr - 0.5)
           - 3 * dc
           - 2 * nr
           - 2 * ohr
           - 3 * tps
           - 4 * geo
           + 1.0)

    s_s = (4 * cr
           + 3 * rr
           + 2 * lc
           + 2 * max(0, freq - 0.03)
           - 2 * max(0, vv - 0.02))

    s_a = (5 * max(0, rr - 0.6)
           + 4 * cr
           + 5 * tps
           + 3 * rar
           - 1 * max(0, freq - 0.12)
           + 2 * max(0, dc - 0.3))

    s_c = (6 * dc
           + 8 * geo
           + 4 * ohr
           + 3 * abs(vv)
           + 3 * nr
           + 2 * max(0, freq - 0.08)
           - 1 * max(0, alt - 14))

    s_b = (5 * max(0, freq - 0.08)
           + 3 * max(0, av / 1200 - 1.5)
           + 4 * lc
           + 3 * max(0, rr - 0.6)
           + 5 * nr
           + 4 * max(0, vv - 0.01)
           + 2 * max(0, n_b - 8)
           + 6 * max(0, esc - 0.1)
           + 2 * ohr)

    return [s_n, s_s, s_a, s_c, s_b]


def _calibrated_regime(anomaly_score: float, baseline: float,
                        network_risk: float, macro: bool, features: Dict) -> str:
    """
    Regime is now relative to the agency's own historical anomaly baseline,
    not a fixed global threshold.

    A new agency with baseline=0.15 and current score=0.50 is more suspicious
    than an established high-variance agency with baseline=0.40 at score=0.50.
    """
    geo = float(features.get("geo_velocity_flag", False))
    tps = features.get("threshold_probe_score", 0.0)

    # Absolute adversarial triggers (not relative)
    if network_risk > 0.5 or geo > 0:
        return "Adversarial"

    # Relative threshold: how many standard deviations above baseline?
    # We approximate: if score > baseline + 0.25, it's elevated for THIS agency
    relative_spike = anomaly_score - baseline
    if relative_spike > 0.35 and network_risk > 0.15:
        return "Adversarial"
    if relative_spike > 0.25 or anomaly_score > 0.65 or macro or tps > 0.5:
        return "Liquidity"

    return "Normal"


class IntentEngine:
    def __init__(self, gamma: float = 0.15):
        self.gamma   = gamma
        self._states: Dict[str, IntentState] = {}
        self._rh     = RiskHead()
        self._rh.train()

    def _get(self, aid: str) -> IntentState:
        if aid not in self._states:
            self._states[aid] = IntentState(agency_id=aid)
        return self._states[aid]

    def set_covenant(self, agency_id: str, covenant: str):
        """Called by GovernanceEngine after covenant update so α adjusts."""
        self._get(agency_id).covenant = covenant

    def update(self, agency_id: str, features: Dict, network_risk: float,
               anomaly_score: float, macro_volatility: bool = False) -> Tuple:

        state = self._get(agency_id)

        # ── Update calibrated anomaly baseline (EMA, warm-up = 10 events) ────
        if state.anomaly_n < 10:
            # During warm-up: simple running average
            state.anomaly_baseline = (
                (state.anomaly_baseline * state.anomaly_n + anomaly_score)
                / (state.anomaly_n + 1)
            )
        else:
            # After warm-up: slow EMA (β=0.05 → baseline moves slowly)
            state.anomaly_baseline = 0.95 * state.anomaly_baseline + 0.05 * anomaly_score
        state.anomaly_n += 1

        # ── α-smoothing: blend new evidence with persistent intent memory ─────
        alpha = ALPHA_BY_COVENANT.get(state.covenant, ALPHA_NORMAL)

        q      = _softmax(_rule_scores(features, network_risk))
        p_loss = self._rh.predict({
            **features,
            "network_risk":  network_risk,
            "anomaly_score": anomaly_score,
        })

        # ML adjustment boosts BustOut / dampens Normal proportionally to p_loss
        adj = [0.0] * N
        adj[INTENT_STATES.index("BustOut")]          =  p_loss * self.gamma
        adj[INTENT_STATES.index("LiquidityStress")]  =  p_loss * self.gamma * 0.4
        adj[INTENT_STATES.index("PolicyAbuse")]      =  p_loss * self.gamma * 0.3
        adj[INTENT_STATES.index("Normal")]           = -p_loss * self.gamma * 0.8

        prev = state.probabilities

        # α-EMA: new = α * evidence + (1-α) * memory
        # This means at RESTRICTED (α=0.12), 10 clean bookings only shifts
        # intent ~70% of the way — memory of fraud persists.
        blended = [
            alpha * (q[i] + adj[i]) + (1 - alpha) * prev[i]
            for i in range(N)
        ]
        blended = [max(1e-9, b) for b in blended]
        total   = sum(blended)
        p       = [b / total for b in blended]

        state.probabilities = p
        state.regime = _calibrated_regime(
            anomaly_score, state.anomaly_baseline,
            network_risk, macro_volatility, features,
        )

        sp = sorted(p, reverse=True)
        ambiguous = (sp[0] - sp[1]) < 0.10

        return p, state.regime, ambiguous

    def get_dominant_intent(self, aid: str) -> str:
        return INTENT_STATES[self._get(aid).probabilities.index(
            max(self._get(aid).probabilities))]

    def get_probabilities(self, aid: str) -> Dict:
        return dict(zip(INTENT_STATES, self._get(aid).probabilities))

    def get_anomaly_baseline(self, aid: str) -> float:
        return self._get(aid).anomaly_baseline

    def serialize_state(self, aid: str) -> Dict:
        """Export intent state for persistence across restarts."""
        s = self._get(aid)
        return {
            "agency_id":        s.agency_id,
            "probabilities":    s.probabilities,
            "regime":           s.regime,
            "anomaly_baseline": s.anomaly_baseline,
            "anomaly_n":        s.anomaly_n,
            "covenant":         s.covenant,
        }

    def restore_state(self, data: Dict):
        """Restore intent state after restart — no more memory loss."""
        aid   = data["agency_id"]
        state = self._get(aid)
        state.probabilities    = data["probabilities"]
        state.regime           = data["regime"]
        state.anomaly_baseline = data["anomaly_baseline"]
        state.anomaly_n        = data["anomaly_n"]
        state.covenant         = data.get("covenant", "NORMAL")
