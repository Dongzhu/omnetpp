"""Event-driven Web 4.0 protocol and network experiment engine.

Flows traverse a topology link by link.  Every hop accounts for propagation
latency, serialisation delay, link occupancy, loss and node processing cost.
DID-authenticated requests, data retrieval, transaction gossip and validator
quorum finality are modelled on top of the same kernel.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .crypto import sha256_hex
from .kernel import Simulation
from .topology import Topology, build_preset

__all__ = ["WorkloadConfig", "NetworkExperiment"]

PROCESS_MS = {
    "auth": 1.4,
    "query": 1.0,
    "data": 0.6,
    "tx": 2.0,
    "gossip": 1.2,
    "vote": 0.8,
}

FAILURES = {
    "none": "Nominal conditions",
    "packet-loss": "Intercontinental links degraded (6x loss)",
    "validator-down": "Validator Beta offline",
    "congestion": "Intercontinental bandwidth throttled to 6 Mbps",
    "edge-outage": "OCE Edge node offline",
}


@dataclass
class WorkloadConfig:
    preset: str = "web4-global"
    seed: int = 42
    requests: int = 36
    transactions: int = 24
    data_fetches: int = 14
    duration_ms: int = 4000
    failure: str = "none"

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, payload: dict) -> "WorkloadConfig":
        cfg = cls()
        for key in ("preset", "seed", "requests", "transactions", "data_fetches", "duration_ms", "failure"):
            if key in payload and payload[key] is not None:
                setattr(cfg, key, payload[key])
        cfg.seed = int(cfg.seed)
        cfg.requests = max(0, min(400, int(cfg.requests)))
        cfg.transactions = max(0, min(300, int(cfg.transactions)))
        cfg.data_fetches = max(0, min(200, int(cfg.data_fetches)))
        cfg.duration_ms = max(500, min(30000, int(cfg.duration_ms)))
        if cfg.failure not in FAILURES:
            cfg.failure = "none"
        return cfg


class NetworkExperiment:
    def __init__(self, cfg: WorkloadConfig):
        self.cfg = cfg
        self.topo: Topology = build_preset(cfg.preset)
        self.sim = Simulation()
        self.rng = random.Random(cfg.seed)
        self.trace: list[dict] = []
        self.trace_overflow = 0
        self.max_trace = 900
        self.link_busy: dict[str, float] = {lid: 0.0 for lid in self.topo.links}
        self.link_stats: dict[str, dict] = {
            lid: {"busy_ms": 0.0, "packets": 0, "dropped": 0, "bytes": 0}
            for lid in self.topo.links
        }
        self.node_stats: dict[str, dict] = {
            nid: {"packets": 0, "bytes": 0, "processing_ms": 0.0}
            for nid in self.topo.nodes
        }
        self.latencies: list[float] = []
        self.finality: list[float] = []
        self.latency_by_kind: dict[str, list[float]] = {"query": [], "data": [], "tx": []}
        self.completed = 0
        self.failed = 0
        self.drop_events = 0
        self.bytes_total = 0.0
        self.txs_finalized = 0
        self.consensus_rounds = 0
        self.failure_notes: list[str] = []
        self.loss_multiplier = 1.0
        self.horizon = 0.0
        self.request_meta: list[dict] = []
        self.complete_events: list[dict] = []

    # --------------------------------------------------------------- setup
    def _apply_failure(self) -> None:
        mode = self.cfg.failure
        if mode == "packet-loss":
            self.loss_multiplier = 6.0
            for link in self.topo.links.values():
                link.loss = max(link.loss, 0.015)
            self.failure_notes.append("Loss multiplier 6x applied; minimum link loss 1.5%")
        elif mode == "validator-down":
            if "v2" in self.topo.nodes:
                self.topo.nodes["v2"].down = True
            self.failure_notes.append("Validator Beta is offline; quorum recalculated")
        elif mode == "congestion":
            for lid in ("l-r1-r3", "l-r2-r3", "l-r1-r2"):
                if lid in self.topo.links:
                    self.topo.links[lid].bandwidth_mbps = 6
            self.failure_notes.append("Relay backbone throttled to 6 Mbps")
        elif mode == "edge-outage":
            if "e4" in self.topo.nodes:
                self.topo.nodes["e4"].down = True
            for lid, link in self.topo.links.items():
                if link.src == "e4" or link.dst == "e4":
                    link.active = False
            self.failure_notes.append("OCE Edge and its links are offline")

    # --------------------------------------------------------------- logging
    def _log(self, action: str, src: str, dst: str, kind: str, size_kb: float,
             status: str = "ok", flow: str = "", detail: str = "") -> None:
        if len(self.trace) >= self.max_trace:
            self.trace_overflow += 1
            return
        self.trace.append({
            "t": round(self.sim.now, 2),
            "action": action,
            "src": src,
            "dst": dst,
            "kind": kind,
            "size_kb": round(size_kb, 2),
            "status": status,
            "flow": flow,
            "detail": detail,
        })

    def _fail(self, flow: str, t0: float, reason: str) -> None:
        self.failed += 1
        self.request_meta.append({
            "flow": flow,
            "start": round(t0, 2),
            "latency_ms": None,
            "status": "failed",
            "reason": reason,
        })

    # --------------------------------------------------------------- transfer
    def _deliver(self, path: list[str], size_kb: float, kind: str, flow: str,
                 on_success: Optional[Callable[[], None]] = None,
                 on_drop: Optional[Callable[[str], None]] = None) -> Optional[float]:
        """Advance a payload over ``path``; return the estimated arrival time."""
        if len(path) < 2:
            if on_drop:
                on_drop("empty path")
            return None
        t = self.sim.now
        for a, b in zip(path, path[1:]):
            link = self.topo.link_between(a, b)
            if link is None or not link.active:
                self.trace_overflow and None
                self._log("drop", a, b, kind, size_kb, "link-down", flow)
                self.drop_events += 1
                if on_drop:
                    self.sim.schedule_at(t, lambda r="link-down": on_drop(r))
                return None
            node_b = self.topo.nodes[b]
            start = max(t, self.link_busy[link.id])
            serial = size_kb * 8.0 / max(0.5, link.bandwidth_mbps)
            self.link_busy[link.id] = start + serial
            stats = self.link_stats[link.id]
            stats["busy_ms"] += serial
            stats["packets"] += 1
            stats["bytes"] += int(size_kb * 1024)
            jitter = 1.0 + 0.08 * self.rng.random()
            arrive = start + link.latency_ms * jitter + serial
            loss = min(0.6, link.loss * self.loss_multiplier)
            if self.rng.random() < loss:
                stats["dropped"] += 1
                self.drop_events += 1
                self._log("drop", a, b, kind, size_kb, "packet-loss", flow)
                if on_drop:
                    self.sim.schedule_at(arrive, lambda r="packet-loss": on_drop(r))
                return None
            self._log("hop", a, b, kind, size_kb, "ok", flow)
            self.bytes_total += size_kb
            self.node_stats[b]["packets"] += 1
            self.node_stats[b]["bytes"] += int(size_kb * 1024)
            if node_b.down:
                self._log("drop", b, b, kind, size_kb, "node-down", flow)
                self.drop_events += 1
                if on_drop:
                    self.sim.schedule_at(arrive, lambda r="node-down": on_drop(r))
                return None
            proc = PROCESS_MS.get(kind, 1.0) * (500.0 / max(50.0, node_b.cpu))
            self.node_stats[b]["processing_ms"] += proc
            t = arrive + proc
        if on_success:
            self.sim.schedule_at(t, on_success)
        return t

    # --------------------------------------------------------------- flows
    def _request_flow(self, client: str, index: int, service_kind: str) -> None:
        flow = f"REQ-{index:03d}"
        t0 = self.sim.now
        service = self.topo.nearest(client, service_kind)
        path = self.topo.dijkstra(client, service) if service else None
        if not path:
            self._fail(flow, t0, "no route")
            return

        req_size = 2.2
        self._log("send", client, path[1] if len(path) > 1 else service, "auth", req_size, "ok", flow, "DID handshake + query")

        def respond() -> None:
            response = 18.0 if service_kind != "storage" else 64.0
            reverse = list(reversed(path))

            def complete() -> None:
                latency = self.sim.now - t0
                self.completed += 1
                self.latencies.append(latency)
                self.latency_by_kind["query"].append(latency)
                self.request_meta.append({
                    "flow": flow,
                    "start": round(t0, 2),
                    "latency_ms": round(latency, 2),
                    "status": "ok",
                    "service": service,
                })
                self._log("done", service, client, "data", response, "ok", flow, f"RTT {latency:.1f} ms")

            self._deliver(reverse, response, "data", flow, on_success=complete,
                          on_drop=lambda r: self._fail(flow, t0, r))

        self._deliver(path, req_size, "auth", flow, on_success=respond,
                      on_drop=lambda r: self._fail(flow, t0, r))

    def _stake_of(self, nid: str) -> float:
        return max(1.0, self.topo.nodes[nid].stake)

    def _tx_flow(self, client: str, index: int) -> None:
        flow = f"TX-{index:03d}"
        t0 = self.sim.now
        validators = [n.id for n in self.topo.nodes_of("validator")]
        if not validators:
            self._fail(flow, t0, "no validators")
            return
        leader = self.topo.nearest(client, "validator")
        path = self.topo.dijkstra(client, leader) if leader else None
        if not path:
            self._fail(flow, t0, "no route to validator")
            return
        size = 3.4
        self._log("send", client, leader, "tx", size, "ok", flow, "signed transaction")

        def gossip() -> None:
            self.consensus_rounds += 1
            arrivals: list[tuple[float, str]] = []
            quorum_count = max(2, math.ceil(len(validators) * 2 / 3))
            for vid in validators:
                if vid == leader:
                    arrivals.append((self.sim.now, vid))
                    continue
                vpath = self.topo.dijkstra(leader, vid)
                if not vpath:
                    continue
                arrive = self._deliver(vpath, size * 0.8, "gossip", flow)
                if arrive is not None:
                    arrivals.append((arrive, vid))
            if len(arrivals) < quorum_count:
                self._fail(flow, t0, "quorum unreachable")
                return
            arrivals.sort(key=lambda item: item[0])
            quorum_time = arrivals[quorum_count - 1][0]
            vote_ms = 8.0 + 2.5 * quorum_count
            finality_time = max(quorum_time, self.sim.now) + vote_ms

            def finalized() -> None:
                total = finality_time - t0
                self.txs_finalized += 1
                self.finality.append(total)
                self.latencies.append(total)
                self.latency_by_kind["tx"].append(total)
                self.completed += 1
                self.request_meta.append({
                    "flow": flow,
                    "start": round(t0, 2),
                    "latency_ms": round(total, 2),
                    "status": "ok",
                    "validators": len(arrivals),
                })
                self._log("finalized", leader, "quorum", "vote", 0.1, "ok", flow,
                          f"{quorum_count}/{len(validators)} quorum in {total:.1f} ms")

            self.sim.schedule_at(finality_time, finalized)

        self._deliver(path, size, "tx", flow, on_success=gossip,
                      on_drop=lambda r: self._fail(flow, t0, r))

    def _data_flow(self, client: str, index: int) -> None:
        flow = f"DATA-{index:03d}"
        t0 = self.sim.now
        storage = self.topo.nearest(client, "storage")
        path = self.topo.dijkstra(client, storage) if storage else None
        if not path:
            self._fail(flow, t0, "no storage route")
            return
        self._log("send", client, storage, "query", 4.0, "ok", flow, "content address lookup")

        def transfer() -> None:
            reverse = list(reversed(path))
            size = 240.0
            self._log("send", storage, reverse[1], "data", size, "ok", flow, "chunk stream")

            def complete() -> None:
                latency = self.sim.now - t0
                self.completed += 1
                self.latencies.append(latency)
                self.latency_by_kind["data"].append(latency)
                self.request_meta.append({
                    "flow": flow,
                    "start": round(t0, 2),
                    "latency_ms": round(latency, 2),
                    "status": "ok",
                    "service": storage,
                })
                self._log("done", storage, client, "data", size, "ok", flow, f"chunk verified in {latency:.1f} ms")

            self._deliver(reverse, size, "data", flow, on_success=complete,
                          on_drop=lambda r: self._fail(flow, t0, r))

        self._deliver(path, 4.0, "query", flow, on_success=transfer,
                      on_drop=lambda r: self._fail(flow, t0, r))

    # --------------------------------------------------------------- run
    def run(self) -> dict:
        self._apply_failure()
        cfg = self.cfg
        self.horizon = cfg.duration_ms
        clients = [n.id for n in self.topo.nodes_of("client")]
        if not clients:
            clients = ["c1"] if "c1" in self.topo.nodes else [next(iter(self.topo.nodes))]

        def spread(total: int, base_offset: float) -> list[float]:
            if total <= 0:
                return []
            span = max(200.0, cfg.duration_ms - 200.0)
            return [base_offset + (i + 0.5) * span / total for i in range(total)]

        request_services = ["storage", "oracle", "exchange"]
        for i, when in enumerate(spread(cfg.requests, 0.0)):
            client = clients[i % len(clients)]
            service_kind = request_services[i % len(request_services)]
            self.sim.schedule_at(when, lambda c=client, idx=i, k=service_kind: self._request_flow(c, idx, k), tag="request")
        for i, when in enumerate(spread(cfg.transactions, 120.0)):
            client = clients[(i + 1) % len(clients)]
            self.sim.schedule_at(when, lambda c=client, idx=i: self._tx_flow(c, idx), tag="tx")
        for i, when in enumerate(spread(cfg.data_fetches, 60.0)):
            client = clients[(i + 2) % len(clients)]
            self.sim.schedule_at(when, lambda c=client, idx=i: self._data_flow(c, idx), tag="data")

        self.sim.run(until=cfg.duration_ms + 6000)
        return self._result()

    def _percentile(self, values: list[float], pct: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
        return ordered[idx]

    def _result(self) -> dict:
        duration_s = max(0.001, self.cfg.duration_ms / 1000.0)
        total_attempts = self.cfg.requests + self.cfg.transactions + self.cfg.data_fetches
        delivered = self.completed
        delivery_ratio = delivered / total_attempts if total_attempts else 0.0
        p50 = self._percentile(self.latencies, 50)
        p95 = self._percentile(self.latencies, 95)
        p99 = self._percentile(self.latencies, 99)
        avg = sum(self.latencies) / len(self.latencies) if self.latencies else 0.0
        avg_finality = sum(self.finality) / len(self.finality) if self.finality else 0.0
        throughput = delivered / duration_s
        energy = self.bytes_total * 0.0000012 + (delivered * 0.000004)

        hist_edges = [0, 25, 50, 75, 100, 150, 250, 400, 10_000]
        histogram = []
        for lo, hi in zip(hist_edges, hist_edges[1:]):
            count = sum(1 for v in self.latencies if lo <= v < hi)
            histogram.append({"bucket": f"{lo}-{hi}" if hi < 10_000 else f"{lo}+", "count": count})

        bins = 12
        timeline = [{"t": round(self.cfg.duration_ms * i / bins, 1), "completed": 0, "avg_ms": 0.0} for i in range(bins)]
        for item in self.request_meta:
            if item["status"] != "ok":
                continue
            idx = min(bins - 1, int(item["start"] / max(1, self.cfg.duration_ms) * bins))
            timeline[idx]["completed"] += 1
        for item in self.request_meta:
            if item["status"] != "ok":
                continue
            idx = min(bins - 1, int(item["start"] / max(1, self.cfg.duration_ms) * bins))
            bucket = [x["latency_ms"] for x in self.request_meta
                      if x["status"] == "ok" and min(bins - 1, int(x["start"] / max(1, self.cfg.duration_ms) * bins)) == idx]
            timeline[idx]["avg_ms"] = round(sum(bucket) / len(bucket), 2) if bucket else 0

        link_out = {}
        max_busy = max((s["busy_ms"] for s in self.link_stats.values()), default=1.0) or 1.0
        for lid, stats in self.link_stats.items():
            horizon_ms = max(1.0, self.cfg.duration_ms)
            link_out[lid] = {
                "utilization": round(min(100.0, stats["busy_ms"] / horizon_ms * 100.0), 2),
                "pressure": round(stats["busy_ms"] / max_busy * 100.0, 2),
                "packets": stats["packets"],
                "dropped": stats["dropped"],
                "bytes": stats["bytes"],
            }
        top_links = sorted(
            ({"id": lid, **info} for lid, info in link_out.items()),
            key=lambda x: x["utilization"], reverse=True,
        )[:6]

        metrics = {
            "attempts": total_attempts,
            "completed": delivered,
            "failed": self.failed,
            "delivery_ratio": round(delivery_ratio, 4),
            "throughput_rps": round(throughput, 3),
            "latency_p50_ms": round(p50, 2),
            "latency_p95_ms": round(p95, 2),
            "latency_p99_ms": round(p99, 2),
            "latency_avg_ms": round(avg, 2),
            "finality_avg_ms": round(avg_finality, 2),
            "consensus_rounds": self.consensus_rounds,
            "txs_finalized": self.txs_finalized,
            "drop_events": self.drop_events,
            "bytes_mb": round(self.bytes_total / 1024.0, 3),
            "energy_kwh": round(energy, 8),
            "avg_reputation": round(
                sum(n.reputation for n in self.topo.nodes.values()) / max(1, len(self.topo.nodes)), 4
            ),
            "events_processed": self.sim.processed,
        }
        trace_hash = sha256_hex({"trace": self.trace, "metrics": metrics, "seed": self.cfg.seed})
        result = {
            "config": self.cfg.to_dict(),
            "failure_notes": self.failure_notes,
            "topology": self.topo.to_dict(link_out),
            "metrics": metrics,
            "histogram": histogram,
            "timeline": timeline,
            "trace": self.trace,
            "trace_overflow": self.trace_overflow,
            "requests": self.request_meta,
            "links": top_links,
            "latency_by_kind": {
                k: (round(sum(v) / len(v), 2) if v else 0.0) for k, v in self.latency_by_kind.items()
            },
            "trace_hash": trace_hash,
            "seed": self.cfg.seed,
            "event_budget": self.sim.processed,
        }
        return result
