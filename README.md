# TradeChain

A permissioned blockchain for **cross-border import/export logistics and customs documentation**.
Exporters, carriers, ports, customs authorities and importers record signed events about a
shipment (creation, customs clearance, custody handovers, document fingerprints, delivery).
Every node checks the signatures and business rules, so the shipment history is shared and tamper-evident.

Final project (Blockchain course): research PDF + this implementation + recorded presentation.
Built from the class example (`blockchain.py` node + `blockchain_client.py` wallet), extended with
a trade-specific ledger, roles, Merkle trees, SHA-256 / RSA signatures and a full web UI.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_demo.py        # 2 nodes (5001, 5002) + wallet (8000) + demo data
```

Open:

| App | URL | Purpose |
|---|---|---|
| Node 1 | http://127.0.0.1:5001 | Dashboard, mining, shipment tracking, block explorer, verify, network |
| Node 2 | http://127.0.0.1:5002 | Second node for consensus / tamper-repair demo |
| Wallet | http://127.0.0.1:8000 | Create keys, sign and submit trade events |

Or run the pieces yourself: `python node.py -p 5001`, `python wallet.py`, then `python seed_demo.py`.
`python setup_demo.py --force` starts a brand-new network (new authority key + wallets).

## Demo script (about 5 minutes)

1. **Wallet** (`:8000`) > *My wallets* > *Load demo wallets*. Go to *Sign & send event*, sign as the
   exporter and try to hand goods to the carrier on a new shipment: the network refuses (no export clearance).
2. **Node** (`:5001`) > *Track shipments* > `SHP-1001`: full audit trail, custody and anchored documents.
   `SHP-2002` is on an import customs hold; clear it as *Canada Border Services*, mine, and continue the journey.
3. **Verify**: drop a file. Only a file with exactly the hash stored by the exporter matches.
4. **Network** (`:5001`, needs `--allow-tamper`, which `run_demo.py` sets): *Tamper*, then *Validate* on the Verify page
   (fails, naming the broken block). Add peer `127.0.0.1:5002`, click *Sync* and the honest chain repairs it.

## How it maps to the rubric

| Rubric item | Where |
|---|---|
| Interface | `templates/node/*` (5 pages), `templates/wallet/*` (2 pages), `static/` |
| Blockchain implementation | `tradechain/blockchain.py` (blocks, chain, mining, validation, consensus, persistence) |
| Hashing / signatures / logic | `tradechain/crypto.py` (SHA-256, RSA-2048 signatures, Merkle root), `tradechain/ledger.py` (role and customs rules) |
| Testing | `tests/` (70 tests), see `TEST_REPORT.md` |

## Design

- **Events** (`REGISTER_PARTICIPANT`, `CREATE_SHIPMENT`, `HANDOVER`, `CUSTOMS_DECISION`, `ATTACH_DOCUMENT`, `DELIVERY_CONFIRM`)
  are canonical JSON, signed with RSA PKCS#1 v1.5 + SHA-256. The sender is the signer's public key.
- **Permissioned**: only the *Trade Authority* key (set at genesis) can register participants and roles
  (exporter, importer, carrier, port, customs). Customs officers can only decide for their own country.
- **Blocks** hold a Merkle root of their transaction ids; block hash = SHA-256 of the header; proof of work needs `difficulty` leading zeros (default 4).
- **State is replayed** from the chain, so any node can fully re-validate another node's chain (longest *valid* chain wins).
- **Documents stay off-chain**; only their SHA-256 fingerprint is recorded.

Differences from the class code: `cryptography` library instead of PyCrypto (SHA-256 instead of SHA-1), JSON API,
state validation, Merkle tree, persistence, and POST for state-changing routes.

## Tests

```bash
python -m pytest -v
```

## Limitations (be honest in your presentation)

- Proof of work is used for teaching; a real consortium would use PBFT / Proof of Authority.
- Transactions are not broadcast between nodes automatically (nodes pull chains through *Sync*).
- Demo wallets keep private keys in browser `localStorage` and in `data/` (git-ignored). Never use real keys.
- A blockchain cannot verify the physical world: false data signed by a participant is still false.

## Team and GitHub workflow

Team: Pratima and Samikshya. The split is in `WORKLOAD.md`.


Each member must push their own commits (the repository history is marked individually).

```bash
git init && git add . && git commit -m "Initial TradeChain skeleton"
git branch -M main && git remote add origin <your-repo-url> && git push -u origin main
# each member: git checkout -b feature/<name>, commit your part, push, open a pull request
```

Do **not** commit `data/` (keys). It is already in `.gitignore`.
Submit the project as a **.zip** (not .rar).
