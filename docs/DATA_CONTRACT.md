# V1 Data Contract

## Runtime feeds

| Domain | Runtime contract | Purpose |
|---|---|---|
| Retailer hierarchy | `data/secured/roster.json` | Network/market/region/territory/retailer identity and scope |
| Bikes | `data/secured/sales.json` | Bike sell-in/sell-through state only |
| Equipment summary | `data/secured/equipment/index.json` | Compact startup summary by scope |
| Equipment details | `data/secured/equipment/details/<scope>.json` | Lazy category/family/model drill data |
| PreBook catalog/retailers | `data/secured/prebook/appdata.js` | `window.APPDATA`, opaque; moved byte-for-byte from the old inline block |
| PreBook on-hand | `data/secured/prebook/onhand_feed.js` | `window.PREBOOK_ONHAND` side-car from the pipeline |
| PreBook monthly profile | `data/secured/prebook/monthly_model_sellthrough_profiles.js` | Factual retailer/model monthly history for sell-in horizon calculation |

## Standardized historical source format

Transport:

```text
UTF-16 with BOM
Tab-delimited despite .csv extension
Wide monthly metric rows
```

Exact structural columns:

```text
Terr Division
Territory
Customer
Location State
Location Full
Item Line
Rider Exp / Alt Prod
Item Category Map
Item Model
<blank header: metric>
Month YYYY ...
```

Allowed metrics:

```text
Sell In Revenue USD
Sell In Quantity
Sell Through Qty
Available Quantity
```

Supported histories: 12, 18, 24, or 36 contiguous Month YYYY columns. Validate the requested horizon against the detected columns. Do not silently truncate, fill missing months, or coerce blanks to zero.

## Domain routing

```text
Item Line = B  → Bikes
Item Line = E  → Equipment
```

A mixed B/E file must be explicitly split or rejected. Never silently merge the domains.

## Identity grain

Retailer/source identity requires at minimum:

```text
Customer + Location Full + domain
```

Territory/Division are hierarchy context and may change. Product identity is the supplied domain plus family/category/model hierarchy at the source grain. Preserve source labels. Generate deterministic keys; never fuzzy-join into a roster/model identity without a reviewable exception.

## Missing values and totals

- Blank month cell = missing/not reported (`null` in a normalized fact vector), not numeric zero.
- Reported `0` remains a numeric zero.
- Exclude Grand Total/Total rows before aggregation; do not double count pivot totals.
- Report duplicate cells, malformed numeric values, missing hierarchy fields, partial months, and stale availability explicitly.

## New products

The format references are schema references, not product allowlists.

- Valid unseen Bike/Equipment products ingest as newly observed historical identities.
- Dashboard staging may expose new valid products under the correct domain hierarchy.
- PreBook can retain historical Bike demand for a new/legacy identity but only recommends/exports products mapped to an approved current PY27 catalog identity.
- Unmatched availability never offsets a different product.

## Available Quantity

`Available Quantity` is a first-class monthly source metric. Capture source month/as-of context, coverage, blank/negative/duplicate values, and exact product joins.

It is not equivalent to "subtract all inventory." The future policy must calculate and explain any partial availability offset:

```text
Demand-led baseline
Available quantity
Approved offset used
Final recommended buy
Policy reason / source freshness
```

## Promotion model

```text
Raw source
→ dry-run validator
→ normalized/staged facts and diagnostics
→ reconciliation and browser smoke
→ explicit Product Owner promotion
→ active compact runtime feed
```

No failed, ambiguous, or unreviewed import may overwrite active `sales.json` or Equipment feeds.
