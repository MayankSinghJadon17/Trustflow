NORMAL_AGENCY_PARAMS = {
    "device_pool_size": 5, "payment_pool_size": 3,
    "avg_interval_hours": 24, "velocity_ramp": 0.0,
    "book_prob": 0.65, "book_prob_ramp": 0.0,
    "cancel_prob": 0.05, "cancel_prob_ramp": 0.0,
    "avg_booking_value": 1200, "amount_ramp": 0.0,
    "avg_lead_time_days": 21, "lead_time_collapse": 0.0,
    "refundable_ratio": 0.30, "device_churn": 0.05,
}
LIQUIDITY_STRESS_PARAMS = {
    "device_pool_size": 4, "payment_pool_size": 2,
    "avg_interval_hours": 20, "velocity_ramp": 0.3,
    "book_prob": 0.60, "book_prob_ramp": 0.15,
    "cancel_prob": 0.12, "cancel_prob_ramp": 0.25,
    "avg_booking_value": 1500, "amount_ramp": 0.1,
    "avg_lead_time_days": 14, "lead_time_collapse": 0.3,
    "refundable_ratio": 0.55, "device_churn": 0.10,
}
BUST_OUT_PARAMS = {
    "device_pool_size": 8, "payment_pool_size": 6,
    "avg_interval_hours": 6, "velocity_ramp": 0.6,
    "book_prob": 0.75, "book_prob_ramp": 0.20,
    "cancel_prob": 0.05, "cancel_prob_ramp": 0.0,
    "avg_booking_value": 3500, "amount_ramp": 0.35,
    "avg_lead_time_days": 3, "lead_time_collapse": 0.6,
    "refundable_ratio": 0.85, "device_churn": 0.40,
}
COLLUSIVE_CLUSTER_PARAMS = {
    "device_pool_size": 3, "payment_pool_size": 2,
    "avg_interval_hours": 18, "velocity_ramp": 0.2,
    "book_prob": 0.65, "book_prob_ramp": 0.10,
    "cancel_prob": 0.08, "cancel_prob_ramp": 0.10,
    "avg_booking_value": 2000, "amount_ramp": 0.20,
    "avg_lead_time_days": 7, "lead_time_collapse": 0.4,
    "refundable_ratio": 0.70, "device_churn": 0.25,
}

# Borderline agency: signals are genuinely ambiguous — moderate velocity,
# some lead-time pressure, mixed refunds, moderate amounts.
# Intent sits split between Normal/LiquidityStress/PolicyAbuse (~30% each).
# This is the scenario where λ and μ actually change decisions.
BORDERLINE_PARAMS = {
    "device_pool_size": 4,  "payment_pool_size": 3,
    "avg_interval_hours": 14, "velocity_ramp": 0.18,
    "book_prob": 0.62,  "book_prob_ramp": 0.08,
    "cancel_prob": 0.10, "cancel_prob_ramp": 0.12,
    "avg_booking_value": 2200, "amount_ramp": 0.12,
    "avg_lead_time_days": 9,  "lead_time_collapse": 0.25,
    "refundable_ratio": 0.48, "device_churn": 0.18,
}
