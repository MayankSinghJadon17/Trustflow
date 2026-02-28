from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict
from enum import Enum

class ReviewAction(str, Enum):
    NONE             = "NONE"
    MANUAL_REVIEW    = "MANUAL_REVIEW"    # ambiguous signal — human should decide
    BLOCK_AND_ALERT  = "BLOCK_AND_ALERT"  # adversarial — block immediately + notify ops
    FRICTION         = "FRICTION"         # ask for extra docs / 3DS / delay settlement

@dataclass
class DecisionLog:
    timestamp: str
    agency_id: str
    event_type: str
    amount: float
    guardrail_blocked: bool
    guardrail_reason: str
    anomaly_score: float
    temporal_features: Dict[str, float]
    network_risk: float
    intent_probabilities: Dict[str, float]
    regime: str
    is_ambiguous: bool
    covenant_old: str
    covenant_new: str
    covenant_reason: str
    booking_allowed: bool
    natural_language_explanation: str
    review_action: str = ReviewAction.NONE          # NEW
    review_reason: str = ""                         # NEW
    ops_cost: float = 0.0                           # NEW — for objective function

ORDER = ["PREMIUM", "NORMAL", "WATCHLIST", "RESTRICTED", "BLOCKED"]

# Ops cost constants (USD per event)
OPS_COST_MANUAL_REVIEW   = 15.0
OPS_COST_BLOCK_AND_ALERT = 5.0
OPS_COST_FRICTION        = 3.0
OPS_COST_NONE            = 0.0


def flag_manual_review(
    is_ambiguous: bool,
    regime: str,
    anomaly_score: float,
    covenant: str,
    dominant_intent: str,
    features: Dict,
) -> tuple:
    """
    Decide what action to take beyond allow/block.
    Returns (ReviewAction, reason_str, ops_cost)

    This makes the objective function real:
      Objective = Σ(GMV·e^{-ρΔt} − λ·ExpectedLoss − μ·OpsCost)
    Manual review has a real ops cost but prevents expected loss.
    """
    # ── Adversarial regime → immediate block + alert ops team ────────────────
    if regime == "Adversarial":
        return (
            ReviewAction.BLOCK_AND_ALERT,
            f"Adversarial regime detected (anomaly={anomaly_score:.2f}). "
            f"Ops team alerted. Agency placed under immediate review.",
            OPS_COST_BLOCK_AND_ALERT,
        )

    # ── Geo-velocity or threshold probing → friction ──────────────────────────
    if features.get("geo_velocity_flag") or features.get("threshold_probe_score", 0) > 0.4:
        return (
            ReviewAction.FRICTION,
            "Suspicious pattern (geo-velocity or threshold probing). "
            "Applying friction: additional KYC docs required before settlement.",
            OPS_COST_FRICTION,
        )

    # ── Ambiguous signal in a non-NORMAL covenant → manual review ─────────────
    if is_ambiguous and covenant not in ("NORMAL", "PREMIUM"):
        return (
            ReviewAction.MANUAL_REVIEW,
            f"Ambiguous intent signal (top-2 intents within 10%) while covenant={covenant}. "
            f"Queued for human analyst review before next booking window.",
            OPS_COST_MANUAL_REVIEW,
        )

    # ── BustOut intent dominant but not yet BLOCKED → friction ────────────────
    if dominant_intent == "BustOut" and covenant not in ("BLOCKED",):
        return (
            ReviewAction.FRICTION,
            "BustOut intent dominant but covenant not yet BLOCKED. "
            "Applying friction: settlement held pending review.",
            OPS_COST_FRICTION,
        )

    # ── High anomaly on WATCHLIST+ → manual review ────────────────────────────
    if anomaly_score > 0.65 and covenant in ("WATCHLIST", "RESTRICTED"):
        return (
            ReviewAction.MANUAL_REVIEW,
            f"High anomaly score ({anomaly_score:.2f}) on {covenant} agency. "
            f"Queued for manual review.",
            OPS_COST_MANUAL_REVIEW,
        )

    return ReviewAction.NONE, "", OPS_COST_NONE


