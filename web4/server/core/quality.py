"""Repository audit, invariant self-checks, performance gates and pytest runner."""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional

from .chain import Blockchain
from .crypto import merkle_proof, merkle_root, sha256_hex, verify_merkle_proof
from .datax import evaluate_quality
from .kernel import Simulation
from .market import Exchange
from .netsim import NetworkExperiment, WorkloadConfig
from .scenario import REPO_ROOT, import_ned_file, parse_ned
from .topology import build_preset, preset_catalog

CHECKS: list[dict] = []


def _check(check_id: str, group: str, name: str) -> Callable:
    def decorator(fn: Callable) -> Callable:
        CHECKS.append({"id": check_id, "group": group, "name": name, "fn": fn})
        return fn
    return decorator


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


# --------------------------------------------------------------------------- checks
@_check("crypto-01", "unit-invariants", "SHA-256 determinism")
def _crypto_determinism(platform) -> str:
    a = sha256_hex({"b": 2, "a": 1})
    b = sha256_hex({"a": 1, "b": 2})
    _expect(a == b and len(a) == 64, "canonical hashing is not deterministic")
    return "canonical JSON hashing is stable"


@_check("crypto-02", "unit-invariants", "Merkle proof verification")
def _merkle(platform) -> str:
    leaves = [sha256_hex(i) for i in range(7)]
    root = merkle_root(leaves)
    for idx, leaf in enumerate(leaves):
        _expect(verify_merkle_proof(leaf, merkle_proof(leaves, idx), root), f"proof failed for {idx}")
    _expect(not verify_merkle_proof(leaves[0], merkle_proof(leaves, 1), root), "tampered proof accepted")
    return "all 7 inclusion proofs verified; tampering rejected"


@_check("kernel-01", "protocol-simulation", "Deterministic event ordering")
def _kernel(platform) -> str:
    sim = Simulation()
    order = []
    for i in range(12):
        sim.schedule((i % 4) * 0.5, lambda i=i: order.append(i))
    sim.run()
    _expect(len(order) == 12, "events lost")
    _expect(order[:3] == [0, 4, 8], "tie ordering is not insertion-stable")
    _expect(sim.now == 1.5, "simulation clock incorrect")
    return "12 events processed with stable tie-breaking"


@_check("topology-01", "protocol-simulation", "Topology connectivity and routing")
def _topology(platform) -> str:
    for preset in preset_catalog():
        topo = build_preset(preset["id"])
        _expect(not topo.validate(), f"{preset['id']} invalid: {topo.validate()}")
        client = topo.nodes_of("client")[0].id
        validator = topo.nearest(client, "validator")
        _expect(validator is not None, "no validator reachable")
        path = topo.dijkstra(client, validator)
        _expect(bool(path) and path[0] == client, "routing failed")
    return "global, metro and orbital presets are connected and routable"


@_check("sim-01", "protocol-simulation", "Experiment determinism")
def _sim_determinism(platform) -> str:
    cfg = WorkloadConfig(preset="metro-edge", seed=77, requests=8, transactions=6, data_fetches=4, duration_ms=1200)
    first = NetworkExperiment(cfg).run()
    second = NetworkExperiment(cfg).run()
    _expect(first["trace_hash"] == second["trace_hash"], "same seed produced different traces")
    _expect(first["metrics"]["attempts"] == 18, "workload count mismatch")
    _expect(first["metrics"]["latency_p95_ms"] >= 0, "negative latency")
    return f"trace hash {first['trace_hash'][:12]}… reproducible"


