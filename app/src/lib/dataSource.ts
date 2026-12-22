// The one place the app reads feeds and saves records.
//
// Screens never know where data lives: the Mac version uses the dev server's
// /local/* endpoints, the SharePoint pilot uses the in-memory source below.
// A SharePoint library or Azure Blob is another implementation of this shape.
import type { Audit } from '@/types'
import type { PhotoEntry, PhotoFile, RecordHierarchy } from '@/lib/localData'

export interface EvidenceMeta { auditId: string; hierarchy: RecordHierarchy; bucket: 'audit' | 'appeal' }

export interface DataSource {
  /** A feed by its path under the data root, e.g. "analysis/index.json". Null when absent. */
  readJson<T>(path: string): Promise<T | null>
  writeJson(path: string, value: unknown): Promise<boolean>
  listAudits(): Promise<Audit[] | null>
  saveAudit(audit: Audit, hierarchy: RecordHierarchy): Promise<boolean>
  deleteAudit(id: string): Promise<boolean>
  saveEvidence(meta: EvidenceMeta, file: File): Promise<PhotoFile | null>
  loadEvidence(auditId: string): Promise<PhotoEntry | null>
}

const evidenceKind = (file: File) => (file.type.startsWith('image/') ? 'photo' as const : 'text' as const)

/** Feeds and records served over HTTP under one base path (the Vite dev server today). */
export function httpDataSource(base = '/local/'): DataSource {
  const readJson = async <T>(path: string): Promise<T | null> => {
    try {
      const res = await fetch(base + path, { cache: 'no-store' })
      if (!res.ok) return null
      const text = await res.text()
      return text.trim() ? (JSON.parse(text) as T) : null
    } catch {
      return null
    }
  }
  const ok = async (path: string, init: RequestInit) => {
    try { return (await fetch(base + path, init)).ok } catch { return false }
  }
  const json = { 'Content-Type': 'application/json' }
  return {
    readJson,
    writeJson: (path, value) => ok(path, { method: 'POST', headers: json, body: JSON.stringify(value, null, 2) }),
    listAudits: () => readJson<Audit[]>('records/audits'),
    saveAudit: (audit, hierarchy) => ok('records/audits', { method: 'POST', headers: json, body: JSON.stringify({ audit, hierarchy }) }),
    deleteAudit: (id) => ok(`records/audits/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    async saveEvidence(meta, file) {
      try {
        const res = await fetch(`${base}records/evidence`, {
          method: 'POST',
          headers: {
            'Content-Type': file.type || 'application/octet-stream',
            'X-Record-Meta': JSON.stringify({ ...meta, name: file.name, mime: file.type }),
          },
          body: file,
        })
        if (!res.ok) return null
        const saved = (await res.json()) as { url: string }
        return { name: file.name, url: saved.url, mime: file.type, kind: evidenceKind(file) }
      } catch {
        return null
      }
    },
    loadEvidence: (auditId) => readJson<PhotoEntry>(`records/evidence/${encodeURIComponent(auditId)}/manifest`),
  }
}

/** Sample data only: no feeds, and records last until the page is closed. */
export function sampleDataSource(): DataSource {
  const evidence = new Map<string, PhotoEntry>()
  return {
    readJson: async () => null,
    writeJson: async () => true,
    listAudits: async () => null,
    saveAudit: async () => true,
    deleteAudit: async (id) => { evidence.delete(id); return true },
    async saveEvidence(meta, file) {
      const saved: PhotoFile = { name: file.name, url: URL.createObjectURL(file), mime: file.type, kind: evidenceKind(file) }
      const entry = evidence.get(meta.auditId) ?? { audit: [], appeal: [] }
      evidence.set(meta.auditId, { ...entry, [meta.bucket]: [...entry[meta.bucket], saved] })
      return saved
    },
    loadEvidence: async (auditId) => evidence.get(auditId) ?? null,
  }
}
