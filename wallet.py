"""TradeChain wallet: create keys, build + digitally sign trade events, submit to a node.

    python wallet.py               # wallet on http://127.0.0.1:8000

Like the class example (blockchain_client.py) this is a separate app from the node.
DEMO NOTE: keys are kept in the browser's localStorage so the demo is easy to follow;
a production wallet would use a hardware key or secure enclave.
"""
import argparse
import json
import os
from urllib.parse import urlparse

import requests
from flask import Flask, jsonify, render_template, request

from tradechain import crypto, demo, ledger

ALLOWED_HOSTS = {"127.0.0.1", "localhost"} | {
    h for h in os.environ.get("TRADECHAIN_ALLOWED_NODES", "").split(",") if h}


def create_app() -> Flask:
    app = Flask(__name__, template_folder="templates/wallet")

    @app.route("/")
    def page_wallets():
        return render_template("wallets.html", active="wallets")

    @app.route("/event")
    def page_event():
        return render_template("event.html", active="event")

    @app.get("/api/wallet/new")
    def new_wallet():
        priv, pub = crypto.generate_keypair()
        return jsonify(private_key=priv, public_key=pub, fingerprint=crypto.fingerprint(pub))

    @app.get("/api/demo-wallets")
    def demo_wallets():
        authority, wallets = demo.ensure_setup()
        out = [{**authority}] + wallets
        for w in out:
            w["fingerprint"] = crypto.fingerprint(w["public_key"])
        return jsonify(wallets=out)

    @app.post("/api/sign")
    def sign():
        body = request.get_json(silent=True) or {}
        priv, tx_type = body.get("private_key", ""), body.get("type")
        data, sid = body.get("data", {}), body.get("shipment_id", "")
        if tx_type not in ledger.TX_TYPES or tx_type == "GENESIS":
            return jsonify(error="unknown event type"), 400
        if not isinstance(data, dict) or not isinstance(sid, str):
            return jsonify(error="'data' must be an object"), 400
        try:
            tx = crypto.build_transaction(priv, tx_type, sid.strip().upper(), data)
        except (ValueError, TypeError):
            return jsonify(error="private key is not valid"), 400
        return jsonify(transaction=tx)

    @app.post("/api/submit")
    def submit():
        body = request.get_json(silent=True) or {}
        node, tx = str(body.get("node", "")), body.get("transaction")
        u = urlparse(node if "//" in node else "http://" + node)
        if u.scheme not in ("http", "https") or u.hostname not in ALLOWED_HOSTS:
            return jsonify(error="node address must be localhost / 127.0.0.1 (see TRADECHAIN_ALLOWED_NODES)"), 400
        try:
            r = requests.post(f"{u.scheme}://{u.netloc}/api/transactions/new", json=tx, timeout=10)
            return jsonify(r.json()), r.status_code
        except (requests.RequestException, ValueError):
            return jsonify(error=f"could not reach a TradeChain node at {u.netloc}"), 502

    @app.post("/api/hash-file")
    def hash_file():
        import hashlib
        f = request.files.get("file")
        if not f:
            return jsonify(error="no file"), 400
        return jsonify(sha256=hashlib.sha256(f.read()).hexdigest(), filename=f.filename)

    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
    return app


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("-p", "--port", type=int, default=8000)
    args = ap.parse_args()
    create_app().run(host="127.0.0.1", port=args.port, debug=False)
