"""
Economic Policy Engine
======================
Generates a purpose-built borderline event stream that stays at WATCHLIST/RESTRICTED
(never escalates to BLOCKED) so λ and μ actually change booking decisions.

The key insight: instead of fighting the anomaly detector, we directly construct
events with controlled ambiguity scores and inject them into governance, bypassing
the trained IsolationForest for the economic policy demo only.
"""
import random
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import List, Dict, Tuple
from engine.guardrails import GuardrailConfig, StructuralGuardrails, GuardrailResult
from engine.covenants import CovenantEngine, CovenantState
from engine.intent_engine import IntentEngine, INTENT_STATES
from engine.network_risk import NetworkRiskEngine
from engine.explanations import (
    ExplainabilityLogger, flag_manual_review, ReviewAction,
    OPS_COST_MANUAL_REVIEW, OPS_COST_FRICTION, OPS_COST_BLOCK_AND_ALERT
)


@dataclass
class PolicyDecision:
    event_idx:      int
    amount:         float
    lead_time:      int
    is_refundable:  bool
    anomaly_score:  float
    network_risk:   float
    intent:         Dict[str, float]
    dominant:       str
    dominant_prob:  float
    is_ambiguous:   bool
    covenant:       str
    review_action:  str
    ops_cost:       float
    booking_allowed_base:   bool   # what covenant engine decided
    booking_allowed_lambda: bool   # after λ override
    lambda_triggered:       bool   # did λ change the decision?
    mu_triggered:           bool   # did μ reroute the review?
    explanation:    str


