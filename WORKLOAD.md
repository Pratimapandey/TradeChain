# Workload division (two members, two equal halves)

| | Pratima | Samikshya |
|---|---|---|
| Core code | `tradechain/crypto.py` (hashing, RSA signatures, Merkle), `tradechain/ledger.py` (roles, customs, custody, document rules), `tradechain/demo.py`, `setup_demo.py` | `tradechain/blockchain.py` (blocks, proof of work, validation, consensus, saving) |
| Apps and UI | `wallet.py`, `templates/wallet/`, `seed_demo.py` | `node.py` (REST API), `templates/node/`, `static/`, `run_demo.py` |
| Tests | `tests/test_crypto.py`, `tests/test_rules.py` | `tests/test_chain.py`, `tests/test_api.py` |
| Lines of code | about 1,130 | about 1,150 |
| Research (25 marks each) | Q1 (2), Q2 (10), Q3 (10), Q5 (3) | Q4 (8), Q6 (3), Q7 (3), Q8 (3), Q9 (8) |
| Presentation | Slides 2 and 3, and her half of slide 5 | Slides 4 and 6, and her half of slide 5; both introduce themselves on slide 1 |

Git tip: each member commits their own files from their own account (or `git commit --author`), so the history shows both contributions.
