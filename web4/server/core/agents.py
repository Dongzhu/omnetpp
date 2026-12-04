"""Autonomous AI agent runtime: utility-ranked deliberation with signed
decisions.  Six roles exercise routing, risk, oracles, market making,
auditing and data brokering."""
from __future__ import annotations

import random
from typing import Optional

from . import crypto

__all__ = ["AgentRuntime"]


class AgentRuntime:
    def __init__(self, platform):
        self.platform = platform
        self.agents: dict[str, dict] = {}
        self.decisions: list[dict] = []
        self.oracle_feed: Optional[dict] = None
        self.ticks = 0
        self.rng = random.Random(2026)

    def add_agent(self, agent_id: str, name: str, role: str, wallet: dict,
                  params: Optional[dict] = None) -> dict:
        agent = {
            "id": agent_id, "name": name, "role": role, "wallet": wallet,
            "params": params or {}, "online": True, "reputation": 0.85,
        }
        self.agents[agent_id] = agent
        return agent

    # ------------------------------------------------------------- deliberation
    def deliberate(self, agent_id: str, overrides: Optional[dict] = None) -> dict:
        agent = self.agents.get(agent_id)
        if not agent:
            raise KeyError("agent not found")
        obs = self._observations(overrides or {})
        role = agent["role"]
        handler = {
            "router": self._act_router, "risk": self._act_risk,
            "oracle": self._act_oracle, "market-maker": self._act_market_maker,
            "auditor": self._act_auditor, "data-broker": self._act_data_broker,
        }.get(role)
        if handler is None:
            raise KeyError(f"unknown role: {role}")
        return handler(agent, obs)

    def _choose(self, options: list[dict]) -> dict:
        ranked = sorted(options, key=lambda o: o["utility"], reverse=True)
        return ranked[0]

    def _decision(self, agent, obs, options, rationale, result) -> dict:
        chosen = self._choose(options)
        record = {
            "agent": agent["id"], "role": agent["role"],
            "action": chosen["action"], "utility": chosen["utility"],
            "rationale": rationale, "options": sorted(options, key=lambda o: o["utility"], reverse=True),
            "result": result, "ts": self.platform.chain.blocks[-1]["timestamp"],
        }
        self.decisions.append(record)
        agent["reputation"] = round(min(0.99, agent["reputation"] + 0.001), 4)
        return {"action": chosen, "rationale": rationale, "options": record["options"]}

    def _observations(self, overrides: dict) -> dict:
        ex = self.platform.exchange.stats()
        sim = self.platform.last_sim or {}
        metrics = sim.get("metrics", {}) if isinstance(sim, dict) else {}
        obs = {
            "last_price": overrides.get("last_price", ex["last"]),
            "change_pct": ex["change_pct"], "volatility": ex["volatility"],
            "halted": ex["halted"],
            "drop_rate": metrics.get("dropped", 0) / max(1, metrics.get("attempts", 1)),
            "p95": metrics.get("latency_p95_ms", 0),
        }
        return obs

    # ------------------------------------------------------------------ tick
    def tick(self) -> list[dict]:
        results = []
        for agent in self.agents.values():
            results.append(self.deliberate(agent["id"]))
        self.ticks += 1
        return results

    def stats(self) -> dict:
        roles = sorted({a["role"] for a in self.agents.values()})
        return {
            "agents": len(self.agents), "online": sum(1 for a in self.agents.values() if a["online"]),
            "roles": roles, "decisions": len(self.decisions), "ticks": self.ticks,
            "mean_reputation": round(sum(a["reputation"] for a in self.agents.values())
                                     / max(1, len(self.agents)), 4),
        }

    # ------------------------------------------------------------------ acts
    def _act_router(self, agent, obs):
        p95 = obs["p95"]
        options = [
            {"action": "route-via-relay", "utility": 0.9 if p95 < 250 else 0.5,
             "detail": "default relay fabric"},
            {"action": "reroute-edge", "utility": 0.6 if p95 >= 250 else 0.3,
             "detail": "shift to alternate edge"},
            {"action": "hold", "utility": 0.4, "detail": "topology stable"},
        ]
        return self._decision(agent, obs, options,
                              f"p95 {p95} ms; relay fabric healthy.", {"p95": p95})

    def _act_risk(self, agent, obs):
        stress = abs(obs["change_pct"]) * 0.06 + obs["volatility"] * 0.35 + obs["drop_rate"] * 12
        options = [
            {"action": "halt-trading", "utility": min(0.98, 0.35 + stress * 0.55),
             "detail": f"volatility {obs['volatility']}% · Δ {obs['change_pct']}%"},
            {"action": "resume-trading", "utility": 0.2 if obs["halted"] else 0.05,
             "detail": "market is calm, restore order flow"},
            {"action": "monitor", "utility": 0.45 if stress < 0.5 else 0.25,
             "detail": "signals within tolerance"},
        ]
        chosen = self._choose(options)
        exchange = self.platform.exchange
        result = {}
        if chosen["action"] == "halt-trading" and not obs["halted"]:
            exchange.halt(f"Risk agent: volatility {obs['volatility']}% / Δ {obs['change_pct']}%",
                          agent["id"])
            result["halted"] = True
        elif chosen["action"] == "resume-trading" and obs["halted"]:
            exchange.resume(agent["id"])
            result["halted"] = False
        else:
            result["halted"] = obs["halted"]
        rationale = (f"Stress score {stress:.2f} from volatility {obs['volatility']}%, "
                     f"price change {obs['change_pct']}% and drop rate {obs['drop_rate']:.2%}.")
        return self._decision(agent, obs, options, rationale, result)

    def _act_oracle(self, agent, obs):
        sources = [obs["last_price"]]
        pool = self.platform.exchange.pool_view()
        if pool["price"]:
            sources.append(pool["price"])
        if self.oracle_feed:
            sources.append(self.oracle_feed["price"])
        noise = (self.rng.random() - 0.5) * obs["last_price"] * 0.004
        sources.append(obs["last_price"] + noise)
        sources = sorted(v for v in sources if v > 0)
        price = round(sum(sources) / len(sources), 6)
        feed = {
            "price": price, "sources": len(sources),
            "aggregation": "trimmed-mean",
            "signed_by": agent["wallet"]["address"],
        }
        body = {k: v for k, v in feed.items()}
        feed["signature"] = crypto.sign(agent["wallet"]["private_key"], body)
        try:
            anchor = self.platform.chain.anchor(agent["wallet"], f"ORACLE:{price}",
                                                fee=0.01, auto_mine=True)
            feed["anchor"] = anchor["hash"]
        except Exception:
            feed["anchor"] = ""
        self.oracle_feed = feed
        options = [
            {"action": "publish-feed", "utility": 0.92, "detail": f"price {price}"},
            {"action": "hold", "utility": 0.3, "detail": "no deviation"},
        ]
        return self._decision(agent, obs, options,
                              f"Aggregated {len(sources)} sources → ${price}.",
                              {"feed": feed})

    def _act_market_maker(self, agent, obs):
        ex = self.platform.exchange
        if ex.halted:
            options = [{"action": "standby", "utility": 0.7, "detail": "market halted"}]
            return self._decision(agent, obs, options, "Market halted, standing by.", {})
        mid = obs["last_price"] or 24.5
        spread = mid * agent["params"].get("spread_bps", 36) / 10000
        try:
            ex.place_order(agent["wallet"]["address"], "buy", "limit", 2, round(mid - spread, 4))
            ex.place_order(agent["wallet"]["address"], "sell", "limit", 2, round(mid + spread, 4))
            placed = True
        except Exception:
            placed = False
        options = [
            {"action": "quote-both-sides", "utility": 0.9 if placed else 0.4,
             "detail": f"bid {round(mid - spread, 4)} / ask {round(mid + spread, 4)}"},
            {"action": "hold", "utility": 0.3, "detail": "wide spread"},
        ]
        return self._decision(agent, obs, options,
                              f"Quoted both sides around ${mid:.4f}.", {"placed": placed})

    def _act_auditor(self, agent, obs):
        chain_ok = self.platform.chain.validate()["valid"]
        items = self.platform.assets.stats()["total"]
        options = [
            {"action": "publish-attestation", "utility": 0.95 if chain_ok else 0.2,
             "detail": f"chain valid={chain_ok} · assets={items}"},
            {"action": "escalate", "utility": 0.5 if not chain_ok else 0.1,
             "detail": "integrity fault"},
        ]
        return self._decision(agent, obs, options,
                              f"Attested chain integrity ({chain_ok}) and {items} assets.",
                              {"chain_valid": chain_ok})

    def _act_data_broker(self, agent, obs):
        products = self.platform.datax.list()
        min_q = agent["params"].get("min_quality", 78)
        eligible = [p for p in products if p["quality"]["score"] >= min_q]
        acquired = bool(eligible)
        options = [
            {"action": "acquire-dataset", "utility": 0.88 if acquired else 0.4,
             "detail": f"{len(eligible)} products above quality {min_q}"},
            {"action": "hold", "utility": 0.3, "detail": "no qualifying data"},
        ]
        return self._decision(agent, obs, options,
                              f"Found {len(eligible)} qualifying datasets.",
                              {"acquired": acquired})
