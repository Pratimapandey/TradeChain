"""Fill a RUNNING node with demo data: registers participants and runs two shipments.

    python node.py &            # in another terminal
    python seed_demo.py         # default http://127.0.0.1:5001

Shipment SHP-1001 (Shenzhen -> Vancouver, LED panels) is completed end-to-end.
Shipment SHP-2002 (apparel) is left HELD by Canadian customs so you can continue the demo
from the wallet UI (clear it, hand it over, confirm delivery...).
"""
import hashlib
import sys

import requests

from tradechain import crypto, demo

NODE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5001"


def send(wallet, tx_type, sid, data):
    tx = crypto.build_transaction(wallet["private_key"], tx_type, sid, data)
    r = requests.post(f"{NODE}/api/transactions/new", json=tx, timeout=10)
    if r.status_code != 201:
        sys.exit(f"{tx_type} {sid} rejected: {r.json().get('error')}")


def mine():
    r = requests.post(f"{NODE}/api/mine", timeout=120)
    print("  mined block", r.json().get("block_number"))


def main():
    authority, wallets = demo.ensure_setup()
    by = {(w["role"], w["country"]): w for w in wallets}
    exp, imp = by[("EXPORTER", "CN")], by[("IMPORTER", "CA")]
    cn, ca = by[("CUSTOMS", "CN")], by[("CUSTOMS", "CA")]
    carrier, port = by[("CARRIER", "SG")], by[("PORT", "CA")]

    print("Registering participants...")
    for w in wallets:
        send(authority, "REGISTER_PARTICIPANT", "", {"public_key": w["public_key"], "name": w["name"],
                                                     "role": w["role"], "country": w["country"]})
    mine()

    def invoice(text):
        return hashlib.sha256(text.encode()).hexdigest()

    print("Shipment SHP-1001: full journey...")
    send(exp, "CREATE_SHIPMENT", "SHP-1001", {"goods": "LED display panels", "hs_code": "853931", "quantity": 500,
         "value_usd": 42000, "origin_country": "CN", "destination_country": "CA",
         "importer": imp["public_key"], "invoice_hash": invoice("INVOICE-1001 LED panels USD 42000")})
    send(cn, "CUSTOMS_DECISION", "SHP-1001", {"side": "EXPORT", "decision": "CLEARED", "reason": "Documents verified"})
    mine()
    send(exp, "HANDOVER", "SHP-1001", {"to": carrier["public_key"], "location": "Shenzhen terminal", "note": "Container MSKU1234567 sealed"})
    send(carrier, "ATTACH_DOCUMENT", "SHP-1001", {"doc_type": "BILL_OF_LADING", "doc_hash": invoice("BOL-1001"), "description": "Ocean bill of lading"})
    mine()
    send(carrier, "HANDOVER", "SHP-1001", {"to": port["public_key"], "location": "Port of Vancouver"})
    send(ca, "CUSTOMS_DECISION", "SHP-1001", {"side": "IMPORT", "decision": "CLEARED", "reason": "Duties paid"})
    mine()
    send(port, "HANDOVER", "SHP-1001", {"to": imp["public_key"], "location": "Maple Retail DC, Toronto"})
    send(imp, "DELIVERY_CONFIRM", "SHP-1001", {"condition": "GOOD", "note": "500/500 units counted"})
    mine()

    print("Shipment SHP-2002: stopped on import hold...")
    send(exp, "CREATE_SHIPMENT", "SHP-2002", {"goods": "Cotton apparel", "hs_code": "610910", "quantity": 12000,
         "value_usd": 96000, "origin_country": "CN", "destination_country": "CA",
         "importer": imp["public_key"], "invoice_hash": invoice("INVOICE-2002 apparel USD 96000")})
    send(cn, "CUSTOMS_DECISION", "SHP-2002", {"side": "EXPORT", "decision": "CLEARED"})
    mine()
    send(exp, "HANDOVER", "SHP-2002", {"to": carrier["public_key"], "location": "Shenzhen terminal"})
    mine()
    send(ca, "CUSTOMS_DECISION", "SHP-2002", {"side": "IMPORT", "decision": "HELD", "reason": "Origin certificate missing"})
    mine()
    print("Done. Open http://127.0.0.1:5001/shipments")


if __name__ == "__main__":
    main()
