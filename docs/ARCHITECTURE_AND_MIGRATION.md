# Architecture and Migration Guidance

## Current local architecture

```text
React/Vite Dashboard
 ├─ localData.ts loads local compact JSON contracts
 ├─ Dashboard hierarchy/analytics/audit UI
 ├─ static PreBook module under public/prebook
 └─ Vite local middleware for development persistence

Local secured data
 ├─ roster.json
 ├─ sales.json (Bikes)
 ├─ equipment/index.json + details/ (Equipment)
 └─ granular audit/order records in active local runtime only
```

The Dashboard loader is intentionally separate from raw ingestion. A raw CSV/ZIP import must be normalized outside React, validated, and atomically staged before it is considered a runtime feed.

## Equipment architecture

Equipment raw/full datasets are too large to startup-load. The runtime uses a compact summary index plus per-scope details. This supports Network, country, region, territory, and retailer views without replacing Bike state or blocking the initial dashboard.

Equipment visuals remain numeric-first because category scales are heterogeneous. Do not introduce shared-scale Equipment bar charts.

## PreBook architecture

PreBook relies on annual per-model historical facts, current PY27 orderable catalog data, and a governed legacy-successor bridge. It layers factual monthly demand profiles over the annual model baseline for the sell-in planning horizon.

```text
Historical Bike fact
→ approved legacy/current bridge
→ current PY27 model
→ demand-led baseline
→ selected sell-in-month share
→ two-month prior-year sell-through lead
→ Optimizer working order
→ immutable local order/variant snapshot
```

Any historical identity missing a bridge remains history plus an exception, not a recommendation.

## Azure target

```text
Browser UI
→ Microsoft Entra ID
→ authenticated API
  ├─ Azure SQL: hierarchy, audit/order metadata, indexes, roles
  └─ Azure Blob: evidence binaries, thumbnails, immutable order exports
```

The enterprise task is a seam replacement, not a V1 UI rewrite:

- retain the business workflow and proven calculation semantics;
- replace browser-to-local-file writes with API calls;
- move record metadata/indexes to SQL and binary/immutable artifacts to Blob;
- add RBAC, audit logging, retention, backup, observability, and CI/CD;
- stage dev/UAT/production environments and a controlled 40–50 user pilot.

## Explicit non-goals

- Do not rebuild V1 as CIE during this migration.
- Do not migrate raw historical exports into browser bundles.
- Do not centralize Bikes and Equipment into a one-size-fits-all schema/UI treatment.
- Do not infer mappings or allow unbridged legacy product identities to reach exports.

## Open decisions for enterprise implementation

1. Microsoft/Global Tech ownership, subscription, environments, and landing zone.
2. Entra groups and role model.
3. API/hosting standard and CI/CD ownership.
4. SQL schema and Blob retention/data-classification policy.
5. Final Available Quantity reduction policy and freshness/warehouse semantics.
6. Data Intake Studio promotion controls and recurring feed refresh ownership.
7. Current-catalog/legacy bridge governance workflow.
