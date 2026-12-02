"""TradeChain node: blockchain + REST API + web dashboard.

    python node.py                 # node on port 5001
    python node.py -p 5002         # second node (separate chain file) for consensus demos
"""
import argparse
import hashlib
import os

import requests
from flask import Flask, jsonify, render_template, request

from tradechain import demo, ledger
from tradechain.blockchain import DEFAULT_DIFFICULTY, Blockchain
from tradechain.ledger import TxError


def fetch_peer_chain(node: str):
    r = requests.get(f"http://{node}/api/chain", timeout=5)
    return r.json()["chain"] if r.status_code == 200 else None


def create_app(blockchain: Blockchain, allow_tamper: bool = False) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
    bc = blockchain

    def name_of(key):
        p = bc.state["participants"].get(key)
        return p["name"] if p else ("Trade Authority" if key == bc.authority else "unknown")

    def shipment_view(s):
        v = {k: s[k] for k in ("id", "goods", "hs_code", "quantity", "value_usd", "origin_country",
                               "destination_country", "status", "hold", "handovers",
                               "export_cleared", "import_cleared")}
        v.update(exporter=name_of(s["exporter"]), importer=name_of(s["importer"]),
                 custodian=name_of(s["custodian"]), custodian_key=s["custodian"])
        v["documents"] = [{**d, "by_name": name_of(d["by"])} for d in s["documents"]]
        v["history"] = s["history"]
        return v

    # ---------------------------------------------------------------- pages
    @app.route("/")
    def page_dashboard():
        return render_template("node/dashboard.html", active="dashboard")

    @app.route("/shipments")
    def page_shipments():
        return render_template("node/shipments.html", active="shipments")

    @app.route("/explorer")
    def page_explorer():
        return render_template("node/explorer.html", active="explorer")

    @app.route("/verify")
    def page_verify():
        return render_template("node/verify.html", active="verify")

    @app.route("/network")
    def page_network():
        return render_template("node/network.html", active="network", allow_tamper=allow_tamper)

    # ---------------------------------------------------------------- API
    @app.get("/api/info")
    def info():
        ok, err = bc.validate()
        return jsonify(node_id=bc.node_id, blocks=len(bc.chain), pending=len(bc.pending),
                       difficulty=bc.difficulty, participants=len(bc.state["participants"]),
                       shipments=len(bc.state["shipments"]), peers=sorted(bc.nodes),
                       chain_valid=ok, chain_error=err, warning=bc.load_warning,
                       authority=bc.authority, tamper_enabled=allow_tamper)

    @app.get("/api/chain")
    def get_chain():
        return jsonify(chain=bc.chain, length=len(bc.chain))

    @app.get("/api/pending")
    def get_pending():
        return jsonify(transactions=bc.pending)

    @app.post("/api/transactions/new")
    def new_transaction():
        tx = request.get_json(silent=True)
        if not isinstance(tx, dict):
            return jsonify(error="body must be a JSON transaction object"), 400
        try:
            block_no = bc.add_transaction(tx)
        except TxError as e:
            return jsonify(error=str(e)), 406
        return jsonify(message=f"Transaction accepted; it will be added to block {block_no}",
                       tx_id=tx["tx_id"]), 201

    @app.post("/api/mine")
    def mine():
        try:
            block = bc.mine()
        except TxError as e:
            return jsonify(error=str(e)), 409
        return jsonify(message="New block mined", block_number=block["index"], hash=block["hash"],
                       nonce=block["nonce"], transactions=len(block["transactions"])), 200

    @app.get("/api/participants")
    def participants():
        return jsonify(participants=[{"public_key": k, **v} for k, v in bc.state["participants"].items()])

    @app.get("/api/shipments")
    def shipments():
        items = [shipment_view(s) for s in bc.state["shipments"].values()]
        for it in items:
            it.pop("history")
        return jsonify(shipments=items)

    @app.get("/api/shipments/<sid>")
    def shipment(sid):
        s = bc.state["shipments"].get(sid.upper())
        if not s:
            return jsonify(error="shipment not found"), 404
        return jsonify(shipment_view(s))

    @app.post("/api/documents/verify")
    def verify_document():
        """Hash an uploaded file (or accept a hash) and look it up on-chain."""
        digest = None
        if "file" in request.files:
            digest = hashlib.sha256(request.files["file"].read()).hexdigest()
        else:
            body = request.get_json(silent=True) or {}
            digest = str(body.get("hash", "")).strip().lower()
        if not ledger.HEX64_RE.match(digest or ""):
            return jsonify(error="send a file, or a 64-character SHA-256 hash"), 400
        matches = bc.state["doc_index"].get(digest, [])
        return jsonify(hash=digest, found=bool(matches), matches=matches)

    @app.get("/api/validate")
    def validate():
        ok, err = bc.validate()
        return jsonify(valid=ok, error=err, blocks=len(bc.chain))

    @app.get("/api/nodes")
    def get_nodes():
        return jsonify(nodes=sorted(bc.nodes))

    @app.post("/api/nodes/register")
    def register_nodes():
        body = request.get_json(silent=True) or {}
        nodes = body.get("nodes")
        if isinstance(nodes, str):
            nodes = [n for n in nodes.replace(" ", "").split(",") if n]
        if not nodes or not isinstance(nodes, list):
            return jsonify(error="supply a list of nodes, e.g. 127.0.0.1:5002"), 400
        try:
            for n in nodes:
                bc.register_node(str(n))
        except ValueError as e:
            return jsonify(error=str(e)), 400
        return jsonify(message="Nodes added", nodes=sorted(bc.nodes)), 200

    @app.post("/api/nodes/resolve")
    def resolve():
        replaced = bc.resolve_conflicts(fetch_peer_chain)
        return jsonify(replaced=replaced, blocks=len(bc.chain),
                       message="Our chain was replaced by a longer valid chain" if replaced
                       else "Our chain is authoritative")

    if allow_tamper:
        @app.post("/api/debug/tamper")
        def tamper():
            """DEMO ONLY (--allow-tamper): silently edit a recorded value to show detection."""
            for block in bc.chain[1:]:
                for tx in block["transactions"]:
                    if tx["type"] == "CREATE_SHIPMENT":
                        tx["data"]["value_usd"] = 1
                        return jsonify(message=f"Tampered with block {block['index']}: declared value set to 1")
            return jsonify(error="no shipment found to tamper with"), 409

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify(error="not found"), 404
        return e

    @app.errorhandler(413)
    def too_large(e):
        return jsonify(error="upload too large (max 5 MB)"), 413

    return app


def main():
    ap = argparse.ArgumentParser(description="TradeChain node")
    ap.add_argument("-p", "--port", type=int, default=5001)
    ap.add_argument("--difficulty", type=int, default=DEFAULT_DIFFICULTY)
    ap.add_argument("--allow-tamper", action="store_true", help="enable demo tamper endpoint")
    args = ap.parse_args()
    storage = os.path.join(demo.DATA_DIR, f"chain_{args.port}.json")
    bc = Blockchain(demo.authority_public_key(), difficulty=args.difficulty, storage_path=storage)
    if bc.load_warning:
        print("WARNING:", bc.load_warning)
    app = create_app(bc, allow_tamper=args.allow_tamper)
    print(f"TradeChain node {bc.node_id[:8]} on http://127.0.0.1:{args.port}  (difficulty {bc.difficulty})")
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
