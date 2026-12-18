import io
import json
import math
import re
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Tuple, Any
from urllib.parse import quote

import pandas as pd
import requests

METRIC_LABELS = {
    "Sell In Revenue USD": "sellInUSD",
    "Sell In Quantity": "sellInQty",
    "Sell Through Qty": "sellThruQty",
}

CANONICAL_TIER_TEMPLATE = {
    "Fitness": ["Core Model", "1.0", "2.0", "3.0", "4.0", "5.0", "6.0", "Sport", "Comp", "Elite", "Expert", "Pro"],
    "Performance": ["Alloy (no comp)", "Base", "Sport", "Comp", "Comp Alloy", "Elite", "Expert", "Pro", "S-Level", "SW", "4.0"],
    "Turbo Active": ["Base", "1.0", "2.0", "3.0", "4.0", "5.0", "6.0", "S-Level"],
}

FITNESS_CATEGORIES = {
    "ROLL", "SIRRUS X", "HOTWALK", "JETT", "RIPROCK", "CROSSROADS", "HOTROCK", "CROSSTRAIL",
    "ALIBI", "EXPEDITION", "DAILY", "PORTO",
}
TURBO_ACTIVE_CATEGORIES = {
    "COMO", "COMO SL", "CREO SL", "HAUL", "LEVO", "LEVO SL", "LEVO R", "LEVO SL HT", "LEVO HT",
    "TERO", "TERO X", "VADO", "VADO SL", "VADO EVO", "KENEVO", "KENEVO SL",
}


def _ensure_dataframe(uploaded_file_or_path) -> pd.DataFrame:
    if hasattr(uploaded_file_or_path, "read"):
        uploaded_file_or_path.seek(0)
        return pd.read_excel(uploaded_file_or_path, engine="openpyxl")
    return pd.read_excel(uploaded_file_or_path, engine="openpyxl")


def load_json(uploaded_json) -> Dict[str, Any]:
    if hasattr(uploaded_json, "read"):
        uploaded_json.seek(0)
        return json.load(uploaded_json)
    with open(uploaded_json, "r", encoding="utf-8") as fh:
        return json.load(fh)


def split_customer_name_account(customer_raw: str) -> Tuple[str, str]:
    if customer_raw is None:
        return None, None
    s = str(customer_raw).strip()
    match = re.match(r"^(.*?)\s*-\s*(\d+)\s*$", s)
    if match:
        return match.group(1).strip(), match.group(2)
    return s, None


def normalize_territory_code(code: str) -> str:
    if not code:
        return code
    s = str(code).strip().upper()
    if s in {"MX", "MX-MX"}:
        return "MX-MX"
    match = re.match(r"^([A-Z]+)-0*([0-9]+)([A-Z]*)$", s)
    if match:
        prefix, num, suffix = match.groups()
        return f"{prefix}-{int(num)}{suffix}"
    return s


def infer_country_from_code(code: str) -> str:
    code = normalize_territory_code(code)
    if code.startswith("US-"):
        return "US"
    if code.startswith("CA-"):
        return "CA"
    if code.startswith("MX-"):
        return "MX"
    return "US"


def infer_region_id(country: str) -> str:
    return {"US": "us-unknown", "CA": "ca-e", "MX": "mx-nat"}.get(country, "unknown")


def infer_territory_id_from_code(code: str) -> str:
    code = normalize_territory_code(code)
    country = infer_country_from_code(code)
    suffix = code.split("-", 1)[1].lower() if "-" in code else code.lower()
    if country == "CA":
        return f"ca-t-{suffix}"
    if country == "MX":
        return f"mx-t-{suffix.lower()}"
    return f"us-t-{suffix.lower()}"


def parse_address_components(location_full: str, location_state: str, country: str) -> Dict[str, str]:
    address = (location_full or "").strip()
    city = ""
    state = location_state or ""
    if address:
        parts = [p.strip() for p in address.split(",") if p.strip()]
        if len(parts) >= 2:
            city = parts[-2]
        if len(parts) >= 1 and not state:
            last = parts[-1]
            # pull province / state if last block starts with letters
            m = re.match(r"([A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]+)\b", last)
            if m:
                state = m.group(1).strip()
    country_name = {"US": "United States", "CA": "Canada", "MX": "Mexico"}.get(country, country)
    return {"address": address, "city": city, "state": state, "country": country_name}


