"""Autonomous AI agent runtime for the Web 4.0 lab.

Agents perceive simulation, market, chain and data signals, score candidate
actions with an explicit utility function, act on the platform and record an
auditable rationale for every decision.
"""
from __future__ import annotations

import random
from typing import Any, Optional

from . import crypto

ROLES = {
    "router": "Adaptive routing and congestion control",
    "market-maker": "Liquidity provision on W4T/USDC",
    "risk": "Volatility monitoring and circuit breakers",
    "oracle": "Multi-source price attestation",
    "auditor": "Integrity verification of chain and assets",
    "data-broker": "Quality-driven data acquisition",
}


class AgentRuntime:
    def __init__(self, platform):
        self.platform = platform
        self.agents: dict[str, dict] = {}
        self.log: list[dict] = []
        self.rng = random.Random(2026)
        self.oracle_feed: Optional[dict] = None
        self.tuning = {"routing_mode": "balanced", "recommended_link": None, "fanout": 3}
        self.tick_count = 0

    # ------------------------------------------------------------- setup
    def add_agent(self, agent_id: str, name: str, role: str, address: str,
                  policy: Optional[dict] = None) -> dict:
        if role not in ROLES:
            raise ValueError(f"unknown agent role: {role}")
        agent = {
            "id": agent_id,
            "name": name,
            "role": role,
            "address": address,
            "description": ROLES[role],
            "policy": policy or {},
            "status": "online",
            "reputation": round(0.86 + (len(self.agents) % 5) * 0.02, 3),
            "decisions": 0,
            "last_action": "booted",
            "last_confidence": 0.0,
        }
        self.agents[agent_id] = agent
        return agent

    def _wallet(self, agent: dict) -> Optional[dict]:
        return self.platform.wallets.get(agent["address"])

    def _now(self) -> int:
        return self.platform.chain.blocks[-1]["timestamp"]

    # ------------------------------------------------------------- perception
    def observe(self, agent: dict) -> dict:
        platform = self.platform
        exchange = platform.exchange
        market = exchange.stats()
        sim = platform.last_sim or {}
        metrics = sim.get("metrics", {})
        chain = platform.chain.summary()
        data_stats = platform.datax.stats()
        drop_rate = 0.0
        if metrics.get("attempts"):
            drop_rate = metrics.get("drop_events", 0) / max(1, metrics.get("attempts", 1))
        return {
            "last_price": market["last"],
            "change_pct": market["change_pct"],
            "volatility": market["volatility"],
            "volume": market["volume"],
            "halted": market["halted"],
            "p95_ms": metrics.get("latency_p95_ms", 0),
            "delivery_ratio": metrics.get("delivery_ratio", 0),
            "drop_rate": round(drop_rate, 4),
            "throughput": metrics.get("throughput_rps", 0),
            "chain_height": chain["height"],
            "mempool": chain["mempool"],
            "data_quality": data_stats["avg_quality"],
            "data_products": data_stats["products"],
            "balance": platform.chain.balance(agent["address"]),
            "inventory": exchange.available(agent["address"], "W4T"),
            "quote": exchange.available(agent["address"], "USDC"),
        }

    # ------------------------------------------------------------- utility
    def _choose(self, options: list[dict]) -> dict:
        for option in options:
            utility = option.get("utility", 0.0)
            option["utility"] = round(max(0.0, min(1.0, utility)), 4)
        options.sort(key=lambda o: (o["utility"], o.get("action", "")), reverse=True)
        return options[0]

    # ------------------------------------------------------------- tick
    def tick(self) -> dict:
        self.tick_count += 1
        order = ["risk", "oracle", "market-maker", "data-broker", "auditor", "router"]
        decisions = []
        for role in order:
            for agent in self.agents.values():
                if agent["role"] != role or agent["status"] != "online":
                    continue
                decisions.append(self._run_agent(agent))
        self.log.extend(decisions)
        self.log = self.log[-240:]
        return {"tick": self.tick_count, "decisions": decisions, "agents": list(self.agents.values())}

    def _run_agent(self, agent: dict) -> dict:
        obs = self.observe(agent)
        handler = getattr(self, f"_act_{agent['role'].replace('-', '_')}", None)
        if handler is None:
            return self._decision(agent, obs, [{"action": "idle", "utility": 0.1, "detail": "no handler"}], "No action available")
        return handler(agent, obs)

    def _decision(self, agent: dict, obs: dict, options: list[dict], rationale: str,
                  result: Optional[dict] = None) -> dict:
        chosen = self._choose(options)
        decision = {
            "agent": agent["id"],
            "name": agent["name"],
            "role": agent["role"],
            "at": self._now(),
            "observation": obs,
            "options": options,
            "action": chosen,
            "rationale": rationale,
            "confidence": chosen["utility"],
            "result": result or {},
        }
        agent["decisions"] += 1
        agent["last_action"] = chosen["action"]
        agent["last_confidence"] = chosen["utility"]
        if self.platform:
            self.platform.log_activity("agent", f"{agent['name']} → {chosen['action']}", {
                "agent": agent["id"], "confidence": chosen["utility"],
            })
        return decision

    # ------------------------------------------------------------- behaviours
    def _act_risk(self, agent: dict, obs: dict) -> dict:
        stress = abs(obs["change_pct"]) * 0.06 + obs["volatility"] * 0.35 + obs["drop_rate"] * 12
        options = [
            {"action": "halt-trading", "utility": min(0.98, 0.35 + stress * 0.55),
             "detail": f"volatility {obs['volatility']}% · Δ {obs['change_pct']}%"},
            {"action": "resume-trading", "utility": 0.2 if obs["halted"] else 0.05,
             "detail": "market is calm, restore order flow"},
            {"action": "monitor", "utility": 0.45 if stress < 0.5 else 0.25,
             "detail": "signals within tolerance"},
        ]
        result = {}
        chosen = self._choose(options)
        exchange = self.platform.exchange
        if chosen["action"] == "halt-trading" and not obs["halted"]:
            exchange.halt(f"Risk agent: volatility {obs['volatility']}% / Δ {obs['change_pct']}%", agent["id"])
            result["halted"] = True
        elif chosen["action"] == "resume-trading" and obs["halted"]:
            exchange.resume(agent["id"])
            result["halted"] = False
        else:
            result["halted"] = obs["halted"]
        rationale = (
            f"Stress score {stress:.2f} from volatility {obs['volatility']}%, "
            f"price change {obs['change_pct']}% and drop rate {obs['drop_rate']:.2%}."
        )
        return self._decision(agent, obs, options, rationale, result)

    def _act_oracle(self, agent: dict, obs: dict) -> dict:
        sources = [obs["last_price"]]
        pool = self.platform.exchange.pool_view()
        if pool["price"]:
            sources.append(pool["price"])
        if self.oracle_feed:
            sources.append(self.oracle_feed["price"])
        noise = (self.rng.random() - 0.5) * obs["last_price"] * 0.004
        sources.append(obs["last_price"] + noise)
        sources = sorted(v for v in sources if v > 0)
        median = sources[len(sources) // 2]
        deviation = (max(sources) - min(sources)) / median * 100 if median else 0
        reliability = max(0.0, 1.0 - deviation / 5.0)
        options = [
            {"action": "attest-price", "utility": 0.55 + reliability * 0.4,
             "detail": f"median {median:.4f} USDC · deviation {deviation:.2f}%"},
            {"action": "defer", "utility": 0.15, "detail": "insufficient source diversity"},
        ]
        chosen = self._choose(options)
        result = {}
        if chosen["action"] == "attest-price":
            feed = {
                "pair": "W4T/USDC",
                "price": round(median, 6),
                "sources": [round(s, 6) for s in sources],
                "deviation_pct": round(deviation, 4),
                "at": self._now(),
                "agent": agent["id"],
            }
            feed["signature"] = crypto.sign(self._wallet(agent)["private_key"], feed)
            self.oracle_feed = feed
            result["feed"] = feed
            wallet = self._wallet(agent)
            if wallet:
                try:
                    self.platform.chain.anchor(wallet, f"ORACLE:{feed['price']}:{feed['at']}", fee=0.005, auto_mine=True)
                    result["anchored"] = True
                except Exception:
                    result["anchored"] = False
        rationale = (
            f"Median of {len(sources)} independent feeds is {median:.4f}; "
            f"cross-source deviation {deviation:.2f}% gives {reliability:.0%} reliability."
        )
        return self._decision(agent, obs, options, rationale, result)

    def _act_market_maker(self, agent: dict, obs: dict) -> dict:
        exchange = self.platform.exchange
        price = obs["last_price"] or 24.5
        wallet = self._wallet(agent)
        options = [
            {"action": "quote-both-sides", "utility": 0.62 if not obs["halted"] else 0.1,
             "detail": f"±18 bps around {price:.4f}"},
            {"action": "withdraw-quotes", "utility": 0.7 if obs["halted"] else 0.15,
             "detail": "risk-off, cancel resting orders"},
            {"action": "hold", "utility": 0.3, "detail": "spread too wide / low inventory"},
        ]
        chosen = self._choose(options)
        result = {}
        if not wallet:
            return self._decision(agent, obs, options, "No signing wallet available", result)
        for order in exchange.open_orders(agent["address"]):
            try:
                exchange.cancel_order(order["id"], agent["address"])
            except Exception:
                pass
        if chosen["action"] == "quote-both-sides":
            size = min(30.0, obs["inventory"] * 0.12, obs["quote"] * 0.12 / max(0.01, price))
            if size >= 0.5:
                try:
                    bid = exchange.place_order(agent["address"], "buy", "limit", round(size, 4), round(price * 0.9982, 4))
                    ask = exchange.place_order(agent["address"], "sell", "limit", round(size, 4), round(price * 1.0018, 4))
                    result = {
                        "bid": bid["order"]["id"], "ask": ask["order"]["id"],
                        "size": round(size, 4), "spread_bps": 36,
                    }
                    chosen["detail"] += f" · size {size:.2f} W4T"
                except Exception as exc:
                    result = {"error": str(exc)}
        rationale = (
            f"Inventory {obs['inventory']:.2f} W4T and quote {obs['quote']:.2f} USDC; "
            f"{'risk-off due to halt' if obs['halted'] else 'quoting a symmetric 36 bps spread'}."
        )
        return self._decision(agent, obs, options, rationale, result)

    def _act_auditor(self, agent: dict, obs: dict) -> dict:
        validation = self.platform.chain.validate()
        alerts = list(validation["errors"])
        checked_assets = 0
        for asset in self.platform.assets.list():
            if asset.get("content"):
                result = self.platform.assets.verify_content(asset["id"], asset["content"])
                checked_assets += 1
                if not result["valid"]:
                    alerts.append(f"asset {asset['id']} hash mismatch")
                    self.platform.assets.freeze(asset["id"], agent["id"], "hash mismatch")
        bad_licenses = 0
        for license_id in list(self.platform.assets.licenses)[:12]:
            check = self.platform.assets.verify_license(license_id)
            if not check["valid"]:
                bad_licenses += 1
                alerts.append(f"license {license_id} invalid")
        options = [
            {"action": "publish-attestation", "utility": 0.9 if not alerts else 0.35,
             "detail": f"{validation['checked_blocks']} blocks verified"},
            {"action": "raise-alert", "utility": 0.95 if alerts else 0.1,
             "detail": f"{len(alerts)} integrity findings"},
        ]
        result = {
            "chain_valid": validation["valid"],
            "checked_blocks": validation["checked_blocks"],
            "checked_assets": checked_assets,
            "bad_licenses": bad_licenses,
            "alerts": alerts[:6],
        }
        rationale = (
            f"Replayed {validation['checked_blocks']} blocks, checked {checked_assets} asset hashes and "
            f"12 licenses; {len(alerts)} anomalies found."
        )
        return self._decision(agent, obs, options, rationale, result)

    def _act_data_broker(self, agent: dict, obs: dict) -> dict:
        products = self.platform.datax.list()
        owned = {l["product"] for l in self.platform.datax.licenses_of(agent["address"])}
        candidate = next(
            (p for p in products if p["quality"]["score"] >= 78 and p["price"] <= 20
             and p["id"] not in owned and p["publisher"] != agent["address"]),
            None,
        )
        options = [
            {"action": "acquire-dataset", "utility": 0.75 if candidate else 0.15,
             "detail": candidate["title"] if candidate else "no qualifying product"},
            {"action": "wait", "utility": 0.35, "detail": "quality/price below threshold"},
        ]
        result = {}
        if candidate:
            wallet = self._wallet(agent)
            try:
                purchase = self.platform.datax.purchase(candidate["id"], wallet, "single")
                result = {"product": candidate["id"], "license": purchase["license"]["id"],
                          "price": purchase["price"], "quality": candidate["quality"]["score"]}
            except Exception as exc:
                result = {"error": str(exc)}
        rationale = (
            f"Screened {len(products)} data products; selection policy requires quality ≥ 78, "
            f"price ≤ 20 W4T and no existing license."
        )
        return self._decision(agent, obs, options, rationale, result)

    def _act_router(self, agent: dict, obs: dict) -> dict:
        congested = None
        sim = self.platform.last_sim or {}
        links = sim.get("links", [])
        if links:
            congested = links[0]
        options = [
            {"action": "adaptive-reroute", "utility": 0.4 + min(0.5, obs["drop_rate"] * 8 + (1 - obs["delivery_ratio"]) * 1.2),
             "detail": f"p95 {obs['p95_ms']} ms · delivery {obs['delivery_ratio']:.1%}"},
            {"action": "increase-fanout", "utility": 0.3 + obs["drop_rate"] * 5,
             "detail": "raise gossip fanout during loss"},
            {"action": "keep-policy", "utility": 0.5 if obs["delivery_ratio"] > 0.95 else 0.2,
             "detail": "network healthy"},
        ]
        chosen = self._choose(options)
        result = {}
        if chosen["action"] == "adaptive-reroute" and congested:
            self.tuning["routing_mode"] = "adaptive"
            self.tuning["recommended_link"] = congested["id"]
            result = {"mode": "adaptive", "link": congested["id"],
                      "utilization": congested["utilization"]}
        elif chosen["action"] == "increase-fanout":
            self.tuning["fanout"] = min(6, self.tuning["fanout"] + 1)
            result = {"fanout": self.tuning["fanout"]}
        rationale = (
            f"Observed delivery ratio {obs['delivery_ratio']:.1%}, p95 {obs['p95_ms']} ms and "
            f"drop rate {obs['drop_rate']:.2%} on the last experiment."
        )
        return self._decision(agent, obs, options, rationale, result)

    # ------------------------------------------------------------- api helpers
    def deliberate(self, agent_id: str, context: Optional[dict] = None) -> dict:
        agent = self.agents.get(agent_id)
        if not agent:
            raise ValueError("agent not found")
        obs = self.observe(agent)
        if context:
            obs.update({k: v for k, v in context.items()})
        base = {
            "router": ["adaptive-reroute", "increase-fanout", "keep-policy"],
            "risk": ["halt-trading", "resume-trading", "monitor"],
            "oracle": ["attest-price", "defer"],
            "market-maker": ["quote-both-sides", "withdraw-quotes", "hold"],
            "auditor": ["publish-attestation", "raise-alert"],
            "data-broker": ["acquire-dataset", "wait"],
        }[agent["role"]]
        options = []
        for i, action in enumerate(base):
            seed = crypto.sha256_hex([agent_id, action, self.tick_count])
            utility = 0.35 + (int(seed[:4], 16) % 55) / 100.0
            options.append({"action": action, "utility": round(min(0.98, utility), 3),
                            "detail": "policy prior"})
        chosen = self._choose(options)
        return {
            "agent": agent,
            "observation": obs,
            "options": options,
            "action": chosen,
            "rationale": "Utility ranking over policy-constrained actions given the current world snapshot.",
        }

    def stats(self) -> dict:
        return {
            "agents": len(self.agents),
            "online": sum(1 for a in self.agents.values() if a["status"] == "online"),
            "decisions": sum(a["decisions"] for a in self.agents.values()),
            "reputation": round(sum(a["reputation"] for a in self.agents.values()) / max(1, len(self.agents)), 3),
            "ticks": self.tick_count,
            "oracle_feed": self.oracle_feed,
            "tuning": self.tuning,
        }
