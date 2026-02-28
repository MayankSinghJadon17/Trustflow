import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

FEATURES = ["avg_booking_value","booking_frequency","avg_lead_time","refund_ratio","device_churn","velocity_of_velocity","cancel_ratio","network_risk","anomaly_score"]

class RiskHead:
    def __init__(self):
        self.model = LogisticRegression(random_state=42, max_iter=500)
        self.scaler = StandardScaler()
        self._trained = False

    def _synth(self):
        rng = np.random.default_rng(0)
        n, r = 1500, 500
        normal = np.column_stack([rng.normal(1200,300,n),rng.uniform(0.01,0.08,n),rng.normal(21,5,n).clip(5,60),rng.beta(2,6,n),rng.beta(1,10,n),rng.normal(0,0.005,n),rng.beta(1,15,n),rng.beta(1,15,n),rng.beta(1,10,n)])
        risky = np.column_stack([rng.normal(3500,800,r),rng.uniform(0.15,0.5,r),rng.uniform(0,4,r),rng.beta(8,2,r),rng.beta(5,2,r),rng.normal(0.05,0.02,r),rng.beta(3,5,r),rng.beta(6,2,r),rng.beta(8,2,r)])
        X = np.vstack([normal,risky]); y = np.array([0]*n+[1]*r)
        idx = rng.permutation(len(y)); return X[idx], y[idx]

    def train(self, X=None, y=None):
        if X is None: X, y = self._synth()
        self.scaler.fit_transform(X)
        Xs = self.scaler.transform(X)
        self.model.fit(Xs, y)
        self._trained = True

    def predict(self, features):
        if not self._trained: self.train()
        x = np.array([[features.get(f,0.0) for f in FEATURES]])
        return float(self.model.predict_proba(self.scaler.transform(x))[0][1])
