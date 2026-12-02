"""Blocks, proof of work, tamper detection, consensus and persistence."""
import copy
import json

import pytest

from tradechain import crypto
from tradechain.blockchain import Blockchain, make_genesis, replay_chain
from tradechain.ledger import ChainError, TxError

from conftest import DIFF


def built(net):
    net.register_all(); net.create(); net.export_clear(); net.bc.mine()
    net.hand(net.exporter, net.carrier); net.bc.mine()
    return net.bc


def test_genesis_deterministic(net):
    assert make_genesis(net.authority["public_key"]) == make_genesis(net.authority["public_key"])
    assert make_genesis(net.authority["public_key"]) != make_genesis(net.exporter["public_key"])


def test_blocks_are_linked_and_meet_difficulty(net):
    bc = built(net)
    assert len(bc.chain) == 4
    for i in range(1, len(bc.chain)):
        b = bc.chain[i]
        assert b["previous_hash"] == crypto.block_hash(bc.chain[i - 1])
        assert b["hash"].startswith("0" * DIFF)
        assert b["merkle_root"] == crypto.merkle_root([t["tx_id"] for t in b["transactions"]])
    assert bc.validate() == (True, None)


def test_cannot_mine_empty_block(net):
    with pytest.raises(TxError):
        net.bc.mine()


def test_pending_emptied_after_mining(net):
    net.register_all()
    assert net.bc.pending == []


def test_tamper_transaction_data_detected(net):
    bc = built(net)
    bc.chain[2]["transactions"][0]["data"]["value_usd"] = 1
    ok, err = bc.validate()
    assert not ok and "block 3" in err


def test_tamper_with_rehashed_tx_still_detected(net):
    """An attacker who also recomputes tx_id cannot forge the owner's signature."""
    bc = built(net)
    tx = bc.chain[2]["transactions"][0]
    tx["data"]["value_usd"] = 1
    tx["tx_id"] = crypto.sha256_hex(crypto.canonical(crypto.tx_body(tx)))
    ok, err = bc.validate()
    assert not ok


def test_tamper_block_header_detected(net):
    bc = built(net)
    bc.chain[1]["timestamp"] += 5
    assert not bc.validate()[0]


def test_removed_block_detected(net):
    bc = built(net)
    del bc.chain[2]
    assert not bc.validate()[0]


def test_reordered_blocks_detected(net):
    bc = built(net)
    bc.chain[2], bc.chain[3] = bc.chain[3], bc.chain[2]
    assert not bc.validate()[0]


def test_fake_proof_of_work_detected(net):
    bc = built(net)
    b = bc.chain[-1]
    b["nonce"] += 1
    b["hash"] = crypto.block_hash(b)
    if crypto.meets_difficulty(b["hash"], DIFF):  
        b["nonce"] += 1
        b["hash"] = crypto.block_hash(b)
    ok, err = bc.validate()
    assert not ok and "proof of work" in err


def test_low_difficulty_block_rejected(net):
    bc = built(net)
    with pytest.raises(ChainError):
        replay_chain(bc.chain, net.authority["public_key"], DIFF + 1)


def test_wrong_authority_chain_rejected(net):
    bc = built(net)
    with pytest.raises(ChainError):
        replay_chain(bc.chain, net.exporter["public_key"], DIFF)


def test_malformed_chains_rejected(net):
    for bad in (None, [], "x", [{}]):
        with pytest.raises(ChainError):
            replay_chain(bad, net.authority["public_key"], DIFF)


# ----------------------------------------------------------------- consensus
def two_nodes(net):
    a = built(net)
    b = Blockchain(net.authority["public_key"], difficulty=DIFF)
    return a, b


def test_longest_valid_chain_wins(net):
    a, b = two_nodes(net)
    b.nodes.add("a")
    assert b.resolve_conflicts(lambda n: copy.deepcopy(a.chain)) is True
    assert len(b.chain) == len(a.chain) and b.validate()[0]
    assert b.state["shipments"]["SHP-1001"]["status"] == "IN_TRANSIT"


def test_shorter_chain_not_adopted(net):
    a, b = two_nodes(net)
    assert a.replace_chain(b.chain) is False


def test_longer_but_invalid_chain_rejected(net):
    a, b = two_nodes(net)
    evil = copy.deepcopy(a.chain)
    evil[1]["transactions"][0]["data"]["name"] = "Mallory"
    assert b.replace_chain(evil) is False and len(b.chain) == 1


def test_unreachable_peer_is_skipped(net):
    a, b = two_nodes(net)
    b.nodes.update({"x", "y"})
    def fetch(n):
        if n == "x":
            raise ConnectionError
        return copy.deepcopy(a.chain)
    assert b.resolve_conflicts(fetch) is True


def test_tampered_node_repairs_from_honest_peer(net):
    a, b = two_nodes(net)
    b.replace_chain(a.chain)
    b.chain[2]["transactions"][0]["data"]["value_usd"] = 1
    assert not b.validate()[0]
    assert b.replace_chain(copy.deepcopy(a.chain)) is True      # equal length, but ours is corrupt
    assert b.validate()[0]


def test_register_node_parsing(net):
    bc = net.bc
    bc.register_node("http://127.0.0.1:5002"); bc.register_node("localhost:5003"); bc.register_node("example.com")
    assert bc.nodes == {"127.0.0.1:5002", "localhost:5003", "example.com"}
    for bad in ("", "ftp://x:1", "http://", "host:notaport"):
        with pytest.raises(ValueError):
            bc.register_node(bad)


# ----------------------------------------------------------------- persistence
def test_chain_persists_and_reloads(net, tmp_path):
    path = str(tmp_path / "chain.json")
    a = Blockchain(net.authority["public_key"], difficulty=DIFF, storage_path=path)
    net.register_all(bc=a)
    net.create(bc=a); a.mine()
    b = Blockchain(net.authority["public_key"], difficulty=DIFF, storage_path=path)
    assert len(b.chain) == 3 and "SHP-1001" in b.state["shipments"] and b.load_warning is None


def test_corrupted_file_is_quarantined(net, tmp_path):
    path = tmp_path / "chain.json"
    path.write_text("{ not json")
    bc = Blockchain(net.authority["public_key"], difficulty=DIFF, storage_path=str(path))
    assert len(bc.chain) == 1 and bc.load_warning and not path.exists()


def test_tampered_file_is_rejected_on_load(net, tmp_path):
    path = tmp_path / "chain.json"
    a = Blockchain(net.authority["public_key"], difficulty=DIFF, storage_path=str(path))
    net.register_all(bc=a)
    saved = json.loads(path.read_text())
    saved["chain"][1]["transactions"][0]["data"]["name"] = "Mallory"
    path.write_text(json.dumps(saved))
    b = Blockchain(net.authority["public_key"], difficulty=DIFF, storage_path=str(path))
    assert len(b.chain) == 1 and "rejected" in b.load_warning


def test_pending_limit(net, monkeypatch):
    import tradechain.blockchain as m
    monkeypatch.setattr(m, "MAX_PENDING", 2)
    net.send(net.authority, "REGISTER_PARTICIPANT", "", {"public_key": net.exporter["public_key"], "name": "a", "role": "EXPORTER", "country": "CN"})
    net.send(net.authority, "REGISTER_PARTICIPANT", "", {"public_key": net.carrier["public_key"], "name": "b", "role": "CARRIER", "country": "SG"})
    with pytest.raises(TxError):
        net.send(net.authority, "REGISTER_PARTICIPANT", "", {"public_key": net.port["public_key"], "name": "c", "role": "PORT", "country": "CA"})
