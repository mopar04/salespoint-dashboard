import { useAtomValue } from 'jotai'
import { Link } from 'react-router-dom'
import { Plus } from 'lucide-react'
import { dbAtom } from '@/state/atoms'
import { OverviewBody } from '@/components/OverviewBody'
import { Button } from '@/components/ui'

export function NorAmOverviewPage() {
  const db = useAtomValue(dbAtom)
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink-900">NorAm Overview</h1>
          <div className="text-sm text-ink-500">{db.market.name} · Tailwind Partnership PY27 — all markets aggregated.</div>
        </div>
        <Link to="/audit/new"><Button variant="primary"><Plus size={15} /> New Audit</Button></Link>
      </div>
      <OverviewBody db={db} regions={db.regions} scopeLabel="all markets" />
    </div>
  )
}
