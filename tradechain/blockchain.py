"""The TradeChain blockchain: blocks, proof of work, validation, consensus, persistence."""
import copy
import json
import os
import threading
import time
from urllib.parse import urlparse
from uuid import uuid4

from . import crypto, ledger
from .ledger import ChainError, TxError

DEFAULT_DIFFICULTY = 4
MAX_TX_PER_BLOCK = 50
MAX_PENDING = 500
MAX_CLOCK_SKEW_MS = 10 * 60 * 1000


def make_genesis(authority_public_key: str) -> dict:
    """Deterministic genesis block: every node derives the identical block from the
    authority's public key, so nodes with a different authority can never merge chains."""
    tx = {
        "type": "GENESIS", "sender": authority_public_key, "shipment_id": "",
        "data": {"network": "TradeChain", "authority": authority_public_key},
        "timestamp": 1, "nonce": "0" * 16, "tx_id": "", "signature": "",
    }
    tx["tx_id"] = crypto.sha256_hex(crypto.canonical(crypto.tx_body(tx)))
    block = {
        "index": 1, "timestamp": 1, "previous_hash": "0" * 64,
        "merkle_root": crypto.merkle_root([tx["tx_id"]]), "nonce": 0,
        "miner": "genesis", "difficulty": 0, "transactions": [tx],
    }
    block["hash"] = crypto.block_hash(block)
    return block


def replay_chain(chain: list, authority_public_key: str, min_difficulty: int):
    """Fully validate a chain from scratch and return the resulting ledger state.
    Raises ChainError describing the first problem found."""
    if not isinstance(chain, list) or not chain:
        raise ChainError("chain is empty")
    expected = make_genesis(authority_public_key)
    if chain[0] != expected:
        raise ChainError("genesis block does not match this network's authority")
    state = ledger.new_state(authority_public_key)
    state["seen_tx"].add(expected["transactions"][0]["tx_id"])

    for i in range(1, len(chain)):
        b, prev = chain[i], chain[i - 1]
        where = f"block {i + 1}"
        try:
            for k in (*crypto.HEADER_KEYS, "hash", "transactions"):
                if k not in b:
                    raise ChainError(f"{where}: missing field '{k}'")
            if b["index"] != i + 1:
                raise ChainError(f"{where}: wrong index")
            if b["previous_hash"] != crypto.block_hash(prev):
                raise ChainError(f"{where}: previous_hash does not match block {i} (chain was altered)")
            if not isinstance(b["transactions"], list) or not 0 < len(b["transactions"]) <= MAX_TX_PER_BLOCK:
                raise ChainError(f"{where}: invalid transaction count")
            if not isinstance(b["difficulty"], int) or b["difficulty"] < min_difficulty:
                raise ChainError(f"{where}: difficulty below network minimum")
            if b["hash"] != crypto.block_hash(b):
                raise ChainError(f"{where}: stored hash does not match contents (block was altered)")
            if not crypto.meets_difficulty(b["hash"], b["difficulty"]):
                raise ChainError(f"{where}: invalid proof of work")
            if not isinstance(b["timestamp"], (int, float)) or b["timestamp"] < prev["timestamp"]:
                raise ChainError(f"{where}: timestamp earlier than previous block")
            ids = [t.get("tx_id") if isinstance(t, dict) else None for t in b["transactions"]]
            if b["merkle_root"] != crypto.merkle_root(ids):
                raise ChainError(f"{where}: merkle root does not match transactions (data was altered)")
            for tx in b["transactions"]:
                ledger.apply_transaction(state, tx, block_index=b["index"])
        except TxError as e:
            raise ChainError(f"{where}: {e}") from None
    return state


