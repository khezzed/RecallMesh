import json
import pathlib
import sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "contracts"))

import genlayer as gl  # noqa: E402
from genlayer.types import Address  # noqa: E402
import recall_mesh as rm  # noqa: E402

UNDERWRITER = Address("0x" + "11" * 20)
DISTRIBUTOR = Address("0x" + "22" * 20)
ATTACKER = Address("0x" + "99" * 20)

HOSTS = json.dumps(["cpsc.gov", "fda.gov", "raw.githubusercontent.com"])


class _Resp:
    def __init__(self, status: int, text: str):
        self.status = status
        self.body = text.encode("utf-8")


def _new_contract() -> rm.RecallMesh:
    gl.chain.emitted_transfers.clear()
    gl.message.timestamp = 1797260000
    gl.message.value = 0
    gl.message.sender_address = UNDERWRITER
    c = rm.RecallMesh()
    c.policies = gl.storage.TreeMap()
    c.claims = gl.storage.TreeMap()
    c.lot_status = gl.storage.TreeMap()
    c.claimable_wei = gl.storage.TreeMap()
    c.policy_ids = gl.storage.DynArray()
    return c


def _create_policy(c: rm.RecallMesh, limit: int = 100_000, reg: str = "CPSC") -> int:
    gl.message.sender_address = UNDERWRITER
    gl.message.value = limit
    return c.create_policy(
        DISTRIBUTOR.as_hex,
        "AeroCell Lithium Pack 48V",
        "AERO-48V",
        "LOT-2026-001..999",
        reg,
        HOSTS,
        86400,
    )


def test_class_ii_settlement_top_up_and_payout(monkeypatch):
    c = _new_contract()
    pid = _create_policy(c, 80_000, "FDA")

    # Underwriter tops up +20,000 -> 100,000 limit
    gl.message.sender_address = UNDERWRITER
    gl.message.value = 20_000
    assert c.top_up_policy(pid) == 100_000

    # Distributor files claim
    gl.message.sender_address = DISTRIBUTOR
    cid = c.file_recall_claim(pid, "LOT-2026-88B", "https://fda.gov/recalls/88b.txt")

    doc = "FDA Class II voluntary recall for AeroCell Lithium Pack 48V SKU AERO-48V Lot LOT-2026-88B."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "severity_class": rm.CLASS_II,
            "mandatory": False,
            "quote": "Class II voluntary recall for AeroCell Lithium Pack 48V",
        }),
    )

    out = json.loads(c.settle_recall_claim(cid))
    assert out["status"] == rm.CLAIM_APPROVED
    assert out["payout_wei"] == 50_000
    assert out["remaining_coverage_wei"] == 50_000

    # Distributor withdraws 50,000 via CEI pull withdrawal
    gl.message.sender_address = DISTRIBUTOR
    assert c.claim_payout() == 50_000
    assert gl.chain.emitted_transfers[-1] == (DISTRIBUTOR.as_hex.lower(), 50_000)

    # Policy expires after duration -> underwriter withdraws remaining 50,000
    gl.message.timestamp += 86401
    assert c.expire_policy(pid) == 50_000
    gl.message.sender_address = UNDERWRITER
    assert c.claim_payout() == 50_000

    acc = json.loads(c.get_accounting())
    assert acc["conservation_ok"] is True
    assert acc["locked_wei"] == 0
    assert acc["withdrawn_wei"] == 100_000


def test_access_control_host_allowlist_and_toctou_lock(monkeypatch):
    c = _new_contract()
    pid = _create_policy(c, 50_000, "CPSC")

    # Unauthorized attacker cannot file claim on distributor's policy
    gl.message.sender_address = ATTACKER
    with pytest.raises(gl.vm.UserError, match="insured distributor"):
        c.file_recall_claim(pid, "LOT-2026-412", "https://cpsc.gov/recall.txt")

    # Spoofed external host rejected
    gl.message.sender_address = DISTRIBUTOR
    with pytest.raises(gl.vm.UserError, match="not in policy allowed_hosts"):
        c.file_recall_claim(pid, "LOT-2026-412", "https://evil-pastebin.io/fake-cpsc.txt")

    # TOCTOU defense: second concurrent claim for the SAME lot is rejected immediately
    cid1 = c.file_recall_claim(pid, "LOT-2026-412", "https://cpsc.gov/recall-412.txt")
    with pytest.raises(gl.vm.UserError, match="Duplicate or in-flight"):
        c.file_recall_claim(pid, "lot-2026-412", "https://cpsc.gov/recall-412.txt")

    # If claim #1 is rejected (NO_MATCHING_RECALL), lot lock releases so a genuine future recall can be filed
    doc = "CPSC notice for unrelated bicycle helmet model TG-Y10."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "severity_class": rm.CLASS_NONE,
            "mandatory": False,
            "quote": "",
        }),
    )
    rej = json.loads(c.settle_recall_claim(cid1))
    assert rej["status"] == rm.CLAIM_REJECTED

    # Now same lot can be filed again and settled as CLASS_I (100% payout -> EXHAUSTED)
    cid2 = c.file_recall_claim(pid, "LOT-2026-412", "https://cpsc.gov/real-412.txt")
    real_doc = "CPSC mandatory Class I critical recall of AeroCell Lithium Pack 48V SKU AERO-48V Lot LOT-2026-412."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, real_doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "severity_class": rm.CLASS_I,
            "mandatory": True,
            "quote": "mandatory Class I critical recall of AeroCell Lithium Pack 48V",
        }),
    )
    ok = json.loads(c.settle_recall_claim(cid2))
    assert ok["status"] == rm.CLAIM_APPROVED
    assert ok["mandatory_recall"] is True
    assert ok["payout_wei"] == 50_000
    assert json.loads(c.get_policy(pid))["status"] == rm.POLICY_EXHAUSTED


def test_hallucinated_quote_rejected_and_transient_http_retryable(monkeypatch):
    c = _new_contract()
    pid = _create_policy(c, 40_000, "CPSC")
    gl.message.sender_address = DISTRIBUTOR
    cid = c.file_recall_claim(pid, "LOT-2026-500", "https://cpsc.gov/500.txt")

    # Transient HTTP 503 reverts cleanly without rejecting claim
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(503, "Unavailable"))
    with pytest.raises(gl.vm.UserError, match="TRANSIENT"):
        c.settle_recall_claim(cid)
    assert json.loads(c.get_claim(cid))["status"] == rm.CLAIM_PENDING

    # Hallucinated quote MUST downgrade CLASS_I to NO_MATCHING_RECALL / REJECTED
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, "Routine consumer newsletter without recalls."))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "severity_class": rm.CLASS_I,
            "mandatory": True,
            "quote": "TOTALLY HALLUCINATED QUOTE NOT IN PAGE",
        }),
    )
    out = json.loads(c.settle_recall_claim(cid))
    assert out["status"] == rm.CLAIM_REJECTED
    assert out["severity_class"] == rm.CLASS_NONE
    assert out["payout_wei"] == 0
