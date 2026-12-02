"""Cryptographic helpers for TradeChain.

Adapted from the class example (blockchain.py / blockchain_client.py):
  * RSA key pairs, keys exchanged as hex-encoded DER (same idea as the class code)
  * PKCS#1 v1.5 signatures, but with SHA-256 instead of SHA-1 (SHA-1 is broken)
  * canonical JSON so that a signature/hash is identical on every node
"""
import binascii
import hashlib
import json
import secrets
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

KEY_BITS = 2048


def canonical(obj) -> bytes:
    """Deterministic JSON encoding (sorted keys, no whitespace)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def generate_keypair():
    """Return (private_key_hex, public_key_hex) - DER encoded, hex string."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=KEY_BITS)
    priv_der = private.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_der = private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return binascii.hexlify(priv_der).decode("ascii"), binascii.hexlify(pub_der).decode("ascii")


def _load_private(private_hex: str):
    return serialization.load_der_private_key(binascii.unhexlify(private_hex), password=None)


def _load_public(public_hex: str):
    return serialization.load_der_public_key(binascii.unhexlify(public_hex))


def is_valid_public_key(public_hex) -> bool:
    if not isinstance(public_hex, str) or not public_hex or len(public_hex) > 2000:
        return False
    try:
        return isinstance(_load_public(public_hex), rsa.RSAPublicKey)
    except (ValueError, binascii.Error, TypeError):
        return False


def public_from_private(private_hex: str) -> str:
    pub = _load_private(private_hex).public_key()
    der = pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return binascii.hexlify(der).decode("ascii")


def fingerprint(public_hex: str) -> str:
    """Short, human friendly id for a public key (first 16 hex chars of its SHA-256)."""
    try:
        return sha256_hex(binascii.unhexlify(public_hex))[:16]
    except (binascii.Error, TypeError, ValueError):
        return "invalid-key"


def sign(private_hex: str, message: bytes) -> str:
    sig = _load_private(private_hex).sign(message, padding.PKCS1v15(), hashes.SHA256())
    return binascii.hexlify(sig).decode("ascii")


def verify(public_hex: str, signature_hex: str, message: bytes) -> bool:
    try:
        _load_public(public_hex).verify(
            binascii.unhexlify(signature_hex), message, padding.PKCS1v15(), hashes.SHA256()
        )
        return True
    except (InvalidSignature, ValueError, binascii.Error, TypeError):
        return False


# ---------------------------------------------------------------- transactions
BODY_KEYS = ("type", "sender", "shipment_id", "data", "timestamp", "nonce")


def tx_body(tx: dict) -> dict:
    return {k: tx[k] for k in BODY_KEYS}


def build_transaction(private_hex: str, tx_type: str, shipment_id: str, data: dict) -> dict:
    """Create and sign a transaction. The sender is derived from the private key."""
    body = {
        "type": tx_type,
        "sender": public_from_private(private_hex),
        "shipment_id": shipment_id or "",
        "data": data,
        "timestamp": int(time.time() * 1000),
        "nonce": secrets.token_hex(8),
    }
    message = canonical(body)
    return {**body, "tx_id": sha256_hex(message), "signature": sign(private_hex, message)}


def verify_transaction_signature(tx: dict) -> bool:
    """True only if tx_id matches the body AND the signature is valid for tx['sender']."""
    try:
        message = canonical(tx_body(tx))
        return tx["tx_id"] == sha256_hex(message) and verify(tx["sender"], tx["signature"], message)
    except (KeyError, TypeError):
        return False


# ---------------------------------------------------------------- merkle / blocks
def merkle_root(tx_ids) -> str:
    level = list(tx_ids)
    if not level:
        return sha256_hex(b"")
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [sha256_hex((level[i] + level[i + 1]).encode()) for i in range(0, len(level), 2)]
    return level[0]


HEADER_KEYS = ("index", "timestamp", "previous_hash", "merkle_root", "nonce", "miner", "difficulty")


def block_hash(block: dict) -> str:
    return sha256_hex(canonical({k: block[k] for k in HEADER_KEYS}))


def meets_difficulty(hash_hex: str, difficulty: int) -> bool:
    return hash_hex.startswith("0" * difficulty)
