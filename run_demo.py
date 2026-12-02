"""One command demo: starts 2 nodes (5001, 5002) and the wallet (8000), then seeds node 5001.

    python run_demo.py
Stop everything with Ctrl+C.
"""
import subprocess
import sys
import time

import requests

from tradechain import demo

demo.ensure_setup()
procs = [
    subprocess.Popen([sys.executable, "node.py", "-p", "5001", "--allow-tamper"]),
    subprocess.Popen([sys.executable, "node.py", "-p", "5002", "--allow-tamper"]),
    subprocess.Popen([sys.executable, "wallet.py", "-p", "8000"]),
]
try:
    for _ in range(40):
        try:
            requests.get("http://127.0.0.1:5001/api/info", timeout=1)
            requests.get("http://127.0.0.1:5002/api/info", timeout=1)
            break
        except requests.RequestException:
            time.sleep(0.5)
    info = requests.get("http://127.0.0.1:5001/api/info", timeout=3).json()
    if info["shipments"] == 0:
        subprocess.run([sys.executable, "seed_demo.py"], check=False)
    requests.post("http://127.0.0.1:5001/api/nodes/register", json={"nodes": ["127.0.0.1:5002"]})
    requests.post("http://127.0.0.1:5002/api/nodes/register", json={"nodes": ["127.0.0.1:5001"]})
    requests.post("http://127.0.0.1:5002/api/nodes/resolve")
    print("\nNode 1: http://127.0.0.1:5001   Node 2: http://127.0.0.1:5002   Wallet: http://127.0.0.1:8000\nCtrl+C to stop.")
    for p in procs:
        p.wait()
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()
