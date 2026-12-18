// Pure db transforms. Components call setDb(addAudit(db, ...)) so persistence
// and re-render flow through the single dbAtom.
import type { Db } from '@/data'
import { seedDb } from '@/data'
import type { Audit, Store } from '@/types'

export function addAudit(db: Db, audit: Audit): Db {
  return { ...db, audits: [...db.audits, audit] }
}

export function updateAudit(db: Db, audit: Audit): Db {
  return { ...db, audits: db.audits.map((a) => (a.id === audit.id ? audit : a)) }
}

export function updateStore(db: Db, store: Store): Db {
  return { ...db, stores: db.stores.map((s) => (s.id === store.id ? store : s)) }
}

export function nextAuditId(db: Db): string {
  const n = db.audits.reduce((m, a) => Math.max(m, parseInt(a.id.slice(1)) || 0), 0)
  return `A${String(n + 1).padStart(4, '0')}`
}

export function resetToSeed(): Db {
  // Deep clone so the seed import is never mutated. Mark as 'sample' so the
  // first-load auto-loader won't override the user's explicit choice.
  const db = JSON.parse(JSON.stringify(seedDb)) as Db
  db.meta = { source: 'sample' }
  return db
}
