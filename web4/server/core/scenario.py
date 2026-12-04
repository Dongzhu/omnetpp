"""Import OMNeT++ NED topologies into the Web 4.0 experiment lab.

The importer understands simple and compound ``network`` blocks, vector
submodules (``tic[6]``) and chain/vector connections, including ``delay``
annotations.  It is intentionally tolerant: unsupported constructs are
reported as warnings instead of aborting the import.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Optional

from .topology import Node, Topology

REPO_ROOT = Path(__file__).resolve().parents[3]

CLASSIFY = [
    ("client", "client"), ("host", "client"), ("app", "client"), ("user", "client"),
    ("edge", "edge"), ("gateway", "edge"),
    ("validator", "validator"),
    ("oracle", "oracle"),
    ("storage", "storage"), ("disk", "storage"), ("data", "storage"),
    ("exchange", "exchange"), ("market", "exchange"),
    ("agent", "agent"), ("broker", "agent"),
    ("registry", "registry"), ("did", "registry"),
    ("router", "relay"), ("switch", "relay"), ("server", "relay"), ("relay", "relay"),
]


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def _extract_networks(text: str) -> list[tuple[str, str]]:
    results = []
    for match in re.finditer(r"\bnetwork\s+(\w+)\s*\{", text):
        start = match.end() - 1
        depth = 0
        for i in range(start, len(text)):
            char = text[i]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    results.append((match.group(1), text[start + 1:i]))
                    break
    return results


def _section(body: str, start_kw: str, end_kws: list[str]) -> str:
    start = re.search(rf"\b{start_kw}\s*:", body)
    if not start:
        return ""
    tail = body[start.end():]
    cut = len(tail)
    for kw in end_kws:
        match = re.search(rf"\b{kw}\s*:", tail)
        if match:
            cut = min(cut, match.start())
    return tail[:cut]


def _classify(name: str, type_name: str, index: int) -> str:
    key = f"{name} {type_name}".lower()
    for token, kind in CLASSIFY:
        if token in key:
            return kind
    return "client" if index % 2 == 0 else "relay"


def _split_statements(text: str) -> list[str]:
    """Split on semicolons that are outside ``{ ... }`` parameter blocks."""
    statements: list[str] = []
    buffer: list[str] = []
    depth = 0
    for char in text:
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        if char == ";" and depth == 0:
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
        else:
            buffer.append(char)
    tail = "".join(buffer).strip()
    if tail:
        statements.append(tail)
    return statements


def _parse_delay(fragment: str, default_ms: float = 10.0) -> float:
    match = re.search(r"delay\s*=\s*([\d.]+)\s*(ms|us|ns|s)\b", fragment)
    if not match:
        return default_ms
    value = float(match.group(1))
    unit = match.group(2)
    factor = {"ms": 1.0, "us": 0.001, "ns": 0.000001, "s": 1000.0}[unit]
    return round(value * factor, 4)


def parse_ned(text: str, source: str = "inline") -> dict:
    text = _strip_comments(text)
    networks = _extract_networks(text)
    if not networks:
        raise ValueError("no network block found in NED source")
    name, body = networks[0]
    warnings: list[str] = []
    subs_text = _section(body, "submodules", ["connections", "gates", "parameters"])
    conn_text = _section(body, "connections", ["submodules", "gates", "parameters"])

    modules: list[dict] = []
    for match in re.finditer(
        r"^\s*([A-Za-z_]\w*)(?:\[(\d+)\])?\s*:\s*([\w.]+)\s*(?:\{[^}]*\})?\s*;",
        subs_text, re.MULTILINE,
    ):
        base, count, type_name = match.group(1), match.group(2), match.group(3)
        count = int(count) if count else 1
        if count > 120:
            warnings.append(f"submodule {base} truncated from {count} to 120 instances")
            count = 120
        for idx in range(count):
            modules.append({
                "base": base,
                "index": idx,
                "count": count,
                "type": type_name,
                "kind": _classify(base, type_name, idx),
            })
    if not modules:
        raise ValueError("network contains no submodules")

    node_ids: dict[tuple[str, int], str] = {}
    for module in modules:
        node_id = module["base"] if module["count"] == 1 else f"{module['base']}-{module['index']}"
        node_ids[(module["base"], module["index"])] = node_id
        module["id"] = node_id

    topology = Topology(f"ned:{name}")
    total = len(modules)
    for i, module in enumerate(modules):
        angle = 2 * math.pi * i / max(1, total)
        ring = 300 if total > 16 else 250
        x = 500 + ring * math.cos(angle)
        y = 310 + ring * 0.64 * math.sin(angle)
        z = 70 * math.sin(angle * 2)
        label = module["base"] if module["count"] == 1 else f"{module['base']}[{module['index']}]"
        topology.add_node(Node(module["id"], module["kind"], label, "ned", x, y, z, 500, 0))

    counters: dict[tuple[str, str], int] = {}
    statements = [s for s in _split_statements(conn_text) if "-->" in s or "<--" in s]
    pattern = re.compile(
        r"([A-Za-z_]\w*)(?:\[(\d+)\])?\.(\w+)(\+\+)?\s*(?:<--|-->)\s*"
        r"(?:\{[^}]*\}\s*)?(?:<--|-->)?\s*"
        r"([A-Za-z_]\w*)(?:\[(\d+)\])?\.(\w+)(\+\+)?"
    )
    links = 0
    for statement in statements:
        match = pattern.search(statement)
        if not match:
            warnings.append(f"unparsed connection: {statement[:60]}")
            continue
        a_base, a_idx, a_gate, a_inc, b_base, b_idx, b_gate, b_inc = match.groups()
        if a_idx is None and a_inc:
            a_idx = counters.get((a_base, a_gate), 0)
            counters[(a_base, a_gate)] = a_idx + 1
        if b_idx is None and b_inc:
            b_idx = counters.get((b_base, b_gate), 0)
            counters[(b_base, b_gate)] = b_idx + 1
        a_index = int(a_idx) if a_idx is not None else 0
        b_index = int(b_idx) if b_idx is not None else 0
        a_id = node_ids.get((a_base, a_index))
        b_id = node_ids.get((b_base, b_index))
        if not a_id or not b_id:
            warnings.append(f"unknown endpoints in: {statement[:60]}")
            continue
        if a_id == b_id:
            continue
        latency = _parse_delay(statement, 10.0)
        bandwidth = 100 + (links * 37) % 900
        topology.add_link(a_id, b_id, latency, bandwidth, 0.001 + (links % 3) * 0.001)
        links += 1
    if links == 0:
        warnings.append("no connections parsed; nodes will be isolated")

    return {
        "network": name,
        "source": source,
        "nodes": len(topology.nodes),
        "links": len(topology.links),
        "modules": [{"id": m["id"], "type": m["type"], "kind": m["kind"]} for m in modules],
        "topology": topology.to_dict(),
        "warnings": warnings,
        "issues": topology.validate(),
    }


def _safe_path(relative_or_abs: str) -> Path:
    path = Path(relative_or_abs)
    if not path.is_absolute():
        path = REPO_ROOT / path
    resolved = path.resolve()
    try:
        resolved.relative_to(REPO_ROOT)
    except ValueError as exc:
        raise ValueError("path must stay inside the repository workspace") from exc
    if not resolved.exists():
        raise FileNotFoundError(f"NED file not found: {relative_or_abs}")
    if resolved.suffix.lower() != ".ned":
        raise ValueError("only .ned files can be imported")
    return resolved


def import_ned_file(path: str) -> dict:
    resolved = _safe_path(path)
    content = resolved.read_text(encoding="utf-8", errors="replace")
    result = parse_ned(content, str(resolved.relative_to(REPO_ROOT)))
    result["path"] = str(resolved.relative_to(REPO_ROOT))
    return result


def list_examples(limit: int = 40) -> list[dict]:
    samples = REPO_ROOT / "samples"
    examples = []
    if not samples.exists():
        return examples
    paths = sorted(samples.rglob("*.ned"), key=lambda p: (0 if "tictoc" in str(p) else 1, str(p)))
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "network " not in text:
            continue
        examples.append({
            "path": str(path.relative_to(REPO_ROOT)),
            "name": path.stem,
            "size": path.stat().st_size,
        })
        if len(examples) >= limit:
            break
    return examples
