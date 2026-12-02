"""Demo set-up: creates the Trade Authority key and a set of demo wallets (kept in ./data,
which is git-ignored so private keys are never pushed to GitHub)."""
import json
import os

from . import crypto

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("TRADECHAIN_DATA", os.path.join(ROOT, "data"))
AUTHORITY_FILE = os.path.join(DATA_DIR, "authority.json")
WALLETS_FILE = os.path.join(DATA_DIR, "demo_wallets.json")

DEMO_PARTICIPANTS = [
    ("Shenzhen Electronics Co.", "EXPORTER", "CN"),
    ("China Customs - Shenzhen", "CUSTOMS", "CN"),
    ("OceanLink Shipping", "CARRIER", "SG"),
    ("Port of Vancouver", "PORT", "CA"),
    ("Canada Border Services", "CUSTOMS", "CA"),
    ("Maple Retail Inc.", "IMPORTER", "CA"),
]


def ensure_setup(force=False):
    """Create authority + demo wallets if missing. Returns (authority_dict, wallets_list)."""
    os.makedirs(DATA_DIR, exist_ok=True)
    if force or not os.path.exists(AUTHORITY_FILE):
        priv, pub = crypto.generate_keypair()
        with open(AUTHORITY_FILE, "w") as f:
            json.dump({"name": "Trade Authority", "role": "AUTHORITY", "private_key": priv, "public_key": pub}, f, indent=2)
        if os.path.exists(WALLETS_FILE):
            os.remove(WALLETS_FILE)  # old wallets belonged to the old authority
    if not os.path.exists(WALLETS_FILE):
        wallets = []
        for name, role, country in DEMO_PARTICIPANTS:
            priv, pub = crypto.generate_keypair()
            wallets.append({"name": name, "role": role, "country": country, "private_key": priv, "public_key": pub})
        with open(WALLETS_FILE, "w") as f:
            json.dump(wallets, f, indent=2)
    with open(AUTHORITY_FILE) as f:
        authority = json.load(f)
    with open(WALLETS_FILE) as f:
        wallets = json.load(f)
    return authority, wallets


def authority_public_key():
    env = os.environ.get("TRADECHAIN_AUTHORITY")
    return env or ensure_setup()[0]["public_key"]
