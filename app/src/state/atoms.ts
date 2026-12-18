import { atomWithStorage, createJSONStorage } from 'jotai/utils'
import { seedDb, type Db } from '@/data'
import { localStorageAdapter, DB_KEY } from '@/lib/storage'

// Single source of mutable truth, persisted via the storage adapter.
const storage = createJSONStorage<Db>(() => localStorageAdapter)
export const dbAtom = atomWithStorage<Db>(DB_KEY, seedDb, storage)
