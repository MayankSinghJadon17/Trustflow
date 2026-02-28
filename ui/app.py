import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime

from simulation.generator import generate_agency, generate_events, generate_collusive_cluster
from engine.guardrails import GuardrailConfig
from engine.governance import GovernanceEngine
from evaluation.metrics import MetricsEngine, BookingRecord, ObjectiveParams

st.set_page_config(page_title="TrustFlow · Governance Engine", page_icon="🛡️", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@300;400;600;700&family=Space+Mono:wght@400;700&display=swap');
:root{
  --bg:#050a12; --panel:#0b1220; --panel2:#0f172a;
  --text:#e5e7eb; --muted:#94a3b8; --border:rgba(148,163,184,0.12);
  --accent:#38bdf8; --good:#22c55e; --warn:#f59e0b; --bad:#ef4444;
  --radius:14px;
}
html, body, [class*="css"]{
  font-family:'IBM Plex Sans',sans-serif;
  background:var(--bg); color:var(--text);
}
.stApp{background:var(--bg);}
h1,h2,h3{
  font-family:'IBM Plex Sans',sans-serif !important;
  letter-spacing:-0.02em; color:var(--text) !important;
}
h1{font-size:2.05rem !important; font-weight:700 !important; margin-bottom:0.25rem;}
h2{font-size:1.35rem !important; font-weight:700 !important; margin-top:1.0rem;}
h3{font-size:1.05rem !important; font-weight:600 !important; color:var(--muted) !important;}
hr, .stDivider{border-color:var(--border) !important;}
section[data-testid="stSidebar"]{
  background:linear-gradient(180deg,#070d18 0%,#050a12 100%) !important;
  border-right:1px solid var(--border);
}
section[data-testid="stSidebar"] *{color:var(--text);}
.stButton>button{
  background:linear-gradient(90deg,#0284c7 0%,#38bdf8 100%) !important;
  color:#06101c !important;
  border:1px solid rgba(56,189,248,0.35) !important;
  border-radius:12px !important; font-weight:700 !important;
  padding:0.55rem 1.05rem !important;
  box-shadow:0 10px 30px rgba(56,189,248,0.10);
  transition: filter 0.15s, transform 0.15s;
}
.stButton>button:hover{filter:brightness(1.05); transform:translateY(-1px);}
div[data-testid="stMetric"]{
  background:var(--panel); border:1px solid var(--border);
  border-radius:var(--radius); padding:10px 12px;
}
div[data-testid="stMetric"] label{color:var(--muted) !important; font-size:0.82rem !important; text-transform:uppercase; letter-spacing:0.05em;}
div[data-testid="stMetric"] div{font-weight:700;}
div[data-testid="stDataFrame"]{border:1px solid var(--border); border-radius:var(--radius); overflow:hidden;}
button[data-baseweb="tab"]{font-weight:600 !important; color:var(--muted) !important; font-size:0.9rem !important;}
button[data-baseweb="tab"][aria-selected="true"]{color:var(--text) !important; border-bottom:2px solid var(--accent) !important;}
.badge{
  display:inline-block; padding:3px 10px; border-radius:9999px;
  font-family:'Space Mono',monospace; font-size:11px; font-weight:700; letter-spacing:0.04em;
}
.PREMIUM{background:rgba(34,197,94,0.10);color:#86efac;border:1px solid rgba(34,197,94,0.35)}
.NORMAL{background:rgba(56,189,248,0.10);color:#7dd3fc;border:1px solid rgba(56,189,248,0.35)}
.WATCHLIST{background:rgba(245,158,11,0.10);color:#fcd34d;border:1px solid rgba(245,158,11,0.35)}
.RESTRICTED{background:rgba(251,146,60,0.10);color:#fdba74;border:1px solid rgba(251,146,60,0.35)}
.BLOCKED{background:rgba(239,68,68,0.10);color:#fca5a5;border:1px solid rgba(239,68,68,0.35)}
.log-ok,.log-warn,.log-block{
  background:var(--panel2); border:1px solid var(--border);
  border-left-width:4px; padding:10px 14px; margin-bottom:8px;
  border-radius:12px; font-size:0.9rem; line-height:1.55;
}
.log-ok{border-left-color:var(--good);}
.log-warn{border-left-color:var(--warn);}
.log-block{border-left-color:var(--bad);}
.section-header{
  font-size:0.75rem; font-weight:700; text-transform:uppercase;
  letter-spacing:0.08em; color:var(--muted); margin:1.2rem 0 0.4rem 0;
}
.small-muted{color:var(--muted); font-size:0.88rem;}
</style>
""", unsafe_allow_html=True)

COLORS  = {"PREMIUM":"#4ade80","NORMAL":"#60a5fa","WATCHLIST":"#fbbf24","RESTRICTED":"#fb923c","BLOCKED":"#f87171"}
INTENTS = ["Normal","LiquidityStress","PolicyAbuse","AccountCompromise","BustOut"]
ICOLORS = ["#4ade80","#fbbf24","#fb923c","#a78bfa","#f87171"]
ICOLORS_FILL = [
    "rgba(74,222,128,0.5)", "rgba(251,191,36,0.5)", "rgba(251,146,60,0.5)",
    "rgba(167,139,250,0.5)", "rgba(248,113,113,0.5)",
]
DARK = dict(
    template="plotly_dark",
    paper_bgcolor="#050a12",
    plot_bgcolor="#0f172a",
    font=dict(family="IBM Plex Sans", size=13, color="#e5e7eb"),
    margin=dict(l=40, r=30, t=55, b=40),
)
# Default legend style applied per-chart to avoid kwarg conflicts with **DARK
_LEGEND = dict(bgcolor="rgba(0,0,0,0)", borderwidth=0)
SCENARIOS = {
    "normal":            ("🟢 Normal Agency",     "Steady, predictable. Low velocity, balanced lead times."),
    "liquidity_stress":  ("🟡 Liquidity Stress",  "Rising cancellations, refundable bookings spike."),
    "bust_out":          ("🔴 Bust-Out",           "High velocity, device churn, last-minute escalating bookings."),
    "collusive_cluster": ("🟠 Collusive Cluster",  "3 agencies sharing IPs & payment IDs."),
}

# ── Simulation runner ─────────────────────────────────────────────────────────
def run(scenario, n_events=60, macro_vol=False, lambda_loss=0.8, mu_ops=0.2):
    engine  = GovernanceEngine(GuardrailConfig(total_portfolio_exposure=5_000_000), tbo_mock_mode=True)
    metrics = MetricsEngine(ObjectiveParams(lambda_loss=lambda_loss, mu_ops=mu_ops))
    if scenario == "collusive_cluster":
        events = generate_collusive_cluster(3, n_events // 3)
        for aid in {e["agency_id"] for e in events}:
            a = generate_agency("collusive_cluster"); a["agency_id"] = aid; engine.register_agency(a)
    else:
        agency = generate_agency(scenario); engine.register_agency(agency)
        events = generate_events(agency, n_events)
    decisions = []
    for ev in events:
        d = engine.process(ev, macro_vol); d["event"] = ev; d["timestamp"] = ev["timestamp"]
        decisions.append(d)
        if ev["event_type"] == "BOOK_ATTEMPT":
            metrics.record(BookingRecord(
                ev["agency_id"], ev["timestamp"], ev["amount"],
                d["booking_allowed"], ev["amount"] < 50000, d["covenant"], scenario,
                review_action=d.get("review_action", "NONE"),
                ops_cost=d.get("ops_cost", 0.0),
            ))
    return decisions, engine, metrics.compute()


# ── Live Demo (defined BEFORE the sidebar/main so it is always in scope) ─────
def render_live_demo():
    import uuid as _uuid
    from adapter.tbo_client import TBOClient
    from adapter.air_client import AirClient
    from adapter.api_bridge import hotel_search_to_events, flight_search_to_events, build_agency_profile

    st.markdown("## 🏨 Live Demo")
    st.caption("API inventory fetched, converted to booking events, evaluated across all 6 governance layers.")
    st.markdown(
        "<div style='text-align:center;padding:0.6rem 0 0.8rem 0;color:#94a3b8;font-size:0.88rem;letter-spacing:0.03em'>"
        "🏢 Agency &nbsp;→&nbsp; 🏨 Hotel / ✈️ Flight API &nbsp;→&nbsp; 🛡️ Governance Engine &nbsp;→&nbsp; ✅ / ⚠️ / ⛔ Decision"
        "</div>", unsafe_allow_html=True
    )

    DEMO_SCENARIOS = {
        "🟢 Normal Agency":     "normal",
        "🟡 Liquidity Stress":  "liquidity_stress",
        "🔴 Bust-Out Fraud":    "bust_out",
        "🟠 Collusive Cluster": "collusive_cluster",
    }

    col_s1, col_s2 = st.columns(2)
    chosen_label    = col_s1.selectbox("Fraud Scenario", list(DEMO_SCENARIOS.keys()), index=2, key="demo_scenario_sel")
    chosen_scenario = DEMO_SCENARIOS[chosen_label]
    api_type        = col_s2.radio("API Source", ["🏨 Hotels (TBO)", "✈️ Flights (TekTravels)"],
                                   horizontal=True, key="demo_api_type_sel")

    with st.expander("🔌 API Connection Settings", expanded=False):
        st.markdown("Toggle **Live UAT Mode** on when TBO grants you access.")
        cc1, cc2, cc3 = st.columns(3)
        use_live = cc1.toggle("🔴 Live UAT Mode", value=False, key="demo_use_live")
        tbo_user = cc2.text_input("TBO Username", value="",              key="demo_tbo_user")
        tbo_pass = cc3.text_input("TBO Password", value="",              key="demo_tbo_pass", type="password")
        ac1, ac2, ac3 = st.columns(3)
        air_user = ac1.text_input("Air Username", value="Hackathon",     key="demo_air_user")
        air_pass = ac2.text_input("Air Password", value="Hackathon@1234",key="demo_air_pass", type="password")
        air_ip   = ac3.text_input("Your IP",      value="192.168.1.1",   key="demo_air_ip")

    if use_live:
        st.warning("🔴 Live UAT Mode — calling real endpoints.", icon="⚠️")
    else:
        st.info("🟡 Mock Mode — schema-identical data. Flip toggle above when UAT access is granted.", icon="ℹ️")

    if st.button("🚀 Run Demo", type="primary", key="demo_run_btn"):
        with st.spinner("Fetching inventory and running governance engine..."):
            try:
                mock_mode = not use_live

                if "Hotel" in api_type:
                    tbo       = TBOClient(username=tbo_user, password=tbo_pass, mock_mode=mock_mode)
                    raw       = tbo.search("2025-11-20", "2025-11-24", "376565,1345318,1345320,1200255")
                    inventory = raw.get("HotelResult", [])
                    fares_map  = {"normal":[120,145,180,220,260],"liquidity_stress":[180,195,210,225,250],
                                  "bust_out":[800,2200,4800,9800,18500],"collusive_cluster":[1200,1800,2400,3000,3500]}
                    refund_map = {"normal":[True,True,False,True,False],"liquidity_stress":[True,True,True,True,False],
                                  "bust_out":[False,False,False,False,False],"collusive_cluster":[True,True,True,True,True]}
                    rooms_list = ["Deluxe King","Superior Twin","Junior Suite","Executive Room","Penthouse"]
                    if use_live and inventory:
                        expanded = inventory
                        st.success(f"✅ Step 1: TBO UAT — {len(expanded)} real hotels")
                    else:
                        expanded = []
                        for hotel in inventory[:3]:
                            for j, (fare, refund, room) in enumerate(zip(
                                    fares_map[chosen_scenario], refund_map[chosen_scenario], rooms_list)):
                                expanded.append({**hotel, "Rooms": [{
                                    "Name": room, "TotalFare": fare, "Currency": "USD",
                                    "IsRefundable": refund,
                                    "BookingCode": f"{hotel.get('HotelCode','999')}!TB!{3+j}!TB!{_uuid.uuid4().hex[:8]}",
                                }]})
                        st.success(f"✅ Step 1: {len(inventory)} hotels → {len(expanded)} scenario events")
                    agency_id      = f"AGY-HOTEL-{chosen_scenario[:4].upper()}"
                    agency_profile = build_agency_profile(agency_id, f"{chosen_label} Travel Co.", "EMEA", 200000)
                    events         = hotel_search_to_events(expanded, agency_id, region="EMEA")

                else:
                    air = AirClient(username=air_user, password=air_pass, end_user_ip=air_ip, mock_mode=mock_mode)
                    air.authenticate()
                    raw          = air.search("DEL", "BOM", "2025-11-20T00:00:00", is_domestic=True)
                    base_flights = raw.get("Response", {}).get("Results", [])
                    fares_map  = {"normal":[3200,3800,4500,5200,6000],"liquidity_stress":[5000,5500,6000,6800,7500],
                                  "bust_out":[8000,15000,28000,45000,68000],"collusive_cluster":[12000,14000,16000,18000,20000]}
                    refund_map = {"normal":[True,False,True,False,True],"liquidity_stress":[True,True,True,True,False],
                                  "bust_out":[False,False,False,False,False],"collusive_cluster":[True,True,True,True,True]}
                    routes   = [("DEL","BOM"),("DEL","MAA"),("BOM","CCU"),("HYD","DEL"),("PNQ","DEL")]
                    airlines = [("AI","Air India"),("6E","IndiGo"),("SG","SpiceJet"),("IX","Air Asia"),("G8","GoFirst")]
                    if use_live and base_flights:
                        expanded = base_flights
                        st.success(f"✅ Step 1: TekTravels UAT — {len(expanded)} real flights")
                    else:
                        expanded = []
                        for i, (fare, refund) in enumerate(zip(fares_map[chosen_scenario], refund_map[chosen_scenario])):
                            orig, dest   = routes[i % len(routes)]
                            acode, aname = airlines[i % len(airlines)]
                            dep = f"2025-11-20T{6+i*2:02d}:00:00"
                            arr = f"2025-11-20T{8+i*2:02d}:30:00"
                            expanded.append({
                                "ResultIndex": f"OB{i+1}", "IsRefundable": refund,
                                "ValidatingAirline": acode,
                                "Fare": {"BaseFare": fare*0.8,"Tax": fare*0.2,"TotalFare": fare,"Currency":"INR","OfferedFare": fare},
                                "Segments": [[{
                                    "Airline": {"AirlineCode": acode,"AirlineName": aname,"FlightNumber": f"{acode}{1000+i*111}"},
                                    "Origin":      {"Airport": {"AirportCode": orig,"CityName": orig},"DepTime": dep},
                                    "Destination": {"Airport": {"AirportCode": dest,"CityName": dest},"ArrTime": arr},
                                    "Duration": "2h 30m","Baggage": "15 Kg","AvailableSeat": max(1, 9-i*2),
                                }]],
                            })
                        st.success(f"✅ Step 1: {len(base_flights)} flights → {len(expanded)} scenario events")
                    agency_id      = f"AGY-FLIGHT-{chosen_scenario[:4].upper()}"
                    agency_profile = build_agency_profile(agency_id, f"{chosen_label} Travel Co.", "APAC", 200000, "INR")
                    events         = flight_search_to_events(expanded, agency_id, region="APAC", currency="INR")

                gov = GovernanceEngine(GuardrailConfig(total_portfolio_exposure=5_000_000), tbo_mock_mode=True)
                gov.register_agency(agency_profile)
                decisions = []
                for ev in events:
                    d = gov.process(ev); d["event"] = ev; decisions.append(d)
                st.success(f"✅ Step 2: Governance engine evaluated {len(decisions)} bookings")
                st.session_state["demo_decisions"]  = decisions
                st.session_state["demo_api_type"]   = api_type
                st.session_state["demo_scenario_l"] = chosen_label

            except Exception as e:
                st.error(f"Error: {e}")
                import traceback; st.code(traceback.format_exc())

    if "demo_decisions" not in st.session_state:
        return

    decisions  = st.session_state["demo_decisions"]
    api_type   = st.session_state.get("demo_api_type", api_type)
    scenario_l = st.session_state.get("demo_scenario_l", chosen_label)
    is_hotel   = "Hotel" in api_type

    st.divider()
    st.markdown(f"## 🛡️ Results — {scenario_l}")

    allowed      = sum(1 for d in decisions if d["booking_allowed"])
    blocked      = len(decisions) - allowed
    risk_avoided = sum(d["event"]["amount"] for d in decisions if not d["booking_allowed"])
    avg_anomaly  = sum(d["anomaly_score"] for d in decisions) / max(len(decisions), 1)
    total_ops    = sum(d.get("ops_cost", 0) for d in decisions)

    k1,k2,k3,k4,k5,k6 = st.columns(6)
    k1.metric("Total Bookings",  len(decisions))
    k2.metric("✅ Allowed",      allowed)
    k3.metric("🚫 Blocked",      blocked)
    k4.metric("💰 Risk Avoided", f"${risk_avoided:,.0f}")
    k5.metric("⚠️ Avg Anomaly",  f"{avg_anomaly:.2f}")
    k6.metric("🔍 Ops Cost",     f"${total_ops:.0f}")

    from collections import Counter as _Counter
    ra_counts = _Counter(d.get("review_action","NONE") for d in decisions)
    rc1,rc2,rc3,rc4 = st.columns(4)
    rc1.metric("🚨 Block & Alert", ra_counts.get("BLOCK_AND_ALERT",0))
    rc2.metric("👁 Manual Review",  ra_counts.get("MANUAL_REVIEW",0))
    rc3.metric("🔒 Friction",       ra_counts.get("FRICTION",0))
    rc4.metric("✅ Clean Pass",      ra_counts.get("NONE",0))

    st.markdown("<div class='section-header'>🧭 Per-Booking Decisions</div>", unsafe_allow_html=True)
    rows = []
    for d in decisions:
        ev   = d["event"]; meta = ev.get("_meta", {})
        dom  = max(d["intent"], key=d["intent"].get)
        ra   = d.get("review_action","NONE")
        icon = {"BLOCK_AND_ALERT":"🚨","MANUAL_REVIEW":"👁","FRICTION":"🔒","NONE":"✅"}.get(ra,"")
        name = (meta.get("hotel_name","Hotel") + " · " + meta.get("room_name","")) if is_hotel else \
               f"{meta.get('origin','?')}→{meta.get('destination','?')} {meta.get('validating_airline','')} {meta.get('flight_number','')}"
        rows.append({"Booking": name,
                     "Amount": f"{'USD' if is_hotel else 'INR'} {ev['amount']:,.0f}",
                     "Lead": f"{ev['lead_time_days']}d",
                     "Refundable": "✅" if ev["is_refundable"] else "❌",
                     "Anomaly": f"{d['anomaly_score']:.2f}",
                     "Net.Risk": f"{d['network_risk']:.2f}",
                     "Intent": dom, "Covenant": d["covenant"],
                     "Action": f'{("⛔" if ra in ("BLOCK_AND_ALERT",) else "⚠️" if ra in ("MANUAL_REVIEW","FRICTION") else "✅")} {ra}',
                     "Decision": "✅ ALLOW" if d["booking_allowed"] else "⛔ BLOCK"})
    with st.container(border=True):
        st.dataframe(pd.DataFrame(rows), use_container_width=True, height=320)

    ORD2 = {"PREMIUM":0,"NORMAL":1,"WATCHLIST":2,"RESTRICTED":3,"BLOCKED":4}
    xs      = list(range(len(decisions)))
    cov_y   = [ORD2.get(d["covenant"],1) for d in decisions]
    anom_y  = [d["anomaly_score"] for d in decisions]
    amounts = [d["event"]["amount"] for d in decisions]

    ch1, ch2 = st.columns(2)
    with ch1:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=xs, y=cov_y, mode="lines+markers",
            line=dict(color="#38bdf8", width=3),
            marker=dict(color=[COLORS.get(d["covenant"],"#60a5fa") for d in decisions], size=14),
            name="Covenant"))
        fig.add_trace(go.Scatter(x=xs, y=anom_y, mode="lines",
            line=dict(color="#f59e0b", width=2, dash="dot"), yaxis="y2", name="Anomaly"))
        fig.update_layout(title="Covenant Escalation & Anomaly Score", **DARK, height=320,
            xaxis_title="Booking #",
            yaxis=dict(tickvals=list(range(5)), ticktext=["PREMIUM","NORMAL","WATCHLIST","RESTRICTED","BLOCKED"]),
            yaxis2=dict(overlaying="y", side="right", range=[0,1], title="Anomaly"),
            legend=dict(x=0.01, y=0.99, bgcolor="rgba(0,0,0,0)", borderwidth=0))
        st.plotly_chart(fig, use_container_width=True)
    with ch2:
        fig2 = go.Figure(go.Bar(x=xs, y=amounts,
            marker_color=["#22c55e" if d["booking_allowed"] else "#ef4444" for d in decisions],
            text=["✅" if d["booking_allowed"] else "🚫" for d in decisions], textposition="outside"))
        fig2.update_layout(title="Booking Values — Allowed vs Blocked", **DARK, height=320, xaxis_title="Booking #")
        st.plotly_chart(fig2, use_container_width=True)

    intent_counts = {i: sum(1 for d in decisions if max(d["intent"], key=d["intent"].get)==i) for i in INTENTS}
    if any(v > 0 for v in intent_counts.values()):
        fig3 = go.Figure(go.Pie(labels=list(intent_counts.keys()), values=list(intent_counts.values()),
            marker=dict(colors=ICOLORS), hole=0.45, textinfo="label+percent"))
        fig3.update_layout(title="Intent Classification Distribution", **DARK, height=300)
        st.plotly_chart(fig3, use_container_width=True)

    st.markdown("<div class='section-header'>📜 Explanation Log</div>", unsafe_allow_html=True)
    for i, d in enumerate(decisions):
        ev   = d["event"]; meta = ev.get("_meta",{})
        ra   = d.get("review_action","NONE")
        css  = "log-block" if not d["booking_allowed"] else ("log-warn" if d["anomaly_score"]>0.4 else "log-ok")
        badge     = f'<span class="badge {d["covenant"]}">{d["covenant"]}</span>'
        ra_color  = {"BLOCK_AND_ALERT":"#ef4444","MANUAL_REVIEW":"#f59e0b","FRICTION":"#a78bfa","NONE":"#22c55e"}.get(ra,"#64748b")
        ra_icon   = {"BLOCK_AND_ALERT":"🚨","MANUAL_REVIEW":"👁","FRICTION":"🔒","NONE":"✅"}.get(ra,"")
        name = (meta.get("hotel_name","Hotel") + " · " + meta.get("room_name","")) if is_hotel else \
               f'{meta.get("origin","?")}→{meta.get("destination","?")} {meta.get("validating_airline","")} {meta.get("flight_number","")}'
        st.markdown(
            f'<div class="{css}"><strong>#{i+1} {name}</strong> | '
            f'{"USD" if is_hotel else "INR"} {ev["amount"]:,.0f} | Lead: {ev["lead_time_days"]}d | '
            f'{"✅ Refundable" if ev["is_refundable"] else "❌ Non-refund"} {badge} '
            f'<span style="background:{ra_color};color:#000;padding:1px 6px;border-radius:4px;font-size:0.75rem">{ra_icon} {ra}</span><br>'
            f'<span style="color:#94a3b8;font-size:0.85rem">{d["explanation"]}</span></div>',
            unsafe_allow_html=True)


# ── Economic Policy renderer ──────────────────────────────────────────────────
def render_economic_policy():
    from evaluation.economic_policy_engine import run_economic_policy

    st.markdown("## 💹 Economic Policy")
    st.caption("Borderline agency (anomaly 0.28–0.58, intent split ~30/30/30). Small λ/μ shifts change real booking decisions — proof of economic flexibility.")

    st.markdown("---")
    col_a, col_b, col_c = st.columns(3)
    lam      = col_a.slider("λ  loss weight",  0.1, 2.5, 0.8, 0.1, key="ep_lambda",
                             help="≥1.2 → block ambiguous bookings (loss-averse) | ≤0.3 → allow borderline (permissive)")
    mu       = col_b.slider("μ  ops weight",   0.0, 2.0, 0.2, 0.1, key="ep_mu",
                             help="≥1.0 → reroute $15 manual reviews → $3 friction | ≤0.1 → keep thorough reviews")
    seed     = col_c.number_input("Seed (fix for fair comparison)", 0, 999, 42, 1, key="ep_seed")
    n_events = st.slider("Bookings", 20, 60, 40, 5, key="ep_nevents")

    col_hint1, col_hint2 = st.columns(2)
    col_hint1.info(
        f"**λ={lam:.1f}** → "
        f"{'🔴 Loss-averse: ambiguous bookings blocked' if lam >= 1.2 else '🟡 Balanced: friction on borderline' if lam >= 0.9 else '🟢 Permissive: allow borderline cleanly'}"
    )
    col_hint2.info(
        f"**μ={mu:.1f}** → "
        f"{'🔴 High ops pressure: reroute manual→friction ($15→$3)' if mu >= 1.0 else '🟡 Moderate' if mu >= 0.3 else '🟢 Low pressure: keep thorough manual reviews'}"
    )

    if st.button("▶  Run Policy Test", type="primary", key="ep_run"):
        with st.spinner("Running borderline scenario with controlled ambiguity..."):
            decisions, summary = run_economic_policy(lam=lam, mu=mu,
                                                      n_events=int(n_events), seed=int(seed))
            st.session_state["ep_decisions"]   = decisions
            st.session_state["ep_summary"]     = summary
            st.session_state["ep_lam_result"]  = lam
            st.session_state["ep_mu_result"]   = mu

    if "ep_decisions" not in st.session_state:
        st.info("👆 Set λ and μ, then click **Run Policy Test**. Try extremes: λ=0.2 vs λ=1.8, μ=0.1 vs μ=1.5")
        return

    decisions  = st.session_state["ep_decisions"]
    summary    = st.session_state["ep_summary"]
    run_lam    = st.session_state["ep_lam_result"]
    run_mu     = st.session_state["ep_mu_result"]

    st.divider()
    st.markdown(f"## 💹 Results  —  λ={run_lam:.1f}, μ={run_mu:.1f}")

    k1,k2,k3,k4,k5,k6 = st.columns(6)
    k1.metric("📋 Bookings",      summary["n_books"])
    k2.metric("✅ Allowed",       summary["allowed"])
    k3.metric("🚫 Blocked",       summary["blocked"])
    k4.metric("🔄 λ Flips",       summary["lambda_flips"],
              help="Bookings where λ changed the default allow/block decision")
    k5.metric("💰 μ Reroutes",    summary["mu_reroutes"],
              help="Manual reviews converted to cheaper friction by μ")
    k6.metric("💸 Ops Cost",      f"${summary['ops_cost']:.0f}")

    ra1,ra2,ra3,ra4 = st.columns(4)
    ra1.metric("🚨 Block & Alert", summary["n_block_alert"])
    ra2.metric("👁 Manual Review",  summary["n_manual"])
    ra3.metric("🔒 Friction",       summary["n_friction"])
    ra4.metric("✅ Clean",          summary["n_clean"])

    # ── λ sweep ───────────────────────────────────────────────────────────────
    st.markdown("<div class='section-header'>💹 λ Sweep — Block Rate on Borderline Agency</div>", unsafe_allow_html=True)
    st.caption("Same seed, same bookings — only λ changes. Proves policy flexibility, not fragility.")

    lambda_vals = [0.1, 0.3, 0.5, 0.7, 0.9, 1.0, 1.1, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5]
    sw_block, sw_allowed, sw_flips, sw_ops = [], [], [], []
    for lv in lambda_vals:
        _, s = run_economic_policy(lam=lv, mu=run_mu, n_events=int(n_events), seed=int(seed))
        sw_block.append(s["blocked"])
        sw_allowed.append(s["allowed"])
        sw_flips.append(s["lambda_flips"])
        sw_ops.append(s["ops_cost"])

    fig_lam = go.Figure()
    fig_lam.add_trace(go.Scatter(
        x=lambda_vals, y=[b/max(summary["n_books"],1)*100 for b in sw_block],
        mode="lines+markers", name="Block Rate %",
        line=dict(color="#ef4444", width=3),
        marker=dict(size=10,
                    color=["#22c55e" if b/max(summary["n_books"],1)<0.15
                           else "#f59e0b" if b/max(summary["n_books"],1)<0.50
                           else "#ef4444" for b in sw_block])))
    fig_lam.add_trace(go.Bar(
        x=lambda_vals, y=sw_flips, name="λ-triggered overrides",
        marker_color="rgba(56,189,248,0.35)", yaxis="y2"))
    fig_lam.add_vline(x=run_lam, line_dash="dash", line_color="#fbbf24",
                      annotation_text=f"Current λ={run_lam}", annotation_position="top right")
    fig_lam.add_vline(x=1.2, line_dash="dot", line_color="#94a3b8",
                      annotation_text="Block threshold (1.2)", annotation_position="bottom right")
    fig_lam.update_layout(
        title="λ Sweep — Block Rate on Borderline Agency (Fixed Seed)",
        **DARK, height=380, xaxis_title="λ (loss weight)",
        yaxis=dict(title="Block Rate %", range=[0, 105]),
        yaxis2=dict(overlaying="y", side="right", title="# Overrides"),
        legend=dict(x=0.01, y=0.99, bgcolor="rgba(0,0,0,0)", borderwidth=0))
    st.plotly_chart(fig_lam, use_container_width=True)

    # ── μ sweep ───────────────────────────────────────────────────────────────
    st.markdown("<div class='section-header'>💹 μ Sweep — Review Routing & Operations Cost</div>", unsafe_allow_html=True)
    st.caption("Higher μ = ops-cost pressure routes $15 manual reviews → $3 friction. GMV unchanged, cost falls.")

    mu_vals = [0.0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0, 1.1, 1.3, 1.5, 1.8, 2.0]
    sw_manual, sw_friction, sw_mu_ops, sw_mu_reroutes = [], [], [], []
    for mv in mu_vals:
        _, s = run_economic_policy(lam=run_lam, mu=mv, n_events=int(n_events), seed=int(seed))
        sw_manual.append(s["n_manual"])
        sw_friction.append(s["n_friction"])
        sw_mu_ops.append(s["ops_cost"])
        sw_mu_reroutes.append(s["mu_reroutes"])

    fig_mu = go.Figure()
    fig_mu.add_trace(go.Bar(x=mu_vals, y=sw_manual,   name="Manual Reviews ($15 each)",
                            marker_color="#ef4444"))
    fig_mu.add_trace(go.Bar(x=mu_vals, y=sw_friction, name="Friction ($3 each)",
                            marker_color="#a78bfa"))
    fig_mu.add_trace(go.Scatter(x=mu_vals, y=sw_mu_ops, mode="lines+markers",
                                name="Total Ops Cost $", line=dict(color="#38bdf8", width=3),
                                yaxis="y2"))
    fig_mu.add_vline(x=run_mu, line_dash="dash", line_color="#fbbf24",
                     annotation_text=f"Current μ={run_mu}", annotation_position="top right")
    fig_mu.add_vline(x=1.0, line_dash="dot", line_color="#94a3b8",
                     annotation_text="Reroute threshold (1.0)", annotation_position="bottom left")
    fig_mu.update_layout(
        title="μ Sweep — Review Routing & Operations Cost",
        **DARK, height=380, barmode="stack",
        xaxis_title="μ (ops weight)",
        yaxis=dict(title="# Actions"),
        yaxis2=dict(overlaying="y", side="right", title="Ops Cost $"),
        legend=dict(x=0.01, y=0.99, bgcolor="rgba(0,0,0,0)", borderwidth=0))
    st.plotly_chart(fig_mu, use_container_width=True)

    # ── Per-booking table ─────────────────────────────────────────────────────
    st.markdown("<div class='section-header'>🧭 Per-Booking Decision Table</div>", unsafe_allow_html=True)
    rows = []
    for d in decisions:
        rows.append({
            "#":          d.event_idx,
            "Amount":     f"${d.amount:,.0f}",
            "Lead":       f"{d.lead_time}d",
            "Refund":     "✅" if d.is_refundable else "❌",
            "Anomaly":    f"{d.anomaly_score:.2f}",
            "Intent":     f"{d.dominant} ({d.dominant_prob:.0%})",
            "Ambiguous":  "⚠️" if d.is_ambiguous else "—",
            "Covenant":   d.covenant,
            "Action":     d.review_action.replace("ReviewAction.",""),
            "Decision":   "✅ ALLOW" if d.booking_allowed_lambda else "⛔ BLOCK",
            "λ flip":     "🔄 YES" if d.lambda_triggered else "—",
            "μ reroute":  "💰 YES" if d.mu_triggered else "—",
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, height=340)

    # ── Override log ──────────────────────────────────────────────────────────
    overridden = [d for d in decisions if d.lambda_triggered or d.mu_triggered]
    if overridden:
        st.markdown(f"<div class='section-header'>📜 Policy Override Log — {len(overridden)} decisions changed by λ/μ</div>", unsafe_allow_html=True)
        for d in overridden:
            css  = "log-block" if not d.booking_allowed_lambda else ("log-warn" if d.mu_triggered else "log-ok")
            badge = f'<span class="badge {d.covenant}">{d.covenant}</span>'
            st.markdown(
                f'<div class="{css}"><strong>Booking #{d.event_idx} — ${d.amount:,.0f}</strong> | '                f'Lead: {d.lead_time}d | {d.dominant} ({d.dominant_prob:.0%}) {badge}<br>'                f'<span style="color:#38bdf8;font-size:0.85rem">{d.explanation}</span></div>',
                unsafe_allow_html=True)
    else:
        st.info(
            "No overrides at current settings. "
            "Try **λ ≥ 1.2** to see loss-averse blocking, or **μ ≥ 1.0** to see review rerouting."
        )


# ── Manual Injection renderer ─────────────────────────────────────────────────
def render_manual_injection():
    import json as _json
    from datetime import datetime as _dt

    st.markdown("## 🧾 Manual Injection")
    st.caption("Evaluate any booking on the spot — single form or JSON batch. Built for when judges hand you specific rows.")

    form_tab, json_tab = st.tabs(["📝 Single Booking Form", "📋 JSON / CSV Batch"])

    # ── shared engine (cached so state persists across tab switches) ──────────
    if "inj_engine" not in st.session_state:
        st.session_state["inj_engine"] = GovernanceEngine(
            GuardrailConfig(total_portfolio_exposure=5_000_000), tbo_mock_mode=True)

    engine = st.session_state["inj_engine"]

    # ══════════════════════════════════════════════════════════════════════════
    # TAB 1 — Single Booking Form
    # ══════════════════════════════════════════════════════════════════════════
    with form_tab:
        st.caption("Fill in any booking the judge gives you and click Evaluate.")

        c1, c2, c3 = st.columns(3)
        agency_id  = c1.text_input("Agency ID",      value="AGY-JUDGE-001",   key="inj_agency")
        region     = c2.selectbox("Region", ["EMEA","APAC","AMER","LATAM"],    key="inj_region")
        currency   = c3.selectbox("Currency", ["USD","EUR","INR","GBP","SGD"], key="inj_currency")

        c4, c5, c6 = st.columns(3)
        amount_str    = c4.text_input("Amount",          value="2500",   key="inj_amount")
        lead_str      = c5.text_input("Lead Time (days)", value="5",     key="inj_lead")
        refundable    = c6.selectbox("Refundable?", ["Yes","No"],        key="inj_refund")

        c7, c8, c9 = st.columns(3)
        device_id  = c7.text_input("Device ID",     value="DEV-ABC123",        key="inj_device")
        ip_address = c8.text_input("IP Address",    value="185.45.12.33",      key="inj_ip")
        ts_offset  = c9.number_input("Timestamp offset (hours from now)",
                                      value=0, min_value=-720, max_value=720,  key="inj_ts")

        eval_btn = st.button("⚡ Evaluate Single Booking", type="primary", key="inj_eval_btn")

        if eval_btn:
            errors = []
            # Soft validation
            try:
                amount = float(amount_str)
                if amount <= 0: errors.append("Amount must be > 0")
            except ValueError:
                amount = 0.0
                errors.append(f"Amount must be a number, got: '{amount_str}'")

            try:
                lead_time = int(float(lead_str))
                if lead_time < 0: errors.append("Lead time must be ≥ 0")
            except ValueError:
                lead_time = 0
                errors.append(f"Lead time must be a number, got: '{lead_str}'")

            import re
            if not re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$", ip_address):
                errors.append(f"IP address format invalid: '{ip_address}' (use x.x.x.x)")

            if errors:
                for e in errors:
                    st.warning(f"⚠️ {e}")
            else:
                event = {
                    "agency_id":      agency_id.strip() or "AGY-UNKNOWN",
                    "event_type":     "BOOK_ATTEMPT",
                    "timestamp":      _dt.utcnow() + __import__("datetime").timedelta(hours=ts_offset),
                    "amount":         amount,
                    "currency":       currency,
                    "lead_time_days": lead_time,
                    "is_refundable":  refundable == "Yes",
                    "device_id":      device_id.strip() or "DEV-UNKNOWN",
                    "ip_address":     ip_address.strip(),
                    "region":         region,
                    "payment_id":     "PAY-MANUAL-001",
                    "scenario":       "manual",
                }

                # Register agency if not seen before
                if agency_id not in engine._profiles:
                    engine.register_agency({
                        "agency_id": agency_id,
                        "scenario": "manual",
                        "region": region,
                        "created_at": _dt.utcnow() - __import__("datetime").timedelta(days=180),
                        "credit_limit": 500000,
                        "currency": currency,
                    })

                try:
                    d = engine.process(event)
                    _show_single_result(d, event)
                    # Append to injection log
                    if "inj_log" not in st.session_state:
                        st.session_state["inj_log"] = []
                    st.session_state["inj_log"].append((event, d))
                except Exception as ex:
                    st.error(f"Engine error: {ex}")
                    import traceback; st.code(traceback.format_exc())

        # Show running injection log
        if st.session_state.get("inj_log"):
            st.divider()
            st.markdown(f"**📋 Injection History ({len(st.session_state['inj_log'])} events)**")
            if st.button("🗑️ Clear History", key="inj_clear"):
                st.session_state["inj_log"] = []
                st.session_state["inj_engine"] = GovernanceEngine(
                    GuardrailConfig(total_portfolio_exposure=5_000_000), tbo_mock_mode=True)
                st.rerun()
            _show_log_table(st.session_state["inj_log"])

    # ══════════════════════════════════════════════════════════════════════════
    # TAB 2 — JSON / CSV Batch
    # ══════════════════════════════════════════════════════════════════════════
    with json_tab:
        st.caption("Paste a JSON array. Each object is one booking event.")
        st.markdown("**Minimum fields:** `agency_id`, `amount`, `lead_time_days`, `is_refundable`")
        st.markdown("**Optional:** `region`, `device_id`, `ip_address`, `currency`, `timestamp`")

        example = _json.dumps([
            {"agency_id":"AGY-JUDGE-001","amount":3200,"lead_time_days":3,
             "is_refundable":False,"region":"EMEA","device_id":"DEV-X1","ip_address":"103.12.44.5"},
            {"agency_id":"AGY-JUDGE-001","amount":7500,"lead_time_days":1,
             "is_refundable":False,"region":"EMEA","device_id":"DEV-X2","ip_address":"103.12.44.6"},
            {"agency_id":"AGY-JUDGE-001","amount":18000,"lead_time_days":0,
             "is_refundable":False,"region":"EMEA","device_id":"DEV-X3","ip_address":"185.99.1.2"},
        ], indent=2)

        with st.expander("📌 Show example JSON"):
            st.code(example, language="json")

        placeholder_txt = '[\n  {"agency_id":"AGY-001","amount":2500,"lead_time_days":4,"is_refundable":true},\n  ...\n]'
        batch_text = st.text_area(
            "Paste JSON array here",
            height=220,
            placeholder=placeholder_txt,
            key="inj_batch_text"
        )

        run_batch = st.button("▶  Evaluate Batch", type="primary", key="inj_batch_btn")

        if run_batch and batch_text.strip():
            # Parse — soft failure
            events_raw = []
            parse_error = None
            try:
                parsed = _json.loads(batch_text.strip())
                if not isinstance(parsed, list):
                    parse_error = "Input must be a JSON array [ ... ]"
                else:
                    events_raw = parsed
            except _json.JSONDecodeError as je:
                parse_error = f"JSON parse error at line {je.lineno}: {je.msg}"

            if parse_error:
                st.error(f"❌ {parse_error}")
            else:
                results = []
                skipped = []
                for i, row in enumerate(events_raw):
                    # Per-row soft validation
                    row_errors = []
                    try:
                        amount = float(row.get("amount", 0))
                        if amount <= 0: row_errors.append("amount must be > 0")
                    except (TypeError, ValueError):
                        amount = 0.0; row_errors.append(f"amount invalid: {row.get('amount')}")

                    try:
                        lead = int(float(row.get("lead_time_days", 0)))
                    except (TypeError, ValueError):
                        lead = 0; row_errors.append(f"lead_time_days invalid: {row.get('lead_time_days')}")

                    aid = str(row.get("agency_id", f"AGY-ROW-{i+1}")).strip()
                    if not aid: aid = f"AGY-ROW-{i+1}"

                    if row_errors:
                        skipped.append(f"Row {i+1}: {', '.join(row_errors)}")
                        continue

                    refund = row.get("is_refundable", False)
                    if isinstance(refund, str):
                        refund = refund.lower() in ("true","yes","1","y")

                    region   = str(row.get("region","EMEA"))
                    device   = str(row.get("device_id","DEV-BATCH"))
                    ip       = str(row.get("ip_address","10.0.0.1"))
                    currency = str(row.get("currency","USD"))

                    ts_raw = row.get("timestamp")
                    try:
                        ts = _dt.fromisoformat(str(ts_raw)) if ts_raw else _dt.utcnow()
                    except ValueError:
                        ts = _dt.utcnow()

                    event = {
                        "agency_id": aid, "event_type": "BOOK_ATTEMPT",
                        "timestamp": ts, "amount": amount, "currency": currency,
                        "lead_time_days": lead, "is_refundable": refund,
                        "device_id": device, "ip_address": ip,
                        "region": region, "payment_id": "PAY-BATCH",
                        "scenario": "manual",
                    }
                    if aid not in engine._profiles:
                        engine.register_agency({
                            "agency_id": aid, "scenario": "manual", "region": region,
                            "created_at": _dt.utcnow() - __import__("datetime").timedelta(days=180),
                            "credit_limit": 500000, "currency": currency,
                        })
                    try:
                        d = engine.process(event)
                        results.append((event, d))
                    except Exception as ex:
                        skipped.append(f"Row {i+1}: engine error — {ex}")

                if skipped:
                    for s in skipped:
                        st.warning(f"⚠️ Skipped: {s}")

                if results:
                    st.success(f"✅ Evaluated {len(results)} bookings ({len(skipped)} skipped)")
                    _show_log_table(results)

                    # Persist to injection log
                    if "inj_log" not in st.session_state:
                        st.session_state["inj_log"] = []
                    st.session_state["inj_log"].extend(results)

                    # Show individual explanations
                    st.markdown("<div class='section-header'>📜 Decision Explanations</div>", unsafe_allow_html=True)
                    for ev, d in results:
                        css   = "log-block" if not d["booking_allowed"] else ("log-warn" if d["anomaly_score"]>0.4 else "log-ok")
                        badge = f'<span class="badge {d["covenant"]}">{d["covenant"]}</span>'
                        ra    = str(d.get("review_action","NONE")).replace("ReviewAction.","")
                        ra_icon = {"BLOCK_AND_ALERT":"🚨","MANUAL_REVIEW":"👁","FRICTION":"🔒","NONE":"✅"}.get(ra,"")
                        st.markdown(
                            f'<div class="{css}"><strong>${ev["amount"]:,.0f}</strong> | '                            f'Lead: {ev["lead_time_days"]}d | {"✅ Refund" if ev["is_refundable"] else "❌ Non-refund"} | '                            f'{ev["agency_id"]} {badge} {ra_icon} {ra}<br>'                            f'<span style="color:#94a3b8;font-size:0.85rem">{d["explanation"]}</span></div>',
                            unsafe_allow_html=True)
                else:
                    st.error("No valid events processed.")


def _show_single_result(d: dict, event: dict):
    """Render a rich decision card for a single evaluated booking."""
    allowed = d["booking_allowed"]
    cov     = d["covenant"]
    ra      = str(d.get("review_action","NONE")).replace("ReviewAction.","")
    regime  = d["regime"]

    color = "#22c55e" if allowed else "#ef4444"
    verdict = "✅ ALLOWED" if allowed else "⛔ BLOCKED"

    st.markdown(f"""
    <div style="border:2px solid {color};border-radius:12px;padding:16px;background:#0f172a;margin:12px 0">
        <div style="font-size:1.4rem;font-weight:700;color:{color};font-family:'Space Mono',monospace">{verdict}</div>
        <div style="margin-top:8px;color:#94a3b8;font-size:0.9rem">{d["explanation"]}</div>
    </div>
    """, unsafe_allow_html=True)

    k1,k2,k3,k4,k5 = st.columns(5)
    k1.metric("Covenant",      cov)
    k2.metric("Regime",        regime)
    k3.metric("Anomaly Score", f"{d['anomaly_score']:.2f}")
    k4.metric("Network Risk",  f"{d['network_risk']:.2f}")
    ra_icon = {"BLOCK_AND_ALERT":"🚨","MANUAL_REVIEW":"👁","FRICTION":"🔒","NONE":"✅"}.get(ra,"")
    k5.metric("Review Action", f"{ra_icon} {ra}")

    # Intent distribution
    ip  = d["intent"]
    dom = max(ip, key=ip.get)
    top2 = sorted(ip.items(), key=lambda x: x[1], reverse=True)[:2]

    fig = go.Figure(go.Bar(
        x=[k for k,v in sorted(ip.items(), key=lambda x: x[1], reverse=True)],
        y=[v for k,v in sorted(ip.items(), key=lambda x: x[1], reverse=True)],
        marker_color=["#ef4444" if k=="BustOut" else "#f59e0b" if k in ("PolicyAbuse","AccountCompromise")
                      else "#4ade80" if k=="Normal" else "#fbbf24" for k,v in sorted(ip.items(), key=lambda x: x[1], reverse=True)],
        text=[f"{v:.0%}" for k,v in sorted(ip.items(), key=lambda x: x[1], reverse=True)],
        textposition="outside"))
    fig.update_layout(title=f"Intent Distribution — dominant: {dom} ({ip[dom]:.0%})",
                      **DARK, height=260, yaxis=dict(range=[0,1.1]))
    st.plotly_chart(fig, use_container_width=True)


def _show_log_table(log_pairs):
    """Render a compact decision log table from (event, decision) pairs."""
    rows = []
    for i, (ev, d) in enumerate(log_pairs):
        ip  = d["intent"]
        top2 = sorted(ip.items(), key=lambda x: x[1], reverse=True)[:2]
        ra   = str(d.get("review_action","NONE")).replace("ReviewAction.","")
        ra_icon = {"BLOCK_AND_ALERT":"🚨","MANUAL_REVIEW":"👁","FRICTION":"🔒","NONE":"✅"}.get(ra,"")
        rows.append({
            "#":           i+1,
            "Agency":      ev["agency_id"],
            "Amount":      f"${ev['amount']:,.0f}",
            "Lead":        f"{ev['lead_time_days']}d",
            "Refund":      "✅" if ev["is_refundable"] else "❌",
            "Anomaly":     f"{d['anomaly_score']:.2f}",
            "Top Intent":  f"{top2[0][0]} ({top2[0][1]:.0%})",
            "2nd Intent":  f"{top2[1][0]} ({top2[1][1]:.0%})",
            "Covenant":    d["covenant"],
            "Regime":      d["regime"],
            "Action":      f"{ra_icon} {ra}",
            "Decision":    "✅ ALLOW" if d["booking_allowed"] else "⛔ BLOCK",
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, height=min(60 + 35*len(rows), 420))


# ══════════════════════════════════════════════════════════════════════════════
# SIDEBAR  (all controls live here — nothing else)
# ══════════════════════════════════════════════════════════════════════════════
go_btn      = False
scenario    = "bust_out"
n_events    = 60
macro_vol   = False
lambda_loss = 0.8
mu_ops      = 0.2

with st.sidebar:
    st.markdown("## TrustFlow")
    st.markdown("<span class='small-muted'>Governance Engine &nbsp;·&nbsp; v2.0</span>", unsafe_allow_html=True)
    st.divider()

    mode = st.radio("Mode", ["✈️ Simulation", "🏨 Live Demo", "💹 Economic Policy", "🧾 Manual Injection"], key="app_mode")
    st.divider()

    if mode == "✈️ Simulation":
        st.markdown("**Configure on the right →**")
        st.caption("Set scenario, events and objective parameters, then run.")
        st.divider()
        st.markdown("🛫 **Normal** — low-risk baseline behaviour")
        st.markdown("💸 **Liquidity** — refund spike + tighter cash flow")
        st.markdown("🚨 **Bust-Out** — sharp velocity & amount escalation")
        st.markdown("🕸️ **Collusive** — shared IPs / payment instruments")
    elif mode == "🏨 Live Demo":
        st.markdown("**Configure on the right →**")
        st.caption("Pick a scenario, choose Hotels or Flights, click Run Demo.")
        st.divider()
        st.markdown("🛫 **Normal** — behaviour clean, covenant stable, bookings allowed")
        st.markdown("💸 **Liquidity** — risk rises, covenant escalates, most bookings still pass")
        st.markdown("🚨 **Bust-Out** — intent shifts to Bust-Out, covenant hits BLOCKED after ramp")
        st.markdown("🕸️ **Collusive** — network risk spikes, cluster moved to WATCHLIST/RESTRICTED")
    elif mode == "💹 Economic Policy":
        st.markdown("**💹 Economic Flexibility Proof**")
        st.caption("Shows λ and μ shifting policy on borderline cases.")
        st.divider()
        st.markdown("**λ** (loss weight) → higher = block more ambiguous bookings")
        st.markdown("**μ** (ops weight) → higher = avoid manual reviews, auto-decide")
        st.markdown("**Borderline scenario**: mixed signals, ~30% each intent — the system is genuinely uncertain. Small parameter shifts change decisions.")
    else:  # Manual Injection
        st.markdown("**🧾 Manual Event Injection**")
        st.caption("Type any booking or paste a JSON batch. Perfect for evaluating judge-supplied data on the spot.")
        st.divider()
        st.markdown("📝 Single booking form")
        st.markdown("📋 JSON/CSV batch paste")
        st.markdown("⚠️ Soft validation — bad input warns, never crashes")

# ══════════════════════════════════════════════════════════════════════════════
# MAIN CONTENT
# ══════════════════════════════════════════════════════════════════════════════
st.markdown("""
<div style="text-align:center; padding: 2.2rem 0 1.4rem 0;">
  <div style="font-family:'IBM Plex Sans',sans-serif; font-size:2.8rem; font-weight:700;
              letter-spacing:-0.03em; color:#e5e7eb; line-height:1.1;">
    ✈️ TrustFlow
  </div>
  <div style="font-family:'IBM Plex Sans',sans-serif; font-size:1.0rem; color:#94a3b8;
              margin-top:0.5rem; font-weight:400; letter-spacing:0.01em;">
    Real-time Trust Governance Engine &nbsp;·&nbsp; B2B Travel &nbsp;·&nbsp; 6-Layer Risk Pipeline
  </div>
  <div style="width:60px; height:3px; background:linear-gradient(90deg,#0284c7,#38bdf8);
              border-radius:2px; margin:1.0rem auto 0 auto;"></div>
</div>
""", unsafe_allow_html=True)

if mode == "✈️ Simulation":

    st.markdown("## ✈️ Simulation")
    st.caption("Configure scenario and parameters below, then run through all 6 governance layers.")

    # ── Inline controls ───────────────────────────────────────────────────────
    with st.container(border=True):
        ctrl1, ctrl2, ctrl3 = st.columns([1, 1, 1])
        with ctrl1:
            scenario = st.selectbox("Scenario", list(SCENARIOS.keys()),
                                    format_func=lambda s: SCENARIOS[s][0], key="sim_scenario_main")
            st.caption(SCENARIOS[scenario][1])
        with ctrl2:
            n_events  = st.slider("Events", 20, 100, 60, 10, key="sim_nevents_main")
            macro_vol = st.checkbox("Macro Volatility", False, key="sim_macro_main")
        with ctrl3:
            st.markdown("<div class='section-header'>⚙️ Objective Parameters</div>", unsafe_allow_html=True)
            lambda_loss = st.slider("λ loss weight", 0.1, 2.0, 0.8, 0.1, key="sim_lambda_main")
            mu_ops      = st.slider("μ ops weight",  0.0, 1.0, 0.2, 0.05, key="sim_mu_main")

        go_btn = st.button("▶  Run Simulation", type="primary", key="sim_run_main", use_container_width=True)

    if go_btn:
        with st.spinner("Running simulation through all 6 governance layers..."):
            decisions, engine, summary = run(scenario, n_events, macro_vol, lambda_loss, mu_ops)
            st.session_state.update(decisions=decisions, summary=summary, engine=engine)

    if "decisions" not in st.session_state:
        st.info("Configure parameters above and click Run Simulation to begin.")
        st.stop()

    decisions = st.session_state.decisions
    summary   = st.session_state.summary
    engine    = st.session_state.engine

    with st.container(border=True):
        c1,c2,c3,c4,c5 = st.columns(5)
        with c1: st.metric("💹 GMV Governance", f"${summary.total_gmv_governance:,.0f}")
        with c2: st.metric("💹 GMV Static",     f"${summary.total_gmv_static:,.0f}")
        with c3: st.metric("🛡️ Loss Prevented", f"${summary.expected_loss_static - summary.expected_loss_governance:,.0f}")
        with c4: st.metric("📈 Obj. Improvement", f"{summary.objective_improvement_pct:+.1f}%")
        with c5:
            cv = decisions[-1]["covenant"]
            st.markdown(f"**Final Covenant**<br><span class='badge {cv}'>{cv}</span>", unsafe_allow_html=True)

    st.divider()
    books = [d for d in decisions if d["event"]["event_type"] == "BOOK_ATTEMPT"]
    times = [d["timestamp"] for d in books]

    sim_tab1, sim_tab2, sim_tab3, sim_tab4 = st.tabs([
        "🧭 Intent & Covenant", "📡 Anomaly & Network", "💹 Metrics", "📜 Decision Log"
    ])

    with sim_tab1:
        ca, cb = st.columns(2)
        with ca:
            fig = go.Figure()
            for intent, c, cf in zip(INTENTS, ICOLORS, ICOLORS_FILL):
                fig.add_trace(go.Scatter(x=times, y=[d["intent"].get(intent,0) for d in books],
                    name=intent, stackgroup="one", fillcolor=cf, line=dict(color=c, width=1), mode="lines"))
            fig.update_layout(title="Intent Probability Distribution", **DARK, height=320,
                              legend=dict(orientation="h", y=-0.25, bgcolor="rgba(0,0,0,0)", borderwidth=0))
            st.plotly_chart(fig, use_container_width=True)
        with cb:
            ORD = {"PREMIUM":0,"NORMAL":1,"WATCHLIST":2,"RESTRICTED":3,"BLOCKED":4}
            fig2 = go.Figure(go.Scatter(x=times,
                y=[ORD.get(d["covenant"],1) for d in books], mode="lines+markers",
                line=dict(color="#38bdf8", width=2),
                marker=dict(color=[COLORS.get(d["covenant"],"#60a5fa") for d in books], size=10)))
            fig2.update_layout(title="Covenant State Timeline", **DARK, height=320,
                yaxis=dict(tickvals=list(range(5)),
                           ticktext=["PREMIUM","NORMAL","WATCHLIST","RESTRICTED","BLOCKED"]))
            st.plotly_chart(fig2, use_container_width=True)

    with sim_tab2:
        ca, cb = st.columns(2)
        with ca:
            fig3 = go.Figure(go.Scatter(x=times, y=[d["anomaly_score"] for d in books],
                mode="lines", fill="tozeroy", line=dict(color="#f59e0b", width=2),
                fillcolor="rgba(245,158,11,0.15)"))
            fig3.add_hline(y=0.5, line_dash="dash", line_color="#ef4444", opacity=0.6,
                           annotation_text="Alert threshold")
            fig3.update_layout(title="Anomaly Score (IsolationForest)", **DARK, height=280,
                               yaxis=dict(range=[0,1]))
            st.plotly_chart(fig3, use_container_width=True)
        with cb:
            fig4 = go.Figure(go.Scatter(x=times, y=[d["network_risk"] for d in books],
                mode="lines+markers", fill="tozeroy", line=dict(color="#a78bfa", width=2),
                fillcolor="rgba(167,139,250,0.15)"))
            fig4.update_layout(title="Network Risk Score", **DARK, height=280, yaxis=dict(range=[0,1]))
            st.plotly_chart(fig4, use_container_width=True)
        amounts = [d["event"]["amount"] for d in books]
        cum_gov = np.cumsum([a if d["booking_allowed"] else 0 for a,d in zip(amounts,books)])
        cum_sta = np.cumsum([a if a < 50000 else 0 for a in amounts])
        fig5 = go.Figure()
        fig5.add_trace(go.Scatter(x=times, y=cum_sta, name="Static Baseline",
                                  line=dict(color="#6b7280", dash="dash", width=2)))
        fig5.add_trace(go.Scatter(x=times, y=cum_gov, name="Governance",
                                  line=dict(color="#38bdf8", width=2),
                                  fill="tozeroy", fillcolor="rgba(56,189,248,0.08)"))
        fig5.update_layout(title="Cumulative Exposure — Governance vs Baseline", **DARK, height=260)
        st.plotly_chart(fig5, use_container_width=True)

    with sim_tab3:
        ca, cb = st.columns(2)
        with ca:
            fig6 = go.Figure(go.Bar(x=["Governance","Static"],
                y=[summary.expected_loss_governance, summary.expected_loss_static],
                marker_color=["#22c55e","#ef4444"]))
            fig6.update_layout(title="Expected Loss Comparison", **DARK, height=300)
            st.plotly_chart(fig6, use_container_width=True)
        with cb:
            fig7 = go.Figure(go.Bar(x=["Governance","Static"],
                y=[summary.objective_governance, summary.objective_static],
                marker_color=["#38bdf8","#6b7280"]))
            fig7.update_layout(title="Objective Function — Governance vs Static", **DARK, height=300)
            st.plotly_chart(fig7, use_container_width=True)
        c1,c2,c3 = st.columns(3)
        c1.metric("Precision (Bust-Out)", f"{summary.precision_bust_out:.0%}")
        c2.metric("Recall (Bust-Out)",    f"{summary.recall_bust_out:.0%}")
        c3.metric("False Positive Rate",  f"{summary.false_positive_rate:.0%}")
        st.markdown("<div class='section-header'>💹 Review Action Breakdown</div>", unsafe_allow_html=True)
        ra1,ra2,ra3,ra4 = st.columns(4)
        ra1.metric("🚨 Block & Alert", summary.n_block_and_alert)
        ra2.metric("👁 Manual Review",  summary.n_manual_review)
        ra3.metric("🔒 Friction",       summary.n_friction)
        ra4.metric("✅ Clean",          summary.n_clean)
        st.markdown("<div class='section-header'>💹 Operations Cost Breakdown</div>", unsafe_allow_html=True)
        fig_ops = go.Figure(go.Bar(
            x=["Block & Alert","Manual Review","Friction","Total Ops","GMV Lost"],
            y=[summary.n_block_and_alert*5, summary.n_manual_review*15, summary.n_friction*3,
               summary.ops_cost_governance, summary.total_gmv_static - summary.total_gmv_governance],
            marker_color=["#ef4444","#f59e0b","#a78bfa","#38bdf8","#6b7280"],
            text=[f"${summary.n_block_and_alert*5:,.0f}", f"${summary.n_manual_review*15:,.0f}",
                  f"${summary.n_friction*3:,.0f}", f"${summary.ops_cost_governance:,.0f}",
                  f"${summary.total_gmv_static - summary.total_gmv_governance:,.0f}"],
            textposition="outside"))
        fig_ops.update_layout(title="Operations Cost vs. GMV Protected", **DARK, height=320)
        st.plotly_chart(fig_ops, use_container_width=True)

    with sim_tab4:
        logs = engine.logger.get_logs()
        st.markdown(f"**{len(logs)} decisions logged**")
        cf, cg = st.columns([2,1])
        with cf: search = st.text_input("Search", placeholder="WATCHLIST, anomaly...", key="sim_search")
        with cg: blocked_only = st.checkbox("Blocked only", key="sim_blocked")
        filtered = [l for l in logs
                    if (not blocked_only or not l.booking_allowed)
                    and (not search or search.lower() in l.natural_language_explanation.lower())]
        for log in reversed(filtered[-40:]):
            css   = "log-block" if not log.booking_allowed else ("log-warn" if log.anomaly_score>0.4 else "log-ok")
            badge = f'<span class="badge {log.covenant_new}">{log.covenant_new}</span>'
            st.markdown(
                f'<div class="{css}"><strong>{log.timestamp[:19]}</strong> | '
                f'{log.agency_id} | {log.event_type} | ${log.amount:,.0f} {badge}<br>'
                f'<span style="color:#94a3b8">{log.natural_language_explanation}</span></div>',
                unsafe_allow_html=True)
        if filtered:
            with st.container(border=True):
                st.dataframe(pd.DataFrame([{
                    "Timestamp": l.timestamp[:19], "Agency": l.agency_id, "Type": l.event_type,
                    "Amount": l.amount, "Covenant": l.covenant_new, "Anomaly": round(l.anomaly_score,3),
                    "Network": round(l.network_risk,3), "Regime": l.regime, "Allowed": l.booking_allowed,
                } for l in filtered]), use_container_width=True, height=220)

elif mode == "🏨 Live Demo":
    render_live_demo()
elif mode == "💹 Economic Policy":
    render_economic_policy()
else:
    render_manual_injection()
