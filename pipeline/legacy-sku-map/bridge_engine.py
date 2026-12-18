
from __future__ import annotations
import io, math, re
from typing import Dict, Optional, Tuple
from difflib import SequenceMatcher
import numpy as np
import pandas as pd
from openpyxl import load_workbook

FAMILY_MAP = {
    'STUMPJUMPER':'SJ','STUMPJUMPER 15':'SJ','STUMPJUMPER EVO':'SJ','SJ':'SJ',
    'AETHOS':'AETHOS','ALLEZ':'ALLEZ','CRUX':'CRUX','DIVERGE':'DIVERGE','EPIC':'EPIC',
    'LEVO':'LEVO','LEVO SL':'LEVO SL','LEVO R':'LEVO R','ROCKHOPPER':'ROCKHOPPER','ROLL':'ROLL',
    'SIRRUS X':'SIRRUS X','SIRRUS':'SIRRUS','TARMAC':'TARMAC','ROUBAIX':'ROUBAIX','COMO':'COMO',
    'COMO SL':'COMO SL','CREO SL':'CREO SL','HAUL':'HAUL','VADO':'VADO','VADO SL':'VADO SL',
    'RIPROCK':'RIPROCK','STATUS':'STATUS','CHISEL':'CHISEL','HOTWALK':'HOTWALK','P SERIES':'P SERIES',
    'DEMO':'DEMO','SHIV TT':'SHIV TT','VADO EVO':'VADO EVO','VADO X':'VADO X','TERO':'TERO','TERO X':'TERO X',
    'KENEVO':'KENEVO','FUSE':'FUSE','JETT':'JETT'
}
TIER_PATTERNS = [
    ('S WORKS','S-WORKS'),('SW','S-WORKS'),('S LEVEL','S-LEVEL'),('SLEVEL','S-LEVEL'),
    ('PRO','PRO'),('EXPERT','EXPERT'),('COMP','COMP'),('SPORT','SPORT'),('ELITE','ELITE'),
    ('ALLOY','ALLOY'),('BASE','BASE'),('E5','E5'),('FRMSET','FRMSET'),('FRAMESET','FRMSET')
]
FRAME_PATTERNS = ['FRM','FRAME','FRMSET','FRAMESET']
STOPWORDS = {'CARBON','ALLOY','UL','EQ','EVO','HT','DI2','AXS','KM','G4','ZERO'}
CONF_RANK = {'High':0,'Medium':1,'Low':2}
ALPHA_SIZE_BY_CODE = {'01':'XXS','02':'S','03':'M','04':'L','05':'XL','06':'XXL'}
ALPHA_ALIASES = {
    'XXS':'XXS','XS':'XS','X SMALL':'XS','XSMALL':'XS',
    'S':'S','SMALL':'S',
    'M':'M','MEDIUM':'M',
    'L':'L','LARGE':'L',
    'XL':'XL','X LARGE':'XL','XLARGE':'XL',
    'XXL':'XXL','XX LARGE':'XXL','XXLARGE':'XXL'
}


def clean_text(x):
    if pd.isna(x): return None
    s = str(x).strip()
    return s if s and s.lower() != 'nan' else None

