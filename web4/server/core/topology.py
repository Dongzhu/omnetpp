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

__all__ = ["Node", "Link", "Topology", "build_preset", "preset_catalog"]

NODE_KINDS = [
    "client", "edge", "relay", "validator", "oracle", "storage",
    "agent", "exchange", "registry",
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
            "id": self.id, "kind": self.kind, "label": self.label,
            "region": self.region, "x": round(self.x, 2), "y": round(self.y, 2),
            "z": round(self.z, 2), "cpu": self.cpu, "stake": self.stake,
            "reputation": round(self.reputation, 4), "down": self.down,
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
            "id": self.id, "src": self.src, "dst": self.dst,
            "latency_ms": round(self.latency_ms, 3),
            "bandwidth_mbps": self.bandwidth_mbps,
            "loss": round(self.loss, 5), "active": self.active,
        }


class Topology:
    def __init__(self, name: str = "custom"):
        self.name = name
        self.nodes: dict[str, Node] = {}
        self.links: dict[str, Link] = {}
        self.adj: dict[str, list[str]] = {}

    def add_node(self, node: Node) -> Node:
        if node.id in self.nodes:
            raise ValueError(f"duplicate node id: {node.id}")
        self.nodes[node.id] = node
        self.adj[node.id] = []
        return node

    def add_link(self, src: str, dst: str, latency_ms: float, bandwidth_mbps: float,
                 loss: float = 0.0, bidirectional: bool = True) -> Link:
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

    def link_between(self, a: str, b: str) -> Optional[Link]:
        return self.links.get(f"l-{a}-{b}") or self.links.get(f"l-{b}-{a}")

    def dijkstra(self, src: str, dst: str, weight: str = "latency") -> Optional[list[str]]:
        if src not in self.nodes or dst not in self.nodes:
            return None
        if self.nodes[src].down or self.nodes[dst].down:
            return None
        if src == dst:
            return [src]
        dist = {src: 0.0}
        prev: dict[str, str] = {}
        heap = [(0.0, src)]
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
            "name": self.name, "nodes": nodes, "links": links, "regions": regions,
            "stats": {
                "nodes": len(self.nodes), "links": len(self.links),
                "validators": len(self.nodes_of("validator")),
                "total_stake": round(sum(n.stake for n in self.nodes.values()), 2),
            },
        }


def _node(t: Topology, node_id, kind, label, region, x, y, z=0.0, cpu=400.0,
          stake=0.0, reputation=0.9) -> None:
    t.add_node(Node(node_id, kind, label, region, x, y, z, cpu, stake, reputation))


def _L(t: Topology, a, b, lat, bw, loss=0.0):
    t.add_link(a, b, lat, bw, loss)


def _global_topology() -> Topology:
    t = Topology("web4-global")
    nodes = [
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
        ("c1", "e1", 14, 1000, 0.001), ("c2", "e1", 11, 1000, 0.001),
        ("c3", "e2", 18, 900, 0.002), ("c4", "e3", 9, 1100, 0.001),
        ("c5", "e3", 12, 1000, 0.001), ("c6", "e4", 16, 950, 0.001),
        ("e1", "r1", 8, 4000), ("e2", "r2", 9, 3600), ("e3", "r3", 7, 4200),
        ("e4", "r3", 22, 3000), ("e2", "r1", 32, 2200), ("e1", "r2", 30, 2200),
        ("r1", "r2", 28, 5000), ("r2", "r3", 40, 4800), ("r1", "r3", 46, 4600),
        ("r1", "v1", 7, 3000), ("r3", "v2", 8, 3000), ("r3", "v3", 10, 3000),
        ("r3", "v4", 24, 2800), ("v1", "v2", 42, 2000), ("v2", "v3", 18, 2000),
        ("v3", "v4", 22, 2000), ("v1", "v3", 50, 1600), ("r1", "o1", 12, 1500),
        ("r3", "o2", 10, 1500), ("r3", "s1", 11, 2000), ("e4", "s2", 13, 2000),
        ("e2", "a1", 10, 1200), ("e2", "a2", 11, 1200), ("e3", "a3", 9, 1200),
        ("v3", "x1", 14, 3000), ("x1", "g1", 9, 1800), ("a3", "x1", 10, 1500),
        ("r2", "v4", 30, 1800), ("s1", "g1", 16, 1500),
    ]
    for a, b, lat, bw, *rest in links:
        _L(t, a, b, lat, bw, rest[0] if rest else 0.0)
    return t


