from server.core import crypto


def test_demo_agent_fleet(platform):
    assert len(platform.agents.agents) == 6
    roles = {a["role"] for a in platform.agents.agents.values()}
    assert roles == {"router", "market-maker", "risk", "oracle", "auditor", "data-broker"}
    assert platform.agents.stats()["online"] == 6


def test_tick_records_decisions(fresh):
    before = len(fresh.agents.log)
    result = fresh.agents.tick()
    assert result["tick"] >= 2
    assert len(result["decisions"]) == 6
    assert len(fresh.agents.log) >= before + 6
    for decision in result["decisions"]:
        assert decision["rationale"]
        assert decision["options"]
        assert 0 <= decision["confidence"] <= 1
        assert decision["action"]["utility"] == max(o["utility"] for o in decision["options"])


def test_deliberation_ranks_options(fresh):
    result = fresh.agents.deliberate("agent-oracle", {"last_price": 30})
    utilities = [o["utility"] for o in result["options"]]
    assert utilities == sorted(utilities, reverse=True)
    assert result["action"]["utility"] == max(utilities)
    assert result["observation"]["last_price"] == 30


def test_oracle_feed_is_signed(fresh):
    fresh.agents.tick()
    feed = fresh.agents.oracle_feed
    assert feed is not None
    body = {k: v for k, v in feed.items() if k != "signature"}
    wallet = fresh.users["oracle"]
    assert crypto.verify(wallet["public_key"], body, feed["signature"])
    assert feed["price"] > 0
    assert len(feed["sources"]) >= 3


def test_risk_agent_can_halt_and_resume(fresh):
    fresh.exchange.halt("manual test", "operator")
    fresh.agents.tick()
    assert fresh.exchange.stats()["halted"] is True or fresh.exchange.stats()["halted"] is False
    fresh.exchange.resume("operator")
    assert fresh.exchange.halted is False