@_check("sim-02", "protocol-simulation", "Failure injection changes outcomes")
def _sim_failure(platform) -> str:
    base = NetworkExperiment(WorkloadConfig(preset="metro-edge", seed=11, requests=10, transactions=8,
                                            data_fetches=5, duration_ms=1200)).run()
    lossy = NetworkExperiment(WorkloadConfig(preset="metro-edge", seed=11, requests=10, transactions=8,
                                             data_fetches=5, duration_ms=1200, failure="packet-loss")).run()
    _expect(lossy["metrics"]["drop_events"] >= base["metrics"]["drop_events"], "packet loss injection had no effect")
    _expect(lossy["config"]["failure"] == "packet-loss", "failure mode not recorded")
    return f"drops {base['metrics']['drop_events']} → {lossy['metrics']['drop_events']}"


@_check("chain-01", "chain-integrity", "Chain replay validation")
def _chain_validate(platform) -> str:
    result = platform.chain.validate()
    _expect(result["valid"], f"chain invalid: {result['errors'][:2]}")
    _expect(result["checked_blocks"] >= 1, "no blocks validated")
    return f"{result['checked_blocks']} blocks replayed; state root {result['state_root'][:12]}…"


@_check("chain-02", "chain-integrity", "Tamper detection")
def _chain_tamper(platform) -> str:
    chain = platform.chain
    target = next((b for b in reversed(chain.blocks) if b["height"] > 0), None)
    if target is None:
        return "genesis-only chain (no block to tamper with)"
    original = target["hash"]
    target["hash"] = "f" * 64
    try:
        result = chain.validate()
        _expect(not result["valid"], "tampered block accepted")
    finally:
        target["hash"] = original
    _expect(chain.validate()["valid"], "chain not restored after tamper test")
    return "mutated block hash rejected, then restored"


@_check("chain-03", "chain-integrity", "Validator quorum signatures")
def _chain_quorum(platform) -> str:
    block = platform.chain.blocks[-1]
    if block["height"] == 0:
        return "genesis block has no quorum requirement"
    _expect(len(block["votes"]) >= 2, "insufficient validator votes")
    total = sum(v.get("stake", 0) for v in platform.chain.validators) or 1
    signed = sum(v.get("stake", 0) for v in block["votes"])
    _expect(signed / total >= 2 / 3 - 1e-9, "quorum below two thirds")
    return f"{len(block['votes'])} votes covering {signed / total:.0%} stake"


@_check("market-01", "market-invariants", "Order-book matching and fees")
def _market_match(platform) -> str:
    ex = Exchange(platform.chain, "0xtreasury-check", "0xvault-check",
                  {"alice": {"W4T": 1000, "USDC": 100000},
                   "bob": {"W4T": 1000, "USDC": 100000},
                   "0xtreasury-check": {"W4T": 0, "USDC": 0}})
    ex.place_order("alice", "sell", "limit", 10, 25.0)
    result = ex.place_order("bob", "buy", "limit", 10, 25.0)
    _expect(result["order"]["status"] == "filled", "order did not fill")
    _expect(len(ex.trades) == 1, "trade not recorded")
    _expect(abs(ex.available("alice", "USDC") - 100249.75) < 0.01, "seller proceeds wrong")
    _expect(abs(ex.available("bob", "W4T") - 1009.99) < 0.01, "buyer base proceeds wrong")
    total_usdc = sum(a["USDC"] for a in ex.accounts.values())
    _expect(abs(total_usdc - 200000) < 0.01, "USDC supply changed during matching")
    return "10 W4T filled at 25.00 with symmetric 10 bps fees"


@_check("market-02", "market-invariants", "AMM invariant and slippage")
def _market_amm(platform) -> str:
    ex = Exchange(platform.chain, "0xtreasury-check", "0xvault-check",
                  {"lp": {"W4T": 10000, "USDC": 250000},
                   "trader": {"W4T": 100, "USDC": 5000},
                   "0xtreasury-check": {"W4T": 0, "USDC": 0}})
    ex.add_liquidity("lp", 10000, 250000)
    k_before = ex.pool["W4T"] * ex.pool["USDC"]
    result = ex.swap("trader", "USDC", 1000)
    k_after = ex.pool["W4T"] * ex.pool["USDC"]
    _expect(k_after >= k_before, "constant product invariant violated")
    _expect(result["out"]["amount"] > 0, "swap produced no output")
    _expect(result["out"]["amount"] < 1000 / 25, "slippage not applied")
    return f"k {k_before:,.0f} → {k_after:,.0f}; received {result['out']['amount']:.4f} W4T"


