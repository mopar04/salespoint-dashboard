import { useMemo } from 'react'
import { useAtomValue } from 'jotai'
import { useParams, Link } from 'react-router-dom'
import { Plus } from 'lucide-react'
import { dbAtom } from '@/state/atoms'
import { deriveOverview } from '@/lib/overview'
import { OverviewBody } from '@/components/OverviewBody'
import { RegionTile } from '@/components/tiles'
import { Button } from '@/components/ui'

export function MarketPage() {
  const db = useAtomValue(dbAtom)
  const { country } = useParams()
  const regions = useMemo(() => db.regions.filter((r) => r.country === country), [db, country])
  const { regionRows } = useMemo(() => deriveOverview(db, regions), [db, regions])

  if (regions.length === 0) {
    return (
      <div>
        <h1 className="text-2xl font-bold text-ink-900">{country} Market</h1>
        <div className="mt-2 text-sm text-ink-500">No regions configured for this market yet.</div>
      </div>
    )
  }

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink-900">{country} Market</h1>
          <div className="text-sm text-ink-500">{regionRows.length} regions · Tailwind Partnership PY27.</div>
        </div>
        <Link to="/audit/new"><Button variant="primary"><Plus size={15} /> New Audit</Button></Link>
      </div>

      {/* Region tiles — prominent, top of the market page */}
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {regionRows.map(({ region, agg }) => <RegionTile key={region.id} region={region} agg={agg} />)}
      </div>

      <OverviewBody db={db} regions={regions} scopeLabel={`${country} market`} />
    </div>
  )
}
