"""Network topologies for the Web 4.0 experiment lab.

Nodes model clients, edge gateways, relays, validators, oracles, storage
providers, AI agents, the exchange and the identity registry.  Links carry
latency, bandwidth and loss, and are used by the event-driven protocol
simulator.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Iterable, Optional

__all__ = ["Node", "Link", "Topology", "PRESETS", "build_preset", "preset_catalog"]

NODE_KINDS = [
    "client",
    "edge",
    "relay",
    "validator",
    "oracle",
    "storage",
    "agent",
    "exchange",
    "registry",
]


@dataclass
class Node:
    id: str
    kind: str
    label: str
    region: str
    x: float
    y: float
    z: float = 0.0
    cpu: float = 400.0  # simulated operations per millisecond
    stake: float = 0.0
    reputation: float = 0.9
    down: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
            "region": self.region,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "z": round(self.z, 2),
            "cpu": self.cpu,
            "stake": self.stake,
            "reputation": round(self.reputation, 4),
            "down": self.down,
        }


@dataclass
class Link:
    id: str
    src: str
    dst: str
    latency_ms: float
    bandwidth_mbps: float
    loss: float = 0.0
    active: bool = True

    def other(self, node_id: str) -> str:
        return self.dst if node_id == self.src else self.src

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "src": self.src,
            "dst": self.dst,
            "latency_ms": round(self.latency_ms, 3),
            "bandwidth_mbps": self.bandwidth_mbps,
            "loss": round(self.loss, 5),
            "active": self.active,
        }


class Topology:
    def __init__(self, name: str = "custom"):
        self.name = name
        self.nodes: dict[str, Node] = {}
        self.links: dict[str, Link] = {}
        self.adj: dict[str, list[str]] = {}

    # ------------------------------------------------------------------ build
    def add_node(self, node: Node) -> Node:
        if node.id in self.nodes:
            raise ValueError(f"duplicate node id: {node.id}")
        self.nodes[node.id] = node
        self.adj[node.id] = []
        return node

    def add_link(
        self,
        src: str,
        dst: str,
        latency_ms: float,
        bandwidth_mbps: float,
        loss: float = 0.0,
        bidirectional: bool = True,
    ) -> Link:
        if src not in self.nodes or dst not in self.nodes:
            raise ValueError(f"link endpoints missing: {src}, {dst}")
        link_id = f"l-{src}-{dst}"
        if link_id in self.links:
            return self.links[link_id]
        link = Link(link_id, src, dst, latency_ms, bandwidth_mbps, loss)
        self.links[link_id] = link
        if bidirectional:
            self.adj[src].append(dst)
            self.adj[dst].append(src)
        else:
            self.adj[src].append(dst)
        return link

    # ------------------------------------------------------------------ query
    def link_between(self, a: str, b: str) -> Optional[Link]:
        return self.links.get(f"l-{a}-{b}") or self.links.get(f"l-{b}-{a}")

    def dijkstra(self, src: str, dst: str, weight: str = "latency") -> Optional[list[str]]:
        if src not in self.nodes or dst not in self.nodes:
            return None
        if self.nodes[src].down or self.nodes[dst].down:
            return None
        if src == dst:
            return [src]
        dist: dict[str, float] = {src: 0.0}
        prev: dict[str, str] = {}
        heap: list[tuple[float, str]] = [(0.0, src)]
        visited: set[str] = set()
        while heap:
            d, node = heapq.heappop(heap)
            if node in visited:
                continue
            visited.add(node)
            if node == dst:
                break
            for nb in self.adj.get(node, []):
                link = self.link_between(node, nb)
                if link is None or not link.active or self.nodes[nb].down:
                    continue
                if weight == "bandwidth":
                    cost = 1.0 / max(1.0, link.bandwidth_mbps)
                else:
                    cost = link.latency_ms
                nd = d + cost
                if nd < dist.get(nb, math.inf):
                    dist[nb] = nd
                    prev[nb] = node
                    heapq.heappush(heap, (nd, nb))
        if dst not in dist:
            return None
        path = [dst]
        while path[-1] != src:
            path.append(prev[path[-1]])
        return list(reversed(path))

    def path_latency(self, path: list[str]) -> float:
        total = 0.0
        for a, b in zip(path, path[1:]):
            link = self.link_between(a, b)
            if link:
                total += link.latency_ms
        return total

    def nodes_of(self, kind: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.kind == kind and not n.down]

    def nearest(self, src: str, kind: str) -> Optional[str]:
        best: Optional[tuple[float, str]] = None
        for node in self.nodes_of(kind):
            path = self.dijkstra(src, node.id)
            if path is None:
                continue
            cost = self.path_latency(path)
            if best is None or cost < best[0]:
                best = (cost, node.id)
        return best[1] if best else None

    def connected(self) -> bool:
        if not self.nodes:
            return False
        start = next(iter(self.nodes))
        seen = {start}
        stack = [start]
        while stack:
            cur = stack.pop()
            for nb in self.adj.get(cur, []):
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        return len(seen) == len(self.nodes)

    def validate(self) -> list[str]:
        issues: list[str] = []
        for link in self.links.values():
            if link.src not in self.nodes or link.dst not in self.nodes:
                issues.append(f"dangling link {link.id}")
        if not self.connected():
            issues.append("topology is not connected")
        for node in self.nodes.values():
            if not self.adj.get(node.id):
                issues.append(f"isolated node {node.id}")
        return issues

    def to_dict(self, link_stats: Optional[dict] = None) -> dict:
        stats = link_stats or {}
        nodes = [n.to_dict() for n in self.nodes.values()]
        links = []
        for link in self.links.values():
            item = link.to_dict()
            item.update(stats.get(link.id, {}))
            links.append(item)
        regions = sorted({n.region for n in self.nodes.values()})
        return {
            "name": self.name,
            "nodes": nodes,
            "links": links,
            "regions": regions,
            "stats": {
                "nodes": len(self.nodes),
                "links": len(self.links),
                "validators": len(self.nodes_of("validator")),
                "total_stake": round(sum(n.stake for n in self.nodes.values()), 2),
            },
        }


def _node(topology: Topology, node_id: str, kind: str, label: str, region: str,
          x: float, y: float, z: float = 0.0, cpu: float = 400.0,
          stake: float = 0.0, reputation: float = 0.9) -> None:
    topology.add_node(Node(node_id, kind, label, region, x, y, z, cpu, stake, reputation))


def _global_topology() -> Topology:
    t = Topology("web4-global")
    nodes = [
        # id, kind, label, region, x, y, z, cpu, stake
        ("c1", "client", "Oslo Studio", "eu-north", 70, 110, -20, 250),
        ("c2", "client", "Berlin DAO", "eu-west", 80, 300, 10, 250),
        ("c3", "client", "Lagos Node", "af-west", 65, 500, -15, 220),
        ("c4", "client", "Tokyo Relay User", "ap-east", 930, 105, 20, 260),
        ("c5", "client", "Singapore Lab", "ap-south", 940, 315, -10, 260),
        ("c6", "client", "Sydney Agent", "ap-oceania", 920, 520, 15, 230),
        ("e1", "edge", "EU Edge", "eu-west", 235, 185, 25, 900, 1200),
        ("e2", "edge", "AF Edge", "af-west", 240, 435, -20, 820, 1000),
        ("e3", "edge", "AP Edge", "ap-east", 760, 165, -15, 940, 1400),
        ("e4", "edge", "OCE Edge", "ap-oceania", 750, 465, 20, 780, 900),
        ("r1", "relay", "Frankfurt Relay", "eu-west", 390, 180, 45, 700),
        ("r2", "relay", "Cape Relay", "af-west", 400, 420, -45, 680),
        ("r3", "relay", "Tokyo Relay", "ap-east", 610, 300, 0, 760),
        ("v1", "validator", "Validator Alpha", "eu-west", 470, 75, 55, 500, 42000),
        ("v2", "validator", "Validator Beta", "ap-east", 500, 235, -35, 520, 38000),
        ("v3", "validator", "Validator Gamma", "ap-south", 520, 395, 40, 480, 33000),
        ("v4", "validator", "Validator Delta", "ap-oceania", 495, 540, -30, 460, 29000),
        ("o1", "oracle", "Price Oracle", "eu-west", 330, 295, 35, 600, 500),
        ("o2", "oracle", "Telemetry Oracle", "ap-east", 685, 205, -35, 620, 500),
        ("s1", "storage", "IPFS Cluster", "ap-east", 620, 85, -20, 850),
        ("s2", "storage", "Archive Vault", "ap-oceania", 660, 505, 25, 800),
        ("a1", "agent", "Routing Agent", "af-west", 150, 545, 40, 900),
        ("a2", "agent", "Risk Agent", "af-west", 355, 565, -25, 950),
        ("a3", "agent", "Market Maker", "ap-south", 845, 300, 30, 950),
        ("x1", "exchange", "Aether DEX", "ap-south", 735, 310, 0, 1100, 2500),
        ("g1", "registry", "DID Registry", "ap-south", 560, 595, 10, 700, 800),
    ]
    for spec in nodes:
        nid, kind, label, region, x, y, z, cpu, *rest = spec
        _node(t, nid, kind, label, region, x, y, z, cpu, rest[0] if rest else 0)

    links = [
        ("c1", "e1", 14, 1000, 0.001),
        ("c2", "e1", 11, 1000, 0.001),
        ("c2", "e2", 26, 500, 0.004),
        ("c3", "e2", 18, 500, 0.006),
        ("c4", "e3", 12, 1000, 0.001),
        ("c5", "e3", 9, 1000, 0.001),
        ("c5", "e4", 24, 500, 0.003),
        ("c6", "e4", 19, 500, 0.004),
        ("e1", "r1", 16, 1000, 0.001),
        ("e2", "r1", 34, 400, 0.008),
        ("e2", "r2", 15, 600, 0.002),
        ("e3", "r1", 38, 400, 0.007),
        ("e3", "r3", 14, 1000, 0.001),
        ("e4", "r2", 36, 400, 0.008),
        ("e4", "r3", 13, 800, 0.002),
        ("r1", "r2", 42, 300, 0.01),
        ("r1", "r3", 31, 500, 0.003),
        ("r2", "r3", 28, 500, 0.004),
        ("r1", "v1", 9, 1000, 0.001),
        ("r1", "v2", 27, 600, 0.003),
        ("r2", "v3", 24, 600, 0.004),
        ("r2", "v4", 33, 400, 0.006),
        ("r3", "v2", 10, 1000, 0.001),
        ("r3", "v3", 12, 1000, 0.001),
        ("v1", "v2", 18, 600, 0.002),
        ("v2", "v3", 15, 800, 0.002),
        ("v3", "v4", 20, 600, 0.003),
        ("r1", "o1", 12, 500, 0.002),
        ("r2", "o1", 30, 300, 0.006),
        ("r3", "o2", 12, 500, 0.002),
        ("r1", "o2", 29, 300, 0.006),
        ("r1", "s1", 25, 2000, 0.002),
        ("r3", "s1", 11, 2000, 0.001),
        ("r2", "s2", 31, 1000, 0.005),
        ("r3", "s2", 22, 1000, 0.003),
        ("e2", "a1", 22, 300, 0.004),
        ("r2", "a2", 18, 300, 0.002),
        ("x1", "a3", 6, 1000, 0.001),
        ("r3", "x1", 11, 2000, 0.001),
        ("e3", "x1", 18, 1000, 0.002),
        ("r2", "g1", 27, 500, 0.003),
        ("r3", "g1", 16, 800, 0.002),
        ("g1", "x1", 19, 500, 0.004),
    ]
    for a, b, latency, bw, loss in links:
        t.add_link(a, b, latency, bw, loss)
    return t


def _metro_topology() -> Topology:
    t = Topology("metro-edge")
    nodes = [
        ("c1", "client", "Metro Wallet", "core", 80, 180, 0, 260),
        ("c2", "client", "Retail App", "core", 90, 360, 15, 260),
        ("c3", "client", "Mobility Hub", "core", 920, 200, -10, 240),
        ("c4", "client", "Civic Portal", "core", 910, 420, 0, 240),
        ("e1", "edge", "North Edge", "core", 280, 210, 20, 800, 900),
        ("e2", "edge", "South Edge", "core", 290, 420, -20, 800, 900),
        ("r1", "relay", "Metro Ring", "core", 500, 310, 0, 700),
        ("v1", "validator", "Metro Val 1", "core", 650, 210, 25, 520, 24000),
        ("v2", "validator", "Metro Val 2", "core", 660, 420, -25, 520, 21000),
        ("o1", "oracle", "Sensor Oracle", "core", 420, 120, 30, 600, 400),
        ("s1", "storage", "City Data Lake", "core", 780, 130, -15, 900),
        ("x1", "exchange", "Metro Exchange", "core", 790, 330, 0, 1000, 1800),
        ("g1", "registry", "City DID", "core", 620, 535, 10, 650, 600),
        ("a1", "agent", "Traffic Agent", "core", 300, 545, 25, 900),
    ]
    for spec in nodes:
        nid, kind, label, region, x, y, z, cpu, *rest = spec
        _node(t, nid, kind, label, region, x, y, z, cpu, rest[0] if rest else 0)
    links = [
        ("c1", "e1", 8, 1000, 0.001), ("c2", "e1", 10, 800, 0.002),
        ("c2", "e2", 9, 800, 0.002), ("c3", "e1", 19, 500, 0.004),
        ("c4", "e2", 18, 500, 0.004), ("c3", "x1", 22, 500, 0.003),
        ("c4", "x1", 21, 500, 0.003), ("e1", "r1", 12, 1000, 0.001),
        ("e2", "r1", 11, 1000, 0.001), ("r1", "v1", 7, 1000, 0.001),
        ("r1", "v2", 7, 1000, 0.001), ("v1", "v2", 6, 1000, 0.001),
        ("r1", "o1", 9, 600, 0.002), ("r1", "s1", 14, 2000, 0.001),
        ("r1", "x1", 10, 1500, 0.001), ("r1", "g1", 13, 800, 0.002),
        ("e1", "a1", 16, 400, 0.003), ("a1", "r1", 15, 400, 0.003),
    ]
    for a, b, latency, bw, loss in links:
        t.add_link(a, b, latency, bw, loss)
    return t


def _orbital_topology() -> Topology:
    """A pseudo-3D orbital mesh used to showcase the 3D experiment view."""
    t = Topology("orbital-mesh")
    specs = [
        ("v1", "validator", "Orbit Validator I", 0, 38000),
        ("v2", "validator", "Orbit Validator II", 120, 34000),
        ("v3", "validator", "Orbit Validator III", 240, 31000),
        ("v4", "validator", "Orbit Validator IV", 300, 29000),
        ("r1", "relay", "Ground Relay EU", 30, 0),
        ("r2", "relay", "Ground Relay AP", 150, 0),
        ("r3", "relay", "Ground Relay US", 270, 0),
        ("e1", "edge", "Orbit Edge North", 60, 700),
        ("e2", "edge", "Orbit Edge South", 210, 700),
        ("c1", "client", "Lunar Client", 90, 0),
        ("c2", "client", "Mars Client", 180, 0),
        ("c3", "client", "Earth Client", 330, 0),
        ("o1", "oracle", "Orbit Oracle", 10, 450),
        ("s1", "storage", "Orbit Archive", 200, 0),
        ("x1", "exchange", "Orbit Exchange", 260, 1600),
        ("a1", "agent", "Orbit Agent", 40, 0),
        ("g1", "registry", "Orbit DID", 310, 500),
    ]
    for i, (nid, kind, label, angle_deg, stake) in enumerate(specs):
        angle = math.radians(angle_deg)
        radius = 310 if kind != "client" else 235
        x = 500 + radius * math.cos(angle)
        y = 310 + radius * 0.62 * math.sin(angle) + (i % 3 - 1) * 40
        z = 90 * math.sin(angle * 1.7)
        _node(t, nid, kind, label, "orbit", x, y, z, 700, stake)
    ordered = [s[0] for s in specs]
    for i, a in enumerate(ordered):
        for j in range(i + 1, len(ordered)):
            b = ordered[j]
            if (i + j) % 3 == 0 or (j - i) == 1:
                latency = 6 + (i * 3 + j * 2) % 38
                bw = 200 + ((i * 7 + j * 5) % 8) * 100
                t.add_link(a, b, latency, bw, 0.001 * ((i + j) % 4))
    return t


PRESETS = {
    "web4-global": {
        "label": "Web 4.0 Global Mesh",
        "description": "26-node intercontinental mesh with 4 validators, dual oracles and an on-chain exchange.",
        "builder": _global_topology,
    },
    "metro-edge": {
        "label": "Metro Edge Consortium",
        "description": "Low-latency city-scale consortium network for DID, IoT telemetry and data licensing.",
        "builder": _metro_topology,
    },
    "orbital-mesh": {
        "label": "Orbital 3D Mesh",
        "description": "Pseudo-3D orbital topology for spatial protocol experiments and 3D visualisation.",
        "builder": _orbital_topology,
    },
}


def build_preset(name: str) -> Topology:
    preset = PRESETS.get(name) or PRESETS["web4-global"]
    return preset["builder"]()


def preset_catalog() -> list[dict]:
    return [
        {"id": key, "label": value["label"], "description": value["description"]}
        for key, value in PRESETS.items()
    ]
