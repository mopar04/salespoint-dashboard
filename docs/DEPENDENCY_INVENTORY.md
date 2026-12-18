# Dependency Inventory

## Required runtime

| Dependency | Version/source | Reason |
|---|---|---|
| Node.js | **22.x required**; validated with `v22.23.1` | Safe Vite/TypeScript runtime in this macOS/iCloud workflow |
| npm | Lockfile-driven install | Reproducible JavaScript dependency resolution |
| Python 3 | Local system dependency | Used by existing data-generation/normalization scripts where applicable |

Install JavaScript dependencies from `app/package-lock.json`:

```bash
cd app
export PATH="/opt/homebrew/opt/node@22/bin:$PATH"
npm ci
```

Do not transfer `node_modules`. It is machine-specific, bulky, reproducible from the lockfile, and a common source of stale native-binary failures.

## Application dependencies

Runtime:

```text
@tanstack/react-query
jotai
lucide-react
pdf-lib
react
react-dom
react-router-dom
```

Build/development:

```text
@tailwindcss/vite
@types/node
@types/react
@types/react-dom
@vitejs/plugin-react
tailwindcss
typescript
vite
```

Exact resolved versions are governed by `app/package-lock.json`, not this prose list.

## Local paths expected by the copied app

```text
app/                         Vite application root
data/secured/                sibling secured runtime data root
tools/build-equipment-feed.mjs
```

The Vite config resolves its secured-data root relative to `app/`. Preserve the package structure rather than relocating only the app subfolder.

## Deliberately external dependencies

Not included and not required for local smoke testing:

```text
Azure subscription/resources
Microsoft Entra tenant configuration
Azure SQL
Azure Blob Storage
CI/CD platform
Secrets/Key Vault
Raw sales exports
Active audit/evidence/order records
```

Those are enterprise implementation inputs, not local V1 runtime dependencies.
