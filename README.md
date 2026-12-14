# RecallMesh — Parametric Product Recall & Supply-Chain Safety Settlement

**RecallMesh** is a GenLayer Intelligent Contract that automates parametric recall insurance and distributor recall-reimbursement pools by verifying official regulatory recall bulletins (FDA, CPSC, NHTSA, EU Safety Gate) directly on-chain via GenLayer's native web access and multi-validator LLM consensus.

## Live GenLayer StudioNet Deployment

- **Network:** GenLayer StudioNet (`https://studio.genlayer.com/api`)
- **Contract Address:** [`0xF36a213978E4BF217971eb685767624E5d169f2a`](https://explorer-studio.genlayer.com/address/0xF36a213978E4BF217971eb685767624E5d169f2a)
- **Deployer:** `0x3E22b7Ca39C8e9eF113BEA23b9CA99e0188E2B0C`
- **Verified Transactions:**
  - Deploy: `0xad43eb2cd605266f93aec1ff031197b4aeb5c9d4f4cffc5475f0303946e9d64f`
  - `create_policy`: `0xdb183cf038cf1aab5ece76c78fe9ff05e175f87e86a27501829c3aff84e96e31`
  - `file_recall_claim`: `0x218f9b12d325b85f68c73014e3919d27ab4bd59b1b24c7932504d77fe5b39e05`
  - `settle_recall_claim` (live web + LLM consensus): `0x42e1eb233ecd9aacf58f114eaf4cad912c25bf3c0cdea99702a67b974bcaf5cb`

Full deployment proof is stored in [`deploy/studionet_deployment.json`](deploy/studionet_deployment.json).

## Parametric Payout Schedule

| Verified Regulatory Class | Payout (% of Policy Limit) | Description |
| --- | --- | --- |
| `CLASS_I_CRITICAL` | **100%** | Reasonable probability of serious adverse health consequences or death |
| `CLASS_II_MODERATE` | **50%** | Temporary or medically reversible health hazard / mandatory hardware recall |
| `CLASS_III_ADVISORY` | **15%** | Labeling, packaging, or voluntary advisory recall |
| `NO_MATCHING_RECALL` | **0%** | Bulletin does not match SKU prefix, regulator, or affected lot code |

### Security & Anti-Fraud Protections
- **Anti-Duplicate Lot Settlement:** Each `(policy_id, affected_lot_code)` is SHA-256-hashed into an on-chain settled registry to prevent double-claiming the same recalled lot.
- **Prompt-Injection Isolation:** Fetched web content is sliced around SKU/lot keywords, hashed with SHA-256, and wrapped in `<UNTRUSTED_RECALL_NOTICE>` tags with strict verbatim-quote grounding checked by validator consensus.

## Local Testing & Verification

```bash
# Validate contract for GenVM v0.4.0
genvm-lint check contracts/recall_mesh.py

# Run deterministic unit test suite (5/5 passing)
pytest tests/ -q

# Deploy & run live end-to-end demo on GenLayer StudioNet
python scripts/deploy_and_demo_studionet.py
```
