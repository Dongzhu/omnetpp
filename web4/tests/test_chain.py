import pytest

from server.core.chain import Blockchain, ChainError


@pytest.fixture()
def chain():
    from server.core import crypto
    a, b, c = crypto.new_keypair(), crypto.new_keypair(), crypto.new_keypair()
    validators = [
        {"address": a["address"], "public_key": a["public_key"], "private_key": a["private_key"],
         "name": "A", "stake": 100},
        {"address": b["address"], "public_key": b["public_key"], "private_key": b["private_key"],
         "name": "B", "stake": 100},
        {"address": c["address"], "public_key": c["public_key"], "private_key": c["private_key"],
         "name": "C", "stake": 100},
    ]
    allocations = {a["address"]: 10_000, b["address"]: 5_000, c["address"]: 1_000}
    chain = Blockchain(allocations, validators, a["address"])
    for wallet in (a, b, c):
        chain.register_wallet(wallet, wallet["address"][:8])
    return chain, a, b, c


def test_genesis_block_valid(chain):
    chain, a, b, c = chain
    assert chain.blocks[0]["height"] == 0
    assert chain.validate()["valid"]
    assert chain.supply() == 16_000


def test_transfer_updates_balances_and_nonce(chain):
    chain, a, b, c = chain
    tx = chain.transfer(a, b["address"], 100, fee=0.5)
    assert chain.balance(a["address"]) == pytest.approx(9_899.5)
    assert chain.balance(b["address"]) == pytest.approx(5_100.5)  # 100 transfer + 0.5 proposer fee
    assert chain.validate()["valid"]
    assert chain.address_history(b["address"])[0]["amount"] == 100
    assert chain.blocks[-1]["height"] == 1


def test_signature_tamper_rejected(chain):
    chain, a, b, c = chain
    tx = chain.build_tx(a, "transfer", b["address"], 10, 0.1)
    tx["amount"] = 999
    with pytest.raises(ChainError):
        chain.submit(tx)


def test_bad_nonce_and_insufficient_balance_rejected(chain):
    chain, a, b, c = chain
    tx = chain.build_tx(c, "transfer", a["address"], 5_000, 0.1)
    with pytest.raises(ChainError):
        chain.submit(tx)
    tx2 = chain.build_tx(a, "transfer", b["address"], 10, 0.1, nonce=9)
    with pytest.raises(ChainError):
        chain.submit(tx2)


def test_multiple_pending_nonces_are_ordered(chain):
    chain, a, b, c = chain
    first = chain.build_tx(a, "transfer", b["address"], 1, 0.1)
    chain.submit(first)
    second = chain.build_tx(a, "transfer", b["address"], 2, 0.1)
    chain.submit(second)
    assert second["nonce"] == first["nonce"] + 1
    block = chain.mine()
    assert [tx["nonce"] for tx in block["txs"]] == [0, 1]
    assert chain.validate()["valid"]


def test_tampered_block_detected(chain):
    chain, a, b, c = chain
    chain.transfer(a, b["address"], 10, fee=0.1)
    block = chain.blocks[-1]
    block["txs"][0]["amount"] = 1_000
    result = chain.validate()
    assert not result["valid"]


def test_stake_and_unstake(chain):
    chain, a, b, c = chain
    stake_tx = chain.build_tx(a, "stake", a["address"], 100, 0.1)
    chain.submit(stake_tx)
    chain.mine()
    assert chain.staked_balance(a["address"]) == 100
    unstake_tx = chain.build_tx(a, "unstake", a["address"], 100, 0.1)
    chain.submit(unstake_tx)
    chain.mine()
    assert chain.staked_balance(a["address"]) == 0
    assert chain.validate()["valid"]


def test_quorum_votes_cover_two_thirds(chain):
    chain, a, b, c = chain
    chain.transfer(a, b["address"], 10, fee=0.1)
    block = chain.blocks[-1]
    assert len(block["votes"]) == 2
    total = sum(v["stake"] for v in chain.validators)
    signed = sum(v["stake"] for v in block["votes"])
    assert signed / total >= 2 / 3


def test_anchor_transaction_has_no_value_transfer(chain):
    chain, a, b, c = chain
    before = chain.balance(a["address"])
    chain.anchor(a, "ASSET_MINT:test:hash", fee=0.01)
    assert chain.balance(a["address"]) == pytest.approx(before - 0.01)
    assert chain.supply() == pytest.approx(16_000)
    assert chain.validate()["valid"]


def test_block_lookup_and_summary(chain):
    chain, a, b, c = chain
    chain.transfer(a, b["address"], 10, fee=0.1)
    assert chain.block_view("1")["height"] == 1
    assert chain.block_view(chain.blocks[-1]["hash"])["height"] == 1
    summary = chain.summary()
    assert summary["height"] == 1
    assert summary["tx_total"] == 1
    assert len(summary["validators"]) == 3
