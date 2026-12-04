from server.core import crypto


def test_canonical_hashing_is_stable():
    assert crypto.sha256_hex({"b": 2, "a": 1}) == crypto.sha256_hex({"a": 1, "b": 2})
    assert len(crypto.sha256_hex("x")) == 64


def test_keypair_and_address_derivation():
    wallet = crypto.new_keypair()
    assert wallet["address"] == crypto.address_of(wallet["public_key"])
    assert wallet["address"].startswith("0x")
    assert len(wallet["address"]) == 42
    assert wallet["private_key"] != wallet["public_key"]


def test_signature_roundtrip_and_tamper():
    wallet = crypto.new_keypair()
    payload = {"amount": 10, "memo": "hello"}
    sig = crypto.sign(wallet["private_key"], payload)
    assert crypto.verify(wallet["public_key"], payload, sig)
    assert not crypto.verify(wallet["public_key"], {**payload, "amount": 11}, sig)
    assert not crypto.verify(wallet["public_key"], payload, "0" * 64)


def test_merkle_root_and_proofs():
    leaves = [crypto.sha256_hex(i) for i in range(9)]
    root = crypto.merkle_root(leaves)
    for index, leaf in enumerate(leaves):
        proof = crypto.merkle_proof(leaves, index)
        assert crypto.verify_merkle_proof(leaf, proof, root)
    assert not crypto.verify_merkle_proof(leaves[0], crypto.merkle_proof(leaves, 1), root)


def test_empty_merkle_root():
    assert len(crypto.merkle_root([])) == 64
    assert crypto.merkle_proof([], 0) == []
