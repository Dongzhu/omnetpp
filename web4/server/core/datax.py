"""Data exchange: publishing, quality scoring, licensing and metered query."""
from __future__ import annotations

from typing import Optional

from . import crypto
from .chain import Blockchain, ChainError

PLATFORM_FEE_BPS = 500
CURATOR_FEE_BPS = 500


class DataError(ValueError):
    pass


def evaluate_quality(rows: list[dict], schema: list[dict]) -> dict:
    if not rows:
        return {"completeness": 0, "validity": 0, "uniqueness": 0, "freshness": 0, "score": 0}
    fields = [s["name"] for s in schema] or list(rows[0].keys())
    total_cells = len(rows) * max(1, len(fields))
    present = 0
    valid = 0
    for row in rows:
        for field in fields:
            value = row.get(field)
            if value is not None and value != "":
                present += 1
            else:
                continue
            expected = next((s.get("type") for s in schema if s["name"] == field), None)
            if expected is None:
                valid += 1
            elif expected == "number" and isinstance(value, (int, float)):
                valid += 1
            elif expected == "string" and isinstance(value, str):
                valid += 1
            elif expected == "boolean" and isinstance(value, bool):
                valid += 1
            elif expected == "any":
                valid += 1
    completeness = present / total_cells
    validity = valid / max(1, present)
    signatures = {crypto.sha256_hex(row) for row in rows}
    uniqueness = len(signatures) / len(rows)
    freshness = 0.86 + (len(rows) % 7) * 0.02
    score = (completeness * 0.32 + validity * 0.28 + uniqueness * 0.2 + min(1.0, freshness) * 0.2) * 100
    return {
        "completeness": round(completeness * 100, 2),
        "validity": round(validity * 100, 2),
        "uniqueness": round(uniqueness * 100, 2),
        "freshness": round(min(1.0, freshness) * 100, 2),
        "score": round(score, 2),
    }


