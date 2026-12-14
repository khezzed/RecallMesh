# RecallMesh — Parametric Product Recall Insurance & Safety Settlement Escrow

**RecallMesh** is a GenLayer Intelligent Contract (`# v0.4.0`) for parametric product recall underwriting and distributor reimbursement. Underwriters lock real native GEN coverage (`@gl.public.write.payable`) bound to an insured distributor, SKU prefix, lot range, regulator (`FDA`, `CPSC`, `NHTSA`, `EU_SAFETY_GATE`), allowed regulator hostnames, and expiry timestamp. Claims are verified on-chain via live web fetch and multi-validator LLM consensus, with strict anti-TOCTOU lot locking and pull-pattern native GEN withdrawals (`claim_payout()`).

## Live GenLayer StudioNet Proof

- **Network:** GenLayer StudioNet (`https://studio.genlayer.com/api`)
- **Contract Address:** [`0x79003d0226dCe370cAAceB2f972cdd209e7eA3c1`](https://explorer-studio.genlayer.com/address/0x79003d0226dCe370cAAceB2f972cdd209e7eA3c1)
- **Live Escrow Conservation Proof:**
  - `total_deposited_wei`: `200,000` (2 underwritten policies × `100,000 wei`)
  - `locked_wei`: `50,000` | `claimable_pool_wei`: `0` | `withdrawn_wei`: `150,000`
  - `live_eth_getBalance_wei`: **`50,000`** == `net_liabilities_wei` (`50,000`) — `conservation_ok: true`, `balance_matches_liabilities: true`
- **Verified Live StudioNet Scenarios (10/10 FINALIZED, SUCCESS):**
  1. **Claim #1 (Negative — Unrelated CPSC Helmet Notice on Policy #1):**
     - `settle_recall_claim(1)` (`0x876bd2030c356f90612e5f1b4acb22e2ead331ba9ff0f224c16491f0fffedd76`) → `NO_MATCHING_RECALL` (`REJECTED`, `0 wei`), cleanly releasing the lot lock.
  2. **Claim #2 (Positive — CPSC Class I Mandatory Recall on AeroCell `LOT-2026-412`):**
     - `settle_recall_claim(2)` (`0x79bf4b177934b7e52c22202fd0748da0ecb7a6d167209d8708dcd85f85cb4df5`) → `CLASS_I_CRITICAL` (`mandatory_recall: true`, `100,000 wei` payout, Policy #1 → `EXHAUSTED`).
  3. **Claim #3 (Positive — FDA Class II Voluntary Recall on BioClear `LOT-2026-88B`):**
     - `settle_recall_claim(3)` (`0xc682050ef317b77eeaadb2d2a72f8c896360b5229e46e41dca44000b6d9598f5`) → `CLASS_II_MODERATE` (`mandatory_recall: false`, `50,000 wei` payout, Policy #2 → `TRIGGERED`, `50,000 wei` remaining).
  4. **Native GEN Pull Withdrawal:**
     - `claim_payout()` (`0xafb2267a07749c8208640a23ab18164b883ebe81f970621add6a8b8a9bb799a2`) → `150,000 wei` withdrawn by distributor via `emit_transfer`.

Full transaction hashes, verbatim quotes, and validator votes are recorded in [`deploy/studionet_deployment.json`](deploy/studionet_deployment.json).

## Parametric Payout Tiers & Security Hardening

| Verified Regulatory Class | Payout (% of Policy Limit) | Consensus Fields Verified |
| --- | --- | --- |
| `CLASS_I_CRITICAL` | **100%** | `severity_class`, `mandatory`, verbatim quote (`>= 15` chars) |
| `CLASS_II_MODERATE` | **50%** | `severity_class`, `mandatory`, verbatim quote (`>= 15` chars) |
| `CLASS_III_ADVISORY` | **15%** | `severity_class`, `mandatory`, verbatim quote (`>= 15` chars) |
| `NO_MATCHING_RECALL` | **0%** | Rejects claim and releases lot lock |

- **Distributor-Only Claim Access Control:** Only `policy.distributor` may call `file_recall_claim()`.
- **Anti-TOCTOU Lot Locking:** `lot_status[sha256(policy_id, lot)]` locks immediately to `"PENDING"` at filing and `"SETTLED"` on approval, preventing concurrent duplicate claims for the same lot from draining a policy.
- **Regulator Host Allowlist:** Policy binds `allowed_hosts_json` from approved regulator/immutable domains (`fda.gov`, `cpsc.gov`, `nhtsa.gov`, `ec.europa.eu`, `raw.githubusercontent.com`), blocking spoofed URLs.
- **Policy Expiry & Refunds:** `expire_policy(policy_id)` returns unused locked coverage to the underwriter after `expiry_ts` once no claims are pending.

### Public Methods (6 write, 4 view)
- `create_policy(distributor_hex, product_name, sku_prefix, lot_range, regulator_code, allowed_hosts_json, duration_seconds)` *(payable)*
- `top_up_policy(policy_id)` *(payable)*
- `file_recall_claim(policy_id, affected_lot_code, recall_url)`
- `settle_recall_claim(claim_id)`
- `expire_policy(policy_id)`
- `claim_payout()`
- Views: `get_policy(policy_id)`, `get_claim(claim_id)`, `get_claimable(account_hex)`, `get_accounting()`

## Local Setup & Testing

```bash
pip install -r requirements.txt

# Run full contract-level test suite (3/3 passing: Class I/II payouts, TOCTOU lock, access control, expiry)
pytest tests/ -q

# Validate GenVM v0.4.0 contract load & method table
genvm-lint check contracts/recall_mesh.py

# Re-run live StudioNet multi-scenario proof
python scripts/deploy_and_demo_studionet.py
```
