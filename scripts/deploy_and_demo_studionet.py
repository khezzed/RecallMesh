import json
import pathlib
import subprocess
import time
from datetime import datetime, timezone

import requests
from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "contracts" / "recall_mesh.py"
OUT_PATH = ROOT / "deploy" / "studionet_deployment.json"
STUDIO_RPC = "https://studio.genlayer.com/api"


def _hex(h) -> str:
    s = h.hex() if isinstance(h, (bytes, bytearray)) else str(h)
    return s if s.startswith("0x") else f"0x{s}"


def _rpc(method: str, params: list) -> dict:
    for attempt in range(6):
        try:
            r = requests.post(STUDIO_RPC, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=45)
            r.raise_for_status()
            return r.json()
        except Exception:
            if attempt == 5:
                raise
            time.sleep(3)
    raise RuntimeError("RPC unreachable")


def fund(address: str) -> None:
    _rpc("sim_fundAccount", [address, "5000000000000000000"])


def _verify_tx(tx_hex: str, label: str) -> dict:
    full = _rpc("eth_getTransactionByHash", [tx_hex]).get("result") or {}
    cd = full.get("consensus_data") or {}
    lr = (cd.get("leader_receipt") or [{}])[0]
    exec_res = lr.get("execution_result", "UNKNOWN")
    status = full.get("status_name") or full.get("status") or "FINALIZED"
    votes = cd.get("votes") or {}
    print(f"  [OK] {label}: tx={tx_hex} status={status} exec={exec_res} votes={votes}", flush=True)
    if exec_res != "SUCCESS":
        raise RuntimeError(f"Step {label} failed on-chain: exec={exec_res}, receipt={lr}")
    return {"label": label, "tx_hash": tx_hex, "status": str(status), "execution_result": exec_res, "votes": votes}