class Blockchain:
    def __init__(self, authority_public_key, difficulty=DEFAULT_DIFFICULTY, storage_path=None, node_id=None):
        self.authority = authority_public_key
        self.difficulty = difficulty
        self.storage_path = storage_path
        self.node_id = node_id or uuid4().hex
        self.nodes = set()
        self.lock = threading.RLock()
        self.chain = [make_genesis(authority_public_key)]
        self.state = replay_chain(self.chain, authority_public_key, 0)
        self.pending = []
        self.pending_state = copy.deepcopy(self.state)
        self.load_warning = None
        self._load()

    # ------------------------------------------------------------ persistence
    def _load(self):
        if not self.storage_path or not os.path.exists(self.storage_path):
            return
        try:
            with open(self.storage_path, encoding="utf-8") as f:
                saved = json.load(f)
            if saved.get("authority") != self.authority:
                raise ChainError("saved chain belongs to a different authority")
            state = replay_chain(saved["chain"], self.authority, self.difficulty)
        except (OSError, ValueError, KeyError, ChainError) as e:
            backup = self.storage_path + f".corrupt-{int(time.time())}"
            try:
                os.replace(self.storage_path, backup)
            except OSError:
                backup = "(could not back up)"
            self.load_warning = f"Saved chain was rejected ({e}). Starting from genesis; old file: {backup}"
            return
        self.chain, self.state = saved["chain"], state
        self.pending_state = copy.deepcopy(state)

    def _save(self):
        if not self.storage_path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.storage_path)), exist_ok=True)
        tmp = self.storage_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"authority": self.authority, "chain": self.chain}, f)
        os.replace(tmp, self.storage_path)

    # ------------------------------------------------------------ transactions
    def add_transaction(self, tx: dict) -> int:
        """Validate a signed transaction and queue it for the next block.
        Returns the number of the block it is expected to go into."""
        with self.lock:
            if len(self.pending) >= MAX_PENDING:
                raise TxError("too many pending transactions; mine a block first")
            ledger.validate_schema(tx)
            ts = tx["timestamp"]
            if ts > time.time() * 1000 + MAX_CLOCK_SKEW_MS:
                raise TxError("transaction timestamp is in the future")
            self.pending_state = ledger.apply_safely(self.pending_state, tx)
            self.pending.append(tx)
            return len(self.chain) + 1

    def _rebuild_pending(self):
        state, keep = copy.deepcopy(self.state), []
        for tx in self.pending:
            try:
                ledger.apply_transaction(state, tx)
                keep.append(tx)
            except TxError:
                pass  # no longer valid after the new block / replaced chain
        self.pending, self.pending_state = keep, state

    # ------------------------------------------------------------ mining
    def mine(self) -> dict:
        with self.lock:
            if not self.pending:
                raise TxError("nothing to mine: no pending transactions")
            txs = self.pending[:MAX_TX_PER_BLOCK]
            prev = self.chain[-1]
            block = {
                "index": len(self.chain) + 1,
                "timestamp": max(time.time(), prev["timestamp"]),
                "previous_hash": crypto.block_hash(prev),
                "merkle_root": crypto.merkle_root([t["tx_id"] for t in txs]),
                "nonce": 0,
                "miner": self.node_id,
                "difficulty": self.difficulty,
                "transactions": txs,
            }
            h = crypto.block_hash(block)
            while not crypto.meets_difficulty(h, self.difficulty):   # proof of work
                block["nonce"] += 1
                h = crypto.block_hash(block)
            block["hash"] = h

            new_state = copy.deepcopy(self.state)
            for tx in txs:
                ledger.apply_transaction(new_state, tx, block_index=block["index"])
            self.chain.append(block)
            self.state = new_state
            self.pending = self.pending[len(txs):]
            self._rebuild_pending()
            self._save()
            return block

    # ------------------------------------------------------------ validation / consensus
    def validate(self):
        """Re-verify the whole chain. Returns (True, None) or (False, reason)."""
        with self.lock:
            try:
                replay_chain(self.chain, self.authority, self.difficulty)
                return True, None
            except ChainError as e:
                return False, str(e)

    def register_node(self, node_url: str):
        url = node_url.strip()
        parsed = urlparse(url if "//" in url else "//" + url)
        if parsed.scheme not in ("", "http", "https") or not parsed.hostname:
            raise ValueError("invalid node address")
        try:
            port = parsed.port
        except ValueError:
            raise ValueError("invalid node address") from None
        self.nodes.add(f"{parsed.hostname}:{port}" if port else parsed.hostname)

    def replace_chain(self, chain: list) -> bool:
        """Adopt `chain` if it is fully valid and strictly longer than ours."""
        with self.lock:
            if not isinstance(chain, list):
                return False
            # Longer chains win. An equal-length chain also wins if OUR chain is corrupted
            # (this is how a tampered node heals itself from an honest peer).
            longer = len(chain) > len(self.chain)
            repair = len(chain) == len(self.chain) and not self.validate()[0]
            if not (longer or repair):
                return False
            try:
                state = replay_chain(chain, self.authority, self.difficulty)
            except ChainError:
                return False
            self.chain, self.state = copy.deepcopy(chain), state
            self._rebuild_pending()
            self._save()
            return True

    def resolve_conflicts(self, fetch_chain) -> bool:
        """Longest valid chain wins. `fetch_chain(node) -> list | None` gets a peer's chain."""
        replaced = False
        for node in list(self.nodes):
            try:
                chain = fetch_chain(node)
            except Exception:
                continue
            if chain and self.replace_chain(chain):
                replaced = True
        return replaced
