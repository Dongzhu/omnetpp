"""Proof-of-Authority blockchain simulator for Web 4.0.

Wallets sign transactions with HMAC-SHA256 (see ``crypto``).  Blocks carry a
Merkle root of transactions and a state root over ``balances``/``staked``/
``nonces``; ``validate()`` replays the whole chain from genesis to detect
tampering.  Finality requires votes from >= 2/3 of validators.
"""
from __future__ import annotations

import math
import time
from typing import Optional

from . import crypto

__all__ = ["Blockchain", "ChainError"]

GENESIS_TS = 1_767_225_600_000
BLOCK_TIME_MS = 12_000


class ChainError(ValueError):
    pass


class Blockchain:
    def __init__(self, allocations: dict, validators: list, treasury: str,
                 difficulty: int = 3):
        self.allocations = {k: float(v) for k, v in allocations.items()}
        self.validators = validators or []
        self.treasury = treasury
        self.difficulty = difficulty
        self.wallets: dict[str, dict] = {}
        self.balances: dict[str, float] = dict(self.allocations)
        self.staked: dict[str, float] = {v["address"]: float(v.get("stake", 0))
                                         for v in self.validators}
        self.nonces: dict[str, int] = {}
        self.mempool: list[dict] = []
        self.blocks: list[dict] = []
        self._bootstrap_genesis()

    # ------------------------------------------------------------------ init
    def _bootstrap_genesis(self) -> None:
        state_root = self._state_root()
        block = {
            "height": 0, "hash": "", "prev_hash": "0" * 64,
            "timestamp": GENESIS_TS, "proposer": self.treasury,
            "transactions": [], "merkle_root": crypto.merkle_root([]),
            "state_root": state_root, "votes": [], "vote_count": len(self.validators),
            "quorum": True,
        }
        block["hash"] = self._block_hash(block)
        self.blocks.append(block)

    def register_wallet(self, wallet: dict, label: str = "") -> None:
        wallet = dict(wallet)
        wallet["label"] = label or wallet.get("label", "wallet")
        self.wallets[wallet["address"]] = wallet
        self.balances.setdefault(wallet["address"], 0.0)
        self.nonces.setdefault(wallet["address"], 0)
        self.staked.setdefault(wallet["address"], 0.0)

    # ------------------------------------------------------------- accounting
    def _balance(self, address: str) -> float:
        return self.balances.get(address, 0.0)

    def _state_root(self) -> str:
        snapshot = {
            "balances": dict(sorted(self.balances.items())),
            "staked": dict(sorted(self.staked.items())),
            "nonces": dict(sorted(self.nonces.items())),
        }
        return crypto.sha256_hex(snapshot)

    def _block_hash(self, block: dict) -> str:
        return crypto.sha256_hex([
            block["height"], block["prev_hash"], block["timestamp"],
            block["proposer"], block["merkle_root"], block["state_root"],
            block["vote_count"],
        ])

    # ------------------------------------------------------------------ txns
    def build_tx(self, wallet: dict, kind: str, to: str, amount: float,
                 fee: float = 0.01, memo: str = "") -> dict:
        address = wallet["address"]
        nonce = self.nonces.get(address, 0) + 1
        body = {
            "kind": kind, "from": address, "to": to, "amount": round(float(amount), 8),
            "fee": round(float(fee), 8), "nonce": nonce, "memo": memo,
        }
        body["signature"] = crypto.sign(wallet["private_key"], body)
        body["hash"] = crypto.sha256_hex(body)
        return body

    def submit(self, tx: dict) -> dict:
        if not crypto.verify(self.wallets.get(tx["from"], {}).get("public_key", ""),
                             {k: v for k, v in tx.items() if k not in ("signature", "hash")},
                             tx.get("signature", "")):
            raise ChainError("invalid transaction signature")
        expected_nonce = self.nonces.get(tx["from"], 0) + 1
        if tx["nonce"] != expected_nonce:
            raise ChainError(f"bad nonce (expected {expected_nonce})")
        if tx["kind"] == "transfer":
            need = tx["amount"] + tx["fee"]
            if self._balance(tx["from"]) < need - 1e-9:
                raise ChainError("insufficient balance")
        self.mempool.append(tx)
        return tx

    def transfer(self, sender: dict, to: str, amount: float, fee: float = 0.01,
                 memo: str = "", auto_mine: bool = True) -> dict:
        tx = self.build_tx(sender, "transfer", to, amount, fee, memo)
        self.submit(tx)
        if auto_mine:
            return self.mine()
        return tx

    def anchor(self, wallet: dict, memo: str, fee: float = 0.01,
               auto_mine: bool = True) -> dict:
        if self._balance(wallet["address"]) < fee - 1e-9:
            raise ChainError("insufficient balance for anchor fee")
        tx = self.build_tx(wallet, "anchor", wallet["address"], 0, fee, memo)
        self.submit(tx)
        if auto_mine:
            return self.mine()
        return tx

    # ------------------------------------------------------------------ mining
    def _quorum_threshold(self) -> int:
        n = max(1, len(self.validators))
        return math.ceil(2 * n / 3)

    def mine(self, voters: Optional[list[str]] = None) -> dict:
        txs = self.mempool[:]
        for tx in txs:
            self._apply_tx(tx)
        self.mempool = []
        proposer = self.validators[len(self.blocks) % len(self.validators)]["address"] \
            if self.validators else self.treasury
        eligible = [v["address"] for v in self.validators]
        if voters is None:
            voters = eligible
        votes = [a for a in voters if a in eligible]
        prev = self.blocks[-1]
        block = {
            "height": prev["height"] + 1, "hash": "", "prev_hash": prev["hash"],
            "timestamp": prev["timestamp"] + BLOCK_TIME_MS, "proposer": proposer,
            "transactions": txs, "merkle_root": crypto.merkle_root(txs) if txs else crypto.merkle_root([]),
            "state_root": self._state_root(), "votes": votes,
            "vote_count": len(votes), "quorum": len(votes) >= self._quorum_threshold(),
        }
        block["hash"] = self._block_hash(block)
        self.blocks.append(block)
        return block

    def _apply_tx(self, tx: dict) -> None:
        self.nonces[tx["from"]] = tx["nonce"]
        kind = tx["kind"]
        if kind == "transfer":
            self.balances[tx["from"]] -= tx["amount"] + tx["fee"]
            self.balances[tx["to"]] = self.balances.get(tx["to"], 0.0) + tx["amount"]
            self.balances[tx.get("proposer") or self.validators[0]["address"]] += tx["fee"]
        elif kind == "anchor":
            self.balances[tx["from"]] -= tx["fee"]
            self.balances[tx.get("proposer") or self.validators[0]["address"]] += tx["fee"]
        elif kind == "stake":
            self.balances[tx["from"]] -= tx["amount"]
            self.staked[tx["from"]] = self.staked.get(tx["from"], 0.0) + tx["amount"]
        elif kind == "unstake":
            self.staked[tx["from"]] = max(0.0, self.staked.get(tx["from"], 0.0) - tx["amount"])
            self.balances[tx["from"]] += tx["amount"]

    # ------------------------------------------------------------- validation
    def validate(self) -> dict:
        balances = dict(self.allocations)
        staked = {v["address"]: float(v.get("stake", 0)) for v in self.validators}
        nonces: dict[str, int] = {}
        issues = []
        for idx, block in enumerate(self.blocks):
            recomputed = crypto.sha256_hex([
                block["height"], block["prev_hash"], block["timestamp"],
                block["proposer"], block["merkle_root"], block["state_root"],
                block["vote_count"],
            ])
            if block["hash"] != recomputed:
                issues.append(f"block {block['height']} hash mismatch")
            if idx > 0 and block["prev_hash"] != self.blocks[idx - 1]["hash"]:
                issues.append(f"block {block['height']} prev_hash broken")
            for tx in block["transactions"]:
                nonces[tx["from"]] = tx["nonce"]
                kind = tx["kind"]
                if kind == "transfer":
                    balances[tx["from"]] -= tx["amount"] + tx["fee"]
                    balances[tx["to"]] = balances.get(tx["to"], 0.0) + tx["amount"]
                    balances[tx.get("proposer") or self.validators[0]["address"]] += tx["fee"]
                elif kind == "anchor":
                    balances[tx["from"]] -= tx["fee"]
                    balances[tx.get("proposer") or self.validators[0]["address"]] += tx["fee"]
            snapshot = {
                "balances": dict(sorted(balances.items())),
                "staked": dict(sorted(staked.items())),
                "nonces": dict(sorted(nonces.items())),
            }
            if crypto.sha256_hex(snapshot) != block["state_root"]:
                issues.append(f"block {block['height']} state root mismatch")
            if len(block["votes"]) < self._quorum_threshold():
                issues.append(f"block {block['height']} lacks validator quorum")
        return {"valid": not issues, "issues": issues, "height": self.blocks[-1]["height"]}

    # ------------------------------------------------------------------ views
    def summary(self) -> dict:
        return {
            "height": self.blocks[-1]["height"],
            "blocks": len(self.blocks),
            "transactions": sum(len(b["transactions"]) for b in self.blocks),
            "validators": len(self.validators),
            "supply": round(sum(self.balances.values()), 4),
            "staked": round(sum(self.staked.values()), 4),
            "valid": self.validate()["valid"],
            "mempool": len(self.mempool),
        }

    def recent_blocks(self, limit: int = 20) -> list[dict]:
        out = []
        for b in self.blocks[-limit:]:
            out.append({
                "height": b["height"], "hash": b["hash"], "prev_hash": b["prev_hash"],
                "proposer": b["proposer"], "timestamp": b["timestamp"],
                "transactions": len(b["transactions"]), "merkle_root": b["merkle_root"],
                "state_root": b["state_root"], "votes": b["vote_count"],
                "quorum": b["quorum"],
            })
        return out

    def address_history(self, address: str, limit: int = 50) -> list[dict]:
        out = []
        for b in reversed(self.blocks):
            for tx in b["transactions"]:
                if tx["from"] == address or tx["to"] == address:
                    out.append({
                        "height": b["height"], "hash": tx["hash"], "kind": tx["kind"],
                        "from": tx["from"], "to": tx["to"], "amount": tx["amount"],
                        "fee": tx["fee"], "memo": tx["memo"],
                    })
                    if len(out) >= limit:
                        return out
        return out
