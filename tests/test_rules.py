"""Business rules: who may record what, in which order."""
import pytest

from tradechain import crypto
from tradechain.ledger import TxError


def reject(fn, text):
    with pytest.raises(TxError) as e:
        fn()
    assert text.lower() in str(e.value).lower()


# ------------------------------------------------------------- registration
def test_only_authority_registers(net):
    w = net.exporter
    reject(lambda: net.send(w, "REGISTER_PARTICIPANT", "", {"public_key": w["public_key"], "name": "x", "role": "EXPORTER", "country": "CN"}),
           "only the Trade Authority")


def test_register_validations(net):
    a, pub = net.authority, net.exporter["public_key"]
    base = {"public_key": pub, "name": "X", "role": "EXPORTER", "country": "CN"}
    reject(lambda: net.send(a, "REGISTER_PARTICIPANT", "", {**base, "role": "KING"}), "role")
    reject(lambda: net.send(a, "REGISTER_PARTICIPANT", "", {**base, "country": "china"}), "country")
    reject(lambda: net.send(a, "REGISTER_PARTICIPANT", "", {**base, "name": ""}), "name")
    reject(lambda: net.send(a, "REGISTER_PARTICIPANT", "", {**base, "public_key": "abc"}), "public key")
    reject(lambda: net.send(a, "REGISTER_PARTICIPANT", "", {**base, "public_key": a["public_key"]}), "authority")


def test_duplicate_registration_rejected(net):
    net.register_all()
    reject(lambda: net.send(net.authority, "REGISTER_PARTICIPANT", "", {
        "public_key": net.exporter["public_key"], "name": "again", "role": "EXPORTER", "country": "CN"}), "already registered")


# ------------------------------------------------------------- shipments
def test_unregistered_sender_cannot_create(net):
    net.register_all(skip=("exporter",))
    reject(net.create, "not a registered")


def test_only_exporter_creates(net):
    net.register_all()
    reject(lambda: net.send(net.carrier, "CREATE_SHIPMENT", "SHP-9", {}), "only an EXPORTER")


def test_create_shipment_validation(net):
    net.register_all()
    good = {"goods": "g", "hs_code": "853931", "quantity": 1, "value_usd": 10, "origin_country": "CN",
            "destination_country": "CA", "importer": net.importer["public_key"], "invoice_hash": "a" * 64}
    send = lambda sid="SHP-1", **o: net.send(net.exporter, "CREATE_SHIPMENT", sid, {**good, **o})
    reject(lambda: send(sid="bad id"), "shipment_id")
    reject(lambda: send(quantity=0), "quantity")
    reject(lambda: send(quantity=True), "quantity")
    reject(lambda: send(value_usd=-5), "value_usd")
    reject(lambda: send(hs_code="12"), "hs_code")
    reject(lambda: send(origin_country="US"), "origin_country")
    reject(lambda: send(destination_country="CN", importer=net.importer["public_key"]), "differ")
    reject(lambda: send(importer=net.carrier["public_key"]), "importer")
    reject(lambda: send(importer=net.importer_us["public_key"]), "importer's country")
    reject(lambda: send(invoice_hash="xyz"), "invoice_hash")
    reject(lambda: send(goods=""), "goods")


def test_duplicate_shipment_id_rejected(net):
    net.register_all()
    net.create()
    reject(net.create, "already exists")           # pending duplicate
    net.bc.mine()
    reject(net.create, "already exists")           # confirmed duplicate


# ------------------------------------------------------------- customs & custody
def test_goods_cannot_leave_before_export_clearance(net):
    net.register_all(); net.create(); net.bc.mine()
    reject(lambda: net.hand(net.exporter, net.carrier), "export customs clearance")


def test_only_custodian_can_hand_over(net):
    net.register_all(); net.create(); net.export_clear(); net.bc.mine()
    reject(lambda: net.hand(net.carrier, net.port), "current custodian")
    reject(lambda: net.hand(net.importer, net.port), "current custodian")


def test_handover_recipient_rules(net):
    net.register_all(); net.create(); net.export_clear(); net.bc.mine()
    reject(lambda: net.hand(net.exporter, net.customs_cn), "CARRIER, PORT or IMPORTER")
    reject(lambda: net.hand(net.exporter, net.exporter), "yourself")
    reject(lambda: net.hand(net.exporter, {"public_key": "00"}), "not a registered")
    reject(lambda: net.hand(net.exporter, net.importer), "IMPORT customs clearance")


def test_wrong_country_customs_rejected(net):
    net.register_all(); net.create(); net.bc.mine()
    reject(lambda: net.send(net.customs_ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "EXPORT", "decision": "CLEARED"}), "customs officer of CN")


def test_non_customs_cannot_decide(net):
    net.register_all(); net.create(); net.bc.mine()
    reject(lambda: net.send(net.carrier, "CUSTOMS_DECISION", "SHP-1001", {"side": "EXPORT", "decision": "CLEARED"}), "only CUSTOMS")


def test_import_clearance_requires_goods_in_transit(net):
    net.register_all(); net.create(); net.export_clear(); net.bc.mine()
    reject(lambda: net.send(net.customs_ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "IMPORT", "decision": "CLEARED"}), "in transit")


