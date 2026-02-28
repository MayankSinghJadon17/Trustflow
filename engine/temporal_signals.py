from typing import List, Dict, Any
from collections import deque
from datetime import timedelta
import statistics

class TemporalSignalEngine:
    def __init__(self, window_hours=72):
        self.window_hours = window_hours
        self._windows: Dict[str, deque] = {}

    def ingest(self, event):
        aid = event["agency_id"]
        if aid not in self._windows: self._windows[aid] = deque()
        w = self._windows[aid]
        w.append(event)
        cutoff = event["timestamp"] - timedelta(hours=self.window_hours)
        while w and w[0]["timestamp"] < cutoff: w.popleft()
        return self._compute(aid)

    def _compute(self, aid):
        events = list(self._windows.get(aid, []))
        if not events: return _empty()
        books = [e for e in events if e["event_type"]=="BOOK_ATTEMPT"]
        cancels = [e for e in events if e["event_type"]=="CANCEL"]
        n_b, n_c = len(books), len(cancels)
        freq = n_b / self.window_hours
        amounts = [e["amount"] for e in books if e["amount"]>0]
        avg_val = statistics.mean(amounts) if amounts else 0.0
        leads = [e["lead_time_days"] for e in books]
        avg_lt = statistics.mean(leads) if leads else 21.0
        mid = len(leads)//2
        early = statistics.mean(leads[:mid]) if leads[:mid] else avg_lt
        recent = statistics.mean(leads[mid:]) if leads[mid:] else avg_lt
        lt_col = max(0.0, (early - recent)/max(early,1))
        refund_r = sum(1 for e in books if e.get("is_refundable"))/max(n_b,1)
        cancel_r = n_c/max(n_b,1)
        devices = [e["device_id"] for e in events]
        device_churn = len(set(devices))/max(len(devices),1)
        vov = _vov(books)
        sd_count = sum(1 for e in cancels if e["timestamp"] > events[-1]["timestamp"] - timedelta(hours=self.window_hours/2))
        return {
            "booking_frequency": round(freq,6), "avg_booking_value": round(avg_val,2),
            "avg_lead_time": round(avg_lt,2), "lead_time_contraction": round(lt_col,4),
            "refund_ratio": round(refund_r,4), "cancel_ratio": round(cancel_r,4),
            "device_churn": round(device_churn,4), "velocity_of_velocity": round(vov,6),
            "settlement_delay_count": sd_count, "n_books_in_window": n_b, "n_cancels_in_window": n_c,
        }

def _vov(books):
    if len(books)<4: return 0.0
    mid = len(books)//2
    f,s = books[:mid], books[mid:]
    r1 = len(f)/max((f[-1]["timestamp"]-f[0]["timestamp"]).total_seconds()/3600, 0.01)
    r2 = len(s)/max((s[-1]["timestamp"]-s[0]["timestamp"]).total_seconds()/3600, 0.01)
    return r2-r1

def _empty():
    return {"booking_frequency":0.0,"avg_booking_value":0.0,"avg_lead_time":21.0,
            "lead_time_contraction":0.0,"refund_ratio":0.0,"cancel_ratio":0.0,
            "device_churn":0.0,"velocity_of_velocity":0.0,"settlement_delay_count":0,
            "n_books_in_window":0,"n_cancels_in_window":0}
