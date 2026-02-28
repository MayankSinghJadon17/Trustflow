import random, uuid
from datetime import datetime, timedelta
from typing import List, Dict, Any
from simulation.scenarios import (
    NORMAL_AGENCY_PARAMS, LIQUIDITY_STRESS_PARAMS, BUST_OUT_PARAMS, COLLUSIVE_CLUSTER_PARAMS
)

CURRENCIES = ["USD","EUR","GBP","SGD"]
REGIONS = ["APAC","EMEA","AMER","LATAM"]

def _random_ip(region):
    p = {"APAC":"103","EMEA":"185","AMER":"72","LATAM":"189"}.get(region,"10")
    return f"{p}.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"

def generate_agency(scenario="normal"):
    return {
        "agency_id": f"AGY-{uuid.uuid4().hex[:8].upper()}",
        "scenario": scenario,
        "region": random.choice(REGIONS),
        "created_at": datetime.utcnow() - timedelta(days=random.randint(90,365)),
        "credit_limit": random.choice([50000,100000,200000,500000]),
        "currency": random.choice(CURRENCIES),
    }

def generate_events(agency, num_events=50, start_time=None):
    scenario = agency["scenario"]
    params = {"normal":NORMAL_AGENCY_PARAMS,"liquidity_stress":LIQUIDITY_STRESS_PARAMS,
              "bust_out":BUST_OUT_PARAMS,"collusive_cluster":COLLUSIVE_CLUSTER_PARAMS}.get(scenario,NORMAL_AGENCY_PARAMS)
    if start_time is None:
        start_time = datetime.utcnow() - timedelta(days=30)
    events = []
    current_time = start_time
    device_pool = [f"DEV-{uuid.uuid4().hex[:6].upper()}" for _ in range(params["device_pool_size"])]
    payment_pool = [f"PAY-{uuid.uuid4().hex[:8].upper()}" for _ in range(params["payment_pool_size"])]
    for i in range(num_events):
        t = i / max(num_events-1,1)
        interval_hours = max(0.5, params["avg_interval_hours"]*(1-params["velocity_ramp"]*t))
        current_time += timedelta(hours=interval_hours+random.gauss(0,interval_hours*0.2))
        r = random.random()
        book_prob = min(params["book_prob"]*(1+params["book_prob_ramp"]*t), 0.98)
        cancel_prob = min(params["cancel_prob"]*(1+params["cancel_prob_ramp"]*t), 0.50)
        if r < book_prob:
            event_type = "BOOK_ATTEMPT"
        elif r < book_prob+cancel_prob:
            event_type = "CANCEL"
        else:
            event_type = "LOGIN"
        if event_type == "BOOK_ATTEMPT":
            base = params["avg_booking_value"]*(1+params["amount_ramp"]*t)
            amount = max(50.0, base+random.gauss(0,base*0.15))
            lead_time = max(0, int(params["avg_lead_time_days"]*(1-params["lead_time_collapse"]*t)+random.gauss(0,2)))
            is_refundable = random.random() < params["refundable_ratio"]
            device_id = random.choice(device_pool) if random.random()>params["device_churn"] else f"DEV-{uuid.uuid4().hex[:6].upper()}"
        else:
            amount, lead_time, is_refundable = 0.0, 0, False
            device_id = random.choice(device_pool)
        events.append({
            "agency_id": agency["agency_id"], "timestamp": current_time,
            "event_type": event_type, "amount": round(amount,2), "currency": agency["currency"],
            "lead_time_days": lead_time, "is_refundable": is_refundable, "device_id": device_id,
            "ip_address": _random_ip(agency["region"]), "region": agency["region"],
            "payment_id": random.choice(payment_pool), "scenario": scenario,
        })
    return events

def generate_collusive_cluster(n_agencies=3, num_events=30):
    shared_ips = [_random_ip("APAC") for _ in range(2)]
    shared_payments = [f"PAY-{uuid.uuid4().hex[:8].upper()}" for _ in range(2)]
    all_events = []
    for _ in range(n_agencies):
        agency = generate_agency("collusive_cluster")
        events = generate_events(agency, num_events)
        for ev in events:
            if random.random() < 0.4: ev["ip_address"] = random.choice(shared_ips)
            if random.random() < 0.35: ev["payment_id"] = random.choice(shared_payments)
        all_events.extend(events)
    return all_events
