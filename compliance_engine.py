"""
compliance_engine.py
====================
Core Spec & Submittal Compliance engine for the Kaya AI Grand Challenge
(Track 03: Vertical Agents - Challenge: Spec & Submittal Compliance).

Both entry points (mcp_server.py and demo_app.py) call THIS module, so the
MCP tool and the Streamlit demo always run the exact same logic.

Dual mode:
  * LIVE mode  - uses gemini-2.5-flash through the google-genai SDK when the
                 GEMINI_API_KEY environment variable is set (and the package
                 is installed). If the API call or its JSON parsing fails for
                 ANY reason, we fall back to deterministic mode automatically.
  * OFFLINE    - a deterministic, rule-based checker that never crashes and
                 never invents data. No network, no API key required.

Zero-hallucination guardrail:
  Every reported value is copied verbatim from the input documents. If a
  required spec field is missing from the vendor submittal, the item is
  marked "missing", human_handoff_required is set to true, and nothing is
  guessed. Confidence below 0.85 also forces a human handoff.
"""

from __future__ import annotations

import json
import os
import re
import time
import difflib
from typing import Any, Dict, List, Optional

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

LIVE_MODEL_NAME = "gemini-2.5-flash"
OFFLINE_MODEL_NAME = "deterministic-rule-engine-v1"
CONFIDENCE_HANDOFF_THRESHOLD = 0.85

# Approximate public pricing for gemini-2.5-flash (USD per 1M tokens).
# Used only to ESTIMATE cost per run; actual billing is Google's.
PRICE_PER_1M_INPUT_TOKENS = 0.30
PRICE_PER_1M_OUTPUT_TOKENS = 2.50


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _norm(text: Any) -> str:
    """Normalize a label for deterministic matching (lowercase, alnum only)."""
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


def _to_number(value: Any) -> Optional[float]:
    """Extract the first numeric value from a string like '520 kW' -> 520.0."""
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group(0)) if match else None


def _citation(document: str, section: str, page: Any = None, row: Any = None) -> Dict[str, Any]:
    """Build one exact citation object. Values always come from the inputs."""
    return {
        "document": str(document),
        "section": str(section),
        "page": page,
        "row": row,
    }


# --------------------------------------------------------------------------
# Deterministic (offline) compliance check
# --------------------------------------------------------------------------

def _compare(expected: Any, offered: Any, operator: str) -> Optional[bool]:
    """
    Compare an offered value against a spec requirement.
    Returns True (complies), False (deviates), or None (cannot determine:
    values are not comparable, so a human must look at it).
    """
    exp_num = _to_number(expected)
    off_num = _to_number(offered)

    if exp_num is not None and off_num is not None:
        if operator == ">=":
            return off_num >= exp_num
        if operator == "<=":
            return off_num <= exp_num
        if operator == "==":
            return abs(off_num - exp_num) < 1e-9
        # Unknown numeric operator: refuse to guess.
        return None

    # Fall back to normalized string comparison for textual requirements
    # (e.g. refrigerant type, filter class). Never fuzzy-pass a deviation.
    if operator == "==":
        return _norm(expected) == _norm(offered)
    return None


def _match_submittal_item(spec_item: Dict[str, Any],
                          submittal_items: List[Dict[str, Any]],
                          used: set) -> tuple[Optional[Dict[str, Any]], float]:
    """
    Find the submittal line item answering a spec requirement.
    Priority: explicit spec_item_ref, then fuzzy parameter-name match.
    Returns (matched_item, match_quality 0..1).
    """
    spec_id = spec_item.get("id")
    for idx, item in enumerate(submittal_items):
        if idx in used:
            continue
        if item.get("spec_item_ref") and item.get("spec_item_ref") == spec_id:
            used.add(idx)
            return item, 1.0

    spec_param = _norm(spec_item.get("parameter", ""))
    best, best_ratio = None, 0.0
    for idx, item in enumerate(submittal_items):
        if idx in used:
            continue
        ratio = difflib.SequenceMatcher(
            None, spec_param, _norm(item.get("parameter", ""))).ratio()
        if ratio > best_ratio:
            best, best_ratio = (idx, item), ratio
    if best and best_ratio >= 0.80:
        used.add(best[0])
        return best[1], best_ratio
    return None, 0.0


