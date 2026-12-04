"""Digital asset marketplace and a W4T/USDC token exchange.

The exchange is a central-limit order book with price-time priority, partial
fills, maker/taker fees, portfolio accounting and a constant-product AMM.  It
is the economic heart of the Web 4.0 lab.
"""
from __future__ import annotations

import math
from typing import Optional

from .assets import AssetError, AssetRegistry
from .chain import Blockchain, ChainError

FEE_RATE = 0.001
SYMBOL = "W4T/USDC"


class MarketError(ValueError):
    pass


class AssetMarketplace:
    def __init__(self, registry: AssetRegistry, chain: Blockchain):
        self.registry = registry
        self.chain = chain
        self.listings: dict[str, dict] = {}
        self._seq = 0

    def list_asset(self, asset_id: str, seller_wallet: dict, price: float,
                   tier_id: str = "personal", title: str = "") -> dict:
        asset = self.registry.get(asset_id)
        if asset["owner"] != seller_wallet["address"]:
            raise MarketError("seller does not own the asset")
        if asset["status"] != "active":
            raise MarketError("asset is frozen")
        if price <= 0:
            raise MarketError("price must be positive")
        self._seq += 1
        listing = {
            "id": f"LST-{self._seq:04d}",
            "asset": asset_id,
            "title": title or asset["name"],
            "seller": seller_wallet["address"],
            "seller_name": asset["owner_name"],
            "price": round(float(price), 4),
            "tier": tier_id,
            "status": "open",
            "created_at": self.chain.blocks[-1]["timestamp"],
            "buyer": None,
        }
        self.listings[listing["id"]] = listing
        return listing

    def buy(self, listing_id: str, buyer_wallet: dict, seller_wallet: dict,
            buyer_name: str = "") -> dict:
        listing = self.listings.get(listing_id)
        if not listing:
            raise MarketError("listing not found")
        if listing["status"] != "open":
            raise MarketError("listing is not open")
        asset = self.registry.get(listing["asset"])
        if asset["owner"] != listing["seller"]:
            listing["status"] = "stale"
            raise MarketError("seller no longer owns the asset")
        if buyer_wallet["address"] == listing["seller"]:
            raise MarketError("cannot buy your own listing")
        price = listing["price"]
        available = self.chain.balance(buyer_wallet["address"]) - self.chain.pending_out(buyer_wallet["address"])
        if available + 1e-9 < price + 0.03:
            raise MarketError(f"insufficient balance: need {price + 0.03:.2f} W4T")
        updated = self.registry.transfer(
            listing["asset"], seller_wallet, buyer_wallet["address"], buyer_name,
            price=price, buyer_wallet=buyer_wallet,
        )
        listing["status"] = "sold"
        listing["buyer"] = buyer_wallet["address"]
        listing["sold_at"] = self.chain.blocks[-1]["timestamp"]
        return {"listing": listing, "asset": updated, "price": price}

    def cancel(self, listing_id: str, seller: str) -> dict:
        listing = self.listings.get(listing_id)
        if not listing:
            raise MarketError("listing not found")
        if listing["seller"] != seller:
            raise MarketError("not your listing")
        if listing["status"] != "open":
            raise MarketError("listing is not open")
        listing["status"] = "cancelled"
        return listing

    def open_listings(self) -> list[dict]:
        return [l for l in self.listings.values() if l["status"] == "open"]

    def all_listings(self) -> list[dict]:
        return sorted(self.listings.values(), key=lambda l: l["created_at"], reverse=True)

    def stats(self) -> dict:
        sold = [l for l in self.listings.values() if l["status"] == "sold"]
        return {
            "open": len([l for l in self.listings.values() if l["status"] == "open"]),
            "sold": len(sold),
            "gmv": round(sum(l["price"] for l in sold), 2),
        }