def classify_tier_group(category: str) -> str:
    cat = (category or "").upper()
    if cat in TURBO_ACTIVE_CATEGORIES:
        return "Turbo Active"
    if cat in FITNESS_CATEGORIES:
        return "Fitness"
    return "Performance"


def classify_tier_name(model: str, category: str) -> str:
    text = f"{category or ''} {model or ''}".upper()
    if "S-WORKS" in text or re.search(r"\bSW\b", text):
        return "SW"
    if "S-LEVEL" in text:
        return "S-Level"
    if "COMP ALLOY" in text:
        return "Comp Alloy"
    if re.search(r"\bBASE\b", text):
        return "Base"
    if re.search(r"\bSPORT\b", text):
        return "Sport"
    if re.search(r"\bCOMP\b", text):
        return "Comp"
    if re.search(r"\bELITE\b", text):
        return "Elite"
    if re.search(r"\bEXPERT\b", text):
        return "Expert"
    if re.search(r"\bPRO\b", text):
        return "Pro"
    m = re.search(r"\b([1-6]\.0)\b", text)
    if m:
        return m.group(1)
    if "ALLOY" in text:
        return "Alloy (no comp)"
    return "Core Model"


def empty_by_tier() -> Dict[str, Dict[str, Dict[str, float]]]:
    out = {}
    for group, tiers in CANONICAL_TIER_TEMPLATE.items():
        out[group] = {tier: {"in": 0, "thru": 0, "rev": 0.0} for tier in tiers}
    return out


def parse_workbook(uploaded_file_or_path, explicit_country: str = None) -> Tuple[pd.DataFrame, List[str]]:
    df = _ensure_dataframe(uploaded_file_or_path)
    month_cols = [c for c in df.columns if isinstance(c, str) and re.match(r"^[A-Za-z]+\s+\d{4}$", c)]
    descriptor_cols = [c for c in df.columns if c not in month_cols]

    state = {
        "territory_code": None,
        "customer_raw": None,
        "location_state": None,
        "location_full": None,
        "item_line": None,
        "rider": None,
        "category": None,
        "model": None,
    }
    records = []

    for _, row in df.iterrows():
        metric_label = None
        for col in descriptor_cols:
            val = row.get(col)
            if isinstance(val, str) and val.strip() in METRIC_LABELS:
                metric_label = val.strip()
                break

        terr = row.get("Territory")
        if isinstance(terr, str) and terr.strip() and terr.strip() != "Grand Total":
            state["territory_code"] = normalize_territory_code(terr.strip())

        cust = row.get("Customer")
        if isinstance(cust, str) and cust.strip() and cust.strip() != "Total":
            state["customer_raw"] = cust.strip()

        loc_state = row.get("Location State")
        if isinstance(loc_state, str) and loc_state.strip() and loc_state.strip() != "Total":
            state["location_state"] = loc_state.strip()

        loc_full = row.get("Location Full")
        if isinstance(loc_full, str) and loc_full.strip() and loc_full.strip() != "Total":
            state["location_full"] = loc_full.strip()

        item_line = row.get("Item Line")
        if isinstance(item_line, str) and item_line.strip() and item_line.strip() not in {"Total", "B"}:
            state["item_line"] = item_line.strip()

        rider = row.get("Rider Exp / Alt Prod")
        if isinstance(rider, str) and rider.strip() and rider.strip() != "Total":
            state["rider"] = rider.strip()

        category = row.get("Item Category Map")
        if isinstance(category, str) and category.strip() and category.strip() != "Total":
            state["category"] = category.strip()

        model = row.get("Item Model")
        if isinstance(model, str) and model.strip() and model.strip() not in {"Total", *METRIC_LABELS.keys()}:
            state["model"] = model.strip()

        if not metric_label:
            continue
        if not state["customer_raw"] or not state["territory_code"]:
            continue

        retailer_name, account_number = split_customer_name_account(state["customer_raw"])
        country = explicit_country or infer_country_from_code(state["territory_code"])
        for month in month_cols:
            val = row.get(month)
            if pd.isna(val) or val == "":
                continue
            try:
                num = float(val)
            except Exception:
                continue
            if abs(num) < 1e-12:
                continue
            records.append(
                {
                    "country": country,
                    "territory_code": state["territory_code"],
                    "retailer_name": retailer_name,
                    "account_number": str(account_number) if account_number is not None else None,
                    "location_state": state["location_state"],
                    "location_full": state["location_full"],
                    "item_line": state["item_line"],
                    "rider": state["rider"],
                    "category": state["category"],
                    "model": state["model"],
                    "month": month,
                    "metric": METRIC_LABELS[metric_label],
                    "value": num,
                }
            )
    parsed = pd.DataFrame.from_records(records)
    if parsed.empty:
        raise ValueError("No monthly metric records were parsed from the workbook. Check the workbook format.")
    return parsed, month_cols


