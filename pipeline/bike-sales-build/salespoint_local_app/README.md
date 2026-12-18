# Tailwind Sales.json Builder (Local Streamlit App)

This app combines the three standard sell-in / sell-through workbooks:
- `Retailers Sell-in & Sell-through-US.xlsx`
- `Retailers Sell-in & Sell-through-CA.xlsx`
- `Retailers Sell-in & Sell-through-MX.xlsx`

and rebuilds `sales.json` for the Tailwind / SalesPoint retailer dashboard.

## What it does
- parses the sparse hierarchical Excel layout into normalized monthly records
- rebuilds the `sales` section and `aggregate` section in `sales.json`
- preserves the rest of the JSON shape (`meta`, `regions`, `territories`, `retailers`, `stores`, `audits`)
- compares the generated output against the current `sales.json`
- flags unusually large revenue / unit jumps before upload
- optionally uploads and overwrites `sales.json` in SharePoint / OneDrive

## 1) Install

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 2) Run locally

```bash
streamlit run app.py
```

Then open the local URL shown by Streamlit (usually `http://localhost:8501`).

## 3) Inputs
Upload:
- US workbook
- CA workbook
- MX workbook
- current `sales.json`

## 4) Optional SharePoint / OneDrive overwrite
The app can upload / overwrite the generated `sales.json` using Microsoft Graph **device code flow**.

### Required setup
Register a Microsoft Entra public client app and grant consent for:
- `Files.ReadWrite.All`
- `User.Read`
- `offline_access`

Then set:
- `MS_TENANT_ID`
- `MS_CLIENT_ID`
- `SP_REMOTE_FOLDER` (optional; defaults to `Documents/Documents/Cowork 1/SalesPoint-Retailer-Dashboard/data/secured`)
- `SP_REMOTE_FILENAME` (optional; defaults to `sales.json`)

You can also type these values in the sidebar without using environment variables.

### Example
```bash
export MS_TENANT_ID="<tenant-guid>"
export MS_CLIENT_ID="<public-client-app-guid>"
export SP_REMOTE_FOLDER="Documents/Documents/Cowork 1/SalesPoint-Retailer-Dashboard/data/secured"
streamlit run app.py
```

When you press **Upload and overwrite remote sales.json**, the app will prompt you with a Microsoft device code sign-in. After sign-in, it performs a `PUT` to Microsoft Graph at the target drive path and overwrites `sales.json`.

## Notes
- The app uses the uploaded `sales.json` as the structure/template source of truth.
- It updates `meta.months` to the months present in the uploaded workbooks.
- The SharePoint / OneDrive upload logic is optional; you can always download the file locally first.
- Long-term automation (Snowflake/API refreshes) can be layered on top later.
