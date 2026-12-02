"""Business rules of TradeChain: who may record which event about a shipment.

The ledger state (participants, shipments, document index) is a pure function of the
chain: every node replays the same transactions and must reach the same state. That is
what lets nodes validate each other's chains.
"""
import copy
import re

from . import crypto

ROLES = ("EXPORTER", "IMPORTER", "CARRIER", "PORT", "CUSTOMS")
TX_TYPES = (
    "GENESIS",
    "REGISTER_PARTICIPANT",
    "CREATE_SHIPMENT",
    "HANDOVER",
    "CUSTOMS_DECISION",
    "ATTACH_DOCUMENT",
    "DELIVERY_CONFIRM",
)
SHIPMENT_ID_RE = re.compile(r"^[A-Z0-9\-]{4,32}$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
HS_RE = re.compile(r"^[0-9]{4,10}$")
FINAL_STATES = ("DELIVERED", "REJECTED")


class TxError(ValueError):
    """A transaction breaks the rules of the network."""


class ChainError(ValueError):
    """A chain (or block) is invalid."""


def new_state(authority_public_key: str) -> dict:
    return {
        "authority": authority_public_key,
        "participants": {},   # public key -> {name, role, country}
        "shipments": {},      # shipment id -> shipment dict
        "seen_tx": set(),     # tx_ids already recorded (replay protection)
        "doc_index": {},      # sha256 -> [{shipment_id, doc_type, tx_id, block}]
    }


# ------------------------------------------------------------------ helpers
def _need(cond, msg):
    if not cond:
        raise TxError(msg)


def _text(data, key, maxlen=120, required=True):
    val = data.get(key, "")
    if not required and val in ("", None):
        return ""
    _need(isinstance(val, str) and val.strip(), f"'{key}' is required")
    _need(len(val) <= maxlen, f"'{key}' is too long (max {maxlen})")
    return val.strip()


def derive_status(s: dict) -> str:
    if s["delivered"]:
        return "DELIVERED"
    if s["rejected"]:
        return "REJECTED"
    if s["hold"]:
        return "HELD"
    if s["import_cleared"]:
        return "IMPORT_CLEARED"
    if s["handovers"] > 0:
        return "IN_TRANSIT"
    if s["export_cleared"]:
        return "EXPORT_CLEARED"
    return "CREATED"


def _participant(state, key, what="sender"):
    p = state["participants"].get(key)
    _need(p is not None, f"{what} is not a registered participant")
    return p


def _log(state, s, tx, summary, block):
    p = state["participants"].get(tx["sender"], {})
    s["history"].append({
        "tx_id": tx["tx_id"],
        "type": tx["type"],
        "by": tx["sender"],
        "by_name": p.get("name", "Trade Authority"),
        "role": p.get("role", "AUTHORITY"),
        "timestamp": tx["timestamp"],
        "summary": summary,
        "block": block,
    })
    s["status"] = derive_status(s)


# ------------------------------------------------------------------ validation
def validate_schema(tx) -> None:
    _need(isinstance(tx, dict), "transaction must be an object")
    for k in (*crypto.BODY_KEYS, "tx_id", "signature"):
        _need(k in tx, f"missing field '{k}'")
    _need(tx["type"] in TX_TYPES, "unknown transaction type")
    for k in ("sender", "shipment_id", "nonce", "tx_id", "signature"):
        _need(isinstance(tx[k], str), f"'{k}' must be text")
    _need(isinstance(tx["data"], dict), "'data' must be an object")
    _need(isinstance(tx["timestamp"], int) and not isinstance(tx["timestamp"], bool) and tx["timestamp"] > 0,
          "'timestamp' must be a positive integer (ms)")
    _need(len(crypto.canonical(tx["data"])) <= 4000, "'data' is too large")


def apply_transaction(state: dict, tx: dict, block_index=None) -> None:
    """Check `tx` against `state` and apply it. Raises TxError and leaves `state`
    untouched if any rule fails (all checks run before the first mutation)."""
    validate_schema(tx)
    _need(crypto.verify_transaction_signature(tx), "invalid signature or transaction id")
    _need(tx["tx_id"] not in state["seen_tx"], "duplicate transaction (replay)")

    handler = _HANDLERS[tx["type"]]
    handler(state, tx, block_index)
    state["seen_tx"].add(tx["tx_id"])


def _get_shipment(state, tx, allow_final=False):
    s = state["shipments"].get(tx["shipment_id"])
    _need(s is not None, "shipment does not exist")
    if not allow_final:
        _need(s["status"] not in FINAL_STATES, f"shipment is already {s['status']}")
    return s


# -- handlers ---------------------------------------------------------------
def _genesis(state, tx, block):
    raise TxError("GENESIS is only valid inside the genesis block")


def _register(state, tx, block):
    _need(tx["sender"] == state["authority"], "only the Trade Authority can register participants")
    _need(tx["shipment_id"] == "", "shipment_id must be empty for registrations")
    d = tx["data"]
    key = d.get("public_key")
    _need(crypto.is_valid_public_key(key), "'public_key' is not a valid RSA public key")
    _need(key != state["authority"], "the authority cannot register itself as a participant")
    _need(key not in state["participants"], "participant already registered")
    name = _text(d, "name", 80)
    role = d.get("role")
    _need(role in ROLES, f"'role' must be one of {', '.join(ROLES)}")
    country = d.get("country")
    _need(isinstance(country, str) and COUNTRY_RE.match(country), "'country' must be a 2-letter code, e.g. CA")
    state["participants"][key] = {"name": name, "role": role, "country": country}


def _create(state, tx, block):
    p = _participant(state, tx["sender"])
    _need(p["role"] == "EXPORTER", "only an EXPORTER can create a shipment")
    sid = tx["shipment_id"]
    _need(SHIPMENT_ID_RE.match(sid), "shipment_id must be 4-32 chars: A-Z, 0-9, '-'")
    _need(sid not in state["shipments"], "shipment_id already exists")
    d = tx["data"]
    goods = _text(d, "goods", 120)
    hs = d.get("hs_code")
    _need(isinstance(hs, str) and HS_RE.match(hs), "'hs_code' must be 4-10 digits")
    qty = d.get("quantity")
    _need(isinstance(qty, int) and not isinstance(qty, bool) and 0 < qty <= 10**9, "'quantity' must be a positive integer")
    val = d.get("value_usd")
    _need(isinstance(val, (int, float)) and not isinstance(val, bool) and 0 < val <= 10**12,
          "'value_usd' must be a positive number")
    origin, dest = d.get("origin_country"), d.get("destination_country")
    _need(isinstance(dest, str) and COUNTRY_RE.match(dest), "'destination_country' must be a 2-letter code")
    _need(origin == p["country"], "'origin_country' must equal the exporter's registered country")
    _need(dest != origin, "origin and destination must differ (this is a cross-border trade)")
    importer = d.get("importer")
    ip = state["participants"].get(importer)
    _need(ip is not None and ip["role"] == "IMPORTER", "'importer' must be a registered IMPORTER")
    _need(ip["country"] == dest, "importer's country must equal the destination country")
    inv = d.get("invoice_hash")
    _need(isinstance(inv, str) and HEX64_RE.match(inv), "'invoice_hash' must be a SHA-256 hex digest (64 chars)")

    s = {
        "id": sid, "goods": goods, "hs_code": hs, "quantity": qty, "value_usd": val,
        "origin_country": origin, "destination_country": dest,
        "exporter": tx["sender"], "importer": importer, "custodian": tx["sender"],
        "export_cleared": False, "import_cleared": False, "hold": None,
        "rejected": False, "delivered": False, "handovers": 0,
        "documents": [{"doc_type": "COMMERCIAL_INVOICE", "doc_hash": inv, "tx_id": tx["tx_id"], "by": tx["sender"]}],
        "involved": [tx["sender"], importer],
        "status": "CREATED", "history": [],
    }
    state["shipments"][sid] = s
    state["doc_index"].setdefault(inv, []).append(
        {"shipment_id": sid, "doc_type": "COMMERCIAL_INVOICE", "tx_id": tx["tx_id"], "block": block})
    _log(state, s, tx, f"Shipment created: {qty} x {goods} ({origin} -> {dest}), declared value USD {val}", block)


def _handover(state, tx, block):
    p = _participant(state, tx["sender"])
    s = _get_shipment(state, tx)
    _need(s["custodian"] == tx["sender"], "only the current custodian can hand the goods over")
    _need(not s["hold"], "shipment is on customs hold; handover is blocked")
    d = tx["data"]
    to = d.get("to")
    rp = state["participants"].get(to)
    _need(rp is not None, "recipient ('to') is not a registered participant")
    _need(to != tx["sender"], "cannot hand over to yourself")
    _need(rp["role"] in ("CARRIER", "PORT", "IMPORTER"), "goods can only be handed to a CARRIER, PORT or IMPORTER")
    location = _text(d, "location", 120)
    note = _text(d, "note", 300, required=False)
    if p["role"] == "EXPORTER":
        _need(s["export_cleared"], "goods cannot leave the exporter before EXPORT customs clearance")
    if rp["role"] == "IMPORTER":
        _need(to == s["importer"], "only the importer named on the shipment can receive it")
        _need(s["import_cleared"], "goods cannot reach the importer before IMPORT customs clearance")

    s["custodian"] = to
    s["handovers"] += 1
    if to not in s["involved"]:
        s["involved"].append(to)
    _log(state, s, tx, f"Custody: {p['name']} -> {rp['name']} at {location}" + (f" ({note})" if note else ""), block)


def _customs(state, tx, block):
    p = _participant(state, tx["sender"])
    _need(p["role"] == "CUSTOMS", "only CUSTOMS officers can record customs decisions")
    s = _get_shipment(state, tx)
    d = tx["data"]
    side, decision = d.get("side"), d.get("decision")
    _need(side in ("EXPORT", "IMPORT"), "'side' must be EXPORT or IMPORT")
    _need(decision in ("CLEARED", "HELD", "REJECTED"), "'decision' must be CLEARED, HELD or REJECTED")
    reason = _text(d, "reason", 300, required=False)
    _need(decision == "CLEARED" or reason, "a reason is required for HELD / REJECTED")
    needed_country = s["origin_country"] if side == "EXPORT" else s["destination_country"]
    _need(p["country"] == needed_country, f"a customs officer of {needed_country} must decide on the {side} side")
    if s["hold"]:
        _need(s["hold"] == side, f"shipment is on {s['hold']} hold; only that side can decide")
    if side == "EXPORT":
        _need(s["handovers"] == 0, "export clearance must happen before the goods leave the exporter")
        _need(not s["export_cleared"], "export already cleared")
    else:
        _need(s["export_cleared"] and s["handovers"] > 0, "import clearance needs export clearance and goods in transit")
        _need(not s["import_cleared"], "import already cleared")
        _need(not (decision == "HELD" and s["hold"]), "shipment is already on hold")

    if decision == "CLEARED":
        s["hold"] = None
        s[f"{side.lower()}_cleared"] = True
    elif decision == "HELD":
        s["hold"] = side
    else:
        s["rejected"], s["hold"] = True, None
    if p["country"] and tx["sender"] not in s["involved"]:
        s["involved"].append(tx["sender"])
    _log(state, s, tx, f"{side} customs ({p['country']}): {decision}" + (f" - {reason}" if reason else ""), block)


def _attach(state, tx, block):
    p = _participant(state, tx["sender"])
    s = _get_shipment(state, tx)
    is_customs_party = p["role"] == "CUSTOMS" and p["country"] in (s["origin_country"], s["destination_country"])
    _need(tx["sender"] in s["involved"] or is_customs_party, "you are not a party to this shipment")
    d = tx["data"]
    doc_type = _text(d, "doc_type", 60)
    h = d.get("doc_hash")
    _need(isinstance(h, str) and HEX64_RE.match(h), "'doc_hash' must be a SHA-256 hex digest (64 chars)")
    _need(all(doc["doc_hash"] != h for doc in s["documents"]), "this document is already attached")
    desc = _text(d, "description", 200, required=False)
    s["documents"].append({"doc_type": doc_type, "doc_hash": h, "tx_id": tx["tx_id"], "by": tx["sender"]})
    if tx["sender"] not in s["involved"]:
        s["involved"].append(tx["sender"])
    state["doc_index"].setdefault(h, []).append(
        {"shipment_id": s["id"], "doc_type": doc_type, "tx_id": tx["tx_id"], "block": block})
    _log(state, s, tx, f"Document attached: {doc_type}" + (f" - {desc}" if desc else ""), block)


def _deliver(state, tx, block):
    p = _participant(state, tx["sender"])
    s = _get_shipment(state, tx)
    _need(tx["sender"] == s["importer"], "only the importer named on the shipment can confirm delivery")
    _need(s["custodian"] == tx["sender"], "importer must hold custody before confirming delivery")
    _need(s["import_cleared"], "delivery requires IMPORT customs clearance")
    cond = tx["data"].get("condition")
    _need(cond in ("GOOD", "DAMAGED"), "'condition' must be GOOD or DAMAGED")
    note = _text(tx["data"], "note", 300, required=False)
    s["delivered"] = True
    _log(state, s, tx, f"Delivery confirmed by {p['name']}: goods {cond}" + (f" - {note}" if note else ""), block)


_HANDLERS = {
    "GENESIS": _genesis,
    "REGISTER_PARTICIPANT": _register,
    "CREATE_SHIPMENT": _create,
    "HANDOVER": _handover,
    "CUSTOMS_DECISION": _customs,
    "ATTACH_DOCUMENT": _attach,
    "DELIVERY_CONFIRM": _deliver,
}


def apply_safely(state: dict, tx: dict, block_index=None) -> dict:
    """Apply on a copy and return the new state (original untouched on failure)."""
    trial = copy.deepcopy(state)
    apply_transaction(trial, tx, block_index)
    return trial
