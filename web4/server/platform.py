"""Platform composition: wallets, chain, simulator, assets, market, data, agents."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from .core import crypto
from .core.agents import AgentRuntime
from .core.assets import ASSET_KINDS, AssetError, AssetRegistry, DEFAULT_TIERS
from .core.chain import Blockchain, ChainError
from .core.datax import DataError, DataExchange
from .core.market import AssetMarketplace, Exchange, MarketError
from .core.netsim import FAILURES, NetworkExperiment, WorkloadConfig
from .core.quality import audit_repo, quality_report, run_pytest
from .core.scenario import import_ned_file, list_examples, parse_ned
from .core.topology import preset_catalog

VERSION = "1.0.0"


class Platform:
    def __init__(self, bootstrap: bool = True):
        self.started = time.time()
        self.lock = threading.RLock()
        self.simulation_runs: dict[str, dict] = {}
        self.last_sim: dict | None = None
        self.activity: list[dict] = []
        self._activity_seq = 0
        self.last_pytest: dict | None = None
        self._quality_cache: dict | None = None
        self._quality_at = 0.0
        self._run_seq = 0
        self.wallets: dict[str, dict] = {}
        self.users: dict[str, dict] = {}
        self.labels: dict[str, str] = {}

        if bootstrap:
            self._bootstrap()

    # ------------------------------------------------------------------ setup
    def _wallet(self, key: str, label: str, balance: float = 0.0) -> dict:
        wallet = crypto.new_keypair()
        wallet["label"] = label
        wallet["balance_hint"] = balance
        self.wallets[wallet["address"]] = wallet
        self.users[key] = wallet
        self.labels[wallet["address"]] = label
        return wallet

    def _bootstrap(self) -> None:
        self._wallet("alice", "Alice", 80_000)
        self._wallet("bob", "Bob", 60_000)
        self._wallet("carol", "Carol", 40_000)
        self._wallet("dave", "Dave", 30_000)
        self._wallet("treasury", "Protocol Treasury", 1_000_000)
        self._wallet("creator", "Studio Nova", 20_000)
        self._wallet("publisher", "Data Guild", 20_000)
        self._wallet("issuer", "Aether Issuer", 10_000)
        self._wallet("vault", "Exchange Vault", 0)
        self._wallet("mm", "Market Maker Agent", 30_000)
        self._wallet("router", "Router Agent", 5_000)
        self._wallet("risk", "Risk Agent", 5_000)
        self._wallet("oracle", "Oracle Agent", 5_000)
        self._wallet("auditor", "Auditor Agent", 5_000)
        self._wallet("broker", "Data Broker Agent", 5_000)
        validator_wallets = []
        for idx, (name, stake) in enumerate([
            ("Validator Alpha", 42_000), ("Validator Beta", 38_000),
            ("Validator Gamma", 33_000), ("Validator Delta", 29_000),
        ]):
            wallet = self._wallet(f"v{idx + 1}", name, 10_000)
            validator_wallets.append({
                "address": wallet["address"], "public_key": wallet["public_key"],
                "private_key": wallet["private_key"], "name": name, "stake": stake,
            })

        allocations = {
            wallet["address"]: float(wallet.pop("balance_hint")) for wallet in self.wallets.values()
        }
        self.chain = Blockchain(allocations, validator_wallets, self.users["treasury"]["address"])
        for address, wallet in self.wallets.items():
            self.chain.register_wallet(wallet, self.labels[address])

        # Fund the exchange vault with on-chain W4T deposits (one block).
        deposits = {
            "alice": 20_000, "bob": 15_000, "carol": 10_000,
            "dave": 12_000, "treasury": 50_000, "mm": 20_000,
        }
        for key, amount in deposits.items():
            wallet = self.users[key]
            tx = self.chain.build_tx(wallet, "transfer", self.users["vault"]["address"], amount, 0.01,
                                     f"EXCHANGE_DEPOSIT:{key}")
            self.chain.submit(tx)
        self.chain.mine()

        exchange_accounts = {
            self.users["alice"]["address"]: {"W4T": 20_000, "USDC": 250_000},
            self.users["bob"]["address"]: {"W4T": 15_000, "USDC": 200_000},
            self.users["carol"]["address"]: {"W4T": 10_000, "USDC": 150_000},
            self.users["dave"]["address"]: {"W4T": 12_000, "USDC": 120_000},
            self.users["treasury"]["address"]: {"W4T": 50_000, "USDC": 5_000_000},
            self.users["mm"]["address"]: {"W4T": 20_000, "USDC": 200_000},
        }
        self.exchange = Exchange(
            self.chain, self.users["treasury"]["address"], self.users["vault"]["address"],
            exchange_accounts,
        )
        self.exchange.add_liquidity(self.users["treasury"]["address"], 50_000, 1_225_000)

        self.assets = AssetRegistry(self.chain, self.users["issuer"], self.users["treasury"]["address"])
        self.marketplace = AssetMarketplace(self.assets, self.chain)
        self.datax = DataExchange(self.chain, self.users["issuer"], self.users["treasury"]["address"])
        self.agents = AgentRuntime(self)

        self._seed_assets()
        self._seed_data()
        self._seed_exchange()
        self._seed_agents()

        default_run = self.new_run(WorkloadConfig(preset="web4-global", seed=42, requests=36,
                                                  transactions=24, data_fetches=14, duration_ms=4000))
        self.last_sim = default_run
        self.agents.tick()
        self.log_activity("boot", "Aether Web 4.0 lab initialised", {"blocks": self.chain.blocks[-1]["height"]})
        self.quality_now()

    def _seed_assets(self) -> None:
        creator = self.users["creator"]
        publisher = self.users["publisher"]
        specs = [
            ("Aether Routing Transformer", "model", {
                "layers": 24, "parameters": "7.1B", "modalities": ["telemetry", "graph"],
                "license": "Aether Research License",
            }, "Adaptive routing policy model for multi-region Web 4.0 meshes.", 900),
            ("Global Edge Telemetry 2026", "dataset", {
                "rows": 2_400_000, "regions": 9, "cadence": "60s", "schema": "v4",
            }, "Normalised edge latency, loss and throughput observations.", 750),
            ("Web4 Global Mesh v3", "scenario", {
                "nodes": 26, "validators": 4, "oracles": 2, "engine": "OMNeT++ compatible",
            }, "Reproducible global mesh experiment scenario with failure injection.", 600),
            ("Orbital Network Atlas", "design", {
                "format": "GLB + USDZ", "polygons": 184_000, "style": "holographic",
            }, "3D design asset of the orbital mesh used by the spatial console.", 1200),
            ("GPU Burst 8×H100", "compute", {
                "gpus": 8, "memory_gb": 640, "hours": 24, "region": "eu-west",
            }, "Reserved accelerated compute lease for agent training and simulation.", 500),
            ("Risk Sentinel Policy", "agent", {
                "policy": "volatility circuit breaker", "thresholds": {"vol": 1.2, "change": 6.0},
            }, "Autonomous risk agent policy package with explainable decisions.", 850),
        ]
        minted = []
        for idx, (name, kind, metadata, description, royalty) in enumerate(specs):
            owner = creator if idx % 2 == 0 else publisher
            content = json.dumps({"name": name, "kind": kind, "metadata": metadata,
                                  "version": 1, "seed": 2026 + idx}, sort_keys=True)
            asset = self.assets.mint(
                owner, name, kind, content, description, metadata, royalty,
                DEFAULT_TIERS, owner_name=self.labels[owner["address"]],
            )
            minted.append(asset)
        design_owner = publisher if minted[3]["owner"] == publisher["address"] else creator
        listing = self.marketplace.list_asset(minted[3]["id"], design_owner, 640.0, "team",
                                              "Orbital Network Atlas · edition 3")
        self.marketplace.buy(listing["id"], self.users["alice"], design_owner, "Alice")

    def _seed_data(self) -> None:
        rng = random.Random(2026)
        base = 1_767_225_600_000
        regions = ["eu-west", "ap-east", "us-east", "ap-south", "af-west"]
        telemetry = []
        for i in range(48):
            telemetry.append({
                "ts": base + i * 60_000,
                "region": regions[i % len(regions)],
                "latency_ms": round(11 + rng.random() * 38, 2),
                "loss_pct": round(rng.random() * 1.4, 3),
                "throughput_rps": round(780 + rng.random() * 260, 1),
            })
        quorum = []
        for i in range(32):
            quorum.append({
                "round": 1000 + i,
                "validators": 4,
                "votes": 3 if i % 5 else 4,
                "finality_ms": round(380 + rng.random() * 260, 1),
                "slashed": 0 if i % 11 else 1,
            })
        agent_logs = []
        actions = ["adaptive-reroute", "attest-price", "quote-both-sides", "halt-trading", "acquire-dataset"]
        for i in range(36):
            agent_logs.append({
                "agent": ["router", "oracle", "market-maker", "risk", "data-broker"][i % 5],
                "action": actions[i % len(actions)],
                "confidence": round(0.62 + rng.random() * 0.35, 3),
                "latency_ms": round(rng.random() * 4, 2),
                "accepted": rng.random() > 0.08,
            })
        dex = []
        price = 24.5
        for i in range(40):
            price = round(price * (1 + (rng.random() - 0.5) * 0.004), 4)
            dex.append({
                "ts": base + i * 30_000,
                "price": price,
                "qty": round(1 + rng.random() * 12, 3),
                "side": "buy" if i % 2 == 0 else "sell",
                "source": "orderbook" if i % 3 else "amm",
            })
        self.datax.publish(
            self.users["publisher"], "Edge Latency Telemetry · Q4", "network", telemetry,
            [{"name": "ts", "type": "number"}, {"name": "region", "type": "string"},
             {"name": "latency_ms", "type": "number"}, {"name": "loss_pct", "type": "number"},
             {"name": "throughput_rps", "type": "number"}],
            8.0, "Intercontinental edge observations collected from the global mesh.", "licensed",
            ["telemetry", "latency", "edge"], "Data Guild",
        )
        self.datax.publish(
            self.users["creator"], "Validator Quorum Traces", "consensus", quorum,
            [{"name": "round", "type": "number"}, {"name": "validators", "type": "number"},
             {"name": "votes", "type": "number"}, {"name": "finality_ms", "type": "number"},
             {"name": "slashed", "type": "number"}],
            12.0, "Round-by-round quorum, finality and slashing traces.", "public",
            ["consensus", "validator", "finality"], "Studio Nova",
        )
        self.datax.publish(
            self.users["publisher"], "AI Agent Decision Logs", "agents", agent_logs,
            [{"name": "agent", "type": "string"}, {"name": "action", "type": "string"},
             {"name": "confidence", "type": "number"}, {"name": "latency_ms", "type": "number"},
             {"name": "accepted", "type": "boolean"}],
            6.0, "Explainable agent decisions with confidence and acceptance labels.", "licensed",
            ["agents", "explainability", "policy"], "Data Guild",
        )
        self.datax.publish(
            self.users["creator"], "DEX Order-Flow Dataset", "markets", dex,
            [{"name": "ts", "type": "number"}, {"name": "price", "type": "number"},
             {"name": "qty", "type": "number"}, {"name": "side", "type": "string"},
             {"name": "source", "type": "string"}],
            15.0, "Tick-level W4T/USDC order flow with order-book and AMM provenance.", "private",
            ["market", "orderflow", "amm"], "Studio Nova",
        )
        product = self.datax.list()[0]
        self.datax.purchase(product["id"], self.users["alice"], "team")

    def _seed_exchange(self) -> None:
        ex = self.exchange
        bob = self.users["bob"]["address"]
        alice = self.users["alice"]["address"]
        # Deterministic 16-print upward walk (2 prints per candle) so the
        # dashboard shows a real OHLC series instead of flat repeats.
        for i in range(16):
            price = round(24.30 + i * 0.02, 4)
            ex.place_order(bob, "sell", "limit", 2, price)
            ex.place_order(alice, "buy", "limit", 2, round(price + 0.01, 4))
        # Resting book for the interactive order ticket.
        ex.place_order(bob, "sell", "limit", 30, 24.62)
        ex.place_order(self.users["carol"]["address"], "sell", "limit", 45, 24.75)
        ex.place_order(self.users["dave"]["address"], "sell", "limit", 60, 24.88)
        ex.place_order(self.users["dave"]["address"], "buy", "limit", 25, 24.40)
        ex.place_order(self.users["carol"]["address"], "buy", "limit", 20, 24.28)

    def _seed_agents(self) -> None:
        runtime = self.agents
        runtime.add_agent("agent-router", "Wayfinder", "router", self.users["router"]["address"],
                          {"objective": "minimise p95 and drops"})
        runtime.add_agent("agent-risk", "Sentinel", "risk", self.users["risk"]["address"],
                          {"volatility_limit": 1.2, "change_limit": 6.0})
        runtime.add_agent("agent-oracle", "Verity", "oracle", self.users["oracle"]["address"],
                          {"sources": 4, "max_deviation_pct": 3.0})
        runtime.add_agent("agent-mm", "Liquid", "market-maker", self.users["mm"]["address"],
                          {"spread_bps": 36, "inventory_limit": 2000})
        runtime.add_agent("agent-auditor", "Ledgerwatch", "auditor", self.users["auditor"]["address"],
                          {"scope": "chain, assets, licences"})
        runtime.add_agent("agent-broker", "Scout", "data-broker", self.users["broker"]["address"],
                          {"min_quality": 78, "max_price": 20})

    # ------------------------------------------------------------------ utils
    def log_activity(self, kind: str, message: str, meta: dict | None = None) -> dict:
        self._activity_seq += 1
        item = {
            "id": f"ACT-{self._activity_seq:05d}",
            "kind": kind,
            "message": message,
            "meta": meta or {},
            "at": self.chain.blocks[-1]["timestamp"] if hasattr(self, "chain") else 0,
            "ts": datetime.now(timezone.utc).strftime("%H:%M:%S"),
        }
        self.activity.append(item)
        self.activity = self.activity[-240:]
        return item

    def _resolve(self, ref: str) -> dict:
        if ref in self.users:
            return self.users[ref]
        if ref in self.wallets:
            return self.wallets[ref]
        raise ValueError(f"unknown wallet: {ref}")

    def _address(self, ref: str) -> str:
        if ref in self.users:
            return self.users[ref]["address"]
        if ref in self.wallets:
            return ref
        if isinstance(ref, str) and ref.startswith("0x") and len(ref) >= 10:
            return ref
        raise ValueError(f"unknown wallet or address: {ref}")

    def _public_wallet(self, wallet: dict) -> dict:
        address = wallet["address"]
        return {
            "name": self.labels.get(address, wallet.get("label", "wallet")),
            "address": address,
            "balance": self.chain.balance(address),
            "staked": self.chain.staked_balance(address),
            "nonce": self.chain.nonces.get(address, 0),
            "exchange": self.exchange.portfolio(address)["available"] if address in self.exchange.accounts else {"W4T": 0, "USDC": 0},
        }

    def _run_summary(self, run: dict) -> dict:
        return {
            "id": run.get("id"),
            "created_at": run.get("created_at"),
            "config": run.get("config"),
            "metrics": run.get("metrics"),
            "trace_hash": run.get("trace_hash"),
        }

    def new_run(self, cfg: WorkloadConfig) -> dict:
        if len(self.simulation_runs) >= 12:
            self.simulation_runs.pop(next(iter(self.simulation_runs)))
        self._run_seq += 1
        run_id = f"SIM-{self._run_seq:03d}"
        result = NetworkExperiment(cfg).run()
        result["id"] = run_id
        result["created_at"] = self.chain.blocks[-1]["timestamp"]
        result["title"] = f"{cfg.preset} · seed {cfg.seed}"
        self.simulation_runs[run_id] = result
        self.last_sim = result
        self.log_activity("simulation", f"Experiment {run_id} completed", {
            "preset": cfg.preset, "seed": cfg.seed, "p95_ms": result["metrics"]["latency_p95_ms"],
            "delivery": result["metrics"]["delivery_ratio"],
        })
        return result

    def quality_now(self, force: bool = False) -> dict:
        now = time.monotonic()
        if not force and self._quality_cache and now - self._quality_at < 30:
            return self._quality_cache
        report = quality_report(self)
        report["pytest"] = self.last_pytest
        self._quality_cache = report
        self._quality_at = now
        return report

    def overview(self) -> dict:
        chain = self.chain.summary()
        market = self.exchange.stats()
        sim = self.last_sim or {}
        metrics = sim.get("metrics", {})
        quality = self.quality_now()
        return {
            "kpis": {
                "block_height": chain["height"],
                "supply": chain["supply"],
                "staked": chain["staked"],
                "last_price": market["last"],
                "change_pct": market["change_pct"],
                "volume": market["volume"],
                "assets": len(self.assets.assets),
                "licenses": len(self.assets.licenses) + len(self.datax.licenses),
                "agents_online": self.agents.stats()["online"],
                "quality_score": quality["score"],
                "p95_ms": metrics.get("latency_p95_ms", 0),
                "throughput": metrics.get("throughput_rps", 0),
                "delivery": metrics.get("delivery_ratio", 0),
                "drop_events": metrics.get("drop_events", 0),
                "data_products": len(self.datax.products),
                "data_rows": self.datax.stats()["rows"],
                "trades": market["trades"],
            },
            "chain": chain,
            "market": market,
            "sim": {
                "id": sim.get("id"), "config": sim.get("config"), "metrics": metrics,
                "histogram": sim.get("histogram", []), "timeline": sim.get("timeline", []),
                "links": sim.get("links", []), "topology": sim.get("topology", {}),
                "trace": sim.get("trace", [])[-24:],
            },
            "assets": self.assets.stats(),
            "data": self.datax.stats(),
            "agents": self.agents.stats(),
            "quality": {"score": quality["score"], "gates": quality["gates"]},
            "activity": list(reversed(self.activity[-14:])),
        }

    # ------------------------------------------------------------------ routing
    def handle(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        body = body or {}
        with self.lock:
            try:
                parts = urlsplit(path)
                clean = parts.path.rstrip("/") or "/"
                query = {k: v[-1] for k, v in parse_qs(parts.query).items()}
                if method == "GET":
                    return self._get(clean, query)
                if method == "POST":
                    return self._post(clean, body)
                return 405, {"error": "method not allowed"}
            except (ChainError, MarketError, AssetError, DataError, ValueError) as exc:
                return 400, {"error": str(exc)}
            except FileNotFoundError as exc:
                return 404, {"error": str(exc)}
            except Exception as exc:  # pragma: no cover - safety net
                return 500, {"error": f"{type(exc).__name__}: {exc}"}

    # ------------------------------------------------------------------ GET
    def _get(self, path: str, query: dict) -> tuple[int, dict]:
        if path == "/api/health":
            return 200, {"status": "ok", "service": "aether-web4", "version": VERSION,
                         "uptime_s": round(time.time() - self.started, 1)}
        if path == "/api/overview":
            return 200, self.overview()
        if path == "/api/activity":
            return 200, {"items": list(reversed(self.activity[-60:]))}
        if path == "/api/sim/scenarios":
            return 200, {
                "presets": preset_catalog(),
                "failures": [{"id": k, "label": v} for k, v in FAILURES.items()],
                "examples": list_examples(30),
            }
        if path == "/api/sim/runs":
            return 200, {"items": [self._run_summary(r) for r in reversed(list(self.simulation_runs.values()))]}
        if path == "/api/scenario/examples":
            return 200, {"items": list_examples(30)}
        if path == "/api/chain":
            return 200, {"summary": self.chain.summary(),
                         "recent": self.chain.recent_blocks(10),
                         "validation": self.chain.validate()}
        if path == "/api/chain/blocks":
            limit = int(query.get("limit", 20))
            return 200, {"items": self.chain.recent_blocks(limit)}
        if path == "/api/chain/validate":
            return 200, self.chain.validate()
        if path == "/api/wallets":
            return 200, {"items": [self._public_wallet(w) for w in self.wallets.values()]}
        if path == "/api/assets":
            items = self.assets.list(query.get("kind"), query.get("owner"))
            return 200, {"items": [self.assets.public_asset(a) for a in items],
                         "stats": self.assets.stats(), "kinds": ASSET_KINDS}
        if path == "/api/market/listings":
            return 200, {"items": self.marketplace.all_listings(), "stats": self.marketplace.stats()}
        if path == "/api/exchange":
            user = query.get("user")
            portfolio = self.exchange.portfolio(self._address(user)) if user else None
            return 200, {"stats": self.exchange.stats(), "portfolio": portfolio,
                         "pool": self.exchange.pool_view()}
        if path == "/api/exchange/book":
            return 200, self.exchange.orderbook(int(query.get("depth", 12)))
        if path == "/api/exchange/trades":
            return 200, {"items": self.exchange.recent_trades(int(query.get("limit", 40)))}
        if path == "/api/exchange/candles":
            return 200, {"items": self.exchange.candles(int(query.get("limit", 48)))}
        if path == "/api/exchange/orders":
            user = query.get("user")
            address = self._address(user) if user else None
            return 200, {"items": self.exchange.open_orders(address)}
        if path == "/api/data":
            return 200, {"items": self.datax.list(query.get("domain")), "stats": self.datax.stats()}
        if path == "/api/data/licenses":
            user = query.get("user")
            address = self._address(user) if user else None
            return 200, {"items": self.datax.licenses_of(address) if address else []}
        if path == "/api/data/audit":
            return 200, {"items": list(reversed(self.datax.audit[-40:]))}
        if path == "/api/agents":
            return 200, {"items": list(self.agents.agents.values()), "stats": self.agents.stats()}
        if path == "/api/agents/log":
            return 200, {"items": list(reversed(self.agents.log[-60:]))}
        if path == "/api/quality":
            return 200, self.quality_now()
        if path == "/api/quality/audit":
            return 200, audit_repo()
        if path == "/api/system/state":
            return 200, {
                "wallets": len(self.wallets), "blocks": len(self.chain.blocks),
                "sim_runs": len(self.simulation_runs), "activity": len(self.activity),
                "assets": len(self.assets.assets), "products": len(self.datax.products),
                "licenses": len(self.datax.licenses), "orders": len(self.exchange.orders),
                "trades": len(self.exchange.trades),
            }

        match = re.fullmatch(r"/api/sim/runs/([\w-]+)", path)
        if match:
            run = self.simulation_runs.get(match.group(1))
            return (200, {"run": run}) if run else (404, {"error": "run not found"})
        match = re.fullmatch(r"/api/chain/blocks/([\w-]+)", path)
        if match:
            block = self.chain.block_view(match.group(1))
            return (200, {"block": block}) if block else (404, {"error": "block not found"})
        match = re.fullmatch(r"/api/chain/address/(0x[0-9a-fA-F]+)", path)
        if match:
            address = match.group(1)
            return 200, {
                "address": address,
                "name": self.labels.get(address, "external"),
                "balance": self.chain.balance(address),
                "staked": self.chain.staked_balance(address),
                "nonce": self.chain.nonces.get(address, 0),
                "history": self.chain.address_history(address),
                "exchange": self.exchange.portfolio(address) if address in self.exchange.accounts else None,
            }
        match = re.fullmatch(r"/api/assets/([\w-]+)", path)
        if match:
            asset_id = match.group(1)
            asset = self.assets.get(asset_id)
            licenses = [l for l in self.assets.licenses.values() if l["asset"] == asset_id]
            return 200, {"asset": self.assets.public_asset(asset, full=True),
                         "provenance": self.assets.provenance(asset_id),
                         "licenses": licenses}
        match = re.fullmatch(r"/api/data/([\w-]+)", path)
        if match:
            preview = self.datax.preview(match.group(1))
            return 200, preview
        match = re.fullmatch(r"/api/agents/([\w-]+)/deliberate", path)
        if match:
            return 200, self.agents.deliberate(match.group(1))
        return 404, {"error": f"unknown endpoint: {path}"}

    # ------------------------------------------------------------------ POST
    def _post(self, path: str, body: dict) -> tuple[int, dict]:
        if path == "/api/sim/run":
            cfg = WorkloadConfig.from_dict(body)
            run = self.new_run(cfg)
            return 200, {"run": run}
        if path == "/api/sim/import":
            if body.get("text"):
                result = parse_ned(body["text"], body.get("source", "inline"))
            else:
                result = import_ned_file(body.get("path", "samples/tictoc/tictoc1.ned"))
            self.log_activity("import", f"Imported NED network {result['network']}",
                              {"nodes": result["nodes"], "links": result["links"]})
            return 200, {"result": result}
        if path == "/api/chain/transfer":
            wallet = self._resolve(body.get("from", "alice"))
            to = self._address(body.get("to", "bob"))
            amount = float(body.get("amount", 0))
            if amount <= 0:
                raise ValueError("amount must be positive")
            tx = self.chain.build_tx(wallet, "transfer", to, amount, 0.01, body.get("memo", "manual transfer"))
            self.chain.submit(tx)
            block = self.chain.mine()
            self.log_activity("chain", f"{wallet['label']} sent {amount:.2f} W4T",
                              {"tx": tx["hash"], "block": block["height"]})
            return 200, {"tx": tx, "block": block}
        if path == "/api/chain/stake":
            wallet = self._resolve(body.get("from", "alice"))
            amount = float(body.get("amount", 0))
            tx = self.chain.build_tx(wallet, "stake", wallet["address"], amount, 0.01, "stake")
            self.chain.submit(tx)
            block = self.chain.mine()
            return 200, {"tx": tx, "block": block}
        if path == "/api/chain/mine":
            block = self.chain.mine()
            return 200, {"block": block}
        if path == "/api/assets/mint":
            wallet = self._resolve(body.get("from", "creator"))
            asset = self.assets.mint(
                wallet, body.get("name", "Untitled asset"), body.get("kind", "model"),
                body.get("content", ""), body.get("description", ""),
                body.get("metadata", {}), int(body.get("royalty_bps", 800)),
                body.get("tiers") or DEFAULT_TIERS, body.get("owner_name", self.labels.get(wallet["address"], "")),
            )
            self.log_activity("asset", f"Minted {asset['kind']} asset {asset['name']}", {"asset": asset["id"]})
            return 200, {"asset": self.assets.public_asset(asset, full=True)}
        if path == "/api/market/list":
            wallet = self._resolve(body.get("from", "creator"))
            listing = self.marketplace.list_asset(
                body.get("asset", ""), wallet, float(body.get("price", 0)),
                body.get("tier", "personal"), body.get("title", ""),
            )
            return 200, {"listing": listing}
        if path == "/api/market/buy":
            buyer = self._resolve(body.get("buyer", "alice"))
            listing = self.marketplace.listings.get(body.get("listing", ""))
            if not listing:
                raise MarketError("listing not found")
            seller = self.wallets[listing["seller"]]
            result = self.marketplace.buy(listing["id"], buyer, seller,
                                          self.labels.get(buyer["address"], "collector"))
            self.log_activity("market", f"{buyer['label']} bought {listing['title']}",
                              {"listing": listing["id"], "price": listing["price"]})
            return 200, result
        if path == "/api/exchange/order":
            user = self._address(body.get("user", "alice"))
            result = self.exchange.place_order(
                user, body.get("side", "buy"), body.get("type", "limit"),
                float(body.get("qty", 0)), float(body["price"]) if body.get("price") is not None else None,
            )
            return 200, result
        if path == "/api/exchange/cancel":
            user = self._address(body.get("user", "alice"))
            return 200, {"order": self.exchange.cancel_order(body.get("order", ""), user)}
        if path == "/api/exchange/swap":
            user = self._address(body.get("user", "alice"))
            return 200, self.exchange.swap(user, body.get("currency_in", "USDC"), float(body.get("amount", 0)))
        if path == "/api/exchange/liquidity/add":
            user = self._address(body.get("user", "treasury"))
            return 200, self.exchange.add_liquidity(user, float(body.get("w4t", 0)), float(body.get("usdc", 0)))
        if path == "/api/exchange/liquidity/remove":
            user = self._address(body.get("user", "treasury"))
            return 200, self.exchange.remove_liquidity(user, float(body.get("shares", 0)))
        if path == "/api/exchange/halt":
            return 200, self.exchange.halt(body.get("reason", "manual halt"), body.get("by", "operator"))
        if path == "/api/exchange/resume":
            return 200, self.exchange.resume(body.get("by", "operator"))
        if path == "/api/data/publish":
            wallet = self._resolve(body.get("from", "publisher"))
            product = self.datax.publish(
                wallet, body.get("title", ""), body.get("domain", "network"), body.get("rows", []),
                body.get("schema", []), float(body.get("price", 0)), body.get("description", ""),
                body.get("privacy", "public"), body.get("tags", []),
                self.labels.get(wallet["address"], ""),
            )
            self.log_activity("data", f"Published dataset {product['title']}", {"product": product["id"]})
            return 200, {"product": self.datax._public(product)}
        if path == "/api/data/from-sim":
            wallet = self._resolve(body.get("from", "publisher"))
            run_id = body.get("run_id") or (self.last_sim or {}).get("id")
            run = self.simulation_runs.get(run_id)
            if not run:
                raise ValueError("simulation run not found")
            product = self.datax.publish_from_simulation(wallet, run, body.get("title", ""))
            return 200, {"product": self.datax._public(product)}
        if path == "/api/agents/tick":
            result = self.agents.tick()
            return 200, result
        if path == "/api/agents/deliberate":
            return 200, self.agents.deliberate(body.get("agent", "agent-risk"), body.get("context"))
        if path == "/api/quality/run-tests":
            result = run_pytest()
            self.last_pytest = result
            report = self.quality_now(force=True)
            return 200, {"result": result, "quality": report}

        match = re.fullmatch(r"/api/assets/([\w-]+)/transfer", path)
        if match:
            asset_id = match.group(1)
            owner = self._resolve(body.get("from", "creator"))
            to = self._address(body.get("to", "alice"))
            buyer = self.wallets.get(to)
            asset = self.assets.transfer(asset_id, owner, to, self.labels.get(to, "collector"),
                                         float(body.get("price", 0)), buyer if body.get("price") else None)
            return 200, {"asset": self.assets.public_asset(asset, full=True)}
        match = re.fullmatch(r"/api/assets/([\w-]+)/license", path)
        if match:
            buyer = self._resolve(body.get("from", "alice"))
            record = self.assets.license(match.group(1), buyer, body.get("tier", "personal"))
            return 200, {"license": record}
        match = re.fullmatch(r"/api/assets/([\w-]+)/verify", path)
        if match:
            return 200, self.assets.verify_content(match.group(1), body.get("content", ""))
        match = re.fullmatch(r"/api/data/([\w-]+)/purchase", path)
        if match:
            buyer = self._resolve(body.get("from", "alice"))
            return 200, self.datax.purchase(match.group(1), buyer, body.get("tier", "single"))
        match = re.fullmatch(r"/api/data/([\w-]+)/query", path)
        if match:
            user = self._address(body.get("from", "alice"))
            return 200, self.datax.query(match.group(1), user, body.get("license", ""),
                                        int(body.get("limit", 5)))
        return 404, {"error": f"unknown endpoint: {path}"}
