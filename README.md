# 🛡️ TrustFlow — Continuous Trust Governance Engine

---

## 📌 Overview

TrustFlow is a dynamic risk governance framework for B2B travel platforms.

Instead of binary fraud classification (**Fraud / Not Fraud**), TrustFlow continuously governs:

- How much an agency can book  
- How fast it can book  
- What inventory it can access  
- How long settlement cycles are  

The system integrates structural guardrails, behavioral modeling, anomaly detection, network intelligence, probabilistic intent inference, and economic optimization into a unified decision spine.

---

## 🎯 Core Principle

> Risk is governed by how an agency is allowed to act, not merely whether it is allowed to act.

TrustFlow reframes fraud detection as **dynamic exposure management**.

---

# 🏗️ System Architecture

All events pass through a deterministic six-layer governance pipeline orchestrated by:

---

## 🔹 Layer I — Structural Guardrails

Hard exposure constraints (no ML):

- Portfolio concentration limit (e.g., 5%)
- Regional circuit breakers
- Probation limits for new agencies

**Purpose:**  
Prevent platform-level instability regardless of model behavior.

---

## 🔹 Layer II — Temporal Drift Detection

Maintains a rolling 72-hour behavioral window per agency.

### Signals Computed:

- Booking frequency
- Average booking value
- Average lead time
- Lead time contraction
- Refund ratio
- Cancel ratio
- Device churn
- Velocity-of-velocity
- Off-hours booking ratio
- Threshold probing patterns

An Isolation Forest model produces: anomaly_score ∈ [0, 1]


---

## 🔹 Layer III — Intent Engine

Maintains probabilistic belief over five states:

| Intent State        | Meaning |
|---------------------|---------|
| Normal              | Stable operations |
| LiquidityStress     | Cash flow pressure |
| PolicyAbuse         | Refund/cancel exploitation |
| AccountCompromise   | Credential misuse |
| BustOut             | Coordinated credit fraud |

### Methodology:

1. Rule-based behavioral scoring  
2. Logistic regression risk head  
3. Softmax normalization  
4. α-smoothed Bayesian update (EMA memory)  

Intent becomes **stickier** as covenant tightens.

---

## 🔹 Layer IV — Network Risk Engine

Builds graph relationships using:

- Shared IP addresses
- Shared payment identifiers

Higher cluster connectivity → higher `network_risk`.

**Purpose:** Detect collusive fraud rings.

---

## 🔹 Layer V — Covenant Engine

Maps intent into dynamic exposure contracts.

| State       | Settlement | Velocity Cap | Inventory Scope |
|------------|------------|--------------|----------------|
| PREMIUM    | 30 days    | High         | All            |
| NORMAL     | 14 days    | Medium       | All            |
| WATCHLIST  | 7 days     | Reduced      | All            |
| RESTRICTED | 3 days     | Very Low     | Non-refundable |
| BLOCKED    | 0 days     | None         | None           |

### Features:
- Hysteresis escalation
- Slow de-escalation
- Exposure throttling instead of instant bans

---

## 🔹 Layer VI — Economic Objective Layer

TrustFlow optimizes decisions using: 
Objective = Σ (GMV · e^(-ρΔt) - λ · ExpectedLoss - μ · OpsCost)


### Parameters:

| Symbol | Meaning |
|--------|----------|
| GMV    | Gross Merchandise Value |
| λ      | Loss aversion weight |
| μ      | Operational cost weight |
| ρ      | Latency discount factor |
| OpsCost| Cost of manual review / friction |

This forces the system to balance:

- Revenue preservation
- Fraud containment
- Operational efficiency

---

# 🔄 Decision Lifecycle

Each event (BOOK_ATTEMPT, CANCEL, REFUND) follows:

1. Guardrail evaluation  
2. Temporal window update  
3. Anomaly scoring  
4. Network risk computation  
5. Intent probability update  
6. Covenant update  
7. Allow / Block determination  
8. Review action assignment  
9. Decision logging  
10. Metrics aggregation  

---

# 🧾 Review Actions

| Action           | Description |
|-----------------|-------------|
| NONE            | Clean approval |
| FRICTION        | Extra documentation / delay |
| MANUAL_REVIEW   | Analyst queue |
| BLOCK_AND_ALERT | Immediate block + notify ops |

Each carries a real operational cost in the objective function.

---

# 🧪 Simulation Framework

TrustFlow includes four synthetic regimes:

- 🟢 Normal Agency
- 🟡 Liquidity Stress
- 🔴 Bust-Out Fraud
- 🟠 Collusive Cluster

Each scenario controls:

- Velocity ramp
- Lead time collapse
- Refund ratios
- Amount escalation
- Device churn

---

# 📊 Dashboard Features

The Streamlit dashboard displays:

- Covenant state transitions
- Intent probability evolution
- Booking decision cards
- Anomaly trends
- Network risk metrics
- Objective comparison (Governance vs Static baseline)
- Precision / Recall / False Positive Rate
- λ / μ policy sweeps

All values map directly to structured decision logs.

---

# 📈 Key Metrics

## GMV
Total approved booking value.

## Expected Loss
ExpectedLoss = GMV × LossRate

## Precision (Bust-Out)
TrueFraudBlocked / TotalBlocked


## Recall (Bust-Out)
TrueFraudBlocked / TotalFraud


## False Positive Rate
LegitimateBlocked / TotalLegitimate


## Objective Improvement %
Improvement over static rule-based baseline.

---

# 📁 Project Structure
engine/
guardrails.py
temporal_signals.py
anomaly_detector.py
network_risk.py
intent_engine.py
risk_head.py
covenants.py
governance.py
explanations.py

adapter/
tbo_client.py
air_client.py
api_bridge.py

simulation/
generator.py
scenarios.py

evaluation/
metrics.py

app.py
robustness_tests.py
economic_policy_engine.py


---

# 🚀 Running the Application

## Install Dependencies

```bash
pip install -r requirements.txt


streamlit run app.py