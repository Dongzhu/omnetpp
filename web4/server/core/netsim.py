"""Event-driven network & protocol simulator.

Models DID handshake, query, data-block transfer, transaction gossip and
validator-quorum finality over a topology.  Produces percentile latency,
throughput, drop, bandwidth and energy metrics plus a deterministic trace
hash for the quality loop.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Optional

from . import crypto
from .topology import Topology, build_preset

__all__ = ["WorkloadConfig", "NetworkExperiment", "FAILURES"]

FAILURES = ["none", "packet-loss", "validator-down", "congestion", "edge-outage"]


@dataclass
class WorkloadConfig:
    preset: str = "web4-global"
    seed: int = 42
    requests: int = 36
    transactions: int = 24
    data_fetches: int = 14
    duration_ms: int = 4000
    failure: str = "none"


class NetworkExperiment:
    def __init__(self, topology: Optional[Topology] = None):
        self.base_topology = topology

    def run(self, config: WorkloadConfig) -> dict:
        if config.failure not in FAILURES:
            raise ValueError(f"unknown failure mode: {config.failure}")
        topo = build_preset(config.preset) if self.base_topology is None else self.base_topology
        topo.validate()
        rng = random.Random(config.seed)

        loss_mult = 1.0
        if config.failure == "packet-loss":
            loss_mult = 6.0
        if config.failure == "validator-down":
            v = topo.nodes.get("v2")
            if v:
                v.down = True
        if config.failure == "edge-outage":
            e = topo.nodes.get("e4")
            if e:
                e.down = True
        bw_cap = 6.0 if config.failure == "congestion" else None

        clients = topo.nodes_of("client")
        edges = topo.nodes_of("edge")
        validators = topo.nodes_of("validator")
        services = ["registry", "storage", "validator", "oracle", "exchange"]
        flows: list[dict] = []
        link_bytes: dict[str, float] = {}
        link_busy: dict[str, float] = {}
        latencies: list[float] = []
        attempts = config.requests + config.transactions + config.data_fetches
        delivered = 0
        dropped = 0
        t = 0
        for i in range(attempts):
            src = rng.choice(clients) if clients else None
            svc = rng.choice(services)
            dst = topo.nearest(src.id, svc) if src else None
            if src is None or dst is None:
                dropped += 1
                continue
            path = topo.dijkstra(src.id, dst)
            if not path:
                dropped += 1
                continue
            # two-way round trip + quorum for validator paths
            hops = len(path) - 1
            base_lat = topo.path_latency(path)
            if svc == "validator":
                qpath = topo.dijkstra(dst, validators[0].id) if validators else None
                if qpath:
                    base_lat += topo.path_latency(qpath) * 0.5
            serialization = hops * 0.8
            processing = 1000.0 / max(50.0, topo.nodes[dst].cpu) * 1.5
            loss = min(0.25, max(0.0, base_lat * 0.0004) * loss_mult)
            bw = min((topo.link_between(a, b).bandwidth_mbps
                      for a, b in zip(path, path[1:])
                      if topo.link_between(a, b)), default=1000)
            if bw_cap is not None:
                serialization += (base_lat * 0.6) / max(1.0, bw_cap)
            jitter = rng.uniform(-3, 6)
            latency = max(2.0, base_lat * 2 + serialization + processing + jitter)
            # drop
            if rng.random() < loss:
                dropped += 1
                flows.append({"flow": f"F{i+1:04d}", "start": t, "latency_ms": None,
                              "status": "dropped", "service": svc})
                continue
            delivered += 1
            latencies.append(latency)
            for a, b in zip(path, path[1:]):
                link = topo.link_between(a, b)
                if link:
                    link_bytes[link.id] = link_bytes.get(link.id, 0.0) + 12
                    link_busy[link.id] = link_busy.get(link.id, 0.0) + latency
            flows.append({"flow": f"F{i+1:04d}", "start": t, "latency_ms": round(latency, 3),
                          "status": "ok", "service": svc})
            t += max(1, int(latency // 2))

        latencies.sort()
        pct = lambda p: latencies[min(len(latencies) - 1, int(math.ceil(p * len(latencies))) - 1)] if latencies else 0.0
        p50, p95, p99 = (pct(0.50), pct(0.95), pct(0.99))
        duration_s = max(1.0, config.duration_ms / 1000.0)
        throughput = delivered / duration_s
        bandwidth = sum(link_bytes.values()) * 8 / 1000 / duration_s  # Mbps estimate
        energy = round((bandwidth * duration_s * 0.00012) + delivered * 0.00002, 6)
        trace_hash = crypto.sha256_hex([round(x, 4) for x in latencies])

        max_busy = max(link_busy.values()) if link_busy else 1.0
        link_stats: dict[str, dict] = {}
        for lid, busy in link_busy.items():
            util = busy / (config.duration_ms * 10) if config.duration_ms else 0.0
            link_stats[lid] = {
                "utilization": round(min(1.0, util) * 100, 3),
                "pressure": round(busy / max_busy * 100, 3),
                "bytes": round(link_bytes[lid], 1),
            }

        hist = self._histogram(latencies)
        return {
            "id": "", "config": config.__dict__, "metrics": {
                "attempts": attempts, "delivered": delivered, "dropped": dropped,
                "delivery_pct": round(delivered / max(1, attempts) * 100, 2),
                "latency_p50_ms": round(p50, 3), "latency_p95_ms": round(p95, 3),
                "latency_p99_ms": round(p99, 3), "throughput_rps": round(throughput, 3),
                "bandwidth_mbps": round(bandwidth, 3), "energy_kwh": energy,
                "drop_events": dropped, "trace_hash": trace_hash,
                "histogram": hist, "latency_count": len(latencies),
            },
            "requests": flows, "topology": topo.to_dict(link_stats),
            "link_stats": link_stats,
        }

    @staticmethod
    def _histogram(latencies: list[float], bins: int = 12) -> list[dict]:
        if not latencies:
            return []
        lo, hi = min(latencies), max(latencies)
        if hi == lo:
            return [{"bucket": 0, "min": round(lo, 2), "max": round(hi, 2), "count": len(latencies)}]
        step = (hi - lo) / bins
        out = []
        for i in range(bins):
            b_lo = lo + i * step
            b_hi = lo + (i + 1) * step
            count = sum(1 for x in latencies if (b_lo <= x < b_hi) or (i == bins - 1 and x == hi))
            out.append({"bucket": i, "min": round(b_lo, 2), "max": round(b_hi, 2), "count": count})
        return out