class ExplainabilityLogger:
    def __init__(self):
        self._logs: List[DecisionLog] = []

    def log(self, event, guardrail_result, temporal_features, anomaly_score,
            network_risk, intent_probs, regime, is_ambiguous,
            covenant_old, covenant_new, covenant_reason, booking_allowed,
            features: Dict = None):

        features = features or temporal_features
        dominant = max(intent_probs, key=intent_probs.get)

        # Determine review action
        review_action, review_reason, ops_cost = flag_manual_review(
            is_ambiguous=is_ambiguous,
            regime=regime,
            anomaly_score=anomaly_score,
            covenant=covenant_new,
            dominant_intent=dominant,
            features=features,
        )

        expl = _explain(
            event, guardrail_result, temporal_features, anomaly_score,
            network_risk, intent_probs, regime, is_ambiguous,
            covenant_old, covenant_new, booking_allowed,
            review_action, review_reason,
        )

        entry = DecisionLog(
            timestamp=event["timestamp"].isoformat(),
            agency_id=event["agency_id"],
            event_type=event["event_type"],
            amount=event.get("amount", 0.0),
            guardrail_blocked=guardrail_result.blocked,
            guardrail_reason=guardrail_result.reason,
            anomaly_score=round(anomaly_score, 4),
            temporal_features={
                k: round(v, 4) if isinstance(v, float) else v
                for k, v in temporal_features.items()
            },
            network_risk=round(network_risk, 4),
            intent_probabilities={k: round(v, 4) for k, v in intent_probs.items()},
            regime=regime,
            is_ambiguous=is_ambiguous,
            covenant_old=covenant_old,
            covenant_new=covenant_new,
            covenant_reason=covenant_reason,
            booking_allowed=booking_allowed,
            natural_language_explanation=expl,
            review_action=review_action,
            review_reason=review_reason,
            ops_cost=ops_cost,
        )
        self._logs.append(entry)
        return entry

    def get_logs(self, aid=None):
        return [l for l in self._logs if l.agency_id == aid] if aid else list(self._logs)

    def to_dicts(self, aid=None):
        return [asdict(l) for l in self.get_logs(aid)]

    def total_ops_cost(self, aid=None):
        return sum(l.ops_cost for l in self.get_logs(aid))


def _explain(event, gr, tf, anomaly, nr, ip, regime, ambig,
             cov_old, cov_new, allowed, review_action, review_reason):
    if gr.blocked:
        return f"❌ Blocked by guardrail: {gr.reason}"

    parts = []

    # Anomaly
    if anomaly > 0.7:
        parts.append(f"⚠️ High anomaly ({anomaly:.2f}).")
    elif anomaly > 0.4:
        parts.append(f"🔶 Moderate anomaly ({anomaly:.2f}).")

    # Temporal signals
    lt   = tf.get("avg_lead_time", 21)
    lc   = tf.get("lead_time_contraction", 0)
    freq = tf.get("booking_frequency", 0)
    rr   = tf.get("refund_ratio", 0)
    vv   = tf.get("velocity_of_velocity", 0)
    esc  = tf.get("amount_escalation", 0)
    ohr  = tf.get("off_hours_ratio", 0)
    tps  = tf.get("threshold_probe_score", 0)
    geo  = tf.get("geo_velocity_flag", False)

    if lc > 0.4:   parts.append(f"Lead-time collapse: avg {lt:.1f}d.")
    if freq > 0.1: parts.append(f"Velocity elevated at {freq:.3f}/hr.")
    if vv > 0.02:  parts.append(f"Velocity-of-velocity spike ({vv:.4f}).")
    if rr > 0.6:   parts.append(f"High refund ratio ({rr:.0%}).")
    if nr > 0.5:   parts.append(f"Network risk elevated ({nr:.2f}).")
    if geo:        parts.append("⚠️ Geo-velocity anomaly — IP location impossible.")
    if tps > 0.4:  parts.append(f"⚠️ Threshold probing detected ({tps:.0%} of bookings).")
    if ohr > 0.5:  parts.append(f"Off-hours booking pattern ({ohr:.0%} of bookings).")
    if esc > 0.2:  parts.append(f"Amount escalation slope {esc:.2f}x — bust-out ramp.")

    # Intent
    dominant = max(ip, key=ip.get)
    parts.append(f"Dominant intent: {dominant} ({ip[dominant]:.0%}).")

    if ambig:
        parts.append("Signal ambiguity — friction applied.")

    if cov_old != cov_new:
        d = "downgraded" if ORDER.index(cov_new) > ORDER.index(cov_old) else "upgraded"
        parts.append(f"Covenant {d}: {cov_old}→{cov_new}.")

    if regime != "Normal":
        parts.append(f"Regime: {regime}.")

    # Review action
    if review_action == ReviewAction.BLOCK_AND_ALERT:
        parts.append(f"🚨 {review_reason}")
    elif review_action == ReviewAction.MANUAL_REVIEW:
        parts.append(f"👁 {review_reason}")
    elif review_action == ReviewAction.FRICTION:
        parts.append(f"🔒 {review_reason}")

    parts.append("✅ Booking allowed." if allowed else "❌ Booking blocked by covenant.")
    return " ".join(parts) or "Booking processed normally."
