"""HTTP API of the node and the wallet."""
import io

import pytest

import node as node_mod
import wallet as wallet_mod
from tradechain import crypto
from tradechain.blockchain import Blockchain

from conftest import DIFF


@pytest.fixture
def client(net):
    app = node_mod.create_app(net.bc, allow_tamper=True)
    return app.test_client()


def post(client, path, tx):
    return client.post(path, json=tx)


def test_pages_render(client):
    for p in ("/", "/shipments", "/explorer", "/verify", "/network"):
        assert client.get(p).status_code == 200


def test_submit_mine_and_track(net, client):
    net.register_all()
    tx = crypto.build_transaction(net.exporter["private_key"], "CREATE_SHIPMENT", "SHP-5000", {
        "goods": "Coffee", "hs_code": "090111", "quantity": 20, "value_usd": 900, "origin_country": "CN",
        "destination_country": "CA", "importer": net.importer["public_key"], "invoice_hash": "a" * 64})
    r = post(client, "/api/transactions/new", tx)
    assert r.status_code == 201
    assert client.get("/api/pending").json["transactions"][0]["tx_id"] == tx["tx_id"]
    assert client.get("/api/shipments/SHP-5000").status_code == 404     
    
    assert client.post("/api/mine").status_code == 200
    s = client.get("/api/shipments/shp-5000").json                      
    assert s["status"] == "CREATED" and s["exporter"] == "exporter" and s["history"][0]["block"] == 3
    assert client.get("/api/shipments").json["shipments"][0]["id"] == "SHP-5000"


def test_bad_requests(net, client):
    assert post(client, "/api/transactions/new", [1]).status_code == 400
    assert client.post("/api/transactions/new", data="not json", content_type="application/json").status_code == 400
    assert post(client, "/api/transactions/new", {"type": "HANDOVER"}).status_code == 406
    tx = crypto.build_transaction(net.exporter["private_key"], "HANDOVER", "NOPE-1", {})
    r = post(client, "/api/transactions/new", tx)
    assert r.status_code == 406 and "error" in r.json
    assert client.post("/api/mine").status_code == 409             
    assert client.get("/api/shipments/ZZZ").status_code == 404
    assert client.get("/api/unknown").status_code == 404


def test_document_verification(net, client):
    net.register_all(); net.create(); net.bc.mine()
    good = b"invoice-SHP-1001"
    r = client.post("/api/documents/verify", data={"file": (io.BytesIO(good), "inv.pdf")}, content_type="multipart/form-data")
    assert r.json["found"] and r.json["matches"][0]["shipment_id"] == "SHP-1001"
    forged = client.post("/api/documents/verify", data={"file": (io.BytesIO(good + b"!"), "inv.pdf")}, content_type="multipart/form-data")
    assert forged.json["found"] is False
    assert client.post("/api/documents/verify", json={"hash": crypto.sha256_hex(good)}).json["found"]
    assert client.post("/api/documents/verify", json={"hash": "short"}).status_code == 400
    assert client.post("/api/documents/verify", json={}).status_code == 400


def test_upload_too_large(client):
    big = io.BytesIO(b"0" * (6 * 1024 * 1024))
    r = client.post("/api/documents/verify", data={"file": (big, "big.bin")}, content_type="multipart/form-data")
    assert r.status_code == 413


def test_validate_and_tamper_endpoints(net, client):
    net.register_all(); net.create(); net.bc.mine()
    assert client.get("/api/validate").json["valid"] is True
    assert client.post("/api/debug/tamper").status_code == 200
    v = client.get("/api/validate").json
    assert v["valid"] is False and "block" in v["error"]
    assert client.get("/api/info").json["chain_valid"] is False


def test_tamper_endpoint_disabled_by_default(net):
    c = node_mod.create_app(net.bc).test_client()
    assert c.post("/api/debug/tamper").status_code == 404


def test_node_registration_and_resolve(net, client, monkeypatch):
    assert client.post("/api/nodes/register", json={}).status_code == 400
    assert client.post("/api/nodes/register", json={"nodes": ["ftp://bad"]}).status_code == 400
    assert client.post("/api/nodes/register", json={"nodes": "127.0.0.1:5002, 127.0.0.1:5003"}).status_code == 200
    assert client.get("/api/nodes").json["nodes"] == ["127.0.0.1:5002", "127.0.0.1:5003"]
    peer = Blockchain(net.authority["public_key"], difficulty=DIFF)
    net.register_all(bc=peer)
    monkeypatch.setattr(node_mod, "fetch_peer_chain", lambda n: peer.chain)
    r = client.post("/api/nodes/resolve").json
    assert r["replaced"] is True and r["blocks"] == 2
    assert client.post("/api/nodes/resolve").json["replaced"] is False

@pytest.fixture
def wclient():
    return wallet_mod.create_app().test_client()


def test_wallet_new_and_sign(wclient):
    w = wclient.get("/api/wallet/new").json
    assert crypto.is_valid_public_key(w["public_key"])
    r = wclient.post("/api/sign", json={"private_key": w["private_key"], "type": "HANDOVER", "shipment_id": " shp-1 ", "data": {"x": 1}})
    tx = r.json["transaction"]
    assert tx["sender"] == w["public_key"] and tx["shipment_id"] == "SHP-1"
    assert crypto.verify_transaction_signature(tx)


def test_wallet_sign_errors(wclient):
    assert wclient.post("/api/sign", json={"private_key": "zz", "type": "HANDOVER", "data": {}}).status_code == 400
    assert wclient.post("/api/sign", json={"private_key": "", "type": "GENESIS", "data": {}}).status_code == 400
    assert wclient.post("/api/sign", json={"type": "HANDOVER", "data": []}).status_code == 400


def test_wallet_submit_refuses_foreign_hosts(wclient):
    r = wclient.post("/api/submit", json={"node": "http://evil.example.com", "transaction": {}})
    assert r.status_code == 400
    r = wclient.post("/api/submit", json={"node": "http://127.0.0.1:1", "transaction": {}})
    assert r.status_code == 502


def test_wallet_hash_file(wclient):
    r = wclient.post("/api/hash-file", data={"file": (io.BytesIO(b"abc"), "a.txt")}, content_type="multipart/form-data")
    assert r.json["sha256"] == crypto.sha256_hex(b"abc")
    assert wclient.post("/api/hash-file").status_code == 400
    assert wclient.get("/").status_code == 200 and wclient.get("/event").status_code == 200
