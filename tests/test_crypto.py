"""Hashing, digital signatures and merkle tree."""
from tradechain import crypto


def test_keypair_and_fingerprint():
    priv, pub = crypto.generate_keypair()
    assert crypto.is_valid_public_key(pub)
    assert crypto.public_from_private(priv) == pub
    assert len(crypto.fingerprint(pub)) == 16
    assert crypto.fingerprint("zz") == "invalid-key"


def test_sign_and_verify_roundtrip():
    priv, pub = crypto.generate_keypair()
    sig = crypto.sign(priv, b"hello")
    assert crypto.verify(pub, sig, b"hello")


def test_signature_fails_for_changed_message():
    priv, pub = crypto.generate_keypair()
    assert not crypto.verify(pub, crypto.sign(priv, b"hello"), b"hellO")


def test_signature_fails_for_wrong_key():
    p1, _ = crypto.generate_keypair()
    _, pub2 = crypto.generate_keypair()
    assert not crypto.verify(pub2, crypto.sign(p1, b"x"), b"x")


def test_verify_handles_garbage_without_crashing():
    _, pub = crypto.generate_keypair()
    assert not crypto.verify(pub, "not-hex", b"x")
    assert not crypto.verify("not-a-key", "00", b"x")
    assert not crypto.verify(pub, None, b"x")


def test_invalid_public_keys_rejected():
    assert not crypto.is_valid_public_key("")
    assert not crypto.is_valid_public_key("abcd")
    assert not crypto.is_valid_public_key(None)
    assert not crypto.is_valid_public_key("00" * 5000)


def test_canonical_json_is_order_independent():
    assert crypto.canonical({"b": 1, "a": 2}) == crypto.canonical({"a": 2, "b": 1})


def test_transaction_tamper_detected():
    priv, _ = crypto.generate_keypair()
    tx = crypto.build_transaction(priv, "HANDOVER", "SHP-1", {"to": "x", "location": "y"})
    assert crypto.verify_transaction_signature(tx)
    tx["data"]["location"] = "elsewhere"
    assert not crypto.verify_transaction_signature(tx)


def test_transaction_sender_swap_detected():
    p1, _ = crypto.generate_keypair()
    _, pub2 = crypto.generate_keypair()
    tx = crypto.build_transaction(p1, "HANDOVER", "SHP-1", {})
    tx["sender"] = pub2
    assert not crypto.verify_transaction_signature(tx)


def test_merkle_root_changes_with_any_tx_and_order():
    a = crypto.merkle_root(["1", "2", "3"])
    assert a != crypto.merkle_root(["1", "2", "4"])
    assert a != crypto.merkle_root(["2", "1", "3"])
    assert crypto.merkle_root([]) == crypto.sha256_hex(b"")
    assert crypto.merkle_root(["1"]) == "1"


def test_difficulty_check():
    assert crypto.meets_difficulty("00ab", 2)
    assert not crypto.meets_difficulty("0aab", 2)