def normalize_spaces(s):
    s = clean_text(s)
    if s is None: return None
    s = s.upper().replace('&', ' AND ')
    s = re.sub(r'[_\-/]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s or None

def norm_family(s):
    s = normalize_spaces(s)
    if not s: return None
    if s in FAMILY_MAP: return FAMILY_MAP[s]
    for k,v in sorted(FAMILY_MAP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if s.startswith(k + ' '): return v
    return s

def extract_tier(model_name):
    s = normalize_spaces(model_name)
    if not s: return None
    for pat,tier in TIER_PATTERNS:
        if f' {pat} ' in f' {s} ': return tier
    return None

def tier_bridge(tier):
    t = clean_text(tier)
    if t is None: return None
    return 'PRO' if t == 'S-LEVEL' else t

def extract_model_year_from_sku(sku):
    sku = clean_text(sku)
    if not sku: return None
    m = re.match(r'^[A-Z0-9]*(\d{2})-[A-Z0-9]+$', sku)
    return m.group(1) if m else None

def extract_size_code_from_sku(sku):
    sku = clean_text(sku)
    if not sku: return None
    m = re.search(r'-[A-Z0-9]*(\d{2})$', sku)
    return m.group(1) if m else None

def size_label(code):
    code = clean_text(code)
    if code is None: return None
    return ALPHA_SIZE_BY_CODE.get(code, code)

def detect_frame_flag(*vals):
    joined = ' '.join([normalize_spaces(v) or '' for v in vals])
    return any(re.search(rf'\b{pat}\b', joined) for pat in FRAME_PATTERNS)

def seq_ratio(a,b):
    return SequenceMatcher(None, normalize_spaces(a) or '', normalize_spaces(b) or '').ratio()

def tokenize_model(model, family=None, tier=None):
    s = normalize_spaces(model) or ''
    fam = normalize_spaces(family)
    if fam: s = s.replace(fam, ' ')
    if fam == 'SJ': s = s.replace('STUMPJUMPER', ' ').replace('SJ', ' ')
    t = tier_bridge(tier)
    if t:
        rep = 'S WORKS' if t == 'S-WORKS' else t
        s = s.replace(rep, ' ')
    s = re.sub(r'\b\d{1,2}(?:\.0)?\b', ' ', s)
    return [tok for tok in s.split() if tok and tok not in STOPWORDS and tok not in FRAME_PATTERNS]

def jaccard_tokens(a,b):
    a=set(a); b=set(b)
    return 0.0 if not a and not b else len(a & b) / max(1, len(a | b))

def choose_history_type(history_type_norm, family_norm, py27_family_types):
    h = clean_text(history_type_norm)
    if h == 'TURBO': return 'TURBO'
    types = py27_family_types.get(family_norm, set())
    return list(types)[0] if len(types) == 1 else 'ANALOG'

def size_sort_key(x):
    x = clean_text(x)
    if x is None: return (2, 0, '')
    if x.isdigit(): return (0, int(x), '')
    return (1, 0, str(x))

def normalize_size_token(token):
    t = normalize_spaces(token)
    if t is None: return None
    if t in ALPHA_ALIASES: return ALPHA_ALIASES[t]
    # bare sizes at end of descriptions/model names or numeric SKU sizes
    if re.fullmatch(r'\d{2}', t): return t
    return None

def infer_size_key(size_code=None, model_name=None, description=None):
    # 1) SKU-derived code
    code = clean_text(size_code)
    if code:
        if code in ALPHA_SIZE_BY_CODE:
            return ALPHA_SIZE_BY_CODE[code]
        if re.fullmatch(r'\d{2}', code):
            # preserve true numeric sizes like 49/52/54/56/58/61
            return code
    # 2) text-derived alpha or numeric size
    text = ' '.join([normalize_spaces(model_name) or '', normalize_spaces(description) or ''])
    if text:
        # prefer explicit alpha/word tokens bounded by spaces
        patterns = [
            (r'\bXXS\b', 'XXS'), (r'\bXS\b', 'XS'), (r'\bSMALL\b', 'S'), (r'\bS\b', 'S'),
            (r'\bMEDIUM\b', 'M'), (r'\bM\b', 'M'), (r'\bLARGE\b', 'L'), (r'\bL\b', 'L'),
            (r'\bXL\b', 'XL'), (r'\bXXL\b', 'XXL')
        ]
        for pat, out in patterns:
            if re.search(pat, text):
                return out
        nums = re.findall(r'\b(4\d|5\d|6\d)\b', text)
        if nums:
            return nums[-1]
    return None

def pick_target_sku_within_model_group(legacy_row, skus_df):
    if len(skus_df) == 0:
        return pd.Series({'py27_sku':None,'py27_sku_model_year':None,'py27_size_code':None,'py27_size_label':None,'py27_size_normalized':None}), 'no_target_sku'
    legacy_size_norm = infer_size_key(legacy_row.get('legacy_size_code'), legacy_row.get('legacy_model_name'), legacy_row.get('legacy_description'))
    df = skus_df.copy()
    df['py27_size_normalized'] = df.apply(lambda r: infer_size_key(r.get('py27_size_code'), r.get('py27_model_name'), r.get('py27_oracle_desc')), axis=1)
    if legacy_size_norm:
        exact = df[df['py27_size_normalized'].fillna('') == str(legacy_size_norm)]
        if len(exact) > 0:
            return exact.sort_values('py27_sku').iloc[0], 'same_size_within_model_group'
    return df.sort_values('py27_sku').iloc[0], 'representative_sku_fallback'

def _excel_bytes(dfs: Dict[str, pd.DataFrame]) -> bytes:
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine='xlsxwriter') as writer:
        for sheet_name, df in dfs.items():
            df.to_excel(writer, sheet_name=sheet_name[:31], index=False)
    bio.seek(0)
    return bio.getvalue()

def _read_excel_any(source, **kwargs):
    return pd.read_excel(source, engine='openpyxl', **kwargs)

def _load_legacy(pricelist_source):
    pricelist = _read_excel_any(pricelist_source, sheet_name=0)
    pricelist.columns = [str(c).strip() for c in pricelist.columns]
    legacy = pricelist[pricelist['Item Group Code'].astype(str).str.upper().eq('BIKE')][[
        'Item Number','Item Category','Item Model','Item Description','Item Max Model Year','Ebike?','MSRP','MAP','Sale Price'
    ]].copy()
    legacy.columns = ['legacy_sku','legacy_family_raw','legacy_model_name','legacy_description','legacy_model_year','legacy_ebike_flag','legacy_msrp','legacy_map','legacy_sale_price']
    legacy['legacy_family_norm'] = legacy['legacy_family_raw'].map(norm_family)
    legacy['legacy_tier_norm'] = legacy['legacy_model_name'].map(extract_tier)
    legacy['legacy_tier_bridge_norm'] = legacy['legacy_tier_norm'].map(tier_bridge)
    legacy['legacy_type_norm'] = legacy['legacy_ebike_flag'].map(lambda x: 'TURBO' if clean_text(x) == 'Y' else ('ANALOG' if clean_text(x) == 'N' else None))
    legacy['legacy_sku_model_year'] = legacy['legacy_sku'].map(extract_model_year_from_sku)
    legacy['legacy_size_code'] = legacy['legacy_sku'].map(extract_size_code_from_sku)
    legacy['legacy_size_label'] = legacy['legacy_size_code'].map(size_label)
    legacy['legacy_size_normalized'] = legacy.apply(lambda r: infer_size_key(r['legacy_size_code'], r['legacy_model_name'], r['legacy_description']), axis=1)
    legacy['legacy_is_frame'] = legacy.apply(lambda r: detect_frame_flag(r['legacy_model_name'], r['legacy_description']), axis=1)
    return legacy

def _load_py27(py27_source):
    wb = load_workbook(py27_source, data_only=True, read_only=True)
    frames = []
    for sn in ['Bikes - IL','Bikes - NIL']:
        rows = list(wb[sn].iter_rows(values_only=True))
        header_idx = None
        for i,row in enumerate(rows[:120]):
            vals = [clean_text(v) for v in row[:12]]
            if vals[:10] == ['TYPE','FAMILY','EXPERIENCE','MODEL NAME','ORACLE DESC','COLOR','SKU','CURRENT MSRP','CURRENT MAP','CURRENT SALE PRICE']:
                header_idx = i; break
        if header_idx is None: continue
        cols = [clean_text(v) or f'col_{j}' for j,v in enumerate(rows[header_idx])]
        df = pd.DataFrame(rows[header_idx+1:], columns=cols)
        df = df[df['SKU'].notna()].copy()
        df['TYPE'] = df['TYPE'].map(clean_text)
        df = df[df['TYPE'].isin(['ANALOG','TURBO'])].copy()
        df = df[['TYPE','FAMILY','EXPERIENCE','MODEL NAME','ORACLE DESC','COLOR','SKU','CURRENT MSRP','CURRENT MAP','CURRENT SALE PRICE']].copy()
        df['source_sheet'] = sn
        frames.append(df)
    orderable = pd.concat(frames, ignore_index=True)
    orderable.columns = ['py27_type','py27_family_raw','py27_experience','py27_model_name','py27_oracle_desc','py27_color','py27_sku','py27_current_msrp','py27_current_map','py27_current_sale_price','source_sheet']
    orderable['py27_family_norm'] = orderable['py27_family_raw'].map(norm_family)
    orderable['py27_tier_norm'] = orderable['py27_model_name'].map(extract_tier)
    orderable['py27_tier_bridge_norm'] = orderable['py27_tier_norm'].map(tier_bridge)
    orderable['py27_sku_model_year'] = orderable['py27_sku'].map(extract_model_year_from_sku)
    orderable['py27_size_code'] = orderable['py27_sku'].map(extract_size_code_from_sku)
    orderable['py27_size_label'] = orderable['py27_size_code'].map(size_label)
    orderable['py27_size_normalized'] = orderable.apply(lambda r: infer_size_key(r['py27_size_code'], r['py27_model_name'], r['py27_oracle_desc']), axis=1)
    orderable['py27_is_frame'] = orderable.apply(lambda r: detect_frame_flag(r['py27_model_name'], r['py27_oracle_desc']), axis=1)
    model_groups = (orderable.groupby(['py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame'], dropna=False)
                    .agg(py27_current_sale_price=('py27_current_sale_price','median'), py27_sku_model_year=('py27_sku_model_year','first'), sku_count=('py27_sku','count'))
                    .reset_index())
    model_groups['py27_model_group_id'] = range(1, len(model_groups)+1)
    roster = (orderable.groupby(['py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame'], dropna=False)['py27_sku']
              .apply(lambda s: ', '.join(sorted(s.astype(str).tolist()))).reset_index(name='py27_sku_roster'))
    size_roster = (orderable.groupby(['py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame'], dropna=False)['py27_size_normalized']
                   .apply(lambda s: ', '.join(sorted([x for x in s.dropna().astype(str).unique().tolist()], key=size_sort_key))).reset_index(name='py27_size_roster'))
    model_groups = model_groups.merge(roster, on=['py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame'], how='left')
    model_groups = model_groups.merge(size_roster, on=['py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame'], how='left')
    py27_family_types = orderable.groupby('py27_family_norm')['py27_type'].agg(lambda s: set(s.dropna().astype(str))).to_dict()
    return orderable, model_groups, py27_family_types

def _load_history(sellthrough_source):
    hist = _read_excel_any(sellthrough_source, sheet_name=0)
    month_cols = list(hist.columns[9:])
    metrics = {'Sell In Revenue USD','Sell In Quantity','Sell Through Qty'}
    current = {'rider_exp_alt_prod': None, 'item_category_map': None, 'item_model': None}
    agg = {}
    for _, row in hist.iterrows():
        vals = [clean_text(v) for v in row.iloc[:9]]
        c0,c1,c2,c3,c4,c5,c6,c7,c8 = vals
        if c0 == 'Grand Total' or c1 == 'Total':
            continue
        if c5 and c5 not in metrics: current['rider_exp_alt_prod'] = c5
        if c6 and c6 not in metrics: current['item_category_map'] = c6
        if c7 and c7 not in metrics: current['item_model'] = c7
        if c8 in metrics and current['item_model']:
            key = (normalize_spaces(current['rider_exp_alt_prod']), norm_family(current['item_category_map']), current['item_model'], extract_tier(current['item_model']), detect_frame_flag(current['item_model']), c8)
            for m in month_cols:
                val = row[m]
                if pd.notna(val) and float(val) != 0:
                    agg[key] = agg.get(key, 0.0) + float(val)
    hist_records = [{'history_type_norm':k[0],'history_family_norm':k[1],'history_item_model':k[2],'history_tier_norm':k[3],'history_tier_bridge_norm':tier_bridge(k[3]),'history_is_frame':k[4],'metric_name':k[5],'metric_value':v} for k,v in agg.items()]
    hist_df = pd.DataFrame(hist_records)
    hist_total = (hist_df[hist_df['metric_name'] == 'Sell Through Qty']
                  .groupby(['history_type_norm','history_family_norm','history_item_model','history_tier_norm','history_tier_bridge_norm','history_is_frame'], dropna=False, as_index=False)['metric_value']
                  .sum().rename(columns={'metric_value':'history_sell_through_qty_total'}))
    return hist_df, hist_total

def _normalize_direct_overrides(df: Optional[pd.DataFrame]) -> pd.DataFrame:
    cols = ['source_type','source_key','target_py27_model_name','target_py27_sku','notes']
    if df is None or len(df) == 0: return pd.DataFrame(columns=cols)
    out = df.copy()
    for c in cols:
        if c not in out.columns: out[c] = None
    out = out[cols]
    for c in cols: out[c] = out[c].map(clean_text)
    return out[out['source_type'].notna() & out['source_key'].notna()].drop_duplicates()

def _normalize_allocation_overrides(df: Optional[pd.DataFrame]) -> pd.DataFrame:
    cols = ['source_type','source_key','target_py27_sku','allocation_pct','notes']
    if df is None or len(df) == 0: return pd.DataFrame(columns=cols)
    out = df.copy()
    for c in cols:
        if c not in out.columns: out[c] = None
    out = out[cols]
    out['source_type'] = out['source_type'].map(clean_text)
    out['source_key'] = out['source_key'].map(clean_text)
    out['target_py27_sku'] = out['target_py27_sku'].map(clean_text)
    out['allocation_pct'] = pd.to_numeric(out['allocation_pct'], errors='coerce')
    return out[out['source_type'].notna() & out['source_key'].notna() & out['target_py27_sku'].notna()]

def build_bridge(pricelist_source, py27_source, sellthrough_source, direct_overrides: Optional[pd.DataFrame]=None, allocation_overrides: Optional[pd.DataFrame]=None) -> Dict[str, pd.DataFrame]:
    legacy = _load_legacy(pricelist_source)
    orderable, model_groups, py27_family_types = _load_py27(py27_source)
    hist_monthly, hist_total = _load_history(sellthrough_source)
    direct_overrides = _normalize_direct_overrides(direct_overrides)
    allocation_overrides = _normalize_allocation_overrides(allocation_overrides)

    review_rows = []
    # history model -> PY27 model group (size excluded from candidate generation)
    hist_rows = []
    for _, h in hist_total.iterrows():
        fam = h['history_family_norm']
        cands = model_groups[(model_groups['py27_family_norm'] == fam) & (model_groups['py27_is_frame'] == h['history_is_frame'])].copy()
        if len(cands) == 0:
            review_rows.append({'review_subject':'history_model','source_key':h['history_item_model'],'family_norm':fam,'reason':'No PY27 family candidate under same frame/complete class','suggested_action':'Review successor manually'})
            continue
        tgt_type = choose_history_type(h['history_type_norm'], fam, py27_family_types)
        typed = cands[cands['py27_type'] == tgt_type]
        if len(typed) > 0: cands = typed
        exact = cands[cands['py27_tier_bridge_norm'].fillna('') == str(clean_text(h['history_tier_bridge_norm']) or '')]
        if len(exact) == 0:
            review_rows.append({'review_subject':'history_model','source_key':h['history_item_model'],'family_norm':fam,'reason':'No PY27 candidate in same tier (tier crossing blocked)','suggested_action':'Use manual override if needed'})
            continue
        cands = exact
        h_tokens = tokenize_model(h['history_item_model'], fam, h['history_tier_norm'])
        scored = []
        for _, c in cands.iterrows():
            token_score = jaccard_tokens(h_tokens, tokenize_model(c['py27_model_name'], fam, c['py27_tier_norm']))
            seq_score_v = seq_ratio(h['history_item_model'], c['py27_model_name'])
            total = 0.70*token_score + 0.30*seq_score_v
            scored.append((total, token_score, seq_score_v, c))
        scored.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        total, token_score, seq_score_v, c = scored[0]
        conf = 'High' if total >= 0.80 else ('Medium' if total >= 0.65 else 'Low')
        if conf == 'Low':
            review_rows.append({'review_subject':'history_model','source_key':h['history_item_model'],'family_norm':fam,'reason':'Low-confidence text-only same-tier mapping','suggested_action':f"Review suggested target {c['py27_model_name']}"})
        hist_rows.append({
            'history_family_norm': fam, 'history_type_norm': h['history_type_norm'], 'history_item_model': h['history_item_model'],
            'history_tier_norm': h['history_tier_norm'], 'history_tier_bridge_norm': h['history_tier_bridge_norm'], 'history_is_frame': h['history_is_frame'],
            'history_sell_through_qty_total': h['history_sell_through_qty_total'], 'py27_model_group_id': c['py27_model_group_id'],
            'py27_family_norm': c['py27_family_norm'], 'py27_type': c['py27_type'], 'py27_experience': c['py27_experience'],
            'py27_model_name': c['py27_model_name'], 'py27_tier_norm': c['py27_tier_norm'], 'py27_tier_bridge_norm': c['py27_tier_bridge_norm'],
            'py27_is_frame': c['py27_is_frame'], 'py27_sku_model_year': c['py27_sku_model_year'], 'py27_current_sale_price': c['py27_current_sale_price'],
            'py27_sku_roster': c['py27_sku_roster'], 'py27_size_roster': c['py27_size_roster'], 'mapping_method': 'family+tier+frame+text_only',
            'mapping_confidence': conf, 'score_total': round(total,4), 'size_role_in_model_group_matching':'none', 'size_role_in_final_sku_selection':'within_model_group_only', 'color_role_in_mapping':'none'
        })
    history_model_bridge = pd.DataFrame(hist_rows)

    if len(direct_overrides) > 0 and len(history_model_bridge) > 0:
        for _, o in direct_overrides[direct_overrides['source_type'].str.lower().eq('history_model')].iterrows():
            mask = history_model_bridge['history_item_model'].astype(str) == str(o['source_key'])
            if not mask.any(): continue
            target_group = None
            if clean_text(o['target_py27_model_name']):
                mg = model_groups[model_groups['py27_model_name'].astype(str) == str(o['target_py27_model_name'])]
                if len(mg) > 0: target_group = mg.iloc[0]
            elif clean_text(o['target_py27_sku']):
                row = orderable[orderable['py27_sku'].astype(str) == str(o['target_py27_sku'])]
                if len(row) > 0:
                    rr = row.iloc[0]
                    mg = model_groups[(model_groups['py27_model_name']==rr['py27_model_name']) & (model_groups['py27_family_norm']==rr['py27_family_norm']) & (model_groups['py27_type']==rr['py27_type']) & (model_groups['py27_experience']==rr['py27_experience']) & (model_groups['py27_is_frame']==rr['py27_is_frame'])]
                    if len(mg) > 0: target_group = mg.iloc[0]
            if target_group is not None:
                for c in ['py27_model_group_id','py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame','py27_sku_model_year','py27_current_sale_price','py27_sku_roster','py27_size_roster']:
                    history_model_bridge.loc[mask, c] = target_group[c]
                history_model_bridge.loc[mask, 'mapping_method'] = 'manual_direct_override'
                history_model_bridge.loc[mask, 'mapping_confidence'] = 'High'

    if len(history_model_bridge) > 0:
        history_model_bridge['conf_rank'] = history_model_bridge['mapping_confidence'].map(CONF_RANK)
        py27_model_to_history = (history_model_bridge.sort_values(['py27_model_group_id','conf_rank','history_sell_through_qty_total','score_total'], ascending=[True,True,False,False])
                                 .groupby('py27_model_group_id', as_index=False).head(1).drop(columns='conf_rank'))
    else:
        py27_model_to_history = pd.DataFrame(columns=['py27_model_group_id'])

    # legacy SKU -> model group (without size), then final SKU pick by size within that matched model group
    legacy_rows = []
    for _, l in legacy.iterrows():
        fam = l['legacy_family_norm']
        cands = model_groups[(model_groups['py27_family_norm'] == fam) & (model_groups['py27_is_frame'] == l['legacy_is_frame'])].copy()
        if len(cands) == 0: continue
        typed = cands[cands['py27_type'] == l['legacy_type_norm']]
        if len(typed) > 0: cands = typed
        exact = cands[cands['py27_tier_bridge_norm'].fillna('') == str(clean_text(l['legacy_tier_bridge_norm']) or '')]
        if len(exact) == 0: continue
        cands = exact
        l_tokens = tokenize_model(l['legacy_model_name'], fam, l['legacy_tier_norm'])
        scored=[]
        for _, c in cands.iterrows():
            token_score = jaccard_tokens(l_tokens, tokenize_model(c['py27_model_name'], fam, c['py27_tier_norm']))
            seq_score_v = seq_ratio(l['legacy_model_name'], c['py27_model_name'])
            total = 0.70*token_score + 0.30*seq_score_v
            scored.append((total, token_score, seq_score_v, c))
        scored.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        total, token_score, seq_score_v, c = scored[0]
        skus = orderable[(orderable['py27_model_name']==c['py27_model_name']) & (orderable['py27_family_norm']==c['py27_family_norm']) & (orderable['py27_type']==c['py27_type']) & (orderable['py27_is_frame']==c['py27_is_frame'])].copy()
        target_sku_row, sku_method = pick_target_sku_within_model_group(l, skus)
        conf = 'High' if total >= 0.80 else ('Medium' if total >= 0.65 else 'Low')
        if sku_method == 'representative_sku_fallback' and len(skus) > 1 and clean_text(l.get('legacy_size_normalized')):
            review_rows.append({'review_subject':'legacy_sku','source_key':l['legacy_sku'],'family_norm':fam,'reason':'Model group matched, but no same-size target SKU found within model line','suggested_action':'Review final target SKU size'})
        legacy_rows.append({
            'legacy_sku': l['legacy_sku'], 'legacy_sku_model_year': l['legacy_sku_model_year'], 'legacy_family_norm': fam,
            'legacy_model_name': l['legacy_model_name'], 'legacy_description': l['legacy_description'], 'legacy_tier_norm': l['legacy_tier_norm'], 'legacy_tier_bridge_norm': l['legacy_tier_bridge_norm'],
            'legacy_is_frame': l['legacy_is_frame'], 'legacy_size_code': l['legacy_size_code'], 'legacy_size_label': l['legacy_size_label'], 'legacy_size_normalized': l['legacy_size_normalized'], 'legacy_model_year': l['legacy_model_year'],
            'py27_model_group_id': c['py27_model_group_id'], 'py27_model_name': c['py27_model_name'], 'py27_family_norm': c['py27_family_norm'], 'py27_type': c['py27_type'],
            'py27_experience': c['py27_experience'], 'py27_tier_norm': c['py27_tier_norm'], 'py27_tier_bridge_norm': c['py27_tier_bridge_norm'], 'py27_is_frame': c['py27_is_frame'],
            'py27_sku': target_sku_row.get('py27_sku'), 'py27_sku_model_year': target_sku_row.get('py27_sku_model_year'), 'py27_size_code': target_sku_row.get('py27_size_code'), 'py27_size_label': target_sku_row.get('py27_size_label'), 'py27_size_normalized': target_sku_row.get('py27_size_normalized'),
            'py27_sku_roster': c['py27_sku_roster'], 'py27_size_roster': c['py27_size_roster'], 'mapping_method': 'family+tier+frame+text_only', 'mapping_confidence': conf,
            'score_total': round(total,4), 'size_role_in_model_group_matching':'none', 'size_role_in_final_sku_selection':'within_model_group_only', 'final_sku_selection_method': sku_method,
            'color_role_in_mapping':'none'
        })
    legacy_sku_bridge = pd.DataFrame(legacy_rows)

    if len(direct_overrides) > 0 and len(legacy_sku_bridge) > 0:
        for _, o in direct_overrides[direct_overrides['source_type'].str.lower().eq('legacy_sku')].iterrows():
            mask = legacy_sku_bridge['legacy_sku'].astype(str) == str(o['source_key'])
            if not mask.any(): continue
            if clean_text(o['target_py27_sku']):
                rr = orderable[orderable['py27_sku'].astype(str) == str(o['target_py27_sku'])]
                if len(rr) > 0:
                    rr = rr.iloc[0]
                    cols = ['py27_sku','py27_sku_model_year','py27_size_code','py27_size_label','py27_size_normalized','py27_model_name','py27_family_norm','py27_type','py27_experience','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame']
                    legacy_sku_bridge.loc[mask, cols] = [rr['py27_sku'],rr['py27_sku_model_year'],rr['py27_size_code'],rr['py27_size_label'],rr['py27_size_normalized'],rr['py27_model_name'],rr['py27_family_norm'],rr['py27_type'],rr['py27_experience'],rr['py27_tier_norm'],rr['py27_tier_bridge_norm'],rr['py27_is_frame']]
                    legacy_sku_bridge.loc[mask, 'mapping_method'] = 'manual_direct_override'
                    legacy_sku_bridge.loc[mask, 'mapping_confidence'] = 'High'
                    legacy_sku_bridge.loc[mask, 'final_sku_selection_method'] = 'manual_direct_override'

    if len(legacy_sku_bridge) > 0:
        legacy_sku_bridge['conf_rank'] = legacy_sku_bridge['mapping_confidence'].map(CONF_RANK)
        legacy_lookup = (legacy_sku_bridge.sort_values(['py27_model_group_id','py27_sku','conf_rank','legacy_model_year'], ascending=[True,True,True,False])
                         .groupby(['py27_model_group_id','py27_sku'], as_index=False).head(1).drop(columns='conf_rank'))
    else:
        legacy_lookup = pd.DataFrame(columns=['py27_sku'])

    py27_master = orderable.merge(model_groups[['py27_model_group_id','py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame','py27_sku_model_year','py27_sku_roster','py27_size_roster']],
                                  on=['py27_family_norm','py27_type','py27_experience','py27_model_name','py27_tier_norm','py27_tier_bridge_norm','py27_is_frame','py27_sku_model_year'], how='left')
    if len(py27_model_to_history) > 0:
        py27_master = py27_master.merge(py27_model_to_history[['py27_model_group_id','history_family_norm','history_type_norm','history_item_model','history_tier_norm','history_tier_bridge_norm','history_is_frame','history_sell_through_qty_total','mapping_method','mapping_confidence']], on='py27_model_group_id', how='left')
    if len(legacy_lookup) > 0:
        py27_master = py27_master.merge(legacy_lookup[['py27_sku','legacy_sku','legacy_model_name','legacy_model_year','final_sku_selection_method']], on='py27_sku', how='left')
    py27_master['manual_review_flag'] = py27_master['mapping_confidence'].eq('Low') | py27_master['history_item_model'].isna()
    py27_master['bridge_notes'] = np.where(py27_master['history_item_model'].isna(), 'No mapped historical reference model', np.where(py27_master['mapping_confidence'].eq('Low'), 'Low-confidence mapping; review', ''))

    allocation_rows=[]
    if len(allocation_overrides) > 0:
        hist_map = hist_total.set_index('history_item_model')['history_sell_through_qty_total'].to_dict()
        py27_sku_to_model = orderable.set_index('py27_sku')[['py27_model_name','py27_family_norm','py27_type','py27_experience','py27_is_frame']].to_dict('index')
        for source_key, grp in allocation_overrides[allocation_overrides['source_type'].str.lower().eq('history_model')].groupby('source_key'):
            total_pct = grp['allocation_pct'].sum()
            if not math.isclose(float(total_pct), 1.0, abs_tol=0.001):
                review_rows.append({'review_subject':'allocation_override','source_key':source_key,'family_norm':None,'reason':f'Allocation override sums to {total_pct:.3f}, not 1.0','suggested_action':'Adjust allocation percentages'})
            hist_qty = hist_map.get(source_key)
            for _, r in grp.iterrows():
                tgt = py27_sku_to_model.get(r['target_py27_sku'], {})
                allocation_rows.append({'source_history_item_model': source_key, 'history_sell_through_qty_total': hist_qty, 'target_py27_sku': r['target_py27_sku'], 'target_py27_model_name': tgt.get('py27_model_name'), 'target_py27_family_norm': tgt.get('py27_family_norm'), 'target_py27_type': tgt.get('py27_type'), 'target_py27_experience': tgt.get('py27_experience'), 'target_py27_is_frame': tgt.get('py27_is_frame'), 'allocation_pct': r['allocation_pct'], 'allocated_history_qty': (hist_qty * r['allocation_pct']) if pd.notna(hist_qty) and pd.notna(r['allocation_pct']) else np.nan, 'notes': r.get('notes')})
    allocation_bridge = pd.DataFrame(allocation_rows)

    review_queue = pd.DataFrame(review_rows).drop_duplicates() if review_rows else pd.DataFrame(columns=['review_subject','source_key','family_norm','reason','suggested_action'])
    build_notes = pd.DataFrame([
        ['history_model_to_py27','History model -> PY27 model group','same family + same tier + same frame/complete class; size excluded from candidate generation'],
        ['legacy_sku_to_py27','Legacy SKU -> PY27 model group, then final SKU within matched model group','size used only after model-group match for final SKU choice (S->S, 49->49)'],
        ['master_bridge_py27_sku','PY27 orderable SKU with best historical reference','size-aware only at final SKU selection stage'],
        ['review_queue','Needs manual review','includes blocked tier-crossing and missing same-size SKU within matched line'],
    ], columns=['sheet','purpose','notes'])
    return {
        'stg_legacy_catalog': legacy.sort_values(['legacy_family_norm','legacy_model_name','legacy_sku']).reset_index(drop=True),
        'stg_py27_orderable': orderable.sort_values(['py27_family_norm','py27_model_name','py27_sku']).reset_index(drop=True),
        'stg_sellthrough_model_total': hist_total.sort_values(['history_family_norm','history_item_model']).reset_index(drop=True),
        'master_bridge_py27_sku': py27_master.sort_values(['py27_family_norm','py27_model_name','py27_sku']).reset_index(drop=True),
        'history_model_to_py27': history_model_bridge.sort_values(['history_family_norm','history_item_model']).reset_index(drop=True),
        'legacy_sku_to_py27': legacy_sku_bridge.sort_values(['legacy_family_norm','legacy_sku']).reset_index(drop=True),
        'py27_model_groups': model_groups.sort_values(['py27_family_norm','py27_model_name']).reset_index(drop=True),
        'direct_overrides_loaded': direct_overrides.reset_index(drop=True),
        'allocation_overrides_loaded': allocation_overrides.reset_index(drop=True),
        'allocation_bridge': allocation_bridge.reset_index(drop=True),
        'review_queue': review_queue.reset_index(drop=True),
        'build_notes': build_notes
    }

def build_excel_bytes(pricelist_source, py27_source, sellthrough_source, direct_overrides: Optional[pd.DataFrame]=None, allocation_overrides: Optional[pd.DataFrame]=None):
    outs = build_bridge(pricelist_source, py27_source, sellthrough_source, direct_overrides, allocation_overrides)
    return _excel_bytes(outs), outs
