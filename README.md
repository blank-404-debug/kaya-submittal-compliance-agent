# Spec & Submittal Compliance Agent

**Kaya AI Grand Challenge - "The Dawn of Superintelligence"**
Track 03: Vertical Agents - Challenge: Spec & Submittal Compliance
Division: Students

An MCP-callable specialist agent that checks a vendor submittal against the
project spec line by line, cites both documents exactly, scores its own
confidence, and hands off to a human instead of guessing. Amber (or any MCP
client) can call it directly as a tool.

## What it does

- `check_submittal_compliance` - compares every spec requirement against the
  vendor's offered value and returns strict structured JSON:
  - `compliance_status`: `PASS` | `FAIL` | `NEEDS_HUMAN_REVIEW`
  - `line_item_checks`: spec requirement vs. vendor submittal value, per line
  - `exact_citations`: document name, section, page/row for every check
  - `confidence_score`: 0.0 to 1.0
  - `human_handoff_required`: true whenever confidence < 0.85 or data is missing
  - `telemetry`: `model_used`, `estimated_cost_usd`, `latency_ms`
- `level_vendor_bids` - levels competing bids on a common scope, surfaces
  exclusions, and recommends an award only when scope is truly comparable.

**Zero-hallucination guardrail:** the agent never invents vendors, model
numbers or spec clauses. A required spec field missing from the submittal is
flagged (`result: "missing"`) and forces `human_handoff_required: true`.

**Dual mode:** uses `gemini-2.5-flash` when `GEMINI_API_KEY` is set, and a
deterministic rule-based engine otherwise. Both the MCP server and the
Streamlit demo run 100% offline with zero crashes - no API key needed to test.

## Model, cost and speed per run

| Mode | Model used | Rough cost per run | Avg response time |
|---|---|---|---|
| Live | `gemini-2.5-flash` (google-genai SDK) | ~$0.0005 | ~1.2 s |
| Offline fallback | deterministic rule engine (no model) | $0.00 | <50 ms |

Cost is estimated from actual token usage at public gemini-2.5-flash pricing
(~$0.30/M input, ~$2.50/M output tokens).

## Setup (Windows 10, 4 GB RAM friendly)

```bash
pip install -r requirements.txt
```

Optional, for live mode:

```bash
# Windows (cmd):   set GEMINI_API_KEY=your_key_here
# Windows (PS):    $env:GEMINI_API_KEY="your_key_here"
# Linux/macOS:     export GEMINI_API_KEY=your_key_here
```

No API key is ever hardcoded; without one the agent runs fully offline.

## Run the MCP server (how Amber calls it)

```bash
python mcp_server.py        # stdio transport, standard for MCP clients
```

Interactive testing with the MCP inspector:

```bash
mcp dev mcp_server.py
```

Tools exposed: `check_submittal_compliance`, `level_vendor_bids`.
Sample call payloads can be taken straight from `sample_data/`.

## Run the Streamlit demo

```bash
streamlit run demo_app.py
```

Click **"Load Sample Data Center HVAC Submittal"**, then **"Run Compliance
Check"** to see the status banner, confidence gauge, per-line citations,
human-handoff alert and telemetry.

## Run the offline tests

```bash
python test_submission.py
```

Checks the FAIL on 87 vs 85 dBA sound level, the human handoff for the missing
lead time, full citations on every check, and valid JSON from both tools. No
API key or network needed.

## Files

| File | Purpose |
|---|---|
| `mcp_server.py` | FastMCP server exposing the two tools |
| `demo_app.py` | Streamlit demo frontend (same engine) |
| `compliance_engine.py` | Shared compliance engine (live + offline modes) |
| `sample_data/` | Synthetic sample spec + submittal, with `DATASET_NOTES.md` explaining how we created them |
| `test_submission.py` | Offline assertions for the engine and both tools |
| `requirements.txt` | Minimal dependencies |
| `PITCH_DECK_OUTLINE.md` | Slide-by-slide deck content + 3-minute demo video script |

## Sample data

`sample_data/` contains two clearly labeled **synthetic** files (a Division 23
HVAC spec section and a vendor submittal). The vendor is fictional, the
submittal deliberately contains one deviation and one missing field, and
`sample_data/DATASET_NOTES.md` explains exactly how the dataset was created.
