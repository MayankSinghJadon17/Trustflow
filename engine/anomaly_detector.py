import numpy as np
from typing import Dict, List, Optional
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

FEATURES = ["avg_booking_value","booking_frequency","avg_lead_time","refund_ratio","device_churn","velocity_of_velocity","cancel_ratio"]

class AnomalyDetector:
    def __init__(self, contamination=0.05):
        self.model = IsolationForest(contamination=contamination, n_estimators=100, random_state=42)
        self.scaler = StandardScaler()
        self._trained = False

    def _synth(self, n=2000):
        rng = np.random.default_rng(42)
        return np.column_stack([
            rng.normal(1200,300,n), rng.uniform(0.01,0.08,n), rng.normal(21,5,n).clip(7,60),
            rng.beta(2,6,n), rng.beta(1,10,n), rng.normal(0,0.005,n), rng.beta(1,15,n)
        ])

    def train(self, X=None):
        if X is None: X = self._synth()
        Xs = self.scaler.fit_transform(X)
        self.model.fit(Xs)
        self._trained = True

    def score(self, features):
        if not self._trained: self.train()
        x = np.array([[features.get(f,0.0) for f in FEATURES]])
        raw = self.model.decision_function(self.scaler.transform(x))[0]
        return float(np.clip(1-(raw+0.5), 0.0, 1.0))
