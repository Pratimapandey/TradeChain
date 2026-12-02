import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tradechain import crypto  # noqa: E402
from tradechain.blockchain import Blockchain  # noqa: E402

DIFF = 2  # low difficulty keeps tests fast; production default is 4


class Net:
    """A small ready-made trade network used by the tests."""

    def __init__(self):
        self.authority = self._wallet("Trade Authority", "AUTHORITY", "")
        spec = [("exporter", "EXPORTER", "CN"), ("customs_cn", "CUSTOMS", "CN"), ("carrier", "CARRIER", "SG"),
                ("port", "PORT", "CA"), ("customs_ca", "CUSTOMS", "CA"), ("importer", "IMPORTER", "CA"),
                ("importer_us", "IMPORTER", "US"), ("outsider", "CARRIER", "JP")]
        for attr, role, country in spec:
            setattr(self, attr, self._wallet(attr, role, country))
        self.wallets = [getattr(self, a) for a, _, _ in spec]
        self.bc = Blockchain(self.authority["public_key"], difficulty=DIFF)

    @staticmethod
    def _wallet(name, role, country):
        priv, pub = crypto.generate_keypair()
        return {"name": name, "role": role, "country": country, "private_key": priv, "public_key": pub}

    def send(self, w, tx_type, sid, data, bc=None):
        tx = crypto.build_transaction(w["private_key"], tx_type, sid, data)
        (bc or self.bc).add_transaction(tx)
        return tx

    def register_all(self, bc=None, skip=()):
        for w in self.wallets:
            if w["name"] in skip:
                continue
            self.send(self.authority, "REGISTER_PARTICIPANT", "", {
                "public_key": w["public_key"], "name": w["name"], "role": w["role"], "country": w["country"]}, bc)
        (bc or self.bc).mine()

    def create(self, sid="SHP-1001", bc=None, importer=None):
        return self.send(self.exporter, "CREATE_SHIPMENT", sid, {
            "goods": "LED panels", "hs_code": "853931", "quantity": 100, "value_usd": 5000,
            "origin_country": "CN", "destination_country": "CA",
            "importer": (importer or self.importer)["public_key"],
            "invoice_hash": crypto.sha256_hex(b"invoice-" + sid.encode())}, bc)

    def export_clear(self, sid="SHP-1001"):
        return self.send(self.customs_cn, "CUSTOMS_DECISION", sid, {"side": "EXPORT", "decision": "CLEARED"})

    def hand(self, frm, to, sid="SHP-1001", loc="somewhere"):
        return self.send(frm, "HANDOVER", sid, {"to": to["public_key"], "location": loc})


@pytest.fixture(scope="session")
def net_template():
    return Net()


@pytest.fixture
def net(net_template):
    """Fresh blockchain per test, but reuse the (slow to generate) RSA keys."""
    net_template.bc = Blockchain(net_template.authority["public_key"], difficulty=DIFF)
    return net_template
