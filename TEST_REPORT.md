# Test report

Run on 2026-11-30 with `python -m pytest -v` (Python 3.13). Result: **70 tests, all passed**.

## What is covered

| File | Area | Tests |
|---|---|---|
| tests/test_crypto.py | Hashing, RSA signatures, tamper detection, Merkle tree | 11 |
| tests/test_rules.py | Roles, customs, custody order, documents, replay and forgery | 24 |
| tests/test_chain.py | Block linking, proof of work, tampering, consensus, persistence | 23 |
| tests/test_api.py | REST API, document verification, wallet, input errors | 12 |

## Edge cases tested

- Forged sender, modified data, re-hashed transaction (cannot forge the signature), replayed transaction, future timestamp, oversized data, malformed JSON
- Goods leaving before export clearance, wrong-country customs, handover by a non-custodian, customs hold blocking movement, rejected shipment is final, delivery twice
- Tampered / removed / reordered blocks, fake proof of work, wrong authority genesis, longer-but-invalid chain refused, corrupted or tampered save file quarantined
- Unreachable peers skipped, corrupted node repairing itself from an honest peer, upload size limit, wallet refusing non-local node addresses

## Manual end-to-end check (done with live servers)

- `seed_demo.py` against a running node: 9 blocks, 2 shipments, chain valid
- Second node synced to 9 blocks; tamper endpoint made validation fail (`block 3: invalid signature or transaction id`); sync repaired it
- All 5 node pages and 2 wallet pages return HTTP 200; document hash lookup finds the bill of lading

## All results

### tests/test_api.py
- PASS `test_pages_render`
- PASS `test_submit_mine_and_track`
- PASS `test_bad_requests`
- PASS `test_document_verification`
- PASS `test_upload_too_large`
- PASS `test_validate_and_tamper_endpoints`
- PASS `test_tamper_endpoint_disabled_by_default`
- PASS `test_node_registration_and_resolve`
- PASS `test_wallet_new_and_sign`
- PASS `test_wallet_sign_errors`
- PASS `test_wallet_submit_refuses_foreign_hosts`
- PASS `test_wallet_hash_file`

### tests/test_chain.py
- PASS `test_genesis_deterministic`
- PASS `test_blocks_are_linked_and_meet_difficulty`
- PASS `test_cannot_mine_empty_block`
- PASS `test_pending_emptied_after_mining`
- PASS `test_tamper_transaction_data_detected`
- PASS `test_tamper_with_rehashed_tx_still_detected`
- PASS `test_tamper_block_header_detected`
- PASS `test_removed_block_detected`
- PASS `test_reordered_blocks_detected`
- PASS `test_fake_proof_of_work_detected`
- PASS `test_low_difficulty_block_rejected`
- PASS `test_wrong_authority_chain_rejected`
- PASS `test_malformed_chains_rejected`
- PASS `test_longest_valid_chain_wins`
- PASS `test_shorter_chain_not_adopted`
- PASS `test_longer_but_invalid_chain_rejected`
- PASS `test_unreachable_peer_is_skipped`
- PASS `test_tampered_node_repairs_from_honest_peer`
- PASS `test_register_node_parsing`
- PASS `test_chain_persists_and_reloads`
- PASS `test_corrupted_file_is_quarantined`
- PASS `test_tampered_file_is_rejected_on_load`
- PASS `test_pending_limit`

### tests/test_crypto.py
- PASS `test_keypair_and_fingerprint`
- PASS `test_sign_and_verify_roundtrip`
- PASS `test_signature_fails_for_changed_message`
- PASS `test_signature_fails_for_wrong_key`
- PASS `test_verify_handles_garbage_without_crashing`
- PASS `test_invalid_public_keys_rejected`
- PASS `test_canonical_json_is_order_independent`
- PASS `test_transaction_tamper_detected`
- PASS `test_transaction_sender_swap_detected`
- PASS `test_merkle_root_changes_with_any_tx_and_order`
- PASS `test_difficulty_check`

### tests/test_rules.py
- PASS `test_only_authority_registers`
- PASS `test_register_validations`
- PASS `test_duplicate_registration_rejected`
- PASS `test_unregistered_sender_cannot_create`
- PASS `test_only_exporter_creates`
- PASS `test_create_shipment_validation`
- PASS `test_duplicate_shipment_id_rejected`
- PASS `test_goods_cannot_leave_before_export_clearance`
- PASS `test_only_custodian_can_hand_over`
- PASS `test_handover_recipient_rules`
- PASS `test_wrong_country_customs_rejected`
- PASS `test_non_customs_cannot_decide`
- PASS `test_import_clearance_requires_goods_in_transit`
- PASS `test_hold_requires_reason_and_blocks_movement`
- PASS `test_rejected_is_final`
- PASS `test_full_happy_path`
- PASS `test_delivery_only_by_importer_after_clearance`
- PASS `test_attach_document_rules`
- PASS `test_forged_signature_rejected`
- PASS `test_modified_transaction_rejected`
- PASS `test_replay_rejected`
- PASS `test_schema_errors`
- PASS `test_future_timestamp_rejected`
- PASS `test_failed_tx_leaves_state_untouched`