def _deterministic_check(spec: Dict[str, Any], submittal: Dict[str, Any]) -> Dict[str, Any]:
    """Fully offline line-by-line compliance check. Deterministic, no LLM."""
    spec_doc = spec.get("document_name", "project_spec")
    sub_doc = submittal.get("document_name", "vendor_submittal")
    submittal_items = submittal.get("line_items", [])
    used: set = set()

    line_item_checks: List[Dict[str, Any]] = []
    any_deviation = False
    any_missing = False
    any_uncertain = False

    for spec_item in spec.get("line_items", []):
        spec_cite = _citation(spec_doc, spec_item.get("section", ""),
                              spec_item.get("page"), spec_item.get("row"))
        matched, match_q = _match_submittal_item(spec_item, submittal_items, used)

        if matched is None:
            # Required spec field absent from the submittal: flag, never guess.
            any_missing = True
            line_item_checks.append({
                "spec_item_id": spec_item.get("id"),
                "parameter": spec_item.get("parameter"),
                "spec_requirement": spec_item.get("requirement"),
                "spec_citation": spec_cite,
                "vendor_value": None,
                "vendor_citation": None,
                "result": "missing",
                "confidence": 0.30,
                "note": "Required spec field not found in the vendor submittal. "
                        "Flagged for human review instead of being guessed.",
            })
            continue

        vendor_cite = _citation(sub_doc, matched.get("section", ""),
                                matched.get("page"), matched.get("row"))
        offered = matched.get("offered_value")
        operator = spec_item.get("operator", "==")
        verdict = _compare(spec_item.get("expected_value"), offered, operator)

        if verdict is None:
            any_uncertain = True
            result, conf, note = ("uncertain", 0.50,
                                  "Values could not be compared deterministically "
                                  "(unparseable or non-numeric); human review required.")
        elif verdict:
            result = "complies"
            # Highest confidence only for a direct, cited, exact comparison.
            conf = 0.97 if match_q >= 0.999 else 0.60 + 0.35 * match_q
            note = "Vendor value satisfies the spec requirement."
        else:
            any_deviation = True
            result, conf, note = ("deviates", 0.95,
                                  "Vendor value deviates from the spec requirement.")

        line_item_checks.append({
            "spec_item_id": spec_item.get("id"),
            "parameter": spec_item.get("parameter"),
            "spec_requirement": spec_item.get("requirement"),
            "spec_citation": spec_cite,
            "vendor_value": offered,
            "vendor_citation": vendor_cite,
            "result": result,
            "confidence": round(conf, 3),
            "note": note,
        })

    confidences = [c["confidence"] for c in line_item_checks] or [0.0]
    overall = sum(confidences) / len(confidences)
    if any_missing:
        overall = min(overall, 0.70)  # missing data caps overall confidence

    if any_deviation:
        status = "FAIL"
    elif any_missing or any_uncertain:
        status = "NEEDS_HUMAN_REVIEW"
    else:
        status = "PASS"

    handoff = (overall < CONFIDENCE_HANDOFF_THRESHOLD
               or any_missing or any_uncertain)

    return {
        "compliance_status": status,
        "line_item_checks": line_item_checks,
        "exact_citations": [
            cite
            for check in line_item_checks
            for cite in ([check["spec_citation"], check["vendor_citation"]])
            if cite
        ],
        "confidence_score": round(overall, 3),
        "human_handoff_required": handoff,
        "handoff_reasons": _handoff_reasons(any_missing, any_uncertain, overall),
        "analysis_mode": "offline_deterministic",
    }


def _handoff_reasons(any_missing: bool, any_uncertain: bool, overall: float) -> List[str]:
    reasons = []
    if any_missing:
        reasons.append("One or more required spec fields are missing from the submittal.")
    if any_uncertain:
        reasons.append("One or more values could not be compared deterministically.")
    if overall < CONFIDENCE_HANDOFF_THRESHOLD:
        reasons.append(f"Overall confidence {overall:.2f} is below the "
                       f"{CONFIDENCE_HANDOFF_THRESHOLD:.2f} handoff threshold.")
    return reasons