def run_economic_policy(lam: float, mu: float, n_events: int = 40, seed: int = 42) -> Tuple[List[PolicyDecision], Dict]:
    """
    Run borderline scenario with λ/μ policy overrides.
    Returns list of decisions + summary stats.
    """
    random.seed(seed)
    agency_id = f"AGY-BORDERLINE-{seed}"
    now = datetime.utcnow() - timedelta(days=5)

    # Build controlled borderline events: anomaly 0.30-0.55, intent genuinely split
    events = _generate_borderline_events(agency_id, n_events, now, seed)

    # Run through covenant + intent engines only (no IsolationForest)
    intent_eng   = IntentEngine(gamma=0.15)
    covenant_eng = CovenantEngine()
    network_eng  = NetworkRiskEngine()
    guardrails   = StructuralGuardrails(GuardrailConfig(total_portfolio_exposure=5_000_000))

    decisions: List[PolicyDecision] = []
    book_idx = 0

    for ev in events:
        if ev["event_type"] != "BOOK_ATTEMPT":
            network_eng.ingest_event(ev)
            continue

        book_idx += 1
        network_eng.ingest_event(ev)

        # Use pre-computed anomaly from event (controlled 0.30-0.55)
        anomaly = ev["_anomaly"]
        nr      = network_eng.get_network_risk(agency_id)

        # Build temporal features matching what intent engine expects
        tf = _build_tf(ev)

        # Intent update
        ip_list, regime, ambig = intent_eng.update(agency_id, tf, nr, anomaly, False)
        ip  = dict(zip(INTENT_STATES, ip_list))
        dom = max(ip, key=ip.get)
        dom_p = ip[dom]

        # Covenant update
        cov_old, cov_new, cov_reason = covenant_eng.update(
            agency_id, dom, anomaly, ambig, regime, features=tf)
        intent_eng.set_covenant(agency_id, cov_new.value)

        # Base booking decision (covenant only)
        base_allowed = (cov_new != CovenantState.BLOCKED and
                        ev["amount"] <= 20000)

        # Base review action
        base_ra, base_reason, base_cost = flag_manual_review(
            is_ambiguous=ambig, regime=regime, anomaly_score=anomaly,
            covenant=cov_new.value, dominant_intent=dom, features=tf)

        # ── λ policy override ─────────────────────────────────────────────────
        lambda_triggered = False
        final_allowed    = base_allowed
        final_ra         = base_ra
        final_cost       = base_cost

        if base_allowed:
            # High λ (loss-averse): block ambiguous bookings where intent is split
            if lam >= 1.2 and ambig and dom_p < 0.52:
                final_allowed    = False
                final_ra         = ReviewAction.BLOCK_AND_ALERT
                final_cost       = OPS_COST_BLOCK_AND_ALERT
                lambda_triggered = True

            # Medium-high λ: add friction to borderline non-ambiguous
            elif lam >= 0.9 and not ambig and dom in ("LiquidityStress", "PolicyAbuse") and dom_p < 0.60:
                if final_ra == ReviewAction.NONE:
                    final_ra    = ReviewAction.FRICTION
                    final_cost  = OPS_COST_FRICTION
                    lambda_triggered = True

            # Low λ (permissive): allow even mild policy-abuse signals cleanly
            elif lam <= 0.3 and dom in ("LiquidityStress","PolicyAbuse") and anomaly < 0.45:
                final_ra    = ReviewAction.NONE
                final_cost  = 0.0
                lambda_triggered = final_ra != base_ra

        # ── μ policy override ─────────────────────────────────────────────────
        mu_triggered = False
        if final_ra == ReviewAction.MANUAL_REVIEW and mu >= 1.0:
            # High ops pressure: reroute $15 manual review → $3 friction
            final_ra     = ReviewAction.FRICTION
            final_cost   = OPS_COST_FRICTION
            mu_triggered = True
        elif final_ra == ReviewAction.FRICTION and mu <= 0.1 and not ambig:
            # Very low ops pressure: upgrade friction → manual review (be thorough)
            final_ra     = ReviewAction.MANUAL_REVIEW
            final_cost   = OPS_COST_MANUAL_REVIEW
            mu_triggered = True

        # Build explanation
        expl_parts = [f"Anomaly: {anomaly:.2f}. Intent: {dom} ({dom_p:.0%})."]
        if ambig:
            expl_parts.append("⚠️ Ambiguous — top-2 intents within 10%.")
        if cov_old != cov_new:
            expl_parts.append(f"Covenant: {cov_old.value}→{cov_new.value}.")
        if lambda_triggered:
            if not final_allowed:
                expl_parts.append(f"🔴 λ={lam:.1f}: loss-averse policy blocked ambiguous booking.")
            else:
                expl_parts.append(f"🟡 λ={lam:.1f}: friction added to borderline intent.")
        if mu_triggered:
            if final_ra == ReviewAction.FRICTION:
                expl_parts.append(f"💰 μ={mu:.1f}: manual review (${OPS_COST_MANUAL_REVIEW:.0f}) → friction (${OPS_COST_FRICTION:.0f}).")
            else:
                expl_parts.append(f"🔍 μ={mu:.1f}: friction upgraded to manual review (thorough mode).")
        expl_parts.append("✅ Allowed." if final_allowed else "🚫 Blocked.")

        decisions.append(PolicyDecision(
            event_idx=book_idx, amount=ev["amount"],
            lead_time=ev["lead_time_days"], is_refundable=ev["is_refundable"],
            anomaly_score=anomaly, network_risk=nr,
            intent=ip, dominant=dom, dominant_prob=dom_p,
            is_ambiguous=ambig, covenant=cov_new.value,
            review_action=str(final_ra), ops_cost=final_cost,
            booking_allowed_base=base_allowed, booking_allowed_lambda=final_allowed,
            lambda_triggered=lambda_triggered, mu_triggered=mu_triggered,
            explanation=" ".join(expl_parts),
        ))

    # Summary
    n   = len(decisions)
    from collections import Counter
    ra_counts = Counter(d.review_action for d in decisions)
    summary = {
        "n_books":          n,
        "allowed":          sum(1 for d in decisions if d.booking_allowed_lambda),
        "blocked":          sum(1 for d in decisions if not d.booking_allowed_lambda),
        "lambda_flips":     sum(1 for d in decisions if d.lambda_triggered),
        "mu_reroutes":      sum(1 for d in decisions if d.mu_triggered),
        "n_manual":         ra_counts.get("ReviewAction.MANUAL_REVIEW", 0) + ra_counts.get("MANUAL_REVIEW", 0),
        "n_friction":       ra_counts.get("ReviewAction.FRICTION", 0) + ra_counts.get("FRICTION", 0),
        "n_block_alert":    ra_counts.get("ReviewAction.BLOCK_AND_ALERT", 0) + ra_counts.get("BLOCK_AND_ALERT", 0),
        "n_clean":          ra_counts.get("ReviewAction.NONE", 0) + ra_counts.get("NONE", 0),
        "ops_cost":         sum(d.ops_cost for d in decisions),
        "risk_avoided":     sum(d.amount for d in decisions if not d.booking_allowed_lambda),
        "gmv_allowed":      sum(d.amount for d in decisions if d.booking_allowed_lambda),
        "covenants":        [d.covenant for d in decisions],
    }
    return decisions, summary