def _merge_template_dimensions(template_json: Dict[str, Any], sales_by_retailer: Dict[str, Dict[str, Any]], records_df: pd.DataFrame) -> Dict[str, Any]:
    result = deepcopy(template_json)
    result["sales"] = sales_by_retailer

    retailers_by_id = {r["id"]: r for r in result.get("retailers", [])}
    stores_by_retailer = {}
    for store in result.get("stores", []):
        stores_by_retailer.setdefault(store.get("retailerId"), store)

    # create missing retailers/stores if needed
    for account_number, chunk in records_df.groupby("account_number", dropna=False):
        if not account_number:
            continue
        rid = f"R-{account_number}"
        first = chunk.iloc[0].to_dict()
        if rid not in retailers_by_id:
            territory_id = infer_territory_id_from_code(first["territory_code"])
            retailers_by_id[rid] = {
                "id": rid,
                "name": first["retailer_name"],
                "territoryId": territory_id,
                "accountNumber": str(account_number),
                "creditGood": True,
                "directDebit": True,
            }
        else:
            if not retailers_by_id[rid].get("territoryId"):
                retailers_by_id[rid]["territoryId"] = infer_territory_id_from_code(first["territory_code"])
            if not retailers_by_id[rid].get("name"):
                retailers_by_id[rid]["name"] = first["retailer_name"]

        if rid not in stores_by_retailer:
            territory_id = retailers_by_id[rid].get("territoryId") or infer_territory_id_from_code(first["territory_code"])
            addr = parse_address_components(first.get("location_full"), first.get("location_state"), first.get("country"))
            stores_by_retailer[rid] = {
                "id": f"S-{account_number}",
                "retailerId": rid,
                "regionId": infer_region_id(first.get("country")),
                "territoryId": territory_id,
                "name": first["retailer_name"],
                "address": addr["address"],
                "city": addr["city"],
                "state": addr["state"],
                "country": addr["country"],
                "demographics": {},
                "floorPlanUrl": "",
                "status": "Active",
            }

    result["retailers"] = sorted(retailers_by_id.values(), key=lambda x: (x.get("name", ""), x.get("id", "")))
    result["stores"] = sorted(stores_by_retailer.values(), key=lambda x: (x.get("name", ""), x.get("id", "")))
    result.setdefault("regions", template_json.get("regions", []))
    result.setdefault("territories", template_json.get("territories", []))
    result.setdefault("audits", template_json.get("audits", []))
    return result