def send_write(client, addr: str, fn: str, args: list, label: str, value: int = 0) -> dict:
    try:
        est = client.estimate_transaction_fees_for_write(address=addr, function_name=fn, args=args, value=value)
        fees = {
            "distribution": est["distribution"],
            "feeValue": est["feeValue"],
            "messageAllocations": est.get("messageAllocations", []),
        }
    except Exception:
        est = client.estimate_transaction_fees()
        fees = {"distribution": est["distribution"], "feeValue": est["feeValue"]}
    tx = client.write_contract(address=addr, function_name=fn, args=args, value=value, fees=fees)
    tx_hex = _hex(tx)
    print(f"  sent {label}: {tx_hex}", flush=True)
    client.wait_for_transaction_receipt(transaction_hash=tx, wait_until="finalized", retries=90, interval=4000)
    res = _verify_tx(tx_hex, label)
    time.sleep(1.5)
    return res


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    base = f"https://raw.githubusercontent.com/khezzed/RecallMesh/{sha}/fixtures"
    hosts = json.dumps(["cpsc.gov", "fda.gov", "raw.githubusercontent.com"])

    underwriter = create_account()
    distributor = create_account()
    for a in (underwriter, distributor):
        fund(a.address)
    print(f"Actors: underwriter={underwriter.address} distributor={distributor.address}", flush=True)

    c_uw = create_client(chain=studionet, endpoint=STUDIO_RPC, account=underwriter)
    c_dist = create_client(chain=studionet, endpoint=STUDIO_RPC, account=distributor)

    est = c_uw.estimate_transaction_fees()
    deploy_tx = c_uw.deploy_contract(
        code=CONTRACT_PATH.read_text(encoding="utf-8"),
        args=[],
        fees={"distribution": est["distribution"], "feeValue": est["feeValue"]},
    )
    deploy_rcpt = c_uw.wait_for_transaction_receipt(transaction_hash=deploy_tx, wait_until="finalized", retries=90, interval=4000)
    addr = deploy_rcpt.get("data", {}).get("contract_address") or deploy_rcpt.get("contract_address") or deploy_rcpt.get("to_address")
    assert addr, f"Missing contract address: {deploy_rcpt}"
    txs = [_verify_tx(_hex(deploy_tx), "deploy RecallMesh")]
    print(f"Deployed RecallMesh at: {addr}", flush=True)

    # Policy 1 (CPSC) + Policy 2 (FDA)
    txs.append(send_write(c_uw, addr, "create_policy", [
        distributor.address, "AeroCell Lithium Pack 48V", "AERO-48V", "LOT-2026-001..999", "CPSC", hosts, 86400 * 30
    ], "create_policy #1 (CPSC AeroCell)", value=100_000))
    txs.append(send_write(c_uw, addr, "create_policy", [
        distributor.address, "BioClear Sterile Saline 500mL", "BIOC-500", "LOT-2026-01A..99Z", "FDA", hosts, 86400 * 30
    ], "create_policy #2 (FDA BioClear)", value=100_000))

    # Negative scenario: unrelated helmet notice -> NO_MATCHING_RECALL -> REJECTED (lot lock released!)
    txs.append(send_write(c_dist, addr, "file_recall_claim", [
        1, "LOT-2026-412", f"{base}/cpsc_unrelated_notice.txt"
    ], "file_recall_claim #1 (unrelated helmet notice)"))
    txs.append(send_write(c_dist, addr, "settle_recall_claim", [1], "settle_recall_claim #1 (live LLM -> NO_MATCHING_RECALL)"))

    # Positive Class I scenario: mandatory CPSC recall on LOT-2026-412 -> 100% (100,000 wei) -> EXHAUSTED
    txs.append(send_write(c_dist, addr, "file_recall_claim", [
        1, "LOT-2026-412", f"{base}/cpsc_aerocell_class1_recall.txt"
    ], "file_recall_claim #2 (CPSC Class I mandatory recall)"))
    txs.append(send_write(c_dist, addr, "settle_recall_claim", [2], "settle_recall_claim #2 (live LLM -> CLASS_I_CRITICAL)"))

    # Positive Class II scenario: FDA voluntary recall on LOT-2026-88B -> 50% (50,000 wei) -> TRIGGERED
    txs.append(send_write(c_dist, addr, "file_recall_claim", [
        2, "LOT-2026-88B", f"{base}/fda_bioclear_class2_recall.txt"
    ], "file_recall_claim #3 (FDA Class II voluntary recall)"))
    txs.append(send_write(c_dist, addr, "settle_recall_claim", [3], "settle_recall_claim #3 (live LLM -> CLASS_II_MODERATE)"))

    # Distributor pulls 150,000 wei real native GEN via emit_transfer!
    txs.append(send_write(c_dist, addr, "claim_payout", [], "claim_payout (distributor 150,000 wei emit_transfer)"))

    pol1 = json.loads(c_uw.read_contract(address=addr, function_name="get_policy", args=[1]))
    pol2 = json.loads(c_uw.read_contract(address=addr, function_name="get_policy", args=[2]))
    cl1 = json.loads(c_uw.read_contract(address=addr, function_name="get_claim", args=[1]))
    cl2 = json.loads(c_uw.read_contract(address=addr, function_name="get_claim", args=[2]))
    cl3 = json.loads(c_uw.read_contract(address=addr, function_name="get_claim", args=[3]))
    acc = json.loads(c_uw.read_contract(address=addr, function_name="get_accounting", args=[]))
    bal_hex = _rpc("eth_getBalance", [addr, "latest"]).get("result", "0x0")
    live_bal = int(bal_hex, 16)
    acc["live_eth_getBalance_wei"] = live_bal
    acc["balance_matches_liabilities"] = live_bal == acc["net_liabilities_wei"]

    assert cl1["status"] == "REJECTED" and cl1["severity_class"] == "NO_MATCHING_RECALL", f"Unexpected cl1: {cl1}"
    assert cl2["status"] == "APPROVED" and cl2["severity_class"] == "CLASS_I_CRITICAL" and cl2["payout_wei"] == 100_000, f"Unexpected cl2: {cl2}"
    assert cl3["status"] == "APPROVED" and cl3["severity_class"] == "CLASS_II_MODERATE" and cl3["payout_wei"] == 50_000, f"Unexpected cl3: {cl3}"
    assert pol1["status"] == "EXHAUSTED" and pol2["status"] == "TRIGGERED"
    assert acc["conservation_ok"] is True and acc["balance_matches_liabilities"] is True, f"Accounting mismatch: {acc}"

    proof = {
        "contract_name": "RecallMesh",
        "network": "GenLayer StudioNet",
        "rpc_url": STUDIO_RPC,
        "explorer_url": f"https://explorer-studio.genlayer.com/address/{addr}",
        "contract_address": addr,
        "fixture_commit": sha,
        "actors": {"underwriter": underwriter.address, "distributor": distributor.address},
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "transactions": txs,
        "final_state": {"policy_1": pol1, "policy_2": pol2, "claim_1": cl1, "claim_2": cl2, "claim_3": cl3, "accounting": acc},
    }
    OUT_PATH.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print(f"ALL ASSERTIONS PASSED! Saved proof to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
