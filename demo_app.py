"""
demo_app.py
===========
Streamlit demo frontend for the Spec & Submittal Compliance agent.
Calls the EXACT same engine as the MCP server (compliance_engine.py), so
what you demo here is what Amber gets through the MCP tool.

Run it:
  streamlit run demo_app.py

Works 100% offline (deterministic engine). If GEMINI_API_KEY is set in the
environment, the live gemini-2.5-flash path is used automatically and the
telemetry panel shows which mode answered.
"""

import json
import os
from pathlib import Path

import streamlit as st

from compliance_engine import (
    CONFIDENCE_HANDOFF_THRESHOLD,
    check_submittal_compliance,
)

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_SPEC = BASE_DIR / "sample_data" / "project_spec_section_23.json"
SAMPLE_SUBMITTAL = BASE_DIR / "sample_data" / "vendor_submittal_quote.json"

st.set_page_config(page_title="Spec & Submittal Compliance Agent",
                   page_icon="🧩", layout="wide")

st.title("🧩 Spec & Submittal Compliance Agent")
st.caption("Track 03: Vertical Agents - Kaya AI Grand Challenge. "
           "Line-by-line spec vs. submittal check with exact citations, "
           "confidence scoring and human handoff. Zero hallucination: "
           "missing data is flagged, never guessed.")

# --------------------------------------------------------------------------
# Sidebar: mode + sample loader
# --------------------------------------------------------------------------
with st.sidebar:
    st.header("Mode")
    live = bool(os.environ.get("GEMINI_API_KEY"))
    st.info(f"Live mode: gemini-2.5-flash (GEMINI_API_KEY detected)"
            if live else
            "Offline mode: deterministic rule engine "
            "(set GEMINI_API_KEY to enable gemini-2.5-flash)")
    force_offline = st.checkbox("Force offline deterministic engine",
                                value=False)

    st.header("Sample data")
    if st.button("📄 Load Sample Data Center HVAC Submittal",
                 use_container_width=True):
        st.session_state["spec_text"] = SAMPLE_SPEC.read_text(encoding="utf-8")
        st.session_state["submittal_text"] = SAMPLE_SUBMITTAL.read_text(
            encoding="utf-8")
        st.success("Synthetic sample loaded (see sample_data/DATASET_NOTES.md).")

# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------
col_spec, col_sub = st.columns(2)
with col_spec:
    st.subheader("Project Spec (JSON)")
    spec_text = st.text_area("spec", key="spec_text", height=320,
                             label_visibility="collapsed",
                             placeholder='Paste the project spec JSON, or use "Load Sample…"')
with col_sub:
    st.subheader("Vendor Submittal (JSON)")
    submittal_text = st.text_area("submittal", key="submittal_text", height=320,
                                  label_visibility="collapsed",
                                  placeholder="Paste the vendor submittal JSON")

run = st.button("▶ Run Compliance Check", type="primary",
                use_container_width=True)

# --------------------------------------------------------------------------
# Run + render
# --------------------------------------------------------------------------
if run:
    if not spec_text.strip() or not submittal_text.strip():
        st.error("Provide both the spec and the submittal JSON "
                 "(or click “Load Sample Data Center HVAC Submittal”).")
        st.stop()
    try:
        spec = json.loads(spec_text)
        submittal = json.loads(submittal_text)
    except json.JSONDecodeError as exc:
        st.error(f"Invalid JSON: {exc}")
        st.stop()

    with st.spinner("Checking compliance…"):
        report = check_submittal_compliance(spec, submittal,
                                            force_offline=force_offline)

    # Status banner ---------------------------------------------------------
    status = report["compliance_status"]
    if status == "PASS":
        st.success(f"✅ compliance_status: {status}")
    elif status == "FAIL":
        st.error(f"❌ compliance_status: {status}")
    else:
        st.warning(f"🟠 compliance_status: {status}")

    # Human-handoff alert ---------------------------------------------------
    if report["human_handoff_required"]:
        st.warning("⚠️ HUMAN HANDOFF REQUIRED - "
                   + " ".join(report.get("handoff_reasons", [])))

    # Confidence gauge ------------------------------------------------------
    conf = float(report["confidence_score"])
    gcol1, gcol2 = st.columns([3, 1])
    with gcol1:
        st.write(f"**Confidence score: {conf:.2f}** "
                 f"(handoff threshold {CONFIDENCE_HANDOFF_THRESHOLD:.2f})")
        st.progress(min(max(conf, 0.0), 1.0))
    with gcol2:
        st.metric("Confidence", f"{conf:.0%}")

    # Line-item checks with citations --------------------------------------
    st.subheader("Line-item checks")
    rows = []
    for check in report["line_item_checks"]:
        sc = check.get("spec_citation") or {}
        vc = check.get("vendor_citation") or {}
        rows.append({
            "Spec item": check.get("spec_item_id"),
            "Parameter": check.get("parameter"),
            "Spec requirement": check.get("spec_requirement"),
            "Spec citation": f"{sc.get('document', '')} · {sc.get('section', '')} "
                             f"· p.{sc.get('page')} · row {sc.get('row')}",
            "Vendor value": check.get("vendor_value")
                            if check.get("vendor_value") is not None else "—",
            "Vendor citation": (f"{vc.get('document', '')} · {vc.get('section', '')} "
                                f"· p.{vc.get('page')} · row {vc.get('row')}"
                                if vc else "—"),
            "Result": check.get("result"),
            "Confidence": check.get("confidence"),
        })
    st.dataframe(rows, use_container_width=True)

    # Exact citations -------------------------------------------------------
    st.subheader("Exact citations")
    for cite in report["exact_citations"]:
        st.markdown(f"- **{cite.get('document')}** — section "
                    f"`{cite.get('section')}`, page {cite.get('page')}, "
                    f"row {cite.get('row')}")

    # Telemetry -------------------------------------------------------------
    tel = report["telemetry"]
    t1, t2, t3 = st.columns(3)
    t1.metric("Model used", tel["model_used"])
    t2.metric("Estimated cost / run", f"${tel['estimated_cost_usd']:.6f}")
    t3.metric("Latency", f"{tel['latency_ms']} ms")

    # Raw JSON --------------------------------------------------------------
    with st.expander("Raw structured JSON output"):
        st.json(report)