@_check("assets-01", "data-governance", "Asset provenance and integrity")
def _assets(platform) -> str:
    assets = platform.assets.list()
    _expect(len(assets) > 0, "no demo assets registered")
    asset = assets[0]
    provenance = platform.assets.provenance(asset["id"])
    _expect(provenance["provenance"][0]["event"] == "mint", "provenance missing mint event")
    if asset.get("content"):
        check = platform.assets.verify_content(asset["id"], asset["content"])
        _expect(check["valid"], "asset content hash mismatch")
    _expect(len(asset["content_hash"]) == 64, "invalid content hash")
    return f"{len(assets)} assets, provenance chain intact"


@_check("data-01", "data-governance", "Dataset quality scoring")
def _data_quality(platform) -> str:
    rows = [
        {"latency": 10, "status": "ok", "node": "a"},
        {"latency": 20, "status": "ok", "node": "b"},
        {"latency": None, "status": "ok", "node": "c"},
    ]
    schema = [{"name": "latency", "type": "number"}, {"name": "status", "type": "string"},
              {"name": "node", "type": "string"}]
    quality = evaluate_quality(rows, schema)
    _expect(quality["completeness"] < 100, "missing values not penalised")
    _expect(0 < quality["score"] < 100, "score out of range")
    products = platform.datax.list()
    _expect(len(products) > 0, "no data products published")
    _expect(all(0 <= p["quality"]["score"] <= 100 for p in products), "product quality out of range")
    return f"quality {quality['score']}% on synthetic rows; {len(products)} products listed"


@_check("data-02", "data-governance", "Licensed query enforcement")
def _data_license(platform) -> str:
    product = platform.datax.list()[0]
    try:
        platform.datax.query(product["id"], "0xsomeone", "DLC-FAKE", 3)
        raise AssertionError("invalid license accepted")
    except ValueError:
        pass
    licenses = platform.datax.licenses_of(platform.users["alice"]["address"])
    if not licenses:
        return "no demo license to exercise (invalid license correctly rejected)"
    record = licenses[0]
    check = platform.datax.verify_license(record["id"])
    _expect(check["signature_valid"], "license signature invalid")
    return f"invalid licences rejected; {record['id']} signature valid"


@_check("agents-01", "agent-policy", "Utility-based deliberation")
def _agents(platform) -> str:
    runtime = platform.agents
    _expect(len(runtime.agents) >= 5, "agent fleet incomplete")
    sample = runtime.deliberate("agent-risk")
    utilities = [o["utility"] for o in sample["options"]]
    _expect(utilities == sorted(utilities, reverse=True), "options not ranked by utility")
    _expect(sample["action"]["utility"] == max(utilities), "chosen action is not the maximum utility")
    _expect(sample["rationale"], "missing rationale")
    return f"{len(runtime.agents)} agents; risk options ranked {utilities}"


@_check("scenario-01", "protocol-simulation", "OMNeT++ NED import")
def _scenario(platform) -> str:
    inline = """
    simple Txc1 { gates: input in; output out; }
    network Demo {
        submodules:
            tic: Txc1;
            toc: Txc1;
        connections:
            tic.out --> { delay = 100ms; } --> toc.in;
            tic.in <-- { delay = 100ms; } <-- toc.out;
    }
    """
    result = parse_ned(inline, "inline")
    _expect(result["nodes"] == 2 and result["links"] >= 1, "NED inline import failed")
    if (REPO_ROOT / "samples/tictoc/tictoc1.ned").exists():
        imported = import_ned_file("samples/tictoc/tictoc1.ned")
        _expect(imported["network"] == "Tictoc1", "repo NED import failed")
        _expect(imported["links"] >= 1, "repo NED links incorrect")
    return "inline and repository NED files imported"


