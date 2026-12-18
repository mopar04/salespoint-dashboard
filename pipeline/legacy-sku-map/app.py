
from __future__ import annotations
from pathlib import Path
import pandas as pd
import streamlit as st
from bridge_engine import build_excel_bytes

APP_TITLE = "PY27 Prebook Bridge Tool (v1.3)"
OVERRIDE_DIR = Path('overrides')
DIRECT_TEMPLATE = OVERRIDE_DIR / 'manual_overrides_template.csv'
ALLOC_TEMPLATE = OVERRIDE_DIR / 'allocation_overrides_template.csv'

st.set_page_config(page_title=APP_TITLE, layout='wide')
st.title(APP_TITLE)
st.caption("v1.3 logic: size excluded from model matching, but enforced for final SKU selection within an already matched model line (e.g., S→S, 49→49).")


def _load_csv(path: Path, columns: list[str]) -> pd.DataFrame:
    if path.exists():
        try: df = pd.read_csv(path)
        except Exception: df = pd.DataFrame(columns=columns)
    else:
        df = pd.DataFrame(columns=columns)
    for c in columns:
        if c not in df.columns: df[c] = None
    return df[columns]

def _save_override_df(df: pd.DataFrame, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)

direct_cols = ['source_type','source_key','target_py27_model_name','target_py27_sku','notes']
alloc_cols = ['source_type','source_key','target_py27_sku','allocation_pct','notes']

with st.sidebar:
    st.header('Source files')
    pricelist_file = st.file_uploader('NorthAm Pricelist Download Bike', type=['xlsx'])
    py27_file = st.file_uploader('PY27 Pre Booking USA Order Form', type=['xlsx'])
    sellthrough_file = st.file_uploader('Retailers Sell-in & Sell-through-US', type=['xlsx'])
    st.divider()
    st.header('Optional override files')
    direct_override_upload = st.file_uploader('Direct overrides CSV', type=['csv'])
    alloc_override_upload = st.file_uploader('Allocation overrides CSV', type=['csv'])
    run_clicked = st.button('Build bridge', type='primary', use_container_width=True)

if direct_override_upload is not None:
    direct_seed = pd.read_csv(direct_override_upload)
else:
    direct_seed = _load_csv(DIRECT_TEMPLATE, direct_cols)
if alloc_override_upload is not None:
    alloc_seed = pd.read_csv(alloc_override_upload)
else:
    alloc_seed = _load_csv(ALLOC_TEMPLATE, alloc_cols)

edit_tab, results_tab = st.tabs(['Override editor', 'Build results'])
with edit_tab:
    st.write('Direct overrides force a target model/SKU. Allocation overrides split one history model across multiple PY27 SKUs.')
    direct_df = st.data_editor(direct_seed, num_rows='dynamic', use_container_width=True, key='direct')
    alloc_df = st.data_editor(alloc_seed, num_rows='dynamic', use_container_width=True, key='alloc')
    c1,c2,c3,c4 = st.columns(4)
    if c1.button('Save direct overrides locally'):
        _save_override_df(direct_df, DIRECT_TEMPLATE)
        st.success(f'Saved to {DIRECT_TEMPLATE}')
    if c2.button('Save allocation overrides locally'):
        _save_override_df(alloc_df, ALLOC_TEMPLATE)
        st.success(f'Saved to {ALLOC_TEMPLATE}')
    c3.download_button('Download direct overrides CSV', direct_df.to_csv(index=False).encode('utf-8'), file_name='manual_overrides.csv', mime='text/csv')
    c4.download_button('Download allocation overrides CSV', alloc_df.to_csv(index=False).encode('utf-8'), file_name='allocation_overrides.csv', mime='text/csv')

if run_clicked:
    missing = [name for name, f in [('NorthAm pricelist', pricelist_file), ('PY27 prebook', py27_file), ('Sell-through', sellthrough_file)] if f is None]
    if missing:
        st.error('Please upload all three source files before building: ' + ', '.join(missing))
    else:
        with st.spinner('Building bridge workbook...'):
            excel_bytes, outputs = build_excel_bytes(pricelist_file, py27_file, sellthrough_file, direct_df, alloc_df)
        st.session_state['bridge_outputs'] = outputs
        st.session_state['bridge_excel'] = excel_bytes

with results_tab:
    if 'bridge_outputs' not in st.session_state:
        st.info('Upload files and click Build bridge to generate outputs.')
    else:
        outputs = st.session_state['bridge_outputs']
        excel_bytes = st.session_state['bridge_excel']
        c1,c2,c3,c4 = st.columns(4)
        c1.metric('PY27 SKU rows', len(outputs['master_bridge_py27_sku']))
        c2.metric('History model bridge rows', len(outputs['history_model_to_py27']))
        c3.metric('Legacy SKU bridge rows', len(outputs['legacy_sku_to_py27']))
        c4.metric('Review queue rows', len(outputs['review_queue']))
        st.download_button('Download bridge workbook (.xlsx)', excel_bytes, file_name='Prebook_Bridge_Tool_Output_v1_3.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', use_container_width=True)
        names = ['master_bridge_py27_sku','history_model_to_py27','legacy_sku_to_py27','review_queue','allocation_bridge']
        tabs = st.tabs(names)
        for name, tab in zip(names, tabs):
            with tab:
                st.dataframe(outputs[name], use_container_width=True, height=520)
