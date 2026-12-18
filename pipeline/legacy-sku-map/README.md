
# PY27 Prebook Bridge Tool (v1.3)

v1.3 logic changes:
- Parse **model year** from the last 2 digits of the first SKU block (`xxx27-xxx` => MY27)
- Parse **size code** from the last 2 digits of the second SKU block
- **Size is NOT a primary match key** for model-group equivalency
- **Size IS used for final SKU selection only after the model line is matched**
  - examples: `S -> S`, `49 -> 49`
- **Tier crossing blocked** except `S-Level` treated as `PRO`-equivalent
- `FRM` / `FRAME` / `FRMSET` / `FRAMESET` map only to frame-only targets
- **Color has zero role** in mapping

Run locally:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```