class Exchange:
    def __init__(self, chain: Blockchain, treasury: str, vault_address: str,
                 initial_accounts: Optional[dict] = None):
        self.chain = chain
        self.treasury = treasury
        self.vault_address = vault_address
        self.accounts: dict[str, dict] = {}
        self.locked: dict[str, dict] = {}
        self.orders: dict[str, dict] = {}
        self.trades: list[dict] = []
        self.pool = {"W4T": 0.0, "USDC": 0.0, "shares": 0.0, "holders": {}}
        self.halted = False
        self.halt_reason = ""
        self.halted_by = ""
        self._seq = 0
        self._trade_seq = 0
        for user, balances in (initial_accounts or {}).items():
            self._acct(user)
            for currency in ("W4T", "USDC"):
                self.accounts[user][currency] = float(balances.get(currency, 0.0))

    # ------------------------------------------------------------- accounts
    def _acct(self, user: str) -> dict:
        if user not in self.accounts:
            self.accounts[user] = {"W4T": 0.0, "USDC": 0.0}
            self.locked[user] = {"W4T": 0.0, "USDC": 0.0}
        return self.accounts[user]

    def _lock(self, user: str) -> dict:
        self._acct(user)
        return self.locked[user]

    def available(self, user: str, currency: str) -> float:
        return round(self._acct(user).get(currency, 0.0), 8)

    def credit(self, user: str, currency: str, amount: float) -> None:
        if currency not in ("W4T", "USDC"):
            raise MarketError("unsupported currency")
        if amount <= 0:
            raise MarketError("amount must be positive")
        self._acct(user)[currency] = round(self._acct(user)[currency] + amount, 8)

    def debit(self, user: str, currency: str, amount: float) -> None:
        if amount <= 0:
            raise MarketError("amount must be positive")
        if self.available(user, currency) + 1e-9 < amount:
            raise MarketError("insufficient exchange balance")
        self._acct(user)[currency] = round(self._acct(user)[currency] - amount, 8)

    def portfolio(self, user: str) -> dict:
        acct = self._acct(user)
        lock = self._lock(user)
        price = self.last_price
        w4t_value = (acct["W4T"] + lock["W4T"]) * price
        usdc_value = acct["USDC"] + lock["USDC"]
        return {
            "user": user,
            "available": dict(acct),
            "locked": dict(lock),
            "value_usdc": round(w4t_value + usdc_value, 2),
            "w4t_value": round(w4t_value, 2),
            "price": price,
            "lp_shares": self.pool["holders"].get(user, 0.0),
        }

    # ------------------------------------------------------------- market data
    @property
    def last_price(self) -> float:
        if self.trades:
            return round(self.trades[-1]["price"], 6)
        if self.pool["W4T"] > 0:
            return round(self.pool["USDC"] / self.pool["W4T"], 6)
        return 0.0

    def _record_trade(self, price: float, qty: float, buyer: str, seller: str,
                      taker: str, source: str = "orderbook") -> dict:
        self._trade_seq += 1
        trade = {
            "id": f"TRD-{self._trade_seq:06d}",
            "price": round(price, 6),
            "qty": round(qty, 6),
            "buyer": buyer,
            "seller": seller,
            "taker": taker,
            "side": "buy" if taker == buyer else "sell",
            "ts": self.chain.blocks[-1]["timestamp"] + self._trade_seq * 1000,
            "source": source,
        }
        self.trades.append(trade)
        if len(self.trades) > 4000:
            self.trades = self.trades[-3000:]
        return trade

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
                "t": i // bucket,
                "o": prices[0],
                "h": max(prices),
                "l": min(prices),
                "c": prices[-1],
                "v": round(sum(t["qty"] for t in group), 4),
            })
        return out

    def stats(self) -> dict:
        prices = [t["price"] for t in self.trades]
        change = 0.0
        if len(prices) > 1 and prices[0]:
            change = (prices[-1] - prices[0]) / prices[0] * 100
        volume = sum(t["price"] * t["qty"] for t in self.trades)
        returns = [
            (prices[i] - prices[i - 1]) / prices[i - 1]
            for i in range(1, len(prices)) if prices[i - 1]
        ]
        volatility = 0.0
        if returns:
            mean = sum(returns) / len(returns)
            volatility = math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns)) * 100
        orders = [o for o in self.orders.values() if o["status"] in ("open", "partial")]
        return {
            "symbol": SYMBOL,
            "last": self.last_price,
            "change_pct": round(change, 3),
            "volume": round(volume, 2),
            "trades": len(self.trades),
            "volatility": round(volatility, 4),
            "open_orders": len(orders),
            "halted": self.halted,
            "halt_reason": self.halt_reason,
            "pool": {
                "W4T": round(self.pool["W4T"], 4),
                "USDC": round(self.pool["USDC"], 4),
                "shares": round(self.pool["shares"], 4),
                "k": round(self.pool["W4T"] * self.pool["USDC"], 2),
            },
        }

    # ------------------------------------------------------------- orders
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
            if side == "sell" and not prices_used:
                raise MarketError("no liquidity for market sell")
            else:
                if self.available(user, "W4T") + 1e-9 < qty:
                    raise MarketError("insufficient W4T for market sell")
        else:
            if side == "buy":
                need = price * qty
                if self.available(user, "USDC") + 1e-9 < need:
                    raise MarketError("insufficient USDC")
            else:
                if self.available(user, "W4T") + 1e-9 < qty:
                    raise MarketError("insufficient W4T")

        self._seq += 1
        order = {
            "id": f"ORD-{self._seq:06d}",
            "user": user,
            "side": side,
            "type": kind,
            "price": price,
            "qty": qty,
            "filled": 0.0,
            "remaining": qty,
            "status": "open",
            "seq": self._seq,
            "created_at": self.chain.blocks[-1]["timestamp"] + self._seq,
        }
        if side == "buy":
            need = price * qty
            self._acct(user)["USDC"] = round(self._acct(user)["USDC"] - need, 8)
            self._lock(user)["USDC"] = round(self._lock(user)["USDC"] + need, 8)
        else:
            self._acct(user)["W4T"] = round(self._acct(user)["W4T"] - qty, 8)
            self._lock(user)["W4T"] = round(self._lock(user)["W4T"] + qty, 8)
        self.orders[order["id"]] = order
        traded = self._match(order)
        if order["remaining"] <= 1e-9 and order["status"] != "filled":
            order["status"] = "filled"
        if kind == "market":
            self._refund_remaining(order)
            if order["filled"] <= 1e-9:
                order["status"] = "cancelled"
        elif order["status"] not in ("filled", "cancelled"):
            order["status"] = "open" if order["filled"] <= 1e-9 else "partial"
        return {"order": order, "trades": traded}

    def _levels(self) -> list[dict]:
        return [o for o in self.orders.values() if o["status"] in ("open", "partial") and o["type"] == "limit"]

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
            self._record_trade(price, qty, buyer, seller, taker["user"])
            executed.append(self.trades[-1])
            taker["filled"] = round(taker["filled"] + qty, 8)
            taker["remaining"] = round(taker["remaining"] - qty, 8)
            maker["filled"] = round(maker["filled"] + qty, 8)
            maker["remaining"] = round(maker["remaining"] - qty, 8)
            if maker["remaining"] <= 1e-9:
                maker["status"] = "filled"
            else:
                maker["status"] = "partial"
            if taker["remaining"] <= 1e-9:
                taker["status"] = "filled"
        return executed

    def _settle(self, buyer: str, seller: str, price: float, qty: float,
                taker: dict, maker: dict) -> None:
        quote = price * qty
        base_fee = qty * FEE_RATE
        quote_fee = quote * FEE_RATE
        # Buyer: release price difference for this fill, then move locked quote.
        buyer_order = taker if taker["user"] == buyer else maker
        locked_price = buyer_order["price"]
        diff = max(0.0, (locked_price - price) * qty)
        self._lock(buyer)["USDC"] = round(self._lock(buyer)["USDC"] - locked_price * qty + diff, 8)
        self._acct(buyer)["USDC"] = round(self._acct(buyer)["USDC"] + diff, 8)
        self._acct(buyer)["W4T"] = round(self._acct(buyer)["W4T"] + qty - base_fee, 8)
        # Seller: move locked base.
        self._lock(seller)["W4T"] = round(self._lock(seller)["W4T"] - qty, 8)
        self._acct(seller)["USDC"] = round(self._acct(seller)["USDC"] + quote - quote_fee, 8)
        # Fees to treasury.
        self._acct(self.treasury)["W4T"] = round(self._acct(self.treasury)["W4T"] + base_fee, 8)
        self._acct(self.treasury)["USDC"] = round(self._acct(self.treasury)["USDC"] + quote_fee, 8)

    def _refund_remaining(self, order: dict) -> None:
        remaining = order["remaining"]
        if remaining <= 1e-9:
            return
        if order["side"] == "buy":
            amount = order["price"] * remaining
            self._lock(order["user"])["USDC"] = round(self._lock(order["user"])["USDC"] - amount, 8)
            self._acct(order["user"])["USDC"] = round(self._acct(order["user"])["USDC"] + amount, 8)
        else:
            self._lock(order["user"])["W4T"] = round(self._lock(order["user"])["W4T"] - remaining, 8)
            self._acct(order["user"])["W4T"] = round(self._acct(order["user"])["W4T"] + remaining, 8)
        order["remaining"] = 0.0

    def cancel_order(self, order_id: str, user: str) -> dict:
        order = self.orders.get(order_id)
        if not order:
            raise MarketError("order not found")
        if order["user"] != user:
            raise MarketError("not your order")
        if order["status"] not in ("open", "partial"):
            raise MarketError("order is not open")
        self._refund_remaining(order)
        order["status"] = "cancelled"
        return order

    def orderbook(self, depth: int = 12) -> dict:
        bids: dict[float, float] = {}
        asks: dict[float, float] = {}
        for order in self._bids():
            bids[order["price"]] = round(bids.get(order["price"], 0.0) + order["remaining"], 8)
        for order in self._asks():
            asks[order["price"]] = round(asks.get(order["price"], 0.0) + order["remaining"], 8)
        bid_levels = [{"price": p, "qty": q} for p, q in sorted(bids.items(), reverse=True)[:depth]]
        ask_levels = [{"price": p, "qty": q} for p, q in sorted(asks.items())[:depth]]
        return {"symbol": SYMBOL, "bids": bid_levels, "asks": ask_levels, "last": self.last_price}

    def open_orders(self, user: Optional[str] = None) -> list[dict]:
        orders = [o for o in self.orders.values() if o["status"] in ("open", "partial")]
        if user:
            orders = [o for o in orders if o["user"] == user]
        return sorted(orders, key=lambda o: o["created_at"], reverse=True)

    def recent_trades(self, limit: int = 40) -> list[dict]:
        return list(reversed(self.trades[-limit:]))

    # ------------------------------------------------------------- AMM
    def add_liquidity(self, user: str, w4t: float, usdc: float) -> dict:
        if w4t <= 0 or usdc <= 0:
            raise MarketError("both amounts must be positive")
        if self.available(user, "W4T") + 1e-9 < w4t or self.available(user, "USDC") + 1e-9 < usdc:
            raise MarketError("insufficient balances")
        if self.pool["shares"] <= 0:
            shares = math.sqrt(w4t * usdc)
        else:
            shares = min(w4t / self.pool["W4T"], usdc / self.pool["USDC"]) * self.pool["shares"]
        if shares <= 0:
            raise MarketError("liquidity too small")
        self._acct(user)["W4T"] = round(self._acct(user)["W4T"] - w4t, 8)
        self._acct(user)["USDC"] = round(self._acct(user)["USDC"] - usdc, 8)
        self.pool["W4T"] = round(self.pool["W4T"] + w4t, 8)
        self.pool["USDC"] = round(self.pool["USDC"] + usdc, 8)
        self.pool["shares"] = round(self.pool["shares"] + shares, 8)
        self.pool["holders"][user] = round(self.pool["holders"].get(user, 0.0) + shares, 8)
        return {"shares": round(shares, 8), "pool": self.pool_view()}

    def remove_liquidity(self, user: str, shares: float) -> dict:
        held = self.pool["holders"].get(user, 0.0)
        if shares <= 0 or shares > held + 1e-9:
            raise MarketError("invalid share amount")
        ratio = shares / self.pool["shares"]
        w4t = self.pool["W4T"] * ratio
        usdc = self.pool["USDC"] * ratio
        self.pool["W4T"] = round(self.pool["W4T"] - w4t, 8)
        self.pool["USDC"] = round(self.pool["USDC"] - usdc, 8)
        self.pool["shares"] = round(self.pool["shares"] - shares, 8)
        self.pool["holders"][user] = round(held - shares, 8)
        self._acct(user)["W4T"] = round(self._acct(user)["W4T"] + w4t, 8)
        self._acct(user)["USDC"] = round(self._acct(user)["USDC"] + usdc, 8)
        return {"W4T": round(w4t, 8), "USDC": round(usdc, 8), "pool": self.pool_view()}

    def pool_view(self) -> dict:
        price = self.pool["USDC"] / self.pool["W4T"] if self.pool["W4T"] else 0.0
        return {
            "W4T": round(self.pool["W4T"], 4),
            "USDC": round(self.pool["USDC"], 4),
            "shares": round(self.pool["shares"], 6),
            "price": round(price, 6),
            "k": round(self.pool["W4T"] * self.pool["USDC"], 2),
            "holders": len(self.pool["holders"]),
        }

    def swap(self, user: str, currency_in: str, amount: float) -> dict:
        if currency_in not in ("W4T", "USDC"):
            raise MarketError("unsupported currency")
        if amount <= 0:
            raise MarketError("amount must be positive")
        if self.available(user, currency_in) + 1e-9 < amount:
            raise MarketError(f"insufficient {currency_in}")
        if self.pool["W4T"] <= 0 or self.pool["USDC"] <= 0:
            raise MarketError("pool is empty")
        amount_after_fee = amount * (1 - 0.003)
        if currency_in == "W4T":
            out = self.pool["USDC"] * amount_after_fee / (self.pool["W4T"] + amount_after_fee)
            self.pool["W4T"] = round(self.pool["W4T"] + amount, 8)
            self.pool["USDC"] = round(self.pool["USDC"] - out, 8)
            out_currency = "USDC"
            self._acct(user)["W4T"] = round(self._acct(user)["W4T"] - amount, 8)
            self._acct(user)["USDC"] = round(self._acct(user)["USDC"] + out, 8)
        else:
            out = self.pool["W4T"] * amount_after_fee / (self.pool["USDC"] + amount_after_fee)
            self.pool["USDC"] = round(self.pool["USDC"] + amount, 8)
            self.pool["W4T"] = round(self.pool["W4T"] - out, 8)
            out_currency = "W4T"
            self._acct(user)["USDC"] = round(self._acct(user)["USDC"] - amount, 8)
            self._acct(user)["W4T"] = round(self._acct(user)["W4T"] + out, 8)
        fee = amount * 0.003
        self._acct(self.treasury)[currency_in] = round(self._acct(self.treasury).get(currency_in, 0.0) + fee, 8)
        price = (amount / out) if out else 0.0
        trade = self._record_trade(price, out, user if currency_in == "USDC" else "amm",
                                   "amm" if currency_in == "USDC" else user, user, source="amm")
        return {
            "in": {"currency": currency_in, "amount": round(amount, 8)},
            "out": {"currency": out_currency, "amount": round(out, 8)},
            "price": round(price, 6),
            "trade": trade,
            "pool": self.pool_view(),
        }

    # ------------------------------------------------------------- risk
    def halt(self, reason: str, by: str = "risk-agent") -> dict:
        self.halted = True
        self.halt_reason = reason
        self.halted_by = by
        return self.stats()

    def resume(self, by: str = "risk-agent") -> dict:
        self.halted = False
        self.halt_reason = ""
        self.halted_by = by
        return self.stats()
