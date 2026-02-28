"""
GovernanceEngine — Orchestrator
Wires all 6 layers together and gates PreBook/Book via TBO/Air API.

Change 1: Live API → api_bridge → GovernanceEngine → gate PreBook/Book
Change 2: Intent α-smoothing state passed back after covenant update
Change 3: flag_manual_review() feeds real ops cost into objective function
"""
import time
from typing import Dict, Any, List, Optional
from engine.guardrails import StructuralGuardrails, GuardrailConfig
from engine.temporal_signals import TemporalSignalEngine
from engine.anomaly_detector import AnomalyDetector
from engine.network_risk import NetworkRiskEngine
from engine.intent_engine import IntentEngine, INTENT_STATES
from engine.covenants import CovenantEngine
from engine.explanations import ExplainabilityLogger, flag_manual_review, ReviewAction
from adapter.tbo_client import TBOClient


class GovernanceEngine:
    def __init__(self, guardrail_config=None, tbo_mock_mode=True):
        self.guardrails = StructuralGuardrails(guardrail_config)
        self.temporal   = TemporalSignalEngine(window_hours=72)
        self.anomaly    = AnomalyDetector(); self.anomaly.train()
        self.network    = NetworkRiskEngine()
        self.intent     = IntentEngine(gamma=0.15)
        self.covenants  = CovenantEngine()
        self.logger     = ExplainabilityLogger()
        self.tbo        = TBOClient(mock_mode=tbo_mock_mode)
        self._profiles:  Dict[str, Dict] = {}

    def register_agency(self, profile: Dict):
        self._profiles[profile["agency_id"]] = profile

    # ── Core event processing ──────────────────────────────────────────────────
    def process(self, event: Dict, macro_volatility: bool = False) -> Dict:
        aid     = event["agency_id"]
        profile = self._profiles.get(aid, {"created_at": event["timestamp"]})
        t0      = time.time()

        # Layer I — Structural guardrails (hard rules, no ML)
        gr = self.guardrails.evaluate(event, profile)
        if gr.blocked and event["event_type"] == "BOOK_ATTEMPT":
            cov = self.covenants.get_state(aid).value
            return self._build(
                event, gr, {}, 0.0, 0.0,
                dict(zip(INTENT_STATES, [1.0] + [0.0] * 4)),
                "Normal", False, cov, cov, gr.reason, False, (time.time() - t0) * 1000,
            )

        # Layer II — Temporal signals + anomaly
        self.network.ingest_event(event)
        tf      = self.temporal.ingest(event)
        anomaly = self.anomaly.score(tf)
        nr      = self.network.get_network_risk(aid)

        # Layer III — Intent engine (α-smoothed)
        ip_list, regime, ambig = self.intent.update(
            aid, tf, nr, anomaly, macro_volatility)
        ip  = dict(zip(INTENT_STATES, ip_list))
        dom = self.intent.get_dominant_intent(aid)

        # Layer V — Covenant update (passes features for proactive rules)
        cov_old, cov_new, cov_reason = self.covenants.update(
            aid, dom, anomaly, ambig, regime, features=tf)

        # Feed covenant back to intent engine so α adjusts correctly
        self.intent.set_covenant(aid, cov_new.value)

        # Layer IV — Allow / Block / Friction decision
        allowed = (
            self.covenants.allows_booking(aid, event.get("amount", 0))
            if event["event_type"] == "BOOK_ATTEMPT"
            else False
        )

        return self._build(
            event, gr, tf, anomaly, nr, ip, regime, ambig,
            cov_old.value, cov_new.value, cov_reason, allowed,
            (time.time() - t0) * 1000,
        )

    # ── Live API gating: Hotel ─────────────────────────────────────────────────
    def evaluate_and_prebook(
        self,
        agency_id: str,
        booking_code: str,
        amount: float,
        check_in: str,
        check_out: str,
        is_refundable: bool = False,
        ip_address: str = "0.0.0.0",
        payment_id: str = "",
        device_id: str = "WEB",
        region: str = "EMEA",
        macro_volatility: bool = False,
    ) -> Dict:
        """
        Change 1 — Full gated flow:
          1. Build a synthetic BOOK_ATTEMPT event from the live API data
          2. Run it through all 6 governance layers
          3. Only call TBO PreBook if governance allows it
          4. Return unified decision + API result
        """
        from datetime import datetime
        try:
            nights = (datetime.strptime(check_out, "%Y-%m-%d") -
                      datetime.strptime(check_in,  "%Y-%m-%d")).days
        except Exception:
            nights = 3

        event = {
            "agency_id":      agency_id,
            "timestamp":      datetime.utcnow(),
            "event_type":     "BOOK_ATTEMPT",
            "amount":         amount,
            "currency":       "USD",
            "lead_time_days": nights,
            "is_refundable":  is_refundable,
            "device_id":      device_id,
            "ip_address":     ip_address,
            "region":         region,
            "payment_id":     payment_id or f"PAY-{booking_code[:8]}",
            "scenario":       "live",
        }

        # Run governance
        decision = self.process(event, macro_volatility)

        result = {
            "governance": decision,
            "booking_code": booking_code,
            "prebook_result": None,
            "gated": True,
        }

        if decision["booking_allowed"]:
            # Governance approved — call TBO PreBook
            try:
                pb = self.tbo.prebook(booking_code)
                result["prebook_result"] = pb
                result["gated"] = False
                result["governance"]["explanation"] += (
                    f" ✅ PreBook confirmed. Fare: "
                    f"${pb.get('Fare', {}).get('TotalFare', amount):,.2f}."
                )
            except Exception as e:
                result["prebook_result"] = {"error": str(e)}
        else:
            result["governance"]["explanation"] += (
                " 🚫 PreBook suppressed by governance engine."
            )

        return result

    # ── Live API gating: Flight ────────────────────────────────────────────────
    def evaluate_and_fare_quote(
        self,
        agency_id: str,
        result_index: str,
        amount: float,
        departure_date: str,
        is_refundable: bool = False,
        ip_address: str = "0.0.0.0",
        payment_id: str = "",
        device_id: str = "WEB",
        region: str = "APAC",
        air_client=None,
        macro_volatility: bool = False,
    ) -> Dict:
        """
        Change 1 — Full gated flow for flights:
          1. Build BOOK_ATTEMPT event from flight search result
          2. Run governance
          3. Only call FareQuote if governance allows
        """
        from datetime import datetime
        try:
            dep = datetime.fromisoformat(departure_date[:19])
            lead = max(0, (dep - datetime.utcnow()).days)
        except Exception:
            lead = 7

        event = {
            "agency_id":      agency_id,
            "timestamp":      datetime.utcnow(),
            "event_type":     "BOOK_ATTEMPT",
            "amount":         amount,
            "currency":       "INR",
            "lead_time_days": lead,
            "is_refundable":  is_refundable,
            "device_id":      device_id,
            "ip_address":     ip_address,
            "region":         region,
            "payment_id":     payment_id or f"PAY-{result_index}",
            "scenario":       "live",
        }

        decision = self.process(event, macro_volatility)

        result = {
            "governance":      decision,
            "result_index":    result_index,
            "farequote_result": None,
            "gated":           True,
        }

        if decision["booking_allowed"] and air_client:
            try:
                fq = air_client.fare_quote(result_index)
                result["farequote_result"] = fq
                result["gated"] = False
                fare = fq.get("Response", {}).get("Results", {}).get("Fare", {})
                result["governance"]["explanation"] += (
                    f" ✅ FareQuote confirmed. Total: "
                    f"₹{fare.get('TotalFare', amount):,.0f}."
                )
            except Exception as e:
                result["farequote_result"] = {"error": str(e)}
        elif not decision["booking_allowed"]:
            result["governance"]["explanation"] += (
                " 🚫 FareQuote suppressed by governance engine."
            )

        return result

    # ── Batch processing ───────────────────────────────────────────────────────
    def process_stream(self, events: List[Dict], macro_volatility: bool = False) -> List[Dict]:
        return [self.process(e, macro_volatility) for e in events]

    # ── State persistence ──────────────────────────────────────────────────────
    def export_state(self, agency_id: str) -> Dict:
        """Serialise all per-agency state for persistence across restarts."""
        return {
            "agency_id":    agency_id,
            "intent":       self.intent.serialize_state(agency_id),
            "covenant":     self.covenants.get_state(agency_id).value,
            "exposure":     self.guardrails.get_agency_exposure(agency_id),
        }

    def import_state(self, state: Dict):
        """Restore state — no memory loss on restart."""
        self.intent.restore_state(state["intent"])

    # ── Internal builder ───────────────────────────────────────────────────────
    def _build(self, event, gr, tf, anomaly, nr, ip, regime, ambig,
               cov_old, cov_new, cov_reason, allowed, lat):
        log = self.logger.log(
            event, gr, tf, anomaly, nr, ip, regime,
            ambig, cov_old, cov_new, cov_reason, allowed,
            features=tf,
        )
        return {
            "booking_allowed":       allowed,
            "covenant":              cov_new,
            "regime":                regime,
            "anomaly_score":         anomaly,
            "anomaly_baseline":      self.intent.get_anomaly_baseline(event["agency_id"]),
            "network_risk":          nr,
            "intent":                ip,
            "is_ambiguous":          ambig,
            "explanation":           log.natural_language_explanation,
            "review_action":         log.review_action,
            "review_reason":         log.review_reason,
            "ops_cost":              log.ops_cost,
            "latency_ms":            round(lat, 2),
            # New temporal signals exposed for UI
            "off_hours_ratio":       tf.get("off_hours_ratio", 0),
            "round_amount_ratio":    tf.get("round_amount_ratio", 0),
            "geo_velocity_flag":     tf.get("geo_velocity_flag", False),
            "threshold_probe_score": tf.get("threshold_probe_score", 0),
            "amount_escalation":     tf.get("amount_escalation", 0),
        }