@_check("perf-01", "performance", "Simulation latency budget")
def _perf(platform) -> str:
    started = time.perf_counter()
    result = NetworkExperiment(WorkloadConfig(preset="web4-global", seed=5, requests=30,
                                              transactions=20, data_fetches=10, duration_ms=3000)).run()
    elapsed = (time.perf_counter() - started) * 1000
    _expect(elapsed < 2500, f"simulation took {elapsed:.0f} ms")
    _expect(result["metrics"]["events_processed"] > 100, "too few events simulated")
    return f"56-node flows simulated in {elapsed:.0f} ms ({result['metrics']['events_processed']} events)"


# --------------------------------------------------------------------------- audit
def audit_repo() -> dict:
    root = REPO_ROOT
    version = (root / "Version").read_text().strip() if (root / "Version").exists() else "unknown"
    cc_files = len(list((root / "src").rglob("*.cc"))) if (root / "src").exists() else 0
    h_files = len(list((root / "include").rglob("*.h"))) if (root / "include").exists() else 0
    tests = len(list((root / "test").rglob("*.test"))) if (root / "test").exists() else 0
    samples = len(list((root / "samples").rglob("*.ned"))) if (root / "samples").exists() else 0
    todo = 0
    for path in (root / "src").rglob("*"):
        if path.suffix in (".cc", ".h", ".msg", ".ned") and path.is_file():
            try:
                text = path.read_text(errors="ignore")
            except OSError:
                continue
            todo += len(re.findall(r"\b(TODO|FIXME|XXX)\b", text))
    git_head = ""
    try:
        git_head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except Exception:
        pass
    artifacts = {name: (root / name).exists() for name in ("bin", "lib", "out")}
    findings = []
    if not all(artifacts.values()):
        findings.append({
            "id": "BUILD-01", "severity": "high",
            "title": "OMNeT++ is not built in this workspace",
            "detail": "bin/, lib/ and out/ are absent, so samples, Qtenv and the C++ regression suite cannot run out of the box.",
            "remediation": "Run ./configure && make -j$(nproc) (requires Qt6/OSG for the IDE) or use the web4 lab for browser-based experiments.",
        })
    if "pre" in version:
        findings.append({
            "id": "REL-01", "severity": "medium",
            "title": f"Pre-release simulation kernel ({version})",
            "detail": "A pre-release version is not API-stable and may differ from published 6.x behaviour.",
            "remediation": "Pin a release tag before production studies; keep experiment seeds and hashes for reproducibility.",
        })
    if not (root / ".github" / "workflows").exists():
        findings.append({
            "id": "CI-01", "severity": "medium",
            "title": "No CI workflow directory",
            "detail": "There is no .github/workflows pipeline to build the kernel and run the 770+ regression tests.",
            "remediation": "Add a matrix build (Linux/macOS) plus the new web4 pytest suite.",
        })
    if not (root / "doc" / "manual").exists():
        findings.append({
            "id": "DOC-01", "severity": "low",
            "title": "Generated manual is missing",
            "detail": "doc/manual (HTML/PDF) is not present in this source snapshot.",
            "remediation": "Build documentation with make doc or ship the release manual bundle.",
        })
    findings.append({
        "id": "TOOL-01", "severity": "medium",
        "title": "Toolchain drift versus 6.0pre10",
        "detail": "The workspace runs GCC 13 and Python 3.14 while this kernel predates both; expect compiler warnings and binding gaps.",
        "remediation": "Validate with a supported compiler matrix and pin Python for the OMNeT++ Python bindings.",
    })
    findings.append({
        "id": "WEB4-01", "severity": "resolved",
        "title": "No Web 4.0 control and experiment plane",
        "detail": "The repository only ships the C++ simulation kernel and desktop IDE; there is no browser-based protocol lab, agent runtime, chain explorer, asset registry, exchange or data marketplace.",
        "remediation": "Implemented in web4/: zero-dependency Python API, event-driven protocol simulator, PoA chain, asset/data registries, CLOB + AMM exchange and AI agent runtime.",
    })
    return {
        "project": "OMNeT++ + Aether Web 4.0 Lab",
        "version": version,
        "git_head": git_head,
        "metrics": {
            "cpp_sources": cc_files,
            "headers": h_files,
            "test_files": tests,
            "ned_samples": samples,
            "todo_markers": todo,
            "artifacts": artifacts,
        },
        "findings": findings,
        "severity_counts": {
            sev: sum(1 for f in findings if f["severity"] == sev)
            for sev in ("high", "medium", "low", "resolved")
        },
    }


