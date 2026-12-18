# Copilot Cowork — Required First Prompt

You are onboarding to the **Network Dashboard V1.6 + PreBook** operational system. This export is a clean transfer snapshot for enterprise implementation planning, not an authorization to redesign, migrate, or deploy it immediately.

## First actions

1. Read the root `README.md`.
2. Read this folder's `ARCHITECTURE_AND_MIGRATION.md`, `DATA_CONTRACT.md`, `OPERATIONS_AND_VERIFICATION.md`, and `INVENTORY.md`.
3. Inspect `app/vite.config.ts`, `app/src/lib/localData.ts`, relevant Dashboard components, and `app/public/prebook/index.html` before proposing changes.
4. Confirm Node 22 and build the copied app before forming conclusions.
5. Identify any discrepancy between written docs and active runtime source; report it rather than silently choosing one.

## Product boundary

- **V1** is the active Network Dashboard + PreBook tool.
- **CIE** is a future platform. Do not treat CIE as a replacement scope for V1 enterprise rollout.
- Preserve approved V1 workflows and calculations while replacing local persistence/integration seams with enterprise-safe equivalents.

## Non-negotiable data boundaries

- Bikes and Equipment are separate domains: separate imports, feeds, calculations, and UI treatments.
- Bike facts feed `sales.json`; Equipment uses compact `equipment/index.json` plus lazy scope details.
- Raw source exports are not web bundles or startup payloads.
- Standardized source files are UTF-16 TSV wide reports with a blank metric header and 12/18/24/36 contiguous monthly columns.
- `Available Quantity` is evidence, not an unconditional subtraction. Any recommendation reduction requires approved policy, product-level explanation, source freshness, and exact identity joining.
- New product names may be valid input. Product novelty is not schema failure.
- A historical Bike identity without a governed current PY27 bridge may be stored/analyzed but may not become a recommendation or export SKU.

## Engineering boundary

- Treat `window.APPDATA` embedded in PreBook as opaque. Never round-trip or rewrite it from tool output.
- Local Vite endpoints are development adapters, not an enterprise API design.
- Preserve the granular audit/evidence/order logical record contract while implementing authenticated API, Azure SQL, and Azure Blob equivalents.
- Do not commit raw source, credentials, active operational records, node_modules, build output, caches, or iCloud-machine-specific files.

## Required response before implementation

Produce a concise reconciliation with:

1. Runtime architecture observed.
2. Data contracts observed.
3. Local-to-Azure migration seams.
4. Risks/open decisions.
5. A phased plan with verification gates and no-silent-data-replacement safeguards.

Do not write production migration code until the plan is approved by the Product Owner.
