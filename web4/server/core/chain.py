"""A deterministic proof-of-authority blockchain with signed transactions.

The chain is intentionally small but complete: wallets, signed transfers,
nonces, mempool, Merkle roots, state roots, validator quorum voting, replay
validation and a block explorer API.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

from . import crypto

GENESIS_TS = 1_767_225_600_000  # 2026-01-01T00:00:00Z, logical clock
BLOCK_TIME_MS = 12_000


class ChainError(ValueError):
    pass


class Blockchain:
    def __init__(self, allocations: dict[str, float], validators: list[dict],
                 treasury: str, difficulty: int = 3):
        self.allocations = {k: round(float(v), 8) for k, v in allocations.items()}
        self.validators = validators
        self.treasury = treasury
        self.difficulty = difficulty
        self.balances: dict[str, float] = dict(self.allocations)
        self.staked: dict[str, float] = {addr: 0.0 for addr in self.allocations}
        self.nonces: dict[str, int] = {addr: 0 for addr in self.allocations}
        self.wallets: dict[str, dict] = {}
        self.mempool: list[dict] = []
        self.blocks: list[dict] = []
        self._tx_seq = 0
        self._genesis_state_root = self.state_root()
        self._make_genesis()

    # ------------------------------------------------------------- registry
    def register_wallet(self, wallet: dict, label: str = "") -> None:
        address = wallet["address"]
        self.wallets[address] = {
            "address": address,
            "public_key": wallet["public_key"],
            "label": label,
        }
        if address not in self.balances:
            self.balances[address] = 0.0
            self.staked[address] = 0.0
            self.nonces[address] = 0

    def public_key_of(self, address: str) -> Optional[str]:
        wallet = self.wallets.get(address)
        return wallet["public_key"] if wallet else None

    # ------------------------------------------------------------- state
    def state_root(self) -> str:
        snapshot = {}
        for address in sorted(set(self.balances) | set(self.staked) | set(self.nonces)):
            balance = round(self.balances.get(address, 0.0), 8)
            staked = round(self.staked.get(address, 0.0), 8)
            nonce = self.nonces.get(address, 0)
            if balance or staked or nonce:
                snapshot[address] = {"b": balance, "s": staked, "n": nonce}
        return crypto.sha256_hex(snapshot)

    def balance(self, address: str) -> float:
        return round(self.balances.get(address, 0.0), 8)

    def staked_balance(self, address: str) -> float:
        return round(self.staked.get(address, 0.0), 8)

    def supply(self) -> float:
        return round(sum(self.balances.values()) + sum(self.staked.values()), 6)

    def next_nonce(self, address: str) -> int:
        pending = sum(1 for tx in self.mempool if tx["from"] == address)
        return self.nonces.get(address, 0) + pending

    def pending_out(self, address: str) -> float:
        return sum(tx["amount"] + tx["fee"] for tx in self.mempool if tx["from"] == address)

    # ------------------------------------------------------------- transactions
    def _timestamp(self) -> int:
        self._tx_seq += 1
        return GENESIS_TS + self._tx_seq

    def build_tx(self, wallet: dict, tx_type: str, to: str, amount: float, fee: float,
                 memo: str = "", nonce: Optional[int] = None) -> dict:
        address = wallet["address"]
        payload = {
            "type": tx_type,
            "from": address,
            "to": to,
            "amount": round(float(amount), 8),
            "fee": round(float(fee), 8),
            "nonce": self.next_nonce(address) if nonce is None else int(nonce),
            "memo": memo,
            "timestamp": self._timestamp(),
            "public_key": wallet["public_key"],
        }
        tx_hash = crypto.sha256_hex(payload)
        payload["hash"] = tx_hash
        payload["signature"] = crypto.sign(wallet["private_key"], tx_hash)
        return payload

    def submit(self, tx: dict) -> dict:
        self._check_tx(tx, pending=True)
        self.mempool.append(tx)
        return tx

    def _check_tx(self, tx: dict, pending: bool = False) -> None:
        required = ("type", "from", "to", "amount", "fee", "nonce", "timestamp", "public_key", "hash", "signature")
        for field in required:
            if field not in tx:
                raise ChainError(f"transaction missing field: {field}")
        if tx["type"] not in ("transfer", "stake", "unstake", "anchor"):
            raise ChainError(f"unsupported transaction type: {tx['type']}")
        payload = {k: tx[k] for k in required if k not in ("hash", "signature")}
        payload["memo"] = tx.get("memo", "")
        if crypto.sha256_hex(payload) != tx["hash"]:
            raise ChainError("transaction hash mismatch")
        if not crypto.verify(tx["public_key"], tx["hash"], tx["signature"]):
            raise ChainError("invalid transaction signature")
        if crypto.address_of(tx["public_key"]) != tx["from"]:
            raise ChainError("public key does not match sender")
        if tx["amount"] < 0 or tx["fee"] < 0:
            raise ChainError("negative amount or fee")
        expected_nonce = self.next_nonce(tx["from"]) if pending else self.nonces.get(tx["from"], 0)
        if tx["nonce"] != expected_nonce:
            raise ChainError(f"bad nonce: expected {expected_nonce}, got {tx['nonce']}")
        available = self.balance(tx["from"]) - (self.pending_out(tx["from"]) if pending else 0.0)
        if tx["type"] in ("transfer", "stake"):
            if available + 1e-9 < tx["amount"] + tx["fee"]:
                raise ChainError("insufficient balance")
        elif tx["type"] == "unstake":
            if self.staked_balance(tx["from"]) + 1e-9 < tx["amount"]:
                raise ChainError("insufficient stake")
            if available + 1e-9 < tx["fee"]:
                raise ChainError("insufficient balance for fee")
        elif tx["type"] == "anchor":
            if available + 1e-9 < tx["fee"]:
                raise ChainError("insufficient balance for fee")

    def transfer(self, wallet: dict, to: str, amount: float, fee: float = 0.01,
                 memo: str = "", auto_mine: bool = True) -> dict:
        tx = self.build_tx(wallet, "transfer", to, amount, fee, memo)
        self.submit(tx)
        if auto_mine:
            self.mine()
        return tx

    def anchor(self, wallet: dict, memo: str, fee: float = 0.01, auto_mine: bool = True) -> dict:
        tx = self.build_tx(wallet, "anchor", wallet["address"], 0.0, fee, memo)
        self.submit(tx)
        if auto_mine:
            self.mine()
        return tx

    def _apply(self, tx: dict, proposer: str, replay: bool = False) -> None:
        sender = tx["from"]
        fee = tx["fee"]
        if replay:
            if tx["nonce"] != self.nonces.get(sender, 0):
                raise ChainError("bad nonce during replay")
            if self.balances.get(sender, 0.0) + 1e-9 < fee + (tx["amount"] if tx["type"] in ("transfer", "stake") else 0.0):
                raise ChainError("insufficient balance during replay")
        kind = tx["type"]
        if kind == "transfer":
            self.balances[sender] = self.balances.get(sender, 0.0) - tx["amount"] - fee
            self.balances[tx["to"]] = self.balances.get(tx["to"], 0.0) + tx["amount"]
        elif kind == "stake":
            self.balances[sender] = self.balances.get(sender, 0.0) - tx["amount"] - fee
            self.staked[sender] = self.staked.get(sender, 0.0) + tx["amount"]
        elif kind == "unstake":
            self.staked[sender] = self.staked.get(sender, 0.0) - tx["amount"]
            self.balances[sender] = self.balances.get(sender, 0.0) + tx["amount"] - fee
        elif kind == "anchor":
            self.balances[sender] = self.balances.get(sender, 0.0) - fee
        self.balances[proposer] = self.balances.get(proposer, 0.0) + fee
        self.nonces[sender] = self.nonces.get(sender, 0) + 1
        for address in (sender, tx["to"], proposer):
            self.balances[address] = round(self.balances.get(address, 0.0), 8)
            self.staked[address] = round(self.staked.get(address, 0.0), 8)

    # ------------------------------------------------------------- blocks
    def _make_genesis(self) -> None:
        block = {
            "height": 0,
            "prev_hash": "0" * 64,
            "merkle_root": crypto.merkle_root([]),
            "state_root": self._genesis_state_root,
            "proposer": self.treasury,
            "timestamp": GENESIS_TS,
            "txs": [],
            "hash": "",
            "votes": [],
            "finality_ms": 0,
            "round": 0,
        }
        block["hash"] = self._block_hash(block)
        self.blocks.append(block)

    def _block_hash(self, block: dict) -> str:
        header = {
            "height": block["height"],
            "prev_hash": block["prev_hash"],
            "merkle_root": block["merkle_root"],
            "state_root": block["state_root"],
            "proposer": block["proposer"],
            "timestamp": block["timestamp"],
            "tx_hashes": [tx["hash"] for tx in block["txs"]],
            "round": block["round"],
        }
        return crypto.sha256_hex(header)

    def _pick_proposer(self) -> dict:
        if not self.validators:
            raise ChainError("no validators configured")
        return self.validators[len(self.blocks) % len(self.validators)]

    def mine(self, max_txs: int = 64, proposer: Optional[dict] = None) -> dict:
        proposer = proposer or self._pick_proposer()
        ordered = sorted(self.mempool, key=lambda tx: (-tx["fee"], tx["nonce"], tx["hash"]))
        accepted: list[dict] = []
        rejected: list[dict] = []
        for tx in ordered:
            if len(accepted) >= max_txs:
                rejected.append(tx)
                continue
            try:
                if tx["nonce"] != self.nonces.get(tx["from"], 0):
                    raise ChainError("nonce gap")
                self._apply(tx, proposer["address"])
                accepted.append(tx)
            except ChainError as exc:
                rejected.append({**tx, "error": str(exc)})
        self.mempool = rejected
        height = len(self.blocks)
        block = {
            "height": height,
            "prev_hash": self.blocks[-1]["hash"],
            "merkle_root": crypto.merkle_root([tx["hash"] for tx in accepted]),
            "state_root": self.state_root(),
            "proposer": proposer["address"],
            "proposer_name": proposer.get("name", "validator"),
            "timestamp": GENESIS_TS + height * BLOCK_TIME_MS,
            "txs": accepted,
            "hash": "",
            "votes": [],
            "finality_ms": 0,
            "round": height,
        }
        block["hash"] = self._block_hash(block)
        self._add_votes(block)
        self.blocks.append(block)
        return block

    def _add_votes(self, block: dict) -> None:
        if not self.validators:
            return
        quorum_need = math.ceil(len(self.validators) * 2 / 3)
        voters = [v for idx, v in enumerate(self.validators) if idx != block["height"] % len(self.validators)]
        while len(voters) < quorum_need:
            voters.append(self.validators[len(voters) % len(self.validators)])
        votes = []
        for validator in voters[: max(quorum_need, len(voters) - 1)]:
            votes.append({
                "address": validator["address"],
                "stake": validator.get("stake", 0),
                "signature": crypto.sign(validator["private_key"], block["hash"]),
            })
        block["votes"] = votes
        block["finality_ms"] = 380 + (block["height"] * 37) % 240 + len(votes) * 12

    # ------------------------------------------------------------- validation
    def validate(self) -> dict:
        errors: list[str] = []
        balances = dict(self.allocations)
        staked = {addr: 0.0 for addr in self.allocations}
        nonces = {addr: 0 for addr in self.allocations}
        checked = 0
        for block in self.blocks:
            if block["height"] == 0:
                if block["merkle_root"] != crypto.merkle_root([]):
                    errors.append("genesis merkle root invalid")
                if block["state_root"] != self._genesis_state_root:
                    errors.append("genesis state root invalid")
                continue
            expected_prev = self.blocks[block["height"] - 1]["hash"]
            if block["prev_hash"] != expected_prev:
                errors.append(f"block {block['height']}: prev hash mismatch")
            if block["height"] != checked + 1:
                errors.append(f"block {block['height']}: bad height")
            if block["merkle_root"] != crypto.merkle_root([tx["hash"] for tx in block["txs"]]):
                errors.append(f"block {block['height']}: merkle root mismatch")
            if self._block_hash(block) != block["hash"]:
                errors.append(f"block {block['height']}: header hash mismatch")
            for tx in block["txs"]:
                payload = {k: tx[k] for k in ("type", "from", "to", "amount", "fee", "nonce", "timestamp", "public_key")}
                payload["memo"] = tx.get("memo", "")
                if crypto.sha256_hex(payload) != tx["hash"]:
                    errors.append(f"tx {tx['hash'][:10]}: hash mismatch")
                if not crypto.verify(tx["public_key"], tx["hash"], tx["signature"]):
                    errors.append(f"tx {tx['hash'][:10]}: bad signature")
                if crypto.address_of(tx["public_key"]) != tx["from"]:
                    errors.append(f"tx {tx['hash'][:10]}: sender mismatch")
                if tx["nonce"] != nonces.get(tx["from"], 0):
                    errors.append(f"tx {tx['hash'][:10]}: bad nonce")
                    continue
                fee = tx["fee"]
                if tx["type"] in ("transfer", "stake"):
                    if balances.get(tx["from"], 0.0) + 1e-9 < tx["amount"] + fee:
                        errors.append(f"tx {tx['hash'][:10]}: overspend")
                        continue
                    balances[tx["from"]] = balances.get(tx["from"], 0.0) - tx["amount"] - fee
                    if tx["type"] == "transfer":
                        balances[tx["to"]] = balances.get(tx["to"], 0.0) + tx["amount"]
                    else:
                        staked[tx["from"]] = staked.get(tx["from"], 0.0) + tx["amount"]
                elif tx["type"] == "unstake":
                    if staked.get(tx["from"], 0.0) + 1e-9 < tx["amount"]:
                        errors.append(f"tx {tx['hash'][:10]}: unstake exceeds stake")
                        continue
                    staked[tx["from"]] -= tx["amount"]
                    balances[tx["from"]] = balances.get(tx["from"], 0.0) + tx["amount"] - fee
                else:
                    if balances.get(tx["from"], 0.0) + 1e-9 < fee:
                        errors.append(f"tx {tx['hash'][:10]}: cannot pay fee")
                        continue
                    balances[tx["from"]] = balances.get(tx["from"], 0.0) - fee
                balances[block["proposer"]] = balances.get(block["proposer"], 0.0) + fee
                nonces[tx["from"]] = nonces.get(tx["from"], 0) + 1
            snapshot = {}
            for address in sorted(set(balances) | set(staked) | set(nonces)):
                bal = round(balances.get(address, 0.0), 8)
                stk = round(staked.get(address, 0.0), 8)
                nonce = nonces.get(address, 0)
                if bal or stk or nonce:
                    snapshot[address] = {"b": bal, "s": stk, "n": nonce}
            if crypto.sha256_hex(snapshot) != block["state_root"]:
                errors.append(f"block {block['height']}: state root mismatch")
            if block.get("votes"):
                stake_total = sum(v.get("stake", 0) for v in self.validators) or 1
                signed_stake = 0
                for vote in block["votes"]:
                    validator = next((v for v in self.validators if v["address"] == vote["address"]), None)
                    if validator is None:
                        errors.append(f"block {block['height']}: unknown voter")
                        continue
                    if not crypto.verify(validator["public_key"], block["hash"], vote["signature"]):
                        errors.append(f"block {block['height']}: bad vote signature")
                    signed_stake += vote.get("stake", 0)
                if signed_stake / stake_total < 2 / 3 - 1e-9:
                    errors.append(f"block {block['height']}: quorum not reached")
            checked += 1
        return {
            "valid": not errors,
            "errors": errors,
            "checked_blocks": checked,
            "state_root": self.state_root(),
        }

    # ------------------------------------------------------------- views
    def summary(self) -> dict:
        last = self.blocks[-1]
        tx_total = sum(len(b["txs"]) for b in self.blocks)
        return {
            "height": last["height"],
            "supply": self.supply(),
            "staked": round(sum(self.staked.values()), 6),
            "mempool": len(self.mempool),
            "tx_total": tx_total,
            "last_hash": last["hash"],
            "last_timestamp": last["timestamp"],
            "difficulty": self.difficulty,
            "validators": [
                {
                    "address": v["address"],
                    "name": v.get("name", "validator"),
                    "stake": v.get("stake", 0),
                    "share": round(v.get("stake", 0) / max(1, sum(x.get("stake", 0) for x in self.validators)), 4),
                }
                for v in self.validators
            ],
            "treasury": self.treasury,
        }

    def block_view(self, height_or_hash: str) -> Optional[dict]:
        if height_or_hash.isdigit():
            idx = int(height_or_hash)
            if idx < len(self.blocks):
                return self.blocks[idx]
        for block in reversed(self.blocks):
            if block["hash"] == height_or_hash:
                return block
        return None

    def recent_blocks(self, limit: int = 20) -> list[dict]:
        return list(reversed(self.blocks[-limit:]))

    def address_history(self, address: str, limit: int = 50) -> list[dict]:
        out = []
        for block in reversed(self.blocks):
            for tx in block["txs"]:
                if tx["from"] == address or tx["to"] == address:
                    out.append({"block": block["height"], "timestamp": block["timestamp"], **tx})
                    if len(out) >= limit:
                        return out
        return out