def _generate_borderline_events(agency_id, n, start_time, seed):
    """Generate controlled borderline events with pre-computed anomaly scores."""
    random.seed(seed)
    events = []
    t = start_time

    for i in range(n):
        t += timedelta(hours=random.uniform(8, 28))  # moderate pacing

        # Controlled anomaly: 0.28-0.58 (clearly in ambiguous zone, never 0.70+)
        # Oscillates so some bookings are cleaner, some more suspicious
        phase   = i / max(n - 1, 1)
        anomaly = 0.28 + 0.25 * abs((phase * 3.5) % 1.0 - 0.5) + random.gauss(0, 0.04)
        anomaly = max(0.25, min(0.58, anomaly))

        # Amount: gentle drift, no dramatic escalation
        amount  = 1400 + 600 * phase + random.gauss(0, 200)
        amount  = max(400, round(amount, 2))

        # Lead time: mild compression
        lead    = max(2, int(12 - 5 * phase + random.gauss(0, 2)))

        # Refundable: mixed, leans non-refundable under pressure
        refund  = random.random() < (0.55 - 0.15 * phase)

        events.append({
            "agency_id":      agency_id,
            "event_type":     "BOOK_ATTEMPT",
            "timestamp":      t,
            "amount":         amount,
            "currency":       "USD",
            "lead_time_days": lead,
            "is_refundable":  refund,
            "device_id":      f"DEV-{(i // 4) % 6:02d}",   # moderate churn
            "ip_address":     f"185.{50 + (i//8)}.{random.randint(1,254)}.1",
            "region":         "EMEA",
            "payment_id":     f"PAY-{(i // 5) % 5:02d}",
            "scenario":       "borderline",
            "_anomaly":       anomaly,
        })

        # Occasional cancel to add signal variety
        if i > 0 and random.random() < 0.15:
            tc = t + timedelta(hours=random.uniform(1, 6))
            events.append({
                "agency_id": agency_id, "event_type": "CANCEL",
                "timestamp": tc, "amount": 0, "currency": "USD",
                "lead_time_days": 0, "is_refundable": False,
                "device_id": f"DEV-{(i//4)%6:02d}", "ip_address": f"185.50.1.1",
                "region": "EMEA", "payment_id": f"PAY-{(i//5)%5:02d}",
                "scenario": "borderline", "_anomaly": 0.0,
            })

    return events


def _build_tf(ev):
    """Build minimal temporal features for intent engine from a single event."""
    phase = 0.5  # borderline events are always mid-range
    return {
        "booking_frequency":    0.04 + random.gauss(0, 0.01),
        "avg_booking_value":    ev["amount"],
        "avg_lead_time":        ev["lead_time_days"],
        "lead_time_contraction":0.12 + random.gauss(0, 0.04),
        "refund_ratio":         0.45 + random.gauss(0, 0.08),
        "cancel_ratio":         0.12 + random.gauss(0, 0.03),
        "device_churn":         0.18 + random.gauss(0, 0.04),
        "velocity_of_velocity": 0.005 + random.gauss(0, 0.002),
        "amount_escalation":    0.06 + random.gauss(0, 0.02),
        "off_hours_ratio":      0.28 + random.gauss(0, 0.06),
        "threshold_probe_score":0.08 + random.gauss(0, 0.03),
        "geo_velocity_flag":    False,
        "sudden_destination_change": False,
    }
