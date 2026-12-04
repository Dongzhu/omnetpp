import pytest


def test_demo_assets_registered(platform):
    assets = platform.assets.list()
    assert len(assets) >= 6
    assert {a["kind"] for a in assets} >= {"model", "dataset", "scenario", "design", "compute", "agent"}
    for asset in assets:
        assert len(asset["content_hash"]) == 64
        assert asset["provenance"][0]["event"] == "mint"


def test_mint_and_integrity_verification(fresh):
    asset = fresh.assets.mint(fresh.users["creator"], "Test Model", "model", "weights-v1",
                              "unit test", {"framework": "aether"}, 500)
    assert asset["id"].startswith("W4A-")
    assert asset["version"] == 1
    assert fresh.assets.verify_content(asset["id"], "weights-v1")["valid"]
    assert not fresh.assets.verify_content(asset["id"], "weights-v2")["valid"]


def test_invalid_asset_kind_and_empty_content(fresh):
    with pytest.raises(ValueError):
        fresh.assets.mint(fresh.users["creator"], "Bad", "unknown", "x")
    with pytest.raises(ValueError):
        fresh.assets.mint(fresh.users["creator"], "Bad", "model", "")


def test_paid_transfer_updates_owner_and_provenance(fresh):
    asset = fresh.assets.mint(fresh.users["creator"], "Transferable", "design", "design-v1")
    buyer = fresh.users["alice"]
    seller = fresh.users["creator"]
    before = fresh.chain.balance(buyer["address"])
    updated = fresh.assets.transfer(asset["id"], seller, buyer["address"], "Alice",
                                    price=500, buyer_wallet=buyer)
    assert updated["owner"] == buyer["address"]
    assert updated["owner_name"] == "Alice"
    assert fresh.chain.balance(buyer["address"]) == pytest.approx(before - 500 - 0.03)
    events = [e["event"] for e in updated["provenance"]]
    assert "mint" in events and "transfer" in events
    assert updated["sales"] == 1


def test_license_issuance_and_signature(fresh):
    asset = fresh.assets.mint(fresh.users["creator"], "Licensable", "model", "model-v9")
    record = fresh.assets.license(asset["id"], fresh.users["alice"], "team")
    check = fresh.assets.verify_license(record["id"])
    assert check["valid"] and check["signature_valid"]
    assert record["seats"] == 10
    assert record["tier"] == "team"


def test_freeze_blocks_transfer(fresh):
    asset = fresh.assets.mint(fresh.users["creator"], "Frozen", "dataset", "rows")
    fresh.assets.freeze(asset["id"], "auditor", "test freeze")
    with pytest.raises(ValueError):
        fresh.assets.transfer(asset["id"], fresh.users["creator"], fresh.users["alice"]["address"])


def test_provenance_returns_anchors(fresh):
    asset = fresh.assets.mint(fresh.users["creator"], "Anchored", "scenario", "scenario-v1")
    provenance = fresh.assets.provenance(asset["id"])
    assert provenance["asset"] == asset["id"]
    assert provenance["anchors"]
    assert provenance["versions"] == 1
