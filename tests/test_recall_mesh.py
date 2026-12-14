import pathlib
import sys
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "contracts"))
import recall_mesh as rm


def test_normalize_ws():
    assert rm._normalize_ws("  Class I\tRecall  Notice ") == "class i recall notice"


def test_extract_relevant_slice_long_matches_lot():
    header = "FDA Enforcement Report\n" + ("X" * 1500) + "\n"
    filler = ("Unrelated product listing.\n") * 180
    target = "VOLUNTARY RECALL: SKU-MED-900 Lot LOT-2026-A4 Class I contamination risk.\n"
    body = header + filler + target + filler
    sliced, digest = rm._extract_relevant_slice(body, ["SKU-MED-900", "LOT-2026-A4"])
    assert "SKU-MED-900" in sliced
    assert len(sliced) <= rm.MAX_SLICE_CHARS
    assert len(digest) == 64


def test_parse_llm_json_clean():
    raw = '{"severity_class": "CLASS_I_CRITICAL", "mandatory": true, "quote": "Class I contamination risk"}'
    parsed = rm._parse_llm_json(raw)
    assert parsed["severity_class"] == "CLASS_I_CRITICAL"
    assert parsed["mandatory"] is True


def test_payout_tiers():
    assert rm.PAYOUT_BPS_BY_CLASS[rm.CLASS_I] == 10000
    assert rm.PAYOUT_BPS_BY_CLASS[rm.CLASS_II] == 5000
    assert rm.PAYOUT_BPS_BY_CLASS[rm.CLASS_III] == 1500
    assert rm.PAYOUT_BPS_BY_CLASS[rm.CLASS_NONE] == 0


def test_validate_url():
    assert rm._validate_url("https://www.fda.gov/safety/recalls") == "https://www.fda.gov/safety/recalls"
    with pytest.raises(Exception):
        rm._validate_url("not-a-url")
