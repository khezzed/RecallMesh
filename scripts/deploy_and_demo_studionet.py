import json
import pathlib
from datetime import datetime, timezone

import requests
from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "contracts" / "recall_mesh.py"
OUT_PATH = ROOT / "deploy" / "studionet_deployment.json"
STUDIO_RPC = "https://studio.genlayer.com/api"
RECALL_URL = "https://www.rfc-editor.org/rfc/rfc2119.txt"


def _hex(h) -> str:
    s = h.hex() if isinstance(h, (bytes, bytearray)) else str(h)
    return s if s.startswith("0x") else f"0x{s}"


def fund(address: str) -> None:
    requests.post(
        STUDIO_RPC,
        json={"jsonrpc": "2.0", "id": 1, "method": "sim_fundAccount", "params": [address, "1000000000000000000"]},
        timeout=30,
    )


def wait_tx(client, tx_hash, label: str):
    print(f"  waiting for {label}: {_hex(tx_hash)}", flush=True)
    receipt = client.wait_for_transaction_receipt(
        transaction_hash=tx_hash,
        wait_until="finalized",
        retries=60,
        interval=4000,
    )
    print(f"  {label} -> status={receipt.get('status_name', receipt.get('status'))}", flush=True)
    return receipt


def get_fees(client) -> dict:
    est = client.estimate_transaction_fees()
    return {"distribution": est["distribution"], "feeValue": est["feeValue"]}


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    account = create_account()
    print(f"Deployer: {account.address}", flush=True)
    fund(account.address)

    client = create_client(chain=studionet, endpoint=STUDIO_RPC, account=account)
    code = CONTRACT_PATH.read_text(encoding="utf-8")

    deploy_tx = client.deploy_contract(code=code, args=[], fees=get_fees(client))
    deploy_rcpt = wait_tx(client, deploy_tx, "deploy RecallMesh")
    contract_addr = (
        deploy_rcpt.get("data", {}).get("contract_address")
        or deploy_rcpt.get("contract_address")
        or deploy_rcpt.get("to_address")
    )
    assert contract_addr, f"Missing contract address in receipt: {deploy_rcpt}"
    print(f"Deployed RecallMesh at: {contract_addr}", flush=True)

    tx1 = client.write_contract(
        address=contract_addr,
        function_name="create_policy",
        args=[account.address, "AeroCell Lithium Pack 48V", "AERO-48V", "LOT-2026-001..999", "CPSC", 100000],
        fees=get_fees(client),
    )
    wait_tx(client, tx1, "create_policy")

    tx2 = client.write_contract(
        address=contract_addr,
        function_name="file_recall_claim",
        args=[1, "LOT-2026-412", RECALL_URL],
        fees=get_fees(client),
    )
    wait_tx(client, tx2, "file_recall_claim")

    tx3 = client.write_contract(
        address=contract_addr,
        function_name="settle_recall_claim",
        args=[1],
        fees=get_fees(client),
    )
    wait_tx(client, tx3, "settle_recall_claim (live web + LLM consensus)")

    pol_json = client.read_contract(address=contract_addr, function_name="get_policy", args=[1])
    claim_json = client.read_contract(address=contract_addr, function_name="get_claim", args=[1])
    stats_json = client.read_contract(address=contract_addr, function_name="get_protocol_stats", args=[])

    result = {
        "contract_name": "RecallMesh",
        "network": "GenLayer StudioNet",
        "rpc": STUDIO_RPC,
        "contract_address": contract_addr,
        "deployer": account.address,
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "transactions": {
            "deploy": _hex(deploy_tx),
            "create_policy": _hex(tx1),
            "file_recall_claim": _hex(tx2),
            "settle_recall_claim": _hex(tx3),
        },
        "final_state": {
            "policy_1": json.loads(pol_json) if isinstance(pol_json, str) else pol_json,
            "claim_1": json.loads(claim_json) if isinstance(claim_json, str) else claim_json,
            "protocol_stats": json.loads(stats_json) if isinstance(stats_json, str) else stats_json,
        },
    }
    OUT_PATH.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Saved live deployment proof to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
