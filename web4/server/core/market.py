"""Market micro-structure: a price-time priority CLOB, constant-product AMM and
an asset marketplace.  All internal accounts are off-chain ledger entries that
mirror on-chain deposits held in the exchange vault.
"""
from __future__ import annotations

import math
from typing import Optional

from . import crypto

__all__ = ["Exchange", "AssetMarketplace", "MarketError"]

FEE_RATE = 0.001  # 10 bps taker fee
AMM_FEE = 0.003   # 30 bps swap fee


class MarketError(ValueError):
    pass


class Exchange:
    def __init__(self, chain, treasury: str, vault: str, accounts: dict):
        self.chain = chain
        self.treasury = treasury
        self.vault = vault
        self.accounts: dict[str, dict] = {a: dict(b) for a, b in accounts.items()}
        self.locks: dict[str, dict] = {a: {"W4T": 0.0, "USDC": 0.0} for a in accounts}
        self.orders: dict[str, dict] = {}
        self.trades: list[dict] = []
        self.pool = {"W4T": 0.0, "USDC": 0.0, "shares": 0.0}
        self.halted = False
        self.halt_reason = ""
        self._seq = 0
        self._trade_seq = 0

    # ------------------------------------------------------------- accounting
    def _acct(self, user: str) -> dict:
        self.accounts.setdefault(user, {"W4T": 0.0, "USDC": 0.0})
        self.locks.setdefault(user, {"W4T": 0.0, "USDC": 0.0})
        return self.accounts[user]

    def _lock(self, user: str) -> dict:
        self.locks.setdefault(user, {"W4T": 0.0, "USDC": 0.0})
        return self.locks[user]

    def available(self, user: str, currency: str) -> float:
        return self._acct(user).get(currency, 0.0) - self._lock(user).get(currency, 0.0)

    def portfolio(self, user: str) -> dict:
        a = self._acct(user)
        l = self._lock(user)
        return {
            "available": {"W4T": round(a["W4T"] - l["W4T"], 6),
                          "USDC": round(a["USDC"] - l["USDC"], 6)},
            "locked": {"W4T": round(l["W4T"], 6), "USDC": round(l["USDC"], 6)},
        }

    # ------------------------------------------------------------------ AMM
    def add_liquidity(self, user: str, w4t: float, usdc: float) -> dict:
        if w4t <= 0 or usdc <= 0:
            raise MarketError("liquidity amounts must be positive")
        if self.available(user, "W4T") < w4t or self.available(user, "USDC") < usdc:
            raise MarketError("insufficient balances for liquidity")
        a = self._acct(user)
        a["W4T"] -= w4t
        a["USDC"] -= usdc
        if self.pool["shares"] == 0:
            shares = math.sqrt(w4t * usdc)
        else:
            shares = min(w4t / self.pool["W4T"], usdc / self.pool["USDC"]) * self.pool["shares"]
        self.pool["W4T"] += w4t
        self.pool["USDC"] += usdc
        self.pool["shares"] += shares
        return {"shares": round(shares, 8), "pool": self.pool_view()}

    def remove_liquidity(self, user: str, shares: float) -> dict:
        if shares <= 0 or shares > self.pool["shares"]:
            raise MarketError("invalid share amount")
        frac = shares / self.pool["shares"]
        w4t = self.pool["W4T"] * frac
        usdc = self.pool["USDC"] * frac
        self.pool["W4T"] -= w4t
        self.pool["USDC"] -= usdc
        self.pool["shares"] -= shares
        a = self._acct(user)
        a["W4T"] += w4t
        a["USDC"] += usdc
        return {"W4T": round(w4t, 8), "USDC": round(usdc, 8), "pool": self.pool_view()}

    def pool_view(self) -> dict:
        price = self.pool["USDC"] / self.pool["W4T"] if self.pool["W4T"] else 0.0
        return {
            "W4T": round(self.pool["W4T"], 4), "USDC": round(self.pool["USDC"], 4),
            "shares": round(self.pool["shares"], 6),
            "price": round(price, 6),
            "k": round(self.pool["W4T"] * self.pool["USDC"], 4),
            "fee_bps": int(AMM_FEE * 10000),
        }

    def swap(self, user: str, currency_in: str, amount: float) -> dict:
        if amount <= 0:
            raise MarketError("amount must be positive")
        if currency_in not in ("W4T", "USDC"):
            raise MarketError("currency must be W4T or USDC")
        if self.available(user, currency_in) < amount:
            raise MarketError("insufficient balance")
        a = self._acct(user)
        a[currency_in] -= amount
        in_amt = amount * (1 - AMM_FEE)
        if currency_in == "USDC":
            out = in_amt * self.pool["W4T"] / (self.pool["USDC"] + in_amt)
            self.pool["USDC"] += amount
            self.pool["W4T"] -= out
            a["W4T"] += out
            self._record_trade(self.pool_view()["price"], out, user, "amm", user, source="amm")
        else:
            out = in_amt * self.pool["USDC"] / (self.pool["W4T"] + in_amt)
            self.pool["W4T"] += amount
            self.pool["USDC"] -= out
            a["USDC"] += out
            self._record_trade(self.pool_view()["price"], amount, "amm", user, user, source="amm")
        return {"currency_in": currency_in, "amount_in": amount, "amount_out": round(out, 8),
                "pool": self.pool_view()}

    # ---------------------------------------------------------------- orders
    def place_order(self, user: str, side: str, kind: str, qty: float,
                    price: Optional[float] = None) -> dict:
        if self.halted:
            raise MarketError(f"trading halted: {self.halt_reason}")
        if side not in ("buy", "sell"):
            raise MarketError("side must be buy or sell")
        if kind not in ("limit", "market"):
            raise MarketError("order type must be limit or market")
        qty = round(float(qty), 8)
        if qty <= 0:
            raise MarketError("quantity must be positive")
        if kind == "limit":
            if price is None or price <= 0:
                raise MarketError("limit orders require a positive price")
            price = round(float(price), 8)

        self._acct(user)
        if kind == "market":
            levels = self._asks() if side == "buy" else self._bids()
            if not levels:
                raise MarketError("no liquidity for market order")
            prices_used: list[float] = []
            remaining = qty
            for order in levels:
                if order["user"] == user:
                    continue
                take = min(remaining, order["remaining"])
                if take > 0:
                    prices_used.append(order["price"])
                remaining -= take
                if remaining <= 0:
                    break
            if side == "buy":
                worst = max(prices_used) if prices_used else 0.0
                if self.available(user, "USDC") + 1e-9 < worst * qty * (1 + FEE_RATE):
                    raise MarketError("insufficient USDC for market buy")
                price = round(worst, 8) or 1e-8
            else:
                if not prices_used:
                    raise MarketError("no liquidity for market sell")
                if self.available(user, "W4T") + 1e-9 < qty:
                    raise MarketError("insufficient W4T for market sell")
                price = round(min(prices_used), 8)
        else:
            if side == "buy":
                if self.available(user, "USDC") + 1e-9 < price * qty:
                    raise MarketError("insufficient USDC")
            else:
                if self.available(user, "W4T") + 1e-9 < qty:
                    raise MarketError("insufficient W4T")

        self._seq += 1
        order = {
            "id": f"ORD-{self._seq:06d}", "user": user, "side": side, "type": kind,
            "price": price, "qty": qty, "filled": 0.0, "remaining": qty,
            "status": "open", "seq": self._seq,
            "created_at": self.chain.blocks[-1]["timestamp"] + self._seq,
        }
        if side == "buy":
            need = price * qty
            self._acct(user)["USDC"] -= need
            self._lock(user)["USDC"] += need
        else:
            self._acct(user)["W4T"] -= qty
            self._lock(user)["W4T"] += qty
        self.orders[order["id"]] = order
        traded = self._match(order)
        if order["remaining"] <= 1e-9:
            order["status"] = "filled"
        if kind == "market":
            self._refund_remaining(order)
            if order["filled"] <= 1e-9:
                order["status"] = "cancelled"
        elif order["status"] != "filled":
            order["status"] = "open" if order["filled"] <= 1e-9 else "partial"
        return {"order": order, "trades": traded,
                "prints": len(traded), "filled_qty": round(order["filled"], 8)}

    def cancel_order(self, order_id: str, user: str) -> dict:
        order = self.orders.get(order_id)
        if not order:
            raise MarketError("order not found")
        if order["user"] != user:
            raise MarketError("order does not belong to user")
        if order["status"] in ("filled", "cancelled"):
            raise MarketError("order already closed")
        order["status"] = "cancelled"
        self._refund_remaining(order)
        return order

    def _refund_remaining(self, order: dict) -> None:
        if order["side"] == "buy":
            locked = order["price"] * order["remaining"]
            self._lock(order["user"])["USDC"] = max(0.0, self._lock(order["user"])["USDC"] - locked)
            self._acct(order["user"])["USDC"] += locked
        else:
            self._lock(order["user"])["W4T"] = max(0.0, self._lock(order["user"])["W4T"] - order["remaining"])
            self._acct(order["user"])["W4T"] += order["remaining"]
        order["remaining"] = 0.0

    def _levels(self) -> list[dict]:
        return [o for o in self.orders.values()
                if o["status"] in ("open", "partial") and o["type"] == "limit"]

    def _bids(self) -> list[dict]:
        return sorted((o for o in self._levels() if o["side"] == "buy"),
                      key=lambda o: (-o["price"], o["seq"]))

    def _asks(self) -> list[dict]:
        return sorted((o for o in self._levels() if o["side"] == "sell"),
                      key=lambda o: (o["price"], o["seq"]))

    def _match(self, taker: dict) -> list[dict]:
        executed: list[dict] = []
        guard = 0
        while taker["remaining"] > 1e-9 and guard < 500:
            guard += 1
            makers = self._bids() if taker["side"] == "sell" else self._asks()
            maker = next((o for o in makers if o["user"] != taker["user"]), None)
            if maker is None:
                break
            if taker["type"] == "limit":
                if taker["side"] == "buy" and maker["price"] > taker["price"] + 1e-12:
                    break
                if taker["side"] == "sell" and maker["price"] < taker["price"] - 1e-12:
                    break
            qty = min(taker["remaining"], maker["remaining"])
            price = maker["price"]
            buyer = taker["user"] if taker["side"] == "buy" else maker["user"]
            seller = maker["user"] if taker["side"] == "buy" else taker["user"]
            self._settle(buyer, seller, price, qty, taker, maker)
            trade = self._record_trade(price, qty, buyer, seller, taker["user"])
            executed.append(trade)
            taker["filled"] = round(taker["filled"] + qty, 8)
            taker["remaining"] = round(taker["remaining"] - qty, 8)
            maker["filled"] = round(maker["filled"] + qty, 8)
            maker["remaining"] = round(maker["remaining"] - qty, 8)
            if maker["remaining"] <= 1e-9:
                maker["status"] = "filled"
        return executed

    def _settle(self, buyer, seller, price, qty, taker, maker):
        fee = round(price * qty * FEE_RATE, 8)
        cost = round(price * qty, 8)
        # buyer: release lock, pay cost+fee
        self._lock(buyer)["USDC"] = max(0.0, self._lock(buyer)["USDC"] - cost)
        self._acct(buyer)["USDC"] -= fee
        # seller: release lock, receive cost
        self._lock(seller)["W4T"] = max(0.0, self._lock(seller)["W4T"] - qty)
        self._acct(seller)["W4T"] += qty
        self._acct(buyer)["W4T"] += qty
        self._acct(seller)["USDC"] += cost
        self._acct(self.treasury)["USDC"] += fee
        # free taker-side over-lock refund handled in _refund_remaining for market

    def _record_trade(self, price, qty, buyer, seller, taker, source="orderbook") -> dict:
        self._trade_seq += 1
        trade = {
            "id": f"TRD-{self._trade_seq:06d}", "price": round(price, 6),
            "qty": round(qty, 6), "buyer": buyer, "seller": seller, "taker": taker,
            "side": "buy" if taker == buyer else "sell",
            "ts": self.chain.blocks[-1]["timestamp"] + self._trade_seq * 1000,
            "source": source,
        }
        self.trades.append(trade)
        if len(self.trades) > 4000:
            self.trades = self.trades[-3000:]
        return trade

    # ------------------------------------------------------------------ views
    def orderbook(self, depth: int = 12) -> dict:
        bids = self._bids()[:depth]
        asks = self._asks()[:depth]
        last = self.trades[-1]["price"] if self.trades else 0.0
        return {
            "last": last,
            "bids": [{"price": o["price"], "qty": round(o["remaining"], 6)} for o in bids],
            "asks": [{"price": o["price"], "qty": round(o["remaining"], 6)} for o in asks],
        }

    def recent_trades(self, limit: int = 40) -> list[dict]:
        return list(reversed(self.trades[-limit:]))

    def candles(self, limit: int = 48) -> list[dict]:
        trades = self.trades[-240:]
        if not trades:
            return []
        bucket = max(2 if len(trades) > 6 else 1, math.ceil(len(trades) / limit))
        out = []
        for i in range(0, len(trades), bucket):
            group = trades[i:i + bucket]
            prices = [t["price"] for t in group]
            out.append({
                "t": i // bucket, "o": prices[0], "h": max(prices), "l": min(prices),
                "c": prices[-1], "v": round(sum(t["qty"] for t in group), 4),
            })
        return out

    def open_orders(self, address: Optional[str] = None) -> list[dict]:
        items = [o for o in self.orders.values()
                 if o["status"] in ("open", "partial")]
        if address:
            items = [o for o in items if o["user"] == address]
        return sorted(items, key=lambda o: o["seq"], reverse=True)

    def stats(self) -> dict:
        prices = [t["price"] for t in self.trades]
        change = 0.0
        if len(prices) > 1 and prices[0]:
            change = (prices[-1] - prices[0]) / prices[0] * 100
        volume = sum(t["price"] * t["qty"] for t in self.trades)
        returns = [(prices[i] - prices[i - 1]) / prices[i - 1]
                   for i in range(1, len(prices)) if prices[i - 1]]
        volatility = 0.0
        if returns:
            mean = sum(returns) / len(returns)
            volatility = (sum((r - mean) ** 2 for r in returns) / len(returns)) ** 0.5 * 100
        return {
            "symbol": "W4T/USDC", "last": prices[-1] if prices else 0.0,
            "change_pct": round(change, 4), "volume": round(volume, 4),
            "trades": len(self.trades), "volatility": round(volatility, 6),
            "open_orders": len(self.open_orders()), "halted": self.halted,
            "halt_reason": self.halt_reason, "pool": self.pool_view(),
        }

    def halt(self, reason: str, by: str = "operator") -> None:
        self.halted = True
        self.halt_reason = reason

    def resume(self, by: str = "operator") -> None:
        self.halted = False
        self.halt_reason = ""