def _build_sales_objects(records_df: pd.DataFrame, month_order: List[str], current_json: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    existing_sales = current_json.get("sales", {})
    all_retailer_ids = set(existing_sales.keys())
    all_retailer_ids.update({f"R-{a}" for a in records_df["account_number"].dropna().astype(str).unique().tolist()})

    sales_by_retailer: Dict[str, Dict[str, Any]] = {}

    for rid in sorted(all_retailer_ids):
        template = deepcopy(existing_sales.get(rid, {})) if rid in existing_sales else {}
        sales_obj = {
            "sellInUSD": 0.0,
            "sellInQty": 0,
            "sellThruQty": 0,
            "sellInUSDByMonth": [0.0] * len(month_order),
            "sellInQtyByMonth": [0] * len(month_order),
            "sellThruByMonth": [0] * len(month_order),
            "byCategory": {},
            "byCategoryIn": {},
            "byLineRev": {},
            "byTier": empty_by_tier(),
        }
        # Preserve shape of any extra existing keys
        for k, v in template.items():
            sales_obj.setdefault(k, deepcopy(v))

        account = rid.replace("R-", "", 1)
        chunk = records_df.loc[records_df["account_number"].astype(str) == account].copy()
        if chunk.empty:
            sales_by_retailer[rid] = sales_obj
            continue

        for idx, month in enumerate(month_order):
            month_chunk = chunk.loc[chunk["month"] == month]
            if month_chunk.empty:
                continue
            sales_obj["sellInUSDByMonth"][idx] = round(float(month_chunk.loc[month_chunk["metric"] == "sellInUSD", "value"].sum()), 2)
            sales_obj["sellInQtyByMonth"][idx] = int(round(float(month_chunk.loc[month_chunk["metric"] == "sellInQty", "value"].sum())))
            sales_obj["sellThruByMonth"][idx] = int(round(float(month_chunk.loc[month_chunk["metric"] == "sellThruQty", "value"].sum())))

        sales_obj["sellInUSD"] = round(float(sum(sales_obj["sellInUSDByMonth"])), 2)
        sales_obj["sellInQty"] = int(sum(sales_obj["sellInQtyByMonth"]))
        sales_obj["sellThruQty"] = int(sum(sales_obj["sellThruByMonth"]))

        by_cat_in = chunk.loc[chunk["metric"] == "sellInQty"].groupby("category", dropna=True)["value"].sum().to_dict()
        by_cat_thru = chunk.loc[chunk["metric"] == "sellThruQty"].groupby("category", dropna=True)["value"].sum().to_dict()
        by_cat_rev = chunk.loc[chunk["metric"] == "sellInUSD"].groupby("category", dropna=True)["value"].sum().to_dict()

        sales_obj["byCategoryIn"] = {str(k): int(round(float(v))) for k, v in sorted(by_cat_in.items())}
        sales_obj["byCategory"] = {str(k): int(round(float(v))) for k, v in sorted(by_cat_thru.items())}
        sales_obj["byLineRev"] = {str(k): round(float(v), 2) for k, v in sorted(by_cat_rev.items())}

        tier_obj = empty_by_tier()
        for _, prod_chunk in chunk.groupby(["category", "model"]):
            first = prod_chunk.iloc[0]
            group = classify_tier_group(first["category"])
            tier = classify_tier_name(first["model"], first["category"])
            if tier not in tier_obj[group]:
                tier_obj[group][tier] = {"in": 0, "thru": 0, "rev": 0.0}
            tier_obj[group][tier]["in"] += int(round(float(prod_chunk.loc[prod_chunk["metric"] == "sellInQty", "value"].sum())))
            tier_obj[group][tier]["thru"] += int(round(float(prod_chunk.loc[prod_chunk["metric"] == "sellThruQty", "value"].sum())))
            tier_obj[group][tier]["rev"] += round(float(prod_chunk.loc[prod_chunk["metric"] == "sellInUSD", "value"].sum()), 2)
        sales_obj["byTier"] = tier_obj

        sales_by_retailer[rid] = sales_obj

    return sales_by_retailer


def _build_aggregate(sales_by_retailer: Dict[str, Dict[str, Any]], month_order: List[str], current_json: Dict[str, Any]) -> Dict[str, Any]:
    agg = {
        "sellInUSD": 0.0,
        "sellInQty": 0,
        "sellThruQty": 0,
        "sellInUSDByMonth": [0.0] * len(month_order),
        "sellInQtyByMonth": [0] * len(month_order),
        "sellThruByMonth": [0] * len(month_order),
        "byCategory": {},
        "byCategoryIn": {},
        "byLineRev": {},
        "byTier": empty_by_tier(),
    }
    for rid, s in sales_by_retailer.items():
        agg["sellInUSD"] += float(s.get("sellInUSD", 0.0) or 0.0)
        agg["sellInQty"] += int(s.get("sellInQty", 0) or 0)
        agg["sellThruQty"] += int(s.get("sellThruQty", 0) or 0)
        for i in range(len(month_order)):
            agg["sellInUSDByMonth"][i] += float((s.get("sellInUSDByMonth") or [0]*len(month_order))[i])
            agg["sellInQtyByMonth"][i] += int((s.get("sellInQtyByMonth") or [0]*len(month_order))[i])
            agg["sellThruByMonth"][i] += int((s.get("sellThruByMonth") or [0]*len(month_order))[i])
        for key in ["byCategory", "byCategoryIn", "byLineRev"]:
            for k, v in (s.get(key) or {}).items():
                agg[key][k] = agg[key].get(k, 0) + v
        for group, tiers in (s.get("byTier") or {}).items():
            agg["byTier"].setdefault(group, {})
            for tier, vals in tiers.items():
                agg["byTier"][group].setdefault(tier, {"in": 0, "thru": 0, "rev": 0.0})
                agg["byTier"][group][tier]["in"] += int(vals.get("in", 0) or 0)
                agg["byTier"][group][tier]["thru"] += int(vals.get("thru", 0) or 0)
                agg["byTier"][group][tier]["rev"] += float(vals.get("rev", 0.0) or 0.0)

    agg["sellInUSD"] = round(agg["sellInUSD"], 2)
    agg["sellInUSDByMonth"] = [round(x, 2) for x in agg["sellInUSDByMonth"]]
    agg["byLineRev"] = {k: round(float(v), 2) for k, v in sorted(agg["byLineRev"].items())}
    agg["byCategory"] = {k: int(round(float(v))) for k, v in sorted(agg["byCategory"].items())}
    agg["byCategoryIn"] = {k: int(round(float(v))) for k, v in sorted(agg["byCategoryIn"].items())}
    return agg


def build_sales_json(us_file, ca_file, mx_file, current_json_file) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    current_json = load_json(current_json_file)
    us_df, us_months = parse_workbook(us_file, explicit_country="US")
    ca_df, ca_months = parse_workbook(ca_file, explicit_country="CA")
    mx_df, mx_months = parse_workbook(mx_file, explicit_country="MX")

    month_order = us_months
    # make sure CA/MX use same order if present; otherwise extend deterministically
    for month_set in [ca_months, mx_months]:
        for month in month_set:
            if month not in month_order:
                month_order.append(month)

    all_records = pd.concat([us_df, ca_df, mx_df], ignore_index=True)
    # meta should match the actual input months that now feed the dashboard
    current_json.setdefault("meta", {})
    current_json["meta"]["months"] = month_order

    sales_by_retailer = _build_sales_objects(all_records, month_order, current_json)
    result = _merge_template_dimensions(current_json, sales_by_retailer, all_records)
    result["aggregate"] = _build_aggregate(sales_by_retailer, month_order, current_json)
    result["meta"]["source"] = ", ".join([
        "Retailers Sell-in & Sell-through-US.xlsx",
        "Retailers Sell-in & Sell-through-CA.xlsx",
        "Retailers Sell-in & Sell-through-MX.xlsx",
    ])

    details = {
        "records_count": len(all_records),
        "months": month_order,
        "current_json": current_json,
        "retailers_with_sales": len([k for k, v in sales_by_retailer.items() if any(abs(x) > 0 for x in v.get("sellInUSDByMonth", [])) or any(abs(x) > 0 for x in v.get("sellInQtyByMonth", [])) or any(abs(x) > 0 for x in v.get("sellThruByMonth", []))]),
        "retailer_count": len(result.get("retailers", [])),
        "store_count": len(result.get("stores", [])),
    }
    return result, details


def pct_change(new_val: float, old_val: float):
    if old_val == 0:
        return None if new_val == 0 else math.inf
    return (new_val - old_val) / old_val


def compare_against_current(current_json: Dict[str, Any], new_json: Dict[str, Any], revenue_warn_pct: float = 40.0, qty_warn_pct: float = 40.0) -> Dict[str, Any]:
    cur_sales = current_json.get("sales", {})
    new_sales = new_json.get("sales", {})
    threshold_rev = revenue_warn_pct / 100.0
    threshold_qty = qty_warn_pct / 100.0

    anomalies = []
    for rid, new_entry in new_sales.items():
        cur_entry = cur_sales.get(rid, {})
        rev_new = float(new_entry.get("sellInUSD", 0.0) or 0.0)
        rev_old = float(cur_entry.get("sellInUSD", 0.0) or 0.0)
        qty_new = int(new_entry.get("sellInQty", 0) or 0)
        qty_old = int(cur_entry.get("sellInQty", 0) or 0)
        thru_new = int(new_entry.get("sellThruQty", 0) or 0)
        thru_old = int(cur_entry.get("sellThruQty", 0) or 0)
        rev_delta = pct_change(rev_new, rev_old)
        qty_delta = pct_change(qty_new, qty_old)
        thru_delta = pct_change(thru_new, thru_old)

        hit = False
        reasons = []
        if rev_delta is math.inf or (rev_delta is not None and abs(rev_delta) > threshold_rev):
            hit = True
            reasons.append("sellInUSD")
        if qty_delta is math.inf or (qty_delta is not None and abs(qty_delta) > threshold_qty):
            hit = True
            reasons.append("sellInQty")
        if thru_delta is math.inf or (thru_delta is not None and abs(thru_delta) > threshold_qty):
            hit = True
            reasons.append("sellThruQty")
        if hit:
            anomalies.append(
                {
                    "retailerId": rid,
                    "reasons": ", ".join(reasons),
                    "current_sellInUSD": round(rev_old, 2),
                    "new_sellInUSD": round(rev_new, 2),
                    "sellInUSD_pct_change": None if rev_delta is None else ("inf" if rev_delta is math.inf else round(rev_delta * 100.0, 2)),
                    "current_sellInQty": qty_old,
                    "new_sellInQty": qty_new,
                    "sellInQty_pct_change": None if qty_delta is None else ("inf" if qty_delta is math.inf else round(qty_delta * 100.0, 2)),
                    "current_sellThruQty": thru_old,
                    "new_sellThruQty": thru_new,
                    "sellThruQty_pct_change": None if thru_delta is None else ("inf" if thru_delta is math.inf else round(thru_delta * 100.0, 2)),
                }
            )

    current_agg = current_json.get("aggregate", {})
    new_agg = new_json.get("aggregate", {})
    aggregate_delta = {
        "sellInUSD_pct_change": None if not current_agg else ("inf" if pct_change(float(new_agg.get("sellInUSD", 0)), float(current_agg.get("sellInUSD", 0))) is math.inf else round((pct_change(float(new_agg.get("sellInUSD", 0)), float(current_agg.get("sellInUSD", 0))) or 0) * 100.0, 2)),
        "sellInQty_pct_change": None if not current_agg else ("inf" if pct_change(int(new_agg.get("sellInQty", 0)), int(current_agg.get("sellInQty", 0))) is math.inf else round((pct_change(int(new_agg.get("sellInQty", 0)), int(current_agg.get("sellInQty", 0))) or 0) * 100.0, 2)),
        "sellThruQty_pct_change": None if not current_agg else ("inf" if pct_change(int(new_agg.get("sellThruQty", 0)), int(current_agg.get("sellThruQty", 0))) is math.inf else round((pct_change(int(new_agg.get("sellThruQty", 0)), int(current_agg.get("sellThruQty", 0))) or 0) * 100.0, 2)),
    }

    anomalies.sort(key=lambda x: (str(x["sellInUSD_pct_change"]), x["retailerId"]), reverse=True)
    return {
        "aggregate_delta": aggregate_delta,
        "retailer_anomalies": anomalies,
    }


def describe_build_summary(details: Dict[str, Any], comparison: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "records_parsed": details["records_count"],
        "months": details["months"],
        "retailers_with_sales": details["retailers_with_sales"],
        "retailer_dimension_count": details["retailer_count"],
        "store_dimension_count": details["store_count"],
        "aggregate_delta": comparison["aggregate_delta"],
        "retailer_anomaly_count": len(comparison["retailer_anomalies"]),
    }


def upload_json_to_onedrive(tenant_id: str, client_id: str, remote_folder: str, file_name: str, file_bytes: bytes) -> Dict[str, Any]:
    import msal
    authority = f"https://login.microsoftonline.com/{tenant_id}"
    scopes = ["Files.ReadWrite.All", "User.Read", "offline_access"]
    app = msal.PublicClientApplication(client_id=client_id, authority=authority)
    accounts = app.get_accounts()
    result = None
    if accounts:
        result = app.acquire_token_silent(scopes, account=accounts[0])
    if not result:
        flow = app.initiate_device_flow(scopes=scopes)
        if "user_code" not in flow:
            raise RuntimeError(f"Failed to create device flow: {flow}")
        print(flow["message"])
        result = app.acquire_token_by_device_flow(flow)
    if "access_token" not in result:
        raise RuntimeError(f"Authentication failed: {result}")

    token = result["access_token"]
    clean_folder = remote_folder.strip("/")
    encoded_path = quote(f"{clean_folder}/{file_name}", safe="/")
    url = f"https://graph.microsoft.com/v1.0/me/drive/root:/{encoded_path}:/content"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    response = requests.put(url, headers=headers, data=file_bytes)
    if response.status_code not in (200, 201):
        raise RuntimeError(f"Upload failed ({response.status_code}): {response.text}")
    body = response.json()
    return {
        "id": body.get("id"),
        "name": body.get("name"),
        "webUrl": body.get("webUrl"),
        "size": body.get("size"),
        "lastModifiedDateTime": body.get("lastModifiedDateTime"),
    }
