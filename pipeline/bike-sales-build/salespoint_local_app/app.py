import io
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from salespoint_builder import (
    build_sales_json,
    compare_against_current,
    describe_build_summary,
    upload_json_to_onedrive,
)

st.set_page_config(page_title="Tailwind Sales.json Builder", layout="wide")
st.title("Tailwind Sales.json Builder")
st.caption("Local Streamlit app for combining US / CA / MX sell-in & sell-through files into sales.json")

with st.sidebar:
    st.header("Build Options")
    revenue_warn_pct = st.number_input("Warn if retailer revenue delta exceeds (%)", min_value=0, max_value=1000, value=40, step=5)
    qty_warn_pct = st.number_input("Warn if retailer unit delta exceeds (%)", min_value=0, max_value=1000, value=40, step=5)
    fail_on_anomalies = st.checkbox("Block SharePoint upload when anomalies are present", value=False)
    st.divider()
    st.header("Optional SharePoint / OneDrive upload")
    tenant_id = st.text_input("Tenant ID", value=os.getenv("MS_TENANT_ID", ""))
    client_id = st.text_input("Client ID (public client app)", value=os.getenv("MS_CLIENT_ID", ""))
    remote_folder = st.text_input(
        "Remote folder path in drive",
        value=os.getenv(
            "SP_REMOTE_FOLDER",
            "Documents/Documents/Cowork 1/SalesPoint-Retailer-Dashboard/data/secured",
        ),
        help="Drive-relative folder path. The app uploads / overwrites sales.json here.",
    )
    output_file_name = st.text_input("Remote file name", value=os.getenv("SP_REMOTE_FILENAME", "sales.json"))

col1, col2 = st.columns([1, 1])
with col1:
    us_file = st.file_uploader("Upload US workbook", type=["xlsx"], key="us")
    ca_file = st.file_uploader("Upload CA workbook", type=["xlsx"], key="ca")
with col2:
    mx_file = st.file_uploader("Upload MX workbook", type=["xlsx"], key="mx")
    current_json = st.file_uploader("Upload current sales.json", type=["json"], key="json")

run = st.button("Build sales.json", type="primary", use_container_width=True)

if run:
    missing = [name for name, obj in {
        "US workbook": us_file,
        "CA workbook": ca_file,
        "MX workbook": mx_file,
        "Current sales.json": current_json,
    }.items() if obj is None]
    if missing:
        st.error("Missing required inputs: " + ", ".join(missing))
        st.stop()

    with st.spinner("Building sales.json from uploaded files..."):
        try:
            new_json, details = build_sales_json(us_file, ca_file, mx_file, current_json)
        except Exception as exc:
            st.exception(exc)
            st.stop()

    comparison = compare_against_current(
        details["current_json"],
        new_json,
        revenue_warn_pct=revenue_warn_pct,
        qty_warn_pct=qty_warn_pct,
    )

    summary = describe_build_summary(details, comparison)
    st.success("Build completed.")
    st.json(summary)

    st.subheader("Anomaly checks vs current sales.json")
    st.write(
        {
            "aggregate_delta": comparison["aggregate_delta"],
            "retailer_anomaly_count": len(comparison["retailer_anomalies"]),
        }
    )
    if comparison["retailer_anomalies"]:
        st.warning("Potential spikes / drops detected. Review before uploading.")
        st.dataframe(pd.DataFrame(comparison["retailer_anomalies"]).head(250), use_container_width=True)
    else:
        st.success("No retailer-level anomalies breached the configured thresholds.")

    output_bytes = json.dumps(new_json, indent=2, ensure_ascii=False).encode("utf-8")

    st.subheader("Download")
    st.download_button(
        "Download generated sales.json",
        data=output_bytes,
        file_name="sales.json",
        mime="application/json",
        use_container_width=True,
    )

    st.subheader("Optional upload to SharePoint / OneDrive")
    can_upload = bool(tenant_id and client_id and remote_folder)
    if not can_upload:
        st.info("Enter Tenant ID, Client ID, and remote folder path in the sidebar to enable upload.")
    else:
        if fail_on_anomalies and comparison["retailer_anomalies"]:
            st.error("Upload blocked because anomalies are present and 'Block SharePoint upload when anomalies are present' is enabled.")
        else:
            if st.button("Upload and overwrite remote sales.json", use_container_width=True):
                try:
                    with st.spinner("Authenticating and uploading to SharePoint / OneDrive..."):
                        result = upload_json_to_onedrive(
                            tenant_id=tenant_id,
                            client_id=client_id,
                            remote_folder=remote_folder,
                            file_name=output_file_name,
                            file_bytes=output_bytes,
                        )
                    st.success("Upload complete.")
                    st.json(result)
                except Exception as exc:
                    st.exception(exc)

st.divider()
with st.expander("How the app works"):
    st.markdown(
        """
        1. Reads the **US**, **CA**, and **MX** sell-in / sell-through workbooks.
        2. Flattens the sparse hierarchical workbook layout into normalized monthly rows.
        3. Rebuilds the `sales` and `aggregate` sections against the uploaded `sales.json` template.
        4. Preserves existing top-level structure (`meta`, `regions`, `territories`, `retailers`, `stores`, `audits`).
        5. Compares the newly generated metrics against the current `sales.json` and flags unusual jumps in revenue or units.
        6. Lets you download locally or upload / overwrite the remote `sales.json` in SharePoint / OneDrive.
        """
    )