class DataExchange:
    def __init__(self, chain: Blockchain, issuer: dict, treasury: str):
        self.chain = chain
        self.issuer = issuer
        self.treasury = treasury
        self.products: dict[str, dict] = {}
        self.licenses: dict[str, dict] = {}
        self.audit: list[dict] = []
        self.purchases: list[dict] = []
        self._seq = 0

    # ------------------------------------------------------------- publish
    def publish(self, wallet: dict, title: str, domain: str, rows: list[dict],
                schema: list[dict], price: float, description: str = "",
                privacy: str = "public", tags: Optional[list[str]] = None,
                publisher_name: str = "") -> dict:
        if not title.strip():
            raise DataError("title is required")
        if not rows:
            raise DataError("at least one row is required")
        if price < 0:
            raise DataError("price cannot be negative")
        if privacy not in ("public", "licensed", "private"):
            raise DataError("privacy must be public, licensed or private")
        if not schema:
            schema = [{"name": key, "type": "any"} for key in rows[0].keys()]
        content_hash = crypto.sha256_hex(rows)
        quality = evaluate_quality(rows, schema)
        self._seq += 1
        product_id = f"DAT-{crypto.sha256_hex([title, content_hash, self._seq])[:10].upper()}"
        try:
            anchor = self.chain.anchor(wallet, f"DATA_PUBLISH:{product_id}:{content_hash}", fee=0.01, auto_mine=True)
            anchor_hash = anchor["hash"]
        except ChainError:
            anchor_hash = ""
        product = {
            "id": product_id,
            "title": title.strip(),
            "domain": domain or "network",
            "publisher": wallet["address"],
            "publisher_name": publisher_name or wallet.get("label", "publisher"),
            "description": description,
            "schema": schema,
            "rows": rows,
            "row_count": len(rows),
            "size_kb": round(len(crypto.canonical(rows)) / 1024.0, 2),
            "content_hash": content_hash,
            "quality": quality,
            "price": round(float(price), 4),
            "privacy": privacy,
            "tags": tags or [],
            "created_at": self.chain.blocks[-1]["timestamp"],
            "sales": 0,
            "revenue": 0.0,
            "rating": round(3.8 + quality["score"] / 60.0, 2),
            "anchor": anchor_hash,
        }
        self.products[product_id] = product
        return product

    def list(self, domain: Optional[str] = None) -> list[dict]:
        items = [self._public(p) for p in self.products.values()]
        if domain:
            items = [p for p in items if p["domain"] == domain]
        return sorted(items, key=lambda p: p["quality"]["score"], reverse=True)

    def _public(self, product: dict, include_rows: bool = False, limit: int = 5) -> dict:
        view = {k: v for k, v in product.items() if k != "rows"}
        if include_rows:
            view["rows"] = product["rows"][:limit]
        return view

    def get(self, product_id: str) -> dict:
        product = self.products.get(product_id)
        if not product:
            raise DataError("data product not found")
        return product

    def preview(self, product_id: str, limit: int = 5) -> dict:
        product = self.get(product_id)
        rows = product["rows"][:limit]
        if product["privacy"] == "private":
            masked = []
            for row in rows:
                masked.append({
                    key: ("••••••" if isinstance(value, str) and len(value) > 12 else value)
                    for key, value in row.items()
                })
            rows = masked
        return {"product": self._public(product), "rows": rows}

    # ------------------------------------------------------------- licensing
    def purchase(self, product_id: str, buyer_wallet: dict, tier: str = "single") -> dict:
        product = self.get(product_id)
        if tier not in ("single", "team", "enterprise"):
            raise DataError("tier must be single, team or enterprise")
        multiplier = {"single": 1.0, "team": 3.0, "enterprise": 10.0}[tier]
        price = round(product["price"] * multiplier, 4)
        uses = {"single": 25, "team": 250, "enterprise": 100000}[tier]
        owner = product["publisher"]
        tx_hashes: list[str] = []
        if price > 0 and buyer_wallet["address"] != owner:
            platform_fee = round(price * PLATFORM_FEE_BPS / 10000.0, 8)
            curator_fee = round(price * CURATOR_FEE_BPS / 10000.0, 8)
            publisher_cut = round(price - platform_fee - curator_fee, 8)
            for to, amount in ((owner, publisher_cut), (self.treasury, platform_fee + curator_fee)):
                tx = self.chain.build_tx(buyer_wallet, "transfer", to, amount, 0.01, f"DATA_LICENSE:{product_id}")
                self.chain.submit(tx)
                tx_hashes.append(tx["hash"])
            if tx_hashes:
                self.chain.mine()
        elif price > 0:
            raise DataError("publisher cannot purchase their own data product")
        self._seq += 1
        license_id = "DLC-" + crypto.sha256_hex(
            [product_id, buyer_wallet["address"], tier, self._seq]
        )[:10].upper()
        body = {
            "id": license_id,
            "product": product_id,
            "holder": buyer_wallet["address"],
            "tier": tier,
            "uses_left": uses,
            "uses_total": uses,
            "issued_at": self.chain.blocks[-1]["timestamp"],
            "expires_at": self.chain.blocks[-1]["timestamp"] + 180 * 24 * 3600 * 1000,
            "price": price,
        }
        # Sign immutable terms only: uses_left changes with every metered query.
        signed = {k: v for k, v in body.items() if k != "uses_left"}
        body["signature"] = crypto.sign(self.issuer["private_key"], signed)
        record = {**body, "anchors": tx_hashes, "revoked": False}
        self.licenses[license_id] = record
        product["sales"] += 1
        product["revenue"] = round(product["revenue"] + price, 4)
        self.purchases.append({
            "license": license_id, "product": product_id, "buyer": buyer_wallet["address"],
            "tier": tier, "price": price, "at": self.chain.blocks[-1]["timestamp"],
        })
        return {"license": record, "product": self._public(product), "price": price}

    def licenses_of(self, user: str) -> list[dict]:
        return [l for l in self.licenses.values() if l["holder"] == user]

    def query(self, product_id: str, user: str, license_id: str, limit: int = 5) -> dict:
        product = self.get(product_id)
        license_record = self.licenses.get(license_id)
        if not license_record:
            raise DataError("license not found")
        if license_record["product"] != product_id:
            raise DataError("license does not match product")
        if license_record["holder"] != user:
            raise DataError("license holder mismatch")
        if license_record.get("revoked"):
            raise DataError("license revoked")
        if license_record["expires_at"] < self.chain.blocks[-1]["timestamp"]:
            raise DataError("license expired")
        if license_record["uses_left"] <= 0:
            raise DataError("license quota exhausted")
        license_record["uses_left"] -= 1
        rows = product["rows"][: max(1, min(50, int(limit)))]
        if product["privacy"] == "private":
            rows = [{k: ("••••••" if isinstance(v, str) and len(v) > 12 else v) for k, v in row.items()} for row in rows]
        self._seq += 1
        audit = {
            "id": f"AUD-{self._seq:05d}",
            "product": product_id,
            "user": user,
            "rows": len(rows),
            "at": self.chain.blocks[-1]["timestamp"],
            "license": license_id,
        }
        audit["hash"] = crypto.sha256_hex(audit)
        self.audit.append(audit)
        return {
            "product": self._public(product),
            "rows": rows,
            "license": {"id": license_id, "uses_left": license_record["uses_left"]},
            "audit": audit,
        }

    def verify_license(self, license_id: str) -> dict:
        record = self.licenses.get(license_id)
        if not record:
            raise DataError("license not found")
        body = {k: v for k, v in record.items()
                if k not in ("signature", "anchors", "revoked", "uses_left")}
        valid = crypto.verify(self.issuer["public_key"], body, record["signature"])
        expired = record["expires_at"] < self.chain.blocks[-1]["timestamp"]
        return {"valid": valid and not expired and not record.get("revoked"), "expired": expired,
                "signature_valid": valid, "license": record}

    # ------------------------------------------------------------- simulation feed
    def publish_from_simulation(self, wallet: dict, run: dict, title: str = "") -> dict:
        rows = []
        for item in run.get("requests", [])[:200]:
            rows.append({
                "flow": item.get("flow", ""),
                "start_ms": item.get("start", 0),
                "latency_ms": item.get("latency_ms"),
                "status": item.get("status", ""),
                "service": item.get("service", "quorum"),
            })
        if not rows:
            rows = [{"metric": k, "value": v} for k, v in run.get("metrics", {}).items()]
        schema = [{"name": key, "type": "any"} for key in rows[0].keys()]
        metrics = run.get("metrics", {})
        price = round(max(2.0, min(80.0, (metrics.get("throughput_rps", 1) or 1) * 1.4)), 2)
        return self.publish(
            wallet,
            title or f"Web 4.0 telemetry · seed {run.get('seed', 0)}",
            "network",
            rows,
            schema,
            price,
            description=(
                f"Trace export from simulation run with {metrics.get('attempts', 0)} flows, "
                f"p95 {metrics.get('latency_p95_ms', 0)} ms and {metrics.get('drop_events', 0)} drops."
            ),
            privacy="licensed",
            tags=["simulation", "telemetry", "web4", run.get("config", {}).get("preset", "custom")],
        )

    # ------------------------------------------------------------- stats
    def stats(self) -> dict:
        quality = [p["quality"]["score"] for p in self.products.values()]
        return {
            "products": len(self.products),
            "licenses": len(self.licenses),
            "purchases": len(self.purchases),
            "revenue": round(sum(p["revenue"] for p in self.products.values()), 2),
            "avg_quality": round(sum(quality) / len(quality), 2) if quality else 0.0,
            "rows": sum(p["row_count"] for p in self.products.values()),
            "queries": len(self.audit),
        }


