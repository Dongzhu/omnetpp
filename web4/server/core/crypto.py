"""Cryptographic primitives for the Web 4.0 simulation platform.

This is a *simulated* signing scheme: HMAC-SHA256 keyed by the public key
(derived from the private seed).  It is deterministic, dependency-free and
strong enough for the integrity proofs exercised by the quality loop
(Merkle inclusion, license signature, tamper detection).  It is intentionally
not a production ECDSA implementation.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from typing import Iterable

__all__ = [
    "canonical",
    "sha256_hex",
    "new_keypair",
    "public_of",
    "address_of",
    "sign",
    "verify",
    "merkle_root",
    "merkle_proof",
    "verify_merkle_proof",
]


def canonical(obj) -> str:
    """Deterministic JSON serialisation (sorted keys, no whitespace)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data) -> str:
    if isinstance(data, (bytes, bytearray)):
        raw = bytes(data)
    elif isinstance(data, str):
        raw = data.encode("utf-8")
    else:
        raw = canonical(data).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def new_keypair() -> dict:
    private_key = secrets.token_hex(32)
    public_key = public_of(private_key)
    return {
        "private_key": private_key,
        "public_key": public_key,
        "address": address_of(public_key),
    }


def public_of(private_key: str) -> str:
    return sha256_hex("pub:" + private_key)


def address_of(public_key: str) -> str:
    return "0x" + sha256_hex("addr:" + public_key)[:40]


def sign(private_key: str, payload) -> str:
    public_key = public_of(private_key)
    key = public_key.encode("utf-8")
    return hmac.new(key, canonical(payload).encode("utf-8"), hashlib.sha256).hexdigest()


def verify(public_key: str, payload, signature: str) -> bool:
    if not signature:
        return False
    expected = hmac.new(public_key.encode("utf-8"), canonical(payload).encode("utf-8"),
                       hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


# --------------------------------------------------------------------- Merkle
def _hash_pair(a: str, b: str) -> str:
    return sha256_hex(a + b)


def merkle_root(leaves: Iterable) -> str:
    items = [sha256_hex(leaf) for leaf in leaves]
    if not items:
        return sha256_hex("")
    while len(items) > 1:
        if len(items) % 2:
            items.append(items[-1])
        items = [_hash_pair(items[i], items[i + 1]) for i in range(0, len(items), 2)]
    return items[0]


def merkle_proof(leaves: list, index: int) -> dict:
    items = [sha256_hex(leaf) for leaf in leaves]
    if not items:
        return {"leaf": "", "root": "", "path": []}
    if index < 0 or index >= len(items):
        raise IndexError("index out of range")
    root_index = index
    path: list[dict] = []
    level = list(items)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        if root_index % 2 == 0:
            sibling = level[root_index + 1]
            path.append({"hash": sibling, "pos": "right"})
        else:
            sibling = level[root_index - 1]
            path.append({"hash": sibling, "pos": "left"})
        level = [_hash_pair(level[i], level[i + 1]) for i in range(0, len(level), 2)]
        root_index //= 2
    return {"leaf": items[index], "root": level[0], "path": path}


def verify_merkle_proof(leaf, proof: dict) -> bool:
    current = sha256_hex(leaf)
    for step in proof.get("path", []):
        if step["pos"] == "left":
            current = _hash_pair(step["hash"], current)
        else:
            current = _hash_pair(current, step["hash"])
    return current == proof.get("root")