def _metro_topology() -> Topology:
    t = Topology("metro-edge")
    nodes = [
        ("u1", "client", "Campus A", "eu-west", 120, 80), ("u2", "client", "Campus B", "eu-west", 880, 90),
        ("u3", "client", "Hospital", "eu-west", 90, 360), ("u4", "client", "Factory", "eu-west", 900, 380),
        ("gw1", "edge", "North GW", "eu-west", 250, 120, 0, 900, 600),
        ("gw2", "edge", "South GW", "eu-west", 250, 380, 0, 900, 600),
        ("gw3", "edge", "East GW", "eu-west", 760, 120, 0, 900, 600),
        ("gw4", "edge", "West GW", "eu-west", 760, 380, 0, 900, 600),
        ("agg1", "relay", "Aggregate NW", "eu-west", 400, 200, 0, 700),
        ("agg2", "relay", "Aggregate SE", "eu-west", 620, 300, 0, 700),
        ("core1", "relay", "Core Router", "eu-west", 510, 250, 30, 1100),
        ("dc1", "storage", "Metro DC", "eu-west", 510, 110, -20, 850),
        ("v1", "validator", "Metro Validator", "eu-west", 510, 390, 0, 500, 20000),
        ("x1", "exchange", "Metro Matcher", "eu-west", 400, 300, 0, 1000, 1000),
    ]
    for spec in nodes:
        nid, kind, label, region, x, y, z, cpu, *rest = spec
        _node(t, nid, kind, label, region, x, y, z, cpu, rest[0] if rest else 0)
    links = [
        ("u1", "gw1", 5, 1000), ("u2", "gw3", 5, 1000), ("u3", "gw2", 5, 1000),
        ("u4", "gw4", 5, 1000), ("gw1", "agg1", 4, 3000), ("gw2", "agg1", 4, 3000),
        ("gw3", "agg2", 4, 3000), ("gw4", "agg2", 4, 3000), ("agg1", "core1", 3, 6000),
        ("agg2", "core1", 3, 6000), ("core1", "dc1", 3, 5000), ("core1", "v1", 4, 3000),
        ("agg1", "x1", 5, 2500), ("agg2", "x1", 5, 2500),
    ]
    for a, b, lat, bw, *rest in links:
        _L(t, a, b, lat, bw, rest[0] if rest else 0.0)
    return t


def _orbital_topology() -> Topology:
    t = Topology("orbital-mesh")
    positions = []
    for i in range(17):
        angle = 2 * math.pi * i / 17
        x = 500 + 380 * math.cos(angle)
        y = 300 + 260 * math.sin(angle)
        z = 60 * math.sin(angle * 2)
        positions.append((x, y, z))
    for i, (x, y, z) in enumerate(positions):
        if i < 6:
            kind, label = "client", f"Ground {i+1}"
        elif i < 10:
            kind, label = "relay", f"ISL Relay {i-5}"
        elif i < 14:
            kind, label = "validator", f"Orb Validator {i-9}"
        elif i == 14:
            kind, label = "oracle", "Ground Truth"
        elif i == 15:
            kind, label = "storage", "Orb Archive"
        else:
            kind, label = "exchange", "LEO Matcher"
        _node(t, f"n{i}", kind, label, "leo", round(x, 1), round(y, 1), round(z, 1),
              600 if kind == "relay" else 450, 25000 if kind == "validator" else 0)
    for i in range(17):
        _L(t, f"n{i}", f"n{(i+1) % 17}", 18, 2000)
        _L(t, f"n{i}", f"n{(i+2) % 17}", 36, 1200)
    return t


_PRESETS = {
    "web4-global": _global_topology,
    "metro-edge": _metro_topology,
    "orbital-mesh": _orbital_topology,
}


def preset_catalog() -> list[dict]:
    out = []
    for key, builder in _PRESETS.items():
        t = builder()
        out.append({"id": key, "name": t.name, "stats": t.to_dict()["stats"]})
    return out


def build_preset(preset: str) -> Topology:
    if preset not in _PRESETS:
        raise ValueError(f"unknown preset: {preset}")
    return _PRESETS[preset]()
