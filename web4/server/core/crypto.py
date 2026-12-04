"""Deterministic, dependency-free cryptographic primitives used by the lab.

The signatures are a simulated HMAC-SHA256 scheme.  They provide the same
tamper-evidence properties needed by the simulation (any change to the signed
payload invalidates the signature) without requiring native elliptic-curve
dependencies in the sandbox.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from typing import Any, Iterable

__all__ = [
    "canonical",
    "sha256_hex",
    "new_keypair",
    "address_of",
    "sign",
    "verify",
    "merkle_root",
    "merkle_proof",
    "verify_merkle_proof",
]


def canonical(obj: Any) -> str:
    """Stable JSON encoding used for hashing and signing."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )


def sha256_hex(data: Any) -> str:
    if isinstance(data, bytes):
        raw = data
    elif isinstance(data, str):
        raw = data.encode("utf-8")
    else:
        raw = canonical(data).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def new_keypair() -> dict:
    private_key = secrets.token_hex(32)
    public_key = hashlib.sha256(("pk:" + private_key).encode()).hexdigest()
    address = "0x" + hashlib.sha256(("addr:" + public_key).encode()).hexdigest()[:40]
    return {"private_key": private_key, "public_key": public_key, "address": address}


def address_of(public_key: str) -> str:
    return "0x" + hashlib.sha256(("addr:" + public_key).encode()).hexdigest()[:40]


def _signing_key(public_key: str) -> bytes:
    return hashlib.sha256(("sigkey:" + public_key).encode("utf-8")).digest()


def sign(private_key: str, payload: Any) -> str:
    public_key = hashlib.sha256(("pk:" + private_key).encode("utf-8")).hexdigest()
    return hmac.new(
        _signing_key(public_key), canonical(payload).encode("utf-8"), hashlib.sha256
    ).hexdigest()


def verify(public_key: str, payload: Any, signature: str) -> bool:
    expected = hmac.new(
        _signing_key(public_key), canonical(payload).encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def merkle_root(hashes: Iterable[str]) -> str:
    level = [sha256_hex(h) if len(h) != 64 else h for h in hashes]
    if not level:
        return sha256_hex("")
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [
            sha256_hex(level[i] + level[i + 1]) for i in range(0, len(level), 2)
        ]
    return level[0]


def merkle_proof(hashes: list[str], index: int) -> list[dict]:
    level = [sha256_hex(h) if len(h) != 64 else h for h in hashes]
    if not level or index < 0 or index >= len(level):
        return []
    proof: list[dict] = []
    idx = index
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        sibling = idx ^ 1
        proof.append({"hash": level[sibling], "side": "left" if sibling < idx else "right"})
        level = [
            sha256_hex(level[i] + level[i + 1]) for i in range(0, len(level), 2)
        ]
        idx //= 2
    return proof


def verify_merkle_proof(leaf: str, proof: list[dict], root: str) -> bool:
    current = sha256_hex(leaf) if len(leaf) != 64 else leaf
    for step in proof:
        sibling = step["hash"]
        if step["side"] == "left":
            current = sha256_hex(sibling + current)
        else:
            current = sha256_hex(current + sibling)
    return hmac.compare_digest(current, root)
