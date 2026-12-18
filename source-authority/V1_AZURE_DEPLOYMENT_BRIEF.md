# V1 Network Dashboard + PreBook — Azure Deployment Brief

**Purpose:** Move the currently tested V1 Network Dashboard and PreBook tool from local laptops to an approved Azure environment for an initial 40–50-user rollout.

**Out of scope:** CIE Platform replacement/rebuild. CIE is future architecture, not this deployment request.

## What V1 needs in Azure

```text
V1 React/Vite Dashboard + PreBook static runtime
        ↓
Authenticated V1 API
        ├── Structured audit / scorecard data store
        └── Photo and video evidence object storage
```

## Request to Global Tech

### 1. Environments and ownership

- Approved Azure subscription, resource group, cost center, and named technical owner.
- `dev`, `UAT`, and `production` environments.
- A controlled 40–50-user UAT/pilot before production rollout.

### 2. Identity and access

- Microsoft Entra ID SSO for the V1 Dashboard and PreBook tool.
- Group-based access roles for V1: Administrator, Market/Regional admin, BDM/auditor, Read-only/support.
- Any Conditional Access, managed-device, MFA, or field-user restrictions that affect pilot users.

### 3. Hosting

- Preferred hosting approach for the existing React/Vite app: Azure Static Web Apps + Functions, or Azure App Service.
- Approved Node.js runtime and deployment standard.
- Custom domain/TLS, network/firewall, CORS, logging, and Application Insights requirements.

### 4. V1 data and evidence persistence

The current laptop-only local JSON persistence must be replaced before multi-user rollout:

```text
Current local development seam:
  /local/audits.json
  /local/audit-photos.json

Required Azure production seam:
  authenticated API endpoints for audit and evidence reads/writes
```

Ask for:

- Azure SQL Database for audit metadata, scorecards, retailer/territory/region query indexes, and audit status.
- Azure Blob Storage for original photo/video evidence, thumbnails, and audit export objects.
- Backup/restore, retention, archive, legal hold, and data-classification requirements.
- Evidence upload restrictions: allowed file types, maximum sizes, malware scanning, and data residency.

### 5. Delivery and operations

- Approved source-control organization/repository and CI/CD path.
- Azure Key Vault / managed identity standard for configuration and secrets.
- UAT and production approval process, rollback procedure, and incident ownership.

## V1 storage upgrade boundary

V1 does **not** need a CIE rewrite to deploy. It does need the persistence adapter upgraded from a shared whole-file JSON model to API-backed records/evidence before multiple users write simultaneously.

```text
V1 UI and approved workflows: preserve
Local development mode: retain
Audit/evidence persistence: upgrade
```

## Meeting success criteria

- Named Azure owner and deployment environments.
- Approved SSO/role model.
- Hosting/API/database/blob service choices.
- Data classification and evidence retention requirements.
- CI/CD and UAT-to-production route.
- Agreed next technical milestone for the V1 pilot.