# --------------------------------------------------------------------------
# Live Gemini mode (optional - only when GEMINI_API_KEY is set)
# --------------------------------------------------------------------------

_GEMINI_PROMPT_TEMPLATE = """You are a construction Spec & Submittal Compliance agent.

Compare every requirement in the PROJECT SPEC against the VENDOR SUBMITTAL,
line by line, and return STRICT JSON only (no markdown, no commentary).

Hard rules:
1. NEVER invent vendors, model numbers, values or spec clauses. Copy every
   value verbatim from the documents below.
2. If a required spec field is missing from the submittal, set that check's
   "result" to "missing" and do NOT guess a value.
3. Every check must cite BOTH documents: document name, section, page/row.
4. confidence_score is 0.0-1.0. Set human_handoff_required to true whenever
   confidence_score < 0.85 or any data is missing.

Return JSON with EXACTLY these keys:
{{
  "compliance_status": "PASS" | "FAIL" | "NEEDS_HUMAN_REVIEW",
  "line_item_checks": [
    {{
      "spec_item_id": str, "parameter": str, "spec_requirement": str,
      "spec_citation": {{"document": str, "section": str, "page": any, "row": any}},
      "vendor_value": any or null,
      "vendor_citation": {{"document": str, "section": str, "page": any, "row": any}} or null,
      "result": "complies" | "deviates" | "missing",
      "confidence": float, "note": str
    }}
  ],
  "exact_citations": [ {{"document": str, "section": str, "page": any, "row": any}} ],
  "confidence_score": float,
  "human_handoff_required": bool,
  "handoff_reasons": [ str ]
}}

PROJECT SPEC:
{spec_json}

VENDOR SUBMITTAL:
{submittal_json}
"""

_REQUIRED_REPORT_KEYS = {"compliance_status", "line_item_checks",
                         "exact_citations", "confidence_score",
                         "human_handoff_required"}


