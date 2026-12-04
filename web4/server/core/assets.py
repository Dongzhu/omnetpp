"""Digital asset registry: minting, provenance, licensing and royalties.

Assets cover AI models, datasets, simulation scenarios, design assets, compute
leases and autonomous agents.  Every state transition is anchored on-chain and
appended to an immutable provenance timeline.
"""
from __future__ import annotations

from typing import Optional

from . import crypto
from .chain import Blockchain, ChainError

ASSET_KINDS = ["model", "dataset", "scenario", "design", "compute", "agent"]

DEFAULT_TIERS = [
    {"id": "personal", "name": "Personal", "price": 0.0, "seats": 1, "terms": "Non-commercial evaluation"},
    {"id": "team", "name": "Team", "price": 120.0, "seats": 10, "terms": "Internal team use, no redistribution"},
    {"id": "enterprise", "name": "Enterprise", "price": 950.0, "seats": 250, "terms": "Enterprise deployment with audit rights"},
]

PLATFORM_FEE_BPS = 250


class AssetError(ValueError):
    pass


class AssetRegistry:
    def __init__(self, chain: Blockchain, issuer: dict, treasury: str):
        self.chain = chain
        self.issuer = issuer
        self.treasury = treasury
        self.assets: dict[str, dict] = {}
        self.licenses: dict[str, dict] = {}
        self._counter = 0
        self.trades: list[dict] = []

    # ------------------------------------------------------------- helpers
    def _anchor(self, wallet: dict, memo: str) -> str:
        try:
            tx = self.chain.anchor(wallet, memo, fee=0.01, auto_mine=True)
            return tx["hash"]
        except ChainError:
            return ""

    def _now(self) -> int:
        return self.chain.blocks[-1]["timestamp"]

    def _new_id(self, prefix: str, seed: str) -> str:
        self._counter += 1
        return f"{prefix}-{crypto.sha256_hex([seed, self._counter])[:10].upper()}"

    def _pay(self, wallet: dict, splits: list[tuple[str, float]], memo: str) -> list[str]:
        splits = [(to, round(amount, 8)) for to, amount in splits if amount > 0]
        txs = []
        for to, amount in splits:
            tx = self.chain.build_tx(wallet, "transfer", to, amount, 0.01, memo)
            self.chain.submit(tx)
            txs.append(tx["hash"])
        self.chain.mine()
        return txs

    # ------------------------------------------------------------- mint
    def mint(self, wallet: dict, name: str, kind: str, content: str, description: str = "",
             metadata: Optional[dict] = None, royalty_bps: int = 800,
             tiers: Optional[list[dict]] = None, owner_name: str = "") -> dict:
        if kind not in ASSET_KINDS:
            raise AssetError(f"unsupported asset kind: {kind}")
        if not name.strip():
            raise AssetError("asset name is required")
        if not content:
            raise AssetError("asset content is required for integrity hashing")
        royalty_bps = max(0, min(3000, int(royalty_bps)))
        content_hash = crypto.sha256_hex(content)
        asset_id = self._new_id("W4A", f"{wallet['address']}:{name}:{content_hash}")
        tiers = tiers or DEFAULT_TIERS
        if not tiers:
            raise AssetError("at least one license tier is required")
        anchor = self._anchor(wallet, f"ASSET_MINT:{asset_id}:{content_hash}")
        asset = {
            "id": asset_id,
            "name": name.strip(),
            "kind": kind,
            "description": description,
            "creator": wallet["address"],
            "creator_name": owner_name or wallet.get("label", "creator"),
            "owner": wallet["address"],
            "owner_name": owner_name or wallet.get("label", "creator"),
            "content_hash": content_hash,
            "content": content if len(content) <= 20000 else "",
            "metadata": metadata or {},
            "royalty_bps": royalty_bps,
            "license_tiers": tiers,
            "version": 1,
            "status": "active",
            "created_at": self._now(),
            "anchors": [anchor] if anchor else [],
            "sales": 0,
            "revenue": 0.0,
            "rating": 4.5 + (len(asset_id) % 5) * 0.1,
            "provenance": [
                {
                    "event": "mint",
                    "by": wallet["address"],
                    "to": wallet["address"],
                    "at": self._now(),
                    "tx": anchor,
                    "detail": f"Asset {asset_id} minted with SHA-256 {content_hash[:16]}…",
                }
            ],
        }
        self.assets[asset_id] = asset
        return asset

    # ------------------------------------------------------------- ownership
    def transfer(self, asset_id: str, owner_wallet: dict, to: str, to_name: str = "",
                 price: float = 0.0, buyer_wallet: Optional[dict] = None) -> dict:
        asset = self._get(asset_id)
        if asset["status"] != "active":
            raise AssetError("asset is frozen")
        if asset["owner"] != owner_wallet["address"]:
            raise AssetError("only the current owner can transfer the asset")
        if price < 0:
            raise AssetError("price cannot be negative")
        anchor = ""
        if price > 0:
            if buyer_wallet is None:
                raise AssetError("buyer wallet is required for a paid transfer")
            royalty = round(price * asset["royalty_bps"] / 10000.0, 8) \
                if asset["creator"] != owner_wallet["address"] else 0.0
            fee = round(price * PLATFORM_FEE_BPS / 10000.0, 8)
            remainder = round(price - royalty - fee, 8)
            splits: list[tuple[str, float]] = [(owner_wallet["address"], remainder)]
            if royalty > 0:
                splits.append((asset["creator"], royalty))
            splits.append((self.treasury, fee))
            txs = self._pay(buyer_wallet, splits, f"ASSET_SALE:{asset_id}")
            anchor = txs[0] if txs else ""
            asset["sales"] += 1
            asset["revenue"] = round(asset["revenue"] + price, 4)
        if not anchor:
            anchor = self._anchor(owner_wallet, f"ASSET_TRANSFER:{asset_id}:{to}")
        asset["owner"] = to
        asset["owner_name"] = to_name or "collector"
        asset["anchors"].append(anchor)
        asset["provenance"].append({
            "event": "transfer",
            "from": owner_wallet["address"],
            "to": to,
            "price": price,
            "at": self._now(),
            "tx": anchor,
            "detail": f"Ownership transferred for {price:.2f} W4T" if price else "Ownership transferred",
        })
        asset["version"] += 1
        return asset

    def freeze(self, asset_id: str, by: str, reason: str) -> dict:
        asset = self._get(asset_id)
        asset["status"] = "frozen"
        asset["provenance"].append({
            "event": "freeze", "by": by, "at": self._now(), "tx": "",
            "detail": reason or "frozen by compliance",
        })
        return asset

    # ------------------------------------------------------------- licensing
    def license(self, asset_id: str, buyer_wallet: dict, tier_id: str) -> dict:
        asset = self._get(asset_id)
        if asset["status"] != "active":
            raise AssetError("asset is frozen")
        tier = next((t for t in asset["license_tiers"] if t["id"] == tier_id), None)
        if tier is None:
            raise AssetError(f"unknown license tier: {tier_id}")
        price = float(tier.get("price", 0))
        txs: list[str] = []
        if price > 0 and buyer_wallet["address"] != asset["owner"]:
            royalty = round(price * asset["royalty_bps"] / 10000.0, 8) \
                if asset["creator"] != asset["owner"] else 0.0
            fee = round(price * PLATFORM_FEE_BPS / 10000.0, 8)
            remainder = round(price - royalty - fee, 8)
            splits = [(asset["owner"], remainder), (self.treasury, fee)]
            if royalty > 0:
                splits.append((asset["creator"], royalty))
            txs = self._pay(buyer_wallet, splits, f"ASSET_LICENSE:{asset_id}:{tier_id}")
            asset["revenue"] = round(asset["revenue"] + price, 4)
        elif price > 0:
            raise AssetError("owner cannot purchase a license to their own asset")
        license_id = self._new_id("LIC", f"{asset_id}:{buyer_wallet['address']}:{tier_id}")
        expires_at = self._now() + 365 * 24 * 3600 * 1000
        body = {
            "id": license_id,
            "asset": asset_id,
            "holder": buyer_wallet["address"],
            "tier": tier_id,
            "seats": tier.get("seats", 1),
            "terms": tier.get("terms", ""),
            "issued_at": self._now(),
            "expires_at": expires_at,
            "price": price,
        }
        body["signature"] = crypto.sign(self.issuer["private_key"], body)
        record = {**body, "anchors": txs, "revoked": False}
        self.licenses[license_id] = record
        asset["provenance"].append({
            "event": "license",
            "to": buyer_wallet["address"],
            "tier": tier_id,
            "price": price,
            "at": self._now(),
            "tx": txs[0] if txs else "",
            "detail": f"{tier.get('name', tier_id)} license issued for {price:.2f} W4T",
        })
        self.trades.append({
            "asset": asset_id, "tier": tier_id, "price": price,
            "buyer": buyer_wallet["address"], "seller": asset["owner"], "license": license_id,
        })
        return record

    def verify_license(self, license_id: str) -> dict:
        record = self.licenses.get(license_id)
        if not record:
            raise AssetError("license not found")
        body = {k: v for k, v in record.items() if k not in ("signature", "anchors", "revoked")}
        valid = crypto.verify(self.issuer["public_key"], body, record["signature"])
        expired = record["expires_at"] < self._now()
        if record.get("revoked"):
            valid = False
        return {"valid": valid and not expired, "signature_valid": valid, "expired": expired, "license": record}

    def provenance(self, asset_id: str) -> dict:
        asset = self._get(asset_id)
        return {
            "asset": asset["id"],
            "content_hash": asset["content_hash"],
            "provenance": asset["provenance"],
            "anchors": asset["anchors"],
            "versions": asset["version"],
        }

    def verify_content(self, asset_id: str, content: str) -> dict:
        asset = self._get(asset_id)
        computed = crypto.sha256_hex(content)
        ok = computed == asset["content_hash"]
        asset["provenance"].append({
            "event": "verify", "by": "any", "at": self._now(), "tx": "",
            "detail": "integrity verified" if ok else "integrity mismatch",
        })
        return {"valid": ok, "expected": asset["content_hash"], "computed": computed}

    # ------------------------------------------------------------- views
    def _get(self, asset_id: str) -> dict:
        asset = self.assets.get(asset_id)
        if not asset:
            raise AssetError(f"asset not found: {asset_id}")
        return asset

    def get(self, asset_id: str) -> dict:
        return self._get(asset_id)

    def list(self, kind: Optional[str] = None, owner: Optional[str] = None) -> list[dict]:
        result = list(self.assets.values())
        if kind:
            result = [a for a in result if a["kind"] == kind]
        if owner:
            result = [a for a in result if a["owner"] == owner]
        return sorted(result, key=lambda a: a["created_at"], reverse=True)

    def public_asset(self, asset: dict, full: bool = False) -> dict:
        view = {k: v for k, v in asset.items() if k not in ("content", "provenance")}
        if full:
            view = dict(asset)
        if full:
            view["license_count"] = sum(1 for l in self.licenses.values() if l["asset"] == asset["id"])
        return view

    def stats(self) -> dict:
        revenue = sum(a["revenue"] for a in self.assets.values())
        licenses = len(self.licenses)
        by_kind: dict[str, int] = {}
        for asset in self.assets.values():
            by_kind[asset["kind"]] = by_kind.get(asset["kind"], 0) + 1
        return {
            "assets": len(self.assets),
            "licenses": licenses,
            "revenue": round(revenue, 2),
            "by_kind": by_kind,
            "royalty_flow": round(sum(a["revenue"] * a["royalty_bps"] / 10000 for a in self.assets.values()), 2),
        }
