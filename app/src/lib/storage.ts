// Storage adapter — localStorage today, behind a tiny interface so a future
// swap to a SharePoint/server backend is a drop-in (replace `localStorageAdapter`
// with a remote-backed implementation of the same shape and pass it to
// createJSONStorage in state/atoms.ts).
import { platform } from '@/lib/platform'

export interface KVStorage {
  getItem: (key: string) => string | null
  setItem: (key: string, value: string) => void
  removeItem: (key: string) => void
}

export const localStorageAdapter: KVStorage = {
  getItem: (k) => (typeof window === 'undefined' ? null : window.localStorage.getItem(k)),
  setItem: (k, v) => {
    if (typeof window !== 'undefined') window.localStorage.setItem(k, v)
  },
  removeItem: (k) => {
    if (typeof window !== 'undefined') window.localStorage.removeItem(k)
  },
}

/** Browser storage, or this page's memory where the host asks for no lasting copy. */
const memory = new Map<string, string>()
export const hostStorageAdapter: KVStorage = {
  getItem: (k) => (platform().persistDb ? localStorageAdapter.getItem(k) : memory.get(k) ?? null),
  setItem: (k, v) => { if (platform().persistDb) localStorageAdapter.setItem(k, v); else memory.set(k, v) },
  removeItem: (k) => { if (platform().persistDb) localStorageAdapter.removeItem(k); else memory.delete(k) },
}

export const DB_KEY = 'salespoint-db-v1'