def test_hold_requires_reason_and_blocks_movement(net):
    net.register_all(); net.create(); net.export_clear(); net.hand(net.exporter, net.carrier); net.bc.mine()
    reject(lambda: net.send(net.customs_ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "IMPORT", "decision": "HELD"}), "reason")
    net.send(net.customs_ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "IMPORT", "decision": "HELD", "reason": "inspection"})
    net.bc.mine()
    assert net.bc.state["shipments"]["SHP-1001"]["status"] == "HELD"
    reject(lambda: net.hand(net.carrier, net.port), "hold")
    net.send(net.customs_ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "IMPORT", "decision": "CLEARED"})
    net.bc.mine()
    assert net.bc.state["shipments"]["SHP-1001"]["status"] == "IMPORT_CLEARED"


def test_rejected_is_final(net):
    net.register_all(); net.create()
    net.send(net.customs_cn, "CUSTOMS_DECISION", "SHP-1001", {"side": "EXPORT", "decision": "REJECTED", "reason": "banned goods"})
    net.bc.mine()
    assert net.bc.state["shipments"]["SHP-1001"]["status"] == "REJECTED"
    reject(net.export_clear, "REJECTED")


def test_full_happy_path(net):
    net.register_all(); net.create(); net.export_clear()
    net.hand(net.exporter, net.carrier, loc="Shenzhen")
    net.send(net.carrier, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "BOL", "doc_hash": "b" * 64})
    net.hand(net.carrier, net.port, loc="Vancouver")
    net.send(net.customs_ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "IMPORT", "decision": "CLEARED"})
    net.hand(net.port, net.importer, loc="Toronto")
    net.send(net.importer, "DELIVERY_CONFIRM", "SHP-1001", {"condition": "GOOD"})
    net.bc.mine()
    s = net.bc.state["shipments"]["SHP-1001"]
    assert s["status"] == "DELIVERED" and s["custodian"] == net.importer["public_key"]
    assert len(s["history"]) == 8 and s["history"][0]["block"] == 3
    assert net.bc.validate() == (True, None)
    reject(lambda: net.send(net.importer, "DELIVERY_CONFIRM", "SHP-1001", {"condition": "GOOD"}), "DELIVERED")


def test_delivery_only_by_importer_after_clearance(net):
    net.register_all(); net.create(); net.export_clear(); net.hand(net.exporter, net.carrier); net.bc.mine()
    reject(lambda: net.send(net.carrier, "DELIVERY_CONFIRM", "SHP-1001", {"condition": "GOOD"}), "only the importer")
    reject(lambda: net.send(net.importer, "DELIVERY_CONFIRM", "SHP-1001", {"condition": "GOOD"}), "custody")


# ------------------------------------------------------------- documents
def test_attach_document_rules(net):
    net.register_all(); net.create(); net.bc.mine()
    reject(lambda: net.send(net.outsider, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "X", "doc_hash": "c" * 64}), "not a party")
    reject(lambda: net.send(net.exporter, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "X", "doc_hash": "zz"}), "doc_hash")
    reject(lambda: net.send(net.exporter, "ATTACH_DOCUMENT", "NOPE-1", {"doc_type": "X", "doc_hash": "c" * 64}), "does not exist")
    net.send(net.exporter, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "PACKING_LIST", "doc_hash": "c" * 64})
    reject(lambda: net.send(net.exporter, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "PACKING_LIST", "doc_hash": "c" * 64}), "already attached")
    net.bc.mine()
    assert "c" * 64 in net.bc.state["doc_index"]
    # customs of origin/destination country may attach too
    net.send(net.customs_ca, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "DUTY_RECEIPT", "doc_hash": "d" * 64})


# ------------------------------------------------------------- transaction integrity
def test_forged_signature_rejected(net):
    net.register_all()
    tx = crypto.build_transaction(net.exporter["private_key"], "CREATE_SHIPMENT", "SHP-7", {})
    tx["sender"] = net.carrier["public_key"]
    reject(lambda: net.bc.add_transaction(tx), "invalid signature")


def test_modified_transaction_rejected(net):
    net.register_all()
    tx = crypto.build_transaction(net.exporter["private_key"], "HANDOVER", "SHP-1", {"to": "a", "location": "b"})
    tx["data"]["location"] = "c"
    reject(lambda: net.bc.add_transaction(tx), "invalid signature")


def test_replay_rejected(net):
    net.register_all()
    tx = net.create()
    net.bc.mine()
    reject(lambda: net.bc.add_transaction(tx), "duplicate")


def test_schema_errors(net):
    for bad in (None, [], "x", {}, {"type": "HANDOVER"}):
        with pytest.raises(TxError):
            net.bc.add_transaction(bad)
    tx = crypto.build_transaction(net.exporter["private_key"], "HANDOVER", "S", {})
    with pytest.raises(TxError):
        net.bc.add_transaction({**tx, "type": "GENESIS"})
    with pytest.raises(TxError):
        net.bc.add_transaction({**tx, "timestamp": "now"})
    with pytest.raises(TxError):
        net.bc.add_transaction({**tx, "data": "oops"})
    big = crypto.build_transaction(net.exporter["private_key"], "HANDOVER", "S", {"note": "x" * 5000})
    reject(lambda: net.bc.add_transaction(big), "too large")


def test_future_timestamp_rejected(net, monkeypatch):
    import time
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 3600)
    tx = crypto.build_transaction(net.authority["private_key"], "REGISTER_PARTICIPANT", "", {})
    monkeypatch.setattr(time, "time", real)
    reject(lambda: net.bc.add_transaction(tx), "future")


def test_failed_tx_leaves_state_untouched(net):
    net.register_all()
    before = len(net.bc.pending)
    with pytest.raises(TxError):
        net.hand(net.exporter, net.carrier)  # shipment doesn't exist
    assert len(net.bc.pending) == before
