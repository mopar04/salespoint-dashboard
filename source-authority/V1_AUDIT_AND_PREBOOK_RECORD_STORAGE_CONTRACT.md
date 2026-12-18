# V1 Audit + PreBook Order Record Storage Contract

**Status:** Proposed implementation contract for V1 before Azure deployment.

## Goal

Replace V1's single mutable audit/evidence JSON persistence with granular records before real production data exists. Add durable, reviewable PreBook order snapshots for every saved order and order variant.

## Scope

- V1 Network Dashboard audits and evidence.
- V1 PreBook saved orders and saved order variants.
- Local development storage first; Azure API/SQL/Blob implementation later uses the same logical contract.
- Preserve approved V1 UI and calculations.

## Shared hierarchy

```text
Operational Records/
└── markets/
    └── noram/
        └── us/
            └── regions/
                └── southwest/
                    └── territories/
                        └── t17/
                            └── retailers/
                                └── R-264755-amain-performance-cycling/
                                    ├── audits/
                                    └── prebook-orders/
```

Every location segment uses a stable code plus a readable slug. The audit/order record captures its hierarchy fields at save time; later territory reorganizations do not rewrite history.

## Audit records

```text
.../audits/
└── 2026/07/
    └── audit_<uuid>/
        ├── audit.json
        ├── evidence-manifest.json
        ├── evidence/
        │   ├── <sha256>.jpg
        │   ├── <sha256>.mp4
        │   └── thumbnails/<sha256>.jpg
        └── integrity.sha256
```

- One saved audit is one independent record directory.
- Evidence binaries are files, never Base64 embedded in JSON.
- `audit.json` contains scorecard, baseline, state, timestamps, hierarchy identifiers, and evidence references.
- Submitted/closed audit revisions are immutable; a correction creates a new revision linked to the prior record.

## PreBook order records

A saved PreBook order is an immutable order snapshot. A saved order variant is its own immutable snapshot linked to the parent order.

```text
.../prebook-orders/
└── 2026/07/
    └── order_<order-id>/
        ├── order-header.csv
        ├── order-events.csv
        ├── variants/
        │   ├── variant_001-baseline/
        │   │   ├── order-header.csv
        │   │   ├── order-lines.csv
        │   │   ├── order-summary.csv
        │   │   └── integrity.sha256
        │   └── variant_002-growth-case/
        │       ├── order-header.csv
        │       ├── order-lines.csv
        │       ├── order-summary.csv
        │       └── integrity.sha256
        └── order-index.csv
```

### CSV contents

**`order-header.csv` — exactly one row per order/variant**

```text
order_id,variant_id,parent_order_id,variant_label,status,saved_at,retailer_id,account_number,retailer_name,market,country,region_id,territory_id,created_by,program_year,currency,source_version
```

**`order-lines.csv` — one row per saved SKU/line**

```text
order_id,variant_id,line_number,sku,product_name,category,family,model,tier,size,color,quantity,unit_price,extended_price,discount_pct,net_price,recommendation_source,reason_code
```

**`order-summary.csv` — one row per calculated rollup**

```text
order_id,variant_id,saved_at,total_units,gross_value,discount_value,net_value,projected_sell_through,margin_estimate,program_tier,booking_status,calculation_version
```

**`order-events.csv` — append-only parent-order history**

```text
order_id,event_id,event_at,event_type,actor,variant_id,prior_variant_id,notes
```

## Why a CSV bundle instead of one giant CSV

- `order-header.csv` is instantly readable as the order context.
- `order-lines.csv` reconstructs the exact product/order content.
- `order-summary.csv` preserves the calculation result presented at save time.
- A new variant never overwrites a previous recommendation or order state.
- An auditor can open the files in Excel without a proprietary application.

## Indexes

Derived, rebuildable indexes support Dashboard and Azure queries:

```text
indexes/
├── retailers/R-264755.csv
├── territories/t17.csv
├── regions/southwest.csv
├── months/2026-07.csv
└── manifest.json
```

Indexes reference record paths and compact summary fields only. They are not the canonical record.

## Azure mapping

```text
V1 local development:
  folder hierarchy + CSV/JSON records

V1 Azure deployment:
  Azure Blob Storage → audit JSON, evidence binaries, CSV order snapshots
  Azure SQL → audit/order indexes, queries, permissions, current hierarchy
  API → validated writes and reads; browser clients do not write paths directly
```

## Implementation sequence

1. Create the storage adapter interface for audits, evidence, orders, and variants.
2. Implement a local filesystem adapter using this contract.
3. Replace fake test JSON writes with granular local records.
4. Add deterministic record/index validation and integrity hashes.
5. Add PreBook `Save order` / `Save variant` persistence without changing current order calculations.
6. Validate export/reconstruction from saved CSV bundles.
7. Implement the Azure API adapter against the same interface before multi-user deployment.

## Non-goals

- No real-data migration is needed; current records are fake test data.
- No approved V1 layout or score/order calculation is changed by this storage work.
- No Azure resources are created by this contract.
