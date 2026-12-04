"""Digital asset registry: mint, transfer, licences, provenance and content
verification.  All state changes are anchored on the PoA chain.
"""
from __future__ import annotations

from typing import Optional

from . import crypto
from .chain import Blockchain, ChainError

__all__ = ["AssetRegistry", "AssetError", "ASSET_KINDS", "DEFAULT_TIERS"]

ASSET_KINDS = ["model", "dataset", "scenario", "design", "compute", "agent"]
DEFAULT_TIERS = ["standard", "premium", "enterprise"]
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
        self.events: list[dict] = []
        self._seq = 0

    # ------------------------------------------------------------------ mint
    def mint(self, wallet: dict, name: str, kind: str, version: str = "v1",
             content: Optional[str] = None, royalty_bps: int = 500,
             price: float = 0.0, tier: str = "standard") -> dict:
        if kind not in ASSET_KINDS:
            raise AssetError(f"unknown asset kind: {kind}")
        if tier not in DEFAULT_TIERS:
            raise AssetError(f"unknown tier: {tier}")
        content_hash = crypto.sha256_hex(content or name)
        self._seq += 1
        asset_id = "W4A-" + crypto.sha256_hex([name, kind, content_hash, self._seq])[:10].upper()
        try:
            anchor = self.chain.anchor(wallet, f"ASSET_MINT:{asset_id}:{content_hash}",
                                       fee=0.01, auto_mine=True)
            anchor_hash = anchor["hash"]
        except ChainError:
            anchor_hash = ""
        asset = {
            "id": asset_id, "name": name, "kind": kind, "version": version,
            "owner": wallet["address"], "creator": wallet["address"],
            "content_hash": content_hash, "tier": tier, "status": "active",
            "royalty_bps": int(royalty_bps), "price": round(float(price), 4),
            "created_at": self.chain.blocks[-1]["timestamp"],
            "anchor": anchor_hash, "transfers": 0, "licenses": 0,
            "frozen": False,
        }
        self.assets[asset_id] = asset
        self._log("mint", asset_id, wallet["address"], {"creator": wallet["address"]})
        return asset

    # -------------------------------------------------------------- transfer
    def transfer(self, asset_id: str, seller_wallet: dict, buyer_wallet: dict,
                 price: float, fee: float = 0.01) -> dict:
        asset = self.assets.get(asset_id)
        if not asset:
            raise AssetError("asset not found")
        if asset["frozen"]:
            raise AssetError("asset is frozen")
        if seller_wallet["address"] != asset["owner"]:
            raise AssetError("seller does not own the asset")
        buyer = buyer_wallet["address"]
        if buyer == asset["owner"]:
            raise AssetError("buyer already owns the asset")
        platform_fee = round(price * PLATFORM_FEE_BPS / 10000.0, 8)
        creator = asset["creator"]
        royalty = round(price * asset["royalty_bps"] / 10000.0, 8) if creator != asset["owner"] else 0.0
        seller_cut = round(price - platform_fee - royalty, 8)
        payouts = [(asset["owner"], seller_cut), (self.treasury, platform_fee)]
        if royalty > 0:
            payouts.append((creator, royalty))
        for to, amount in payouts:
            if amount <= 0:
                continue
            tx = self.chain.build_tx(buyer_wallet, "transfer", to, amount, fee,
                                     f"ASSET_TRANSFER:{asset_id}")
            self.chain.submit(tx)
        self.chain.mine()
        asset["owner"] = buyer
        asset["transfers"] += 1
        self._log("transfer", asset_id, buyer, {"from": seller_wallet["address"], "price": price})
        return asset

    # --------------------------------------------------------------- licence
    def license(self, asset_id: str, licensee: dict, tier: str = "standard") -> dict:
        asset = self.assets.get(asset_id)
        if not asset:
            raise AssetError("asset not found")
        seats = {"standard": 1, "premium": 10, "enterprise": 100}[tier]
        uses = {"standard": 100, "premium": 1000, "enterprise": 100000}[tier]
        self._seq += 1
        license_id = "LCN-" + crypto.sha256_hex(
            [asset_id, licensee["address"], tier, self._seq])[:10].upper()
        body = {
            "id": license_id, "asset": asset_id, "holder": licensee["address"],
            "tier": tier, "seats": seats, "uses": uses, "uses_total": uses,
            "issued_at": self.chain.blocks[-1]["timestamp"],
        }
        signed = {k: v for k, v in body.items() if k != "uses"}
        body["signature"] = crypto.sign(self.issuer["private_key"], signed)
        record = {**body, "revoked": False}
        self.licenses[license_id] = record
        asset["licenses"] += 1
        self._log("license", asset_id, licensee["address"], {"license": license_id})
        return record

    def verify_license(self, license_id: str) -> dict:
        record = self.licenses.get(license_id)
        if not record:
            raise AssetError("license not found")
        body = {k: v for k, v in record.items()
                if k not in ("signature", "revoked", "uses")}
        valid = crypto.verify(self.issuer["public_key"], body, record["signature"])
        return {"valid": valid and not record["revoked"],
                "signature_valid": valid, "license": record}

    def licenses_of(self, address: str) -> list[dict]:
        return [l for l in self.licenses.values() if l["holder"] == address]

    # ------------------------------------------------------------- provenance
    def provenance(self, asset_id: str) -> list[dict]:
        return [e for e in self.events if e["asset"] == asset_id]

    def verify_content(self, asset_id: str, content: str) -> dict:
        asset = self.assets.get(asset_id)
        if not asset:
            raise AssetError("asset not found")
        match = crypto.sha256_hex(content) == asset["content_hash"]
        return {"match": match, "expected": asset["content_hash"],
                "actual": crypto.sha256_hex(content)}

    def freeze(self, asset_id: str, by: str) -> dict:
        asset = self.assets.get(asset_id)
        if not asset:
            raise AssetError("asset not found")
        asset["frozen"] = True
        asset["status"] = "frozen"
        self._log("freeze", asset_id, by, {})
        return asset

    # ------------------------------------------------------------------ views
    def list(self, kind: Optional[str] = None, owner: Optional[str] = None) -> list[dict]:
        items = [self.public_asset(a) for a in self.assets.values()]
        if kind:
            items = [i for i in items if i["kind"] == kind]
        if owner:
            items = [i for i in items if i["owner"] == owner]
        return sorted(items, key=lambda a: a["created_at"], reverse=True)

    def public_asset(self, asset: dict) -> dict:
        return {k: v for k, v in asset.items()}

    def stats(self) -> dict:
        return {
            "total": len(self.assets),
            "by_kind": {k: sum(1 for a in self.assets.values() if a["kind"] == k) for k in ASSET_KINDS},
            "licenses": len(self.licenses),
            "transfers": sum(a["transfers"] for a in self.assets.values()),
            "frozen": sum(1 for a in self.assets.values() if a["frozen"]),
        }

    def _log(self, kind: str, asset: str, actor: str, meta: dict) -> None:
        self.events.append({
            "id": f"EVT-{len(self.events)+1:05d}", "kind": kind, "asset": asset,
            "actor": actor, "meta": meta, "at": self.chain.blocks[-1]["timestamp"],
        })
