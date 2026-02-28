from typing import Dict, Set, Any
from collections import defaultdict

class NetworkRiskEngine:
    def __init__(self):
        self._ip: Dict[str,Set[str]] = defaultdict(set)
        self._pay: Dict[str,Set[str]] = defaultdict(set)
        self._adj: Dict[str,Set[str]] = defaultdict(set)
        self._cache: Dict[str,float] = {}

    def ingest_event(self, event):
        aid = event["agency_id"]; ip = event.get("ip_address",""); pid = event.get("payment_id","")
        for attr, store in [(ip, self._ip), (pid, self._pay)]:
            if attr:
                for other in store[attr]:
                    if other != aid:
                        self._adj[aid].add(other); self._adj[other].add(aid)
                        self._cache.pop(aid,None); self._cache.pop(other,None)
                store[attr].add(aid)

    def get_network_risk(self, aid):
        if aid in self._cache: return self._cache[aid]
        nb = self._adj.get(aid, set())
        if not nb: return 0.0
        base = min(len(nb)/10.0, 0.6)
        pay_conn = sum(1 for o in nb if any(aid in ag and o in ag for ag in self._pay.values()))
        score = min(base + min(pay_conn/5.0,0.4), 1.0)
        self._cache[aid] = score; return score

    def get_cluster(self, aid):
        visited = set(); stack=[aid]
        while stack:
            n=stack.pop()
            if n in visited: continue
            visited.add(n); stack.extend(self._adj.get(n,set())-visited)
        return visited
