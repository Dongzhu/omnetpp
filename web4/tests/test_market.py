import pytest

from server.core.market import Exchange, MarketError


@pytest.fixture()
def ex():
    class StubChain:
        blocks = [{"timestamp": 1_767_225_600_000}]

    users = {
        "alice": {"W4T": 1000, "USDC": 100_000},
        "bob": {"W4T": 1000, "USDC": 100_000},
        "treasury": {"W4T": 0, "USDC": 0},
        "lp": {"W4T": 10_000, "USDC": 250_000},
        "trader": {"W4T": 100, "USDC": 5_000},
    }
    return Exchange(StubChain(), "treasury", "vault", users)


def test_limit_order_fill_and_fees(ex):
    ex.place_order("alice", "sell", "limit", 10, 25.0)
    result = ex.place_order("bob", "buy", "limit", 10, 25.0)
    assert result["order"]["status"] == "filled"
    assert len(ex.trades) == 1
    assert ex.available("alice", "USDC") == pytest.approx(100_249.75)
    assert ex.available("bob", "W4T") == pytest.approx(1_009.99)
    assert ex.available("treasury", "USDC") == pytest.approx(0.25)
    assert ex.available("treasury", "W4T") == pytest.approx(0.01)


def test_partial_fill_rests_in_book(ex):
    ex.place_order("alice", "sell", "limit", 10, 25.0)
    result = ex.place_order("bob", "buy", "limit", 4, 25.0)
    assert result["order"]["status"] == "filled"
    book = ex.orderbook()
    assert book["asks"][0]["qty"] == 6
    assert book["last"] == 25.0


def test_resting_order_and_cancel_refunds(ex):
    ex.place_order("alice", "buy", "limit", 5, 24.0)
    order = ex.open_orders("alice")[0]
    assert ex.available("alice", "USDC") == pytest.approx(100_000 - 120)
    ex.cancel_order(order["id"], "alice")
    assert ex.available("alice", "USDC") == pytest.approx(100_000)
    assert ex.open_orders("alice") == []


def test_price_time_priority(ex):
    ex.place_order("alice", "sell", "limit", 5, 25.0)
    ex.place_order("bob", "sell", "limit", 5, 25.0)
    ex.place_order("trader", "buy", "limit", 5, 25.0)
    assert ex.trades[0]["seller"] == "alice"


def test_insufficient_balance_and_quantity(ex):
    with pytest.raises(MarketError):
        ex.place_order("alice", "buy", "limit", 10_000, 25)
    with pytest.raises(MarketError):
        ex.place_order("alice", "sell", "limit", 10_000, 25)
    with pytest.raises(MarketError):
        ex.place_order("alice", "buy", "limit", 0, 25)


def test_market_order_consumes_liquidity(ex):
    ex.place_order("alice", "sell", "limit", 5, 25.0)
    ex.place_order("bob", "sell", "limit", 5, 26.0)
    result = ex.place_order("trader", "buy", "market", 7)
    assert result["order"]["filled"] == pytest.approx(7)
    assert len(result["trades"]) == 2
    assert result["trades"][0]["price"] == 25.0
    assert result["trades"][1]["price"] == 26.0


def test_halt_blocks_new_orders(ex):
    ex.halt("test circuit breaker", "risk")
    with pytest.raises(MarketError):
        ex.place_order("alice", "buy", "limit", 1, 20)
    ex.resume()
    assert ex.place_order("alice", "buy", "limit", 1, 20)["order"]["status"] == "open"


def test_amm_liquidity_add_remove_and_swap(ex):
    added = ex.add_liquidity("lp", 10_000, 250_000)
    assert added["shares"] > 0
    k_before = ex.pool["W4T"] * ex.pool["USDC"]
    swapped = ex.swap("trader", "USDC", 1000)
    assert swapped["out"]["amount"] > 0
    assert ex.pool["W4T"] * ex.pool["USDC"] >= k_before
    removed = ex.remove_liquidity("lp", added["shares"] / 2)
    assert removed["W4T"] > 0 and removed["USDC"] > 0


def test_portfolio_and_candles(ex):
    ex.place_order("alice", "sell", "limit", 5, 25.0)
    ex.place_order("bob", "buy", "limit", 5, 25.0)
    portfolio = ex.portfolio("alice")
    assert portfolio["value_usdc"] > 0
    candles = ex.candles()
    assert candles and {"o", "h", "l", "c", "v"}.issubset(candles[0])
    assert candles[0]["h"] >= candles[0]["l"]


def test_self_trade_is_avoided(ex):
    ex.place_order("alice", "sell", "limit", 5, 25.0)
    result = ex.place_order("alice", "buy", "limit", 5, 25.0)
    assert result["trades"] == []
    assert ex.open_orders("alice")
