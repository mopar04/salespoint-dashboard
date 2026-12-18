# Export Inventory and Deliberate Exclusions

## Inclusion rule

A file is included only if it is one of the following:

1. Required to build or serve the active V1 Dashboard/PreBook runtime.
2. Required compact runtime data for a representative functional local view.
3. Current source authority needed to explain present PreBook bridge/profile or Azure/persistence decisions.
4. A direct builder needed to regenerate the compact Equipment feed.
5. Copilot onboarding/verification documentation created for this export.

## Included

```text
app/
  Source, TypeScript/Vite config, package.json, package-lock.json
  Static PreBook index and the exact externally loaded scripts/report it uses

data/secured/
  roster.json
  sales.json (Bikes only)
  equipment/index.json
  equipment/details/ (lazy scope details)
tools/
  build-equipment-feed.mjs
source-authority/
  current PY27 bridge/catalog/profile artifacts
  V1 Azure deployment brief
  V1 audit + PreBook storage contract
docs/
  Copilot onboarding, data contract, architecture/migration, dependency,
  operations, and inventory documents
```

## Excluded by design

```text
node_modules/                 Recreated with npm ci from lockfile
app/dist/                     Generated build output
Vite/npm caches               Machine-local implementation detail
.git/                         Not a safe portable project-history boundary here
.DS_Store                     macOS metadata
Raw/full sales or Equipment exports
Older recovery workspaces, nested backups, and stale experiments
Logs, screenshots, temporary fixtures, generated reports not required at runtime
Operational Records/          Audit/evidence/order history intentionally excluded
Legacy audits/audit-photos    Not needed for functional representative runtime
  (The build-required `app/src/data/audits.json` seed fixture remains; it is source code fixture data, not an exported active audit-history record.)
Credentials, tokens, secrets, local environment files
PreBook source/reference dump files that are not loaded by current runtime
```

## Sensitive-data boundary

The transfer includes runtime hierarchy/sales facts needed to demonstrate the current V1 system. It intentionally excludes active user-authored records, evidence, order snapshots, raw source data archives, credentials, and cache/build artifacts. Treat the package as business-confidential due to retailer and sales data.

## Promotion and refresh boundary

This export is a copy for Copilot onboarding. It is not an active data-refresh target and must not overwrite the real Stable Platform. Any new source file must follow the staged intake/promotion pattern documented in `DATA_CONTRACT.md`.
