"""
mcp_server.py
=============
MCP server (official `mcp` SDK, FastMCP) exposing the Spec & Submittal
Compliance agent so Amber - or any MCP client - can call it directly.

Tools exposed:
  * check_submittal_compliance  - line-by-line spec vs. submittal check with
                                  strict structured JSON output, citations,
                                  confidence score and human-handoff flags.
  * level_vendor_bids           - deterministic bid leveling on a common scope.

Runs fully offline (deterministic rule engine) and upgrades to
gemini-2.5-flash automatically when GEMINI_API_KEY is set. No key is ever
hardcoded.

Run it:
  python mcp_server.py            # stdio transport (what MCP clients use)
  mcp dev mcp_server.py           # MCP inspector for interactive testing
"""

import json

from mcp.server.fastmcp import FastMCP

from compliance_engine import (
    check_submittal_compliance as _engine_check,
    level_vendor_bids as _engine_level,
)

mcp = FastMCP("kaya-spec-submittal-compliance")


@mcp.tool()
def check_submittal_compliance(spec_json: str, submittal_json: str,
                               force_offline: bool = False) -> str:
    """Check a vendor submittal against a project spec, line by line.

    Args:
        spec_json: JSON string of the project spec. Expected shape:
            {"document_name": str,
             "line_items": [{"id", "section", "page", "row", "parameter",
                             "requirement", "expected_value", "unit",
                             "operator": ">="|"<="|"=="}]}
        submittal_json: JSON string of the vendor submittal. Expected shape:
            {"document_name": str, "vendor": str,
             "line_items": [{"spec_item_ref", "section", "page", "row",
                             "parameter", "offered_value", "unit"}]}
        force_offline: when true, skip the live Gemini call and use the
            deterministic rule engine even if GEMINI_API_KEY is set.

    Returns:
        JSON string with compliance_status (PASS | FAIL | NEEDS_HUMAN_REVIEW),
        line_item_checks (spec requirement vs. vendor value), exact_citations
        (document, section, page/row), confidence_score (0.0-1.0),
        human_handoff_required, and telemetry
        {model_used, estimated_cost_usd, latency_ms}.

    Guardrail: vendors, model numbers and spec clauses are never invented.
    Missing spec fields are flagged and handed to a human, not guessed.
    """
    try:
        spec = json.loads(spec_json)
        submittal = json.loads(submittal_json)
    except json.JSONDecodeError as exc:
        # Bad input is reported, never crashes the server.
        return json.dumps({
            "compliance_status": "NEEDS_HUMAN_REVIEW",
            "line_item_checks": [],
            "exact_citations": [],
            "confidence_score": 0.0,
            "human_handoff_required": True,
            "handoff_reasons": [f"Invalid JSON input: {exc}"],
            "telemetry": {"model_used": "none", "estimated_cost_usd": 0.0,
                          "latency_ms": 0},
        })
    report = _engine_check(spec, submittal, force_offline=force_offline)
    return json.dumps(report, indent=2)


@mcp.tool()
def level_vendor_bids(bids_json: str) -> str:
    """Level competing bids for one procurement package on a common scope.

    Args:
        bids_json: JSON string shaped as
            {"package": str, "currency": str,
             "bids": [{"bid_id", "vendor", "base_price", "lead_time_weeks",
                       "exclusions": [str],
                       "citation": {"document", "section", "page", "row"}}]}

    Returns:
        JSON string with leveled_bids (ranked, exclusions surfaced),
        award_recommendation (null when scope is not comparable),
        human_handoff_required, confidence_score and telemetry.
        Unquantified exclusions trigger a human handoff instead of a guess.
    """
    try:
        payload = json.loads(bids_json)
    except json.JSONDecodeError as exc:
        return json.dumps({
            "package": None,
            "leveled_bids": [],
            "award_recommendation": None,
            "human_handoff_required": True,
            "handoff_reasons": [f"Invalid JSON input: {exc}"],
            "confidence_score": 0.0,
            "telemetry": {"model_used": "none", "estimated_cost_usd": 0.0,
                          "latency_ms": 0},
        })
    return json.dumps(_engine_level(payload), indent=2)


if __name__ == "__main__":
    # stdio transport: Amber or any MCP client spawns this process and talks
    # JSON-RPC over stdin/stdout.
    mcp.run()
