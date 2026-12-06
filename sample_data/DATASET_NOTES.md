# Synthetic Sample Dataset - How We Created It

Both files in this folder are **100% synthetic**, written by our team for this
hackathon. No confidential client, project or vendor data is used anywhere.

## What the files are

| File | What it represents |
|---|---|
| `project_spec_section_23.json` | A project specification section for Computer Room Air Conditioning (CRAH) units in a data center build, structured on the public CSI MasterFormat Division 23 (HVAC) numbering style. |
| `vendor_submittal_quote.json` | A vendor's product submittal / quote answering that spec, line by line. |

## How we built it

1. We took the **structure** of real construction spec sections (CSI
   MasterFormat Division 23, publicly documented) and typical published
   data-center CRAH requirements (capacity, airflow, electrical, filters,
   acoustics, lead time, warranty).
2. We **wrote every value ourselves**. "Project Meridian" is fictional.
   "ApexAir Thermal Systems Pvt. Ltd." is a fictional vendor, and the model /
   quote references are invented for this sample. Any resemblance to a real
   company is unintentional.
3. We shaped the submittal on purpose so the demo exercises every guardrail:
   - 7 of 9 line items **comply** (some exactly, some with margin),
   - 1 item **deviates** (offered sound level 87 dBA vs. spec max 85 dBA),
   - 1 required item is **missing** (delivery lead time, spec item S-23-08)
     so the agent must flag it and hand off to a human instead of guessing.

Each line item carries its own citation (document, section, page, row) so the
agent's citations can be checked by eye against the source files.
