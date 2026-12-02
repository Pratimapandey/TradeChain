"""Create the Trade Authority key + demo wallets in ./data (git-ignored).

    python setup_demo.py            # create if missing
    python setup_demo.py --force    # start a brand-new network (new authority, new wallets)
"""
import sys

from tradechain import demo

if __name__ == "__main__":
    authority, wallets = demo.ensure_setup(force="--force" in sys.argv)
    print(f"Authority key: ...{authority['public_key'][-16:]}")
    for w in wallets:
        print(f"  {w['role']:<9} {w['country']}  {w['name']}")
    print(f"Saved to {demo.DATA_DIR}. Delete data/chain_*.json if you used --force.")