def _live_gemini_check(spec: Dict[str, Any], submittal: Dict[str, Any]) -> Dict[str, Any]:
    """
    Run the check with gemini-2.5-flash. Raises on ANY failure so the caller
    can fall back to the deterministic engine. Never crashes the tool itself.
    """
    from google import genai  # imported lazily: offline mode needs no SDK

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    client = genai.Client(api_key=api_key)
    prompt = _GEMINI_PROMPT_TEMPLATE.format(
        spec_json=json.dumps(spec, indent=2),
        submittal_json=json.dumps(submittal, indent=2),
    )
    response = client.models.generate_content(
        model=LIVE_MODEL_NAME,
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    report = json.loads(response.text)

    missing_keys = _REQUIRED_REPORT_KEYS - set(report)
    if missing_keys:
        raise ValueError(f"Gemini response missing keys: {sorted(missing_keys)}")

    # Token usage -> estimated cost (fall back to a rough character estimate).
    usage = getattr(response, "usage_metadata", None)
    if usage is not None:
        in_tok = getattr(usage, "prompt_token_count", 0) or 0
        out_tok = getattr(usage, "candidates_token_count", 0) or 0
    else:
        in_tok = len(prompt) // 4
        out_tok = len(response.text) // 4
    cost = (in_tok * PRICE_PER_1M_INPUT_TOKENS
            + out_tok * PRICE_PER_1M_OUTPUT_TOKENS) / 1_000_000

    report["analysis_mode"] = "live_gemini"
    report["_live_cost_usd"] = round(cost, 6)
    return report


# --------------------------------------------------------------------------
# Public API used by BOTH mcp_server.py and demo_app.py
# --------------------------------------------------------------------------

def check_submittal_compliance(spec: Dict[str, Any],
                               submittal: Dict[str, Any],
                               force_offline: bool = False) -> Dict[str, Any]:
    """
    Check a vendor submittal against a project spec.

    Returns the strict structured report:
      compliance_status, line_item_checks, exact_citations,
      confidence_score, human_handoff_required, telemetry
      {model_used, estimated_cost_usd, latency_ms}
    """
    started = time.perf_counter()
    report: Optional[Dict[str, Any]] = None
    model_used = OFFLINE_MODEL_NAME
    cost_usd = 0.0

    if not force_offline and os.environ.get("GEMINI_API_KEY"):
        try:
            report = _live_gemini_check(spec, submittal)
            model_used = LIVE_MODEL_NAME
            cost_usd = report.pop("_live_cost_usd", 0.0)
            # Re-apply the handoff rule locally so the guardrail holds even
            # if the model forgot it.
            if (report.get("confidence_score", 0) < CONFIDENCE_HANDOFF_THRESHOLD
                    or any(c.get("result") == "missing"
                           for c in report.get("line_item_checks", []))):
                report["human_handoff_required"] = True
        except Exception as exc:  # any API/parse failure -> deterministic
            report = None
            model_used = f"{OFFLINE_MODEL_NAME} (live fallback: {type(exc).__name__})"

    if report is None:
        report = _deterministic_check(spec, submittal)

    latency_ms = int((time.perf_counter() - started) * 1000)
    report["telemetry"] = {
        "model_used": model_used,
        "estimated_cost_usd": round(cost_usd, 6),
        "latency_ms": latency_ms,
    }
    return report


def level_vendor_bids(bids_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic bid leveling for one procurement package.

    Lines bids up on a common scope, surfaces exclusions and conditions, and
    recommends an award. Unquantified exclusions are flagged for human review
    instead of being priced by guesswork.

    Expected input:
      {"package": str, "currency": str,
       "bids": [{"bid_id": str, "vendor": str, "base_price": number,
                 "lead_time_weeks": number,
                 "exclusions": [str], "citation": {document, section, page, row}}]}
    """
    started = time.perf_counter()
    bids = bids_payload.get("bids", [])
    currency = bids_payload.get("currency", "INR")
    package = bids_payload.get("package", "unspecified package")

    leveled: List[Dict[str, Any]] = []
    for bid in bids:
        exclusions = bid.get("exclusions", []) or []
        leveled.append({
            "bid_id": bid.get("bid_id"),
            "vendor": bid.get("vendor"),
            "base_price": bid.get("base_price"),
            "currency": currency,
            "lead_time_weeks": bid.get("lead_time_weeks"),
            "exclusions": exclusions,
            "exclusion_count": len(exclusions),
            "citation": bid.get("citation"),
        })

    # Rank: fewest exclusions first, then lowest price, then shortest lead.
    rankable = sorted(
        leveled,
        key=lambda b: (b["exclusion_count"],
                       b["base_price"] if isinstance(b["base_price"], (int, float)) else float("inf"),
                       b["lead_time_weeks"] if isinstance(b["lead_time_weeks"], (int, float)) else float("inf")),
    )
    for rank, bid in enumerate(rankable, start=1):
        bid["level_rank"] = rank

    recommendation = None
    handoff = True
    reasons: List[str] = []
    if rankable:
        best = rankable[0]
        if best["exclusion_count"] == 0 and isinstance(best["base_price"], (int, float)):
            recommendation = {
                "recommended_bid_id": best["bid_id"],
                "vendor": best["vendor"],
                "reason": (f"Lowest evaluated price with a complete scope "
                           f"(no stated exclusions) for {package}."),
            }
            handoff = False
        else:
            reasons.append("Every bid carries exclusions or conditions that are not "
                           "priced in the documents; a human must level the scope "
                           "before award. Nothing was assumed or invented.")

    return {
        "package": package,
        "leveled_bids": rankable,
        "award_recommendation": recommendation,
        "human_handoff_required": handoff,
        "handoff_reasons": reasons,
        "confidence_score": 0.95 if not handoff else 0.60,
        "telemetry": {
            "model_used": OFFLINE_MODEL_NAME,
            "estimated_cost_usd": 0.0,
            "latency_ms": int((time.perf_counter() - started) * 1000),
        },
    }
