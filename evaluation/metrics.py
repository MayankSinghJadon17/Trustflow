"""
MetricsEngine — Objective function with real ops costs from flag_manual_review().

Objective = Σ(GMV·e^{-ρΔt} − λ·ExpectedLoss − μ·OpsCost)

OpsCost is now real:
  - MANUAL_REVIEW    = $15 per event
  - BLOCK_AND_ALERT  = $5 per event
  - FRICTION         = $3 per event
  - NONE             = $0

This makes the trade-off real: too many manual reviews hurts the objective
even if they prevent loss, forcing the system to be precise not just cautious.
"""
import math
from typing import List
from dataclasses import dataclass, field

@dataclass
class ObjectiveParams:
    lambda_loss:  float = 0.8     # weight on expected loss
    mu_ops:       float = 0.2     # weight on ops cost
    rho:          float = 0.001   # latency discount rate
    loss_rate_bust_out:       float = 0.95
    loss_rate_collusive:      float = 0.67
    loss_rate_liquidity:      float = 0.30
    loss_rate_normal:         float = 0.01

@dataclass
class BookingRecord:
    agency_id:            str
    timestamp:            object
    amount:               float
    allowed_governance:   bool
    allowed_static:       bool
    covenant_state:       str
    true_scenario:        str
    processing_latency_ms: float = 0.0
    review_action:        str   = "NONE"    # from flag_manual_review()
    ops_cost:             float = 0.0       # actual cost from logger

@dataclass
class MetricsSummary:
    total_gmv_governance:       float = 0
    total_gmv_static:           float = 0
    expected_loss_governance:   float = 0
    expected_loss_static:       float = 0
    ops_cost_governance:        float = 0
    objective_governance:       float = 0
    objective_static:           float = 0
    objective_improvement_pct:  float = 0
    precision_bust_out:         float = 0
    recall_bust_out:            float = 0
    false_positive_rate:        float = 0
    # Breakdown of review actions
    n_manual_review:            int   = 0
    n_block_and_alert:          int   = 0
    n_friction:                 int   = 0
    n_clean:                    int   = 0

RATES = {
    "bust_out":          0.95,
    "collusive_cluster": 0.67,
    "liquidity_stress":  0.30,
    "live_hotel":        0.05,
    "live_flight":       0.05,
    "live":              0.05,
    "normal":            0.01,
}

class MetricsEngine:
    def __init__(self, params: ObjectiveParams = None):
        self.params   = params or ObjectiveParams()
        self._records: List[BookingRecord] = []

    def record(self, r: BookingRecord):
        self._records.append(r)

    def compute(self) -> MetricsSummary:
        p = self.params
        s = MetricsSummary()

        for r in self._records:
            disc = math.exp(-p.rho * r.processing_latency_ms / 60_000)
            lr   = RATES.get(r.true_scenario, p.loss_rate_normal)

            if r.allowed_governance:
                s.total_gmv_governance      += r.amount * disc
                s.expected_loss_governance  += r.amount * lr * disc
            if r.allowed_static:
                s.total_gmv_static          += r.amount * disc
                s.expected_loss_static      += r.amount * lr * disc

            # Real ops cost from flag_manual_review()
            s.ops_cost_governance += r.ops_cost

            # Count review actions
            if r.review_action == "MANUAL_REVIEW":    s.n_manual_review    += 1
            elif r.review_action == "BLOCK_AND_ALERT": s.n_block_and_alert += 1
            elif r.review_action == "FRICTION":        s.n_friction        += 1
            else:                                      s.n_clean           += 1

        s.objective_governance = (s.total_gmv_governance
                                  - p.lambda_loss * s.expected_loss_governance
                                  - p.mu_ops      * s.ops_cost_governance)
        s.objective_static     = (s.total_gmv_static
                                  - p.lambda_loss * s.expected_loss_static)

        if s.objective_static:
            s.objective_improvement_pct = (
                (s.objective_governance - s.objective_static) / abs(s.objective_static) * 100
            )

        # Classification metrics
        tp = fp = fn = tn = 0
        for r in self._records:
            risky   = r.true_scenario in ("bust_out", "collusive_cluster")
            blocked = not r.allowed_governance
            if risky and blocked:     tp += 1
            elif not risky and blocked: fp += 1
            elif risky and not blocked: fn += 1
            else:                     tn += 1

        s.precision_bust_out    = tp / max(tp + fp, 1)
        s.recall_bust_out       = tp / max(tp + fn, 1)
        s.false_positive_rate   = fp / max(fp + tn, 1)
        return s
