def test_health(api):
    status, data = api("GET", "/api/health")
    assert status == 200
    assert data["status"] == "ok"
    assert data["version"]


def test_overview_shape(api):
    status, data = api("GET", "/api/overview")
    assert status == 200
    assert data["kpis"]["block_height"] >= 0
    assert data["sim"]["topology"]["nodes"]
    assert data["quality"]["score"] >= 0
    assert data["activity"]


def test_sim_scenarios(api):
    status, data = api("GET", "/api/sim/scenarios")
    assert status == 200
    assert {p["id"] for p in data["presets"]} >= {"web4-global", "metro-edge", "orbital-mesh"}
    assert data["failures"]
    assert data["examples"]


def test_run_simulation_and_fetch(api):
    status, data = api("POST", "/api/sim/run", {
        "preset": "metro-edge", "seed": 31, "requests": 6, "transactions": 4,
        "data_fetches": 2, "duration_ms": 900, "failure": "congestion",
    })
    assert status == 200
    run = data["run"]
    assert run["metrics"]["attempts"] == 12
    status, fetched = api("GET", f"/api/sim/runs/{run['id']}")
    assert status == 200
    assert fetched["run"]["trace_hash"] == run["trace_hash"]


def test_sim_run_clamps_bad_input(api):
    status, data = api("POST", "/api/sim/run", {"requests": 99999, "duration_ms": 1})
    assert status == 200
    assert data["run"]["config"]["requests"] <= 400
    assert data["run"]["config"]["duration_ms"] >= 500


def test_import_ned(api):
    status, data = api("POST", "/api/sim/import", {"path": "samples/tictoc/tictoc10.ned"})
    assert status == 200
    assert data["result"]["nodes"] >= 2
    assert data["result"]["network"]


def test_chain_transfer_and_validate(api):
    before_status, before = api("GET", "/api/chain")
    height = before["summary"]["height"]
    status, data = api("POST", "/api/chain/transfer", {
        "from": "alice", "to": "bob", "amount": 1.5, "memo": "api test",
    })
    assert status == 200
    assert data["block"]["height"] == height + 1
    status, chain = api("GET", "/api/chain/validate")
    assert status == 200 and chain["valid"]


def test_block_and_address_views(api):
    status, data = api("GET", "/api/chain/blocks?limit=3")
    assert status == 200 and len(data["items"]) <= 3
    latest = data["items"][0]["height"]
    status, block = api("GET", f"/api/chain/blocks/{latest}")
    assert status == 200
    address = block["block"]["proposer"]
    status, detail = api("GET", f"/api/chain/address/{address}")
    assert status == 200
    assert "balance" in detail and "history" in detail


def test_wallets_hide_private_keys(api):
    status, data = api("GET", "/api/wallets")
    assert status == 200
    assert len(data["items"]) >= 10
    assert all("private_key" not in item for item in data["items"])


def test_asset_endpoints(api):
    status, data = api("GET", "/api/assets")
    assert status == 200
    assert len(data["items"]) >= 6
    asset_id = data["items"][0]["id"]
    status, detail = api("GET", f"/api/assets/{asset_id}")
    assert status == 200
    assert detail["provenance"]["provenance"][0]["event"] == "mint"


def test_mint_asset_validation(api):
    status, data = api("POST", "/api/assets/mint", {
        "from": "creator", "name": "API Asset", "kind": "model", "content": "",
    })
    assert status == 400
    assert "content" in data["error"]


def test_market_listings(api):
    status, data = api("GET", "/api/market/listings")
    assert status == 200
    assert data["items"]
    assert data["stats"]["sold"] >= 1


def test_exchange_views(api):
    status, data = api("GET", "/api/exchange?user=alice")
    assert status == 200
    assert data["stats"]["last"] > 0
    assert data["portfolio"]["available"]["W4T"] > 0
    assert data["pool"]["k"] > 0
    status, book = api("GET", "/api/exchange/book")
    assert status == 200
    assert book["bids"] and book["asks"]


def test_exchange_rejects_bad_order(api):
    status, data = api("POST", "/api/exchange/order", {
        "user": "alice", "side": "hold", "type": "limit", "qty": 1, "price": 10,
    })
    assert status == 400
    status, data = api("POST", "/api/exchange/order", {
        "user": "alice", "side": "buy", "type": "limit", "qty": 999999, "price": 10,
    })
    assert status == 400


def test_data_products_and_preview(api):
    status, data = api("GET", "/api/data")
    assert status == 200 and len(data["items"]) >= 4
    product = data["items"][0]
    status, preview = api("GET", f"/api/data/{product['id']}")
    assert status == 200
    assert preview["rows"]


def test_invalid_data_query(api):
    status, data = api("GET", "/api/data")
    product = data["items"][0]
    status, error = api("POST", f"/api/data/{product['id']}/query", {
        "from": "alice", "license": "DLC-INVALID", "limit": 2,
    })
    assert status == 400


def test_agent_endpoints(api):
    status, data = api("GET", "/api/agents")
    assert status == 200
    assert len(data["items"]) == 6
    status, tick = api("POST", "/api/agents/tick")
    assert status == 200
    assert len(tick["decisions"]) == 6
    status, option = api("POST", "/api/agents/deliberate", {"agent": "agent-risk"})
    assert status == 200
    assert option["action"]["utility"] == max(o["utility"] for o in option["options"])


def test_quality_endpoint(api):
    status, data = api("GET", "/api/quality")
    assert status == 200
    assert data["score"] == 100
    assert len(data["gates"]) == 7
    assert data["audit"]["findings"]


def test_quality_audit_endpoint(api):
    status, data = api("GET", "/api/quality/audit")
    assert status == 200
    assert data["metrics"]["cpp_sources"] > 300
    assert any(f["id"] == "WEB4-01" for f in data["findings"])


def test_unknown_and_method_errors(api):
    status, _ = api("GET", "/api/does-not-exist")
    assert status == 404
    status, _ = api("DELETE", "/api/health")
    assert status == 405