class AssetMarketplace:
    def __init__(self, assets, chain):
        self.assets = assets
        self.chain = chain
        self.listings: dict[str, dict] = {}
        self._seq = 0
        self._sales = 0

    def list(self, asset_id: str, seller: dict, price: float) -> dict:
        asset = self.assets.assets.get(asset_id)
        if not asset:
            raise MarketError("asset not found")
        if asset["owner"] != seller["address"]:
            raise MarketError("seller does not own the asset")
        self._seq += 1
        listing_id = f"LST-{self._seq:05d}"
        listing = {
            "id": listing_id, "asset": asset_id, "asset_name": asset["name"],
            "seller": seller["address"], "price": round(float(price), 4),
            "status": "open",
        }
        self.listings[listing_id] = listing
        return listing

    def buy(self, listing_id: str, buyer: dict, seller: dict, buyer_label: str = "collector") -> dict:
        listing = self.listings.get(listing_id)
        if not listing or listing["status"] != "open":
            raise MarketError("listing not found")
        asset = self.assets.transfer(listing["asset"], seller, buyer, listing["price"])
        listing["status"] = "sold"
        listing["buyer"] = buyer["address"]
        self._sales += 1
        return {"listing": listing, "asset": asset}

    def all_listings(self) -> list[dict]:
        return [l for l in self.listings.values()]

    def stats(self) -> dict:
        return {"open": sum(1 for l in self.listings.values() if l["status"] == "open"),
                "sold": self._sales, "total": len(self.listings)}