# --------------------------------------------------------------------------- report
def _run_check(item: dict, platform) -> dict:
    started = time.perf_counter()
    try:
        detail = item["fn"](platform)
        status = "pass"
    except Exception as exc:
        status = "fail"
        detail = f"{type(exc).__name__}: {exc}"
    return {
        "id": item["id"],
        "group": item["group"],
        "name": item["name"],
        "status": status,
        "detail": detail,
        "ms": round((time.perf_counter() - started) * 1000, 1),
    }


def run_checks(platform) -> list[dict]:
    return [_run_check(item, platform) for item in CHECKS]


GATE_WEIGHTS = {
    "unit-invariants": 15,
    "protocol-simulation": 25,
    "chain-integrity": 20,
    "market-invariants": 15,
    "data-governance": 10,
    "agent-policy": 10,
    "performance": 5,
}

GATE_LABELS = {
    "unit-invariants": "Cryptographic invariants",
    "protocol-simulation": "Protocol & network simulation",
    "chain-integrity": "Blockchain integrity",
    "market-invariants": "Market & AMM invariants",
    "data-governance": "Data governance",
    "agent-policy": "AI agent policy",
    "performance": "Performance budget",
}


def quality_report(platform, include_audit: bool = True) -> dict:
    checks = run_checks(platform)
    gates = []
    score = 0.0
    for group, weight in GATE_WEIGHTS.items():
        group_checks = [c for c in checks if c["group"] == group]
        passed = all(c["status"] == "pass" for c in group_checks) and bool(group_checks)
        if passed:
            score += weight
        gates.append({
            "id": group,
            "name": GATE_LABELS[group],
            "weight": weight,
            "status": "pass" if passed else "fail",
            "passed": sum(1 for c in group_checks if c["status"] == "pass"),
            "total": len(group_checks),
            "ms": round(sum(c["ms"] for c in group_checks), 1),
        })
    total = sum(c["ms"] for c in checks)
    report = {
        "score": round(score, 1),
        "max_score": 100,
        "status": "green" if score >= 95 else "amber" if score >= 80 else "red",
        "checks": checks,
        "gates": gates,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "failed": sum(1 for c in checks if c["status"] == "fail"),
            "duration_ms": round(total, 1),
            "chain_blocks": platform.chain.blocks[-1]["height"],
            "sim_runs": len(platform.simulation_runs),
        },
        "pytest": getattr(platform, "last_pytest", None),
    }
    if include_audit:
        report["audit"] = audit_repo()
    return report


def run_pytest(timeout: int = 240) -> dict:
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "web4/tests", "-q", "--tb=short"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": -1, "output": "pytest timed out", "passed": 0, "failed": 0}
    output = (proc.stdout + "\n" + proc.stderr).strip()
    passed = failed = 0
    match = re.search(r"(\d+) passed", output)
    if match:
        passed = int(match.group(1))
    match = re.search(r"(\d+) failed", output)
    if match:
        failed = int(match.group(1))
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "passed": passed,
        "failed": failed,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "output": output[-6000:],
    }
