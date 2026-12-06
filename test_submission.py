"""
test_submission.py - lightweight offline checks for the Kaya Round 1 package.

Run:  python test_submission.py
No API key, no network. Uses force_offline=True and the sample_data/ files.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from compliance_engine import check_submittal_compliance, level_vendor_bids

CITE_KEYS = ("document", "section", "page", "row")


def _load(name):
    with open(os.path.join(HERE, "sample_data", name), encoding="utf-8") as f:
        return json.load(f)


def _run_check():
    report = check_submittal_compliance(
        _load("project_spec_section_23.json"),
        _load("vendor_submittal_quote.json"),
        force_offline=True,
    )
    return json.loads(json.dumps(report))  # proves it is valid JSON


def _assert_citation(c, where):
    assert isinstance(c, dict), f"{where}: citation missing"
    for k in CITE_KEYS:
        assert c.get(k) not in (None, ""), f"{where}: citation lacks '{k}'"


def test_fail_on_sound_level():
    r = _run_check()
    assert r["compliance_status"] == "FAIL", r["compliance_status"]
    sound = [c for c in r["line_item_checks"] if c["parameter"] == "Sound Level"]
    assert len(sound) == 1, "Sound Level check not found"
    assert sound[0]["result"] == "deviates", sound[0]["result"]
    assert sound[0]["vendor_value"] == 87, sound[0]["vendor_value"]
    assert "85" in sound[0]["spec_requirement"], "spec limit of 85 dBA not shown"


def test_handoff_on_missing_lead_time():
    r = _run_check()
    lead = [c for c in r["line_item_checks"] if c["spec_item_id"] == "S-23-08"]
    assert len(lead) == 1 and lead[0]["result"] == "missing", lead
    assert r["human_handoff_required"] is True


def test_every_check_has_citations():
    r = _run_check()
    assert r["line_item_checks"], "no line item checks returned"
    for c in r["line_item_checks"]:
        _assert_citation(c["spec_citation"], c["spec_item_id"] + " spec")
        if c["result"] == "missing":
            # Nothing to cite in the vendor doc: that absence is the finding.
            assert c["vendor_citation"] is None
        else:
            _assert_citation(c["vendor_citation"], c["spec_item_id"] + " vendor")
    assert r["exact_citations"], "exact_citations is empty"
    for i, c in enumerate(r["exact_citations"]):
        _assert_citation(c, f"exact_citations[{i}]")


def test_level_vendor_bids_valid_json():
    payload = {
        "package": "CRAH Units",
        "currency": "INR",
        "bids": [
            {"bid_id": "B1", "vendor": "Vendor A (synthetic)", "base_price": 1000000,
             "lead_time_weeks": 12, "exclusions": [],
             "citation": {"document": "Bid_A.pdf", "section": "Pricing", "page": 1, "row": 3}},
            {"bid_id": "B2", "vendor": "Vendor B (synthetic)", "base_price": 900000,
             "lead_time_weeks": 10, "exclusions": ["Start-up commissioning"],
             "citation": {"document": "Bid_B.pdf", "section": "Pricing", "page": 1, "row": 4}},
        ],
    }
    r = json.loads(json.dumps(level_vendor_bids(payload)))
    for key in ("leveled_bids", "award_recommendation", "human_handoff_required",
                "confidence_score", "telemetry"):
        assert key in r, f"missing key {key}"
    assert len(r["leveled_bids"]) == 2
    assert r["award_recommendation"]["recommended_bid_id"] == "B1"


TESTS = [test_fail_on_sound_level, test_handoff_on_missing_lead_time,
         test_every_check_has_citations, test_level_vendor_bids_valid_json]

if __name__ == "__main__":
    failed = 0
    for t in TESTS:
        try:
            t()
            print(f"PASS  {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}: {exc}")
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    sys.exit(1 if failed else 0)
