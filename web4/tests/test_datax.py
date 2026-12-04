import pytest

from server.core.datax import evaluate_quality


def test_quality_scoring_penalises_missing_and_invalid():
    rows = [
        {"a": 1, "b": "x"},
        {"a": "bad", "b": "y"},
        {"a": None, "b": ""},
    ]
    schema = [{"name": "a", "type": "number"}, {"name": "b", "type": "string"}]
    quality = evaluate_quality(rows, schema)
    assert quality["completeness"] < 100
    assert quality["validity"] < 100
    assert 0 < quality["score"] < 100


def test_demo_products_and_quality_range(platform):
    products = platform.datax.list()
    assert len(products) >= 4
    for product in products:
        assert 0 <= product["quality"]["score"] <= 100
        assert product["content_hash"]
        assert product["row_count"] > 0


def test_publish_and_preview(fresh):
    rows = [{"value": i, "region": "eu"} for i in range(10)]
    schema = [{"name": "value", "type": "number"}, {"name": "region", "type": "string"}]
    product = fresh.datax.publish(
        fresh.users["publisher"], "Test Telemetry", "network", rows, schema, 5.0,
        "unit test", "public", ["test"], "Data Guild",
    )
    preview = fresh.datax.preview(product["id"], 3)
    assert len(preview["rows"]) == 3
    assert preview["product"]["quality"]["score"] > 0


def test_private_preview_masks_long_strings(fresh):
    rows = [{"wallet": "0x" + "a" * 40, "value": 1}]
    schema = [{"name": "wallet", "type": "string"}, {"name": "value", "type": "number"}]
    product = fresh.datax.publish(fresh.users["publisher"], "Private", "wallet", rows, schema,
                                  9.0, "private data", "private")
    preview = fresh.datax.preview(product["id"])
    assert preview["rows"][0]["wallet"] == "••••••"


def test_purchase_license_and_query_quota(fresh):
    product = fresh.datax.list()[0]
    purchase = fresh.datax.purchase(product["id"], fresh.users["alice"], "single")
    license_id = purchase["license"]["id"]
    assert purchase["license"]["uses_left"] == 25
    check = fresh.datax.verify_license(license_id)
    assert check["valid"]
    result = fresh.datax.query(product["id"], fresh.users["alice"]["address"], license_id, 3)
    assert len(result["rows"]) == 3
    assert result["license"]["uses_left"] == 24
    assert result["audit"]["hash"]
    assert fresh.datax.verify_license(license_id)["signature_valid"]


def test_query_rejects_invalid_license(fresh):
    product = fresh.datax.list()[0]
    with pytest.raises(ValueError):
        fresh.datax.query(product["id"], fresh.users["alice"]["address"], "DLC-NOPE", 3)
    purchase = fresh.datax.purchase(product["id"], fresh.users["alice"])
    with pytest.raises(ValueError):
        fresh.datax.query(product["id"], fresh.users["bob"]["address"],
                          purchase["license"]["id"], 3)


def test_publish_from_simulation(fresh):
    product = fresh.datax.publish_from_simulation(fresh.users["publisher"], fresh.last_sim)
    assert product["row_count"] > 0
    assert "simulation" in product["tags"]
    assert product["quality"]["score"] > 0


def test_revenue_accounting(fresh):
    stats_before = fresh.datax.stats()
    product = fresh.datax.list()[0]
    fresh.datax.purchase(product["id"], fresh.users["bob"], "team")
    stats_after = fresh.datax.stats()
    assert stats_after["revenue"] > stats_before["revenue"]
    assert stats_after["purchases"] == stats_before["purchases"] + 1
