import { Link } from 'react-router-dom'
import { ChevronRight, MapPin } from 'lucide-react'
import type { Region, Territory } from '@/types'
import type { Agg } from '@/lib/rollup'
import { cn, fmtCompactMoney, fmtRate } from '@/lib/utils'

function TileMetric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-lg font-bold tabular-nums text-ink-900">{value}</div>
      <div className="text-[10px] uppercase tracking-wide text-ink-400">{label}</div>
    </div>
  )
}

export function RegionTile({ region, agg, subdued }: { region: Region; agg: Agg; subdued?: boolean }) {
  return (
    <Link to={`/region/${region.id}`}
      className={cn('block rounded-xl border bg-white p-4 shadow-sm transition hover:border-[color:var(--color-spec-red)] hover:shadow',
        subdued ? 'border-dashed border-ink-200 opacity-90' : 'border-ink-200')}>
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-semibold text-ink-800"><MapPin size={14} className="text-ink-400" /> {region.name}</span>
        <ChevronRight size={16} className="text-ink-300" />
      </div>
      <div className="mt-3 flex items-end justify-between">
        <TileMetric label="sell-in (PY26)" value={fmtCompactMoney(agg.sellInUSD)} />
        <TileMetric label="sell-through" value={fmtRate(agg.sellThruRate)} />
      </div>
      <div className="mt-2 text-xs text-ink-500">{agg.doorCount} doors · {agg.needsAttention.length} flagged</div>
    </Link>
  )
}

export function TerritoryTile({ region, terr, agg, retailerCount, share }: {
  region: Region; terr: Territory; agg: Agg; retailerCount: number; share?: number
}) {
  // Compact by design. A page of identical, evenly-padded cards reads like a
  // spreadsheet — here the code and its headline number lead, supporting
  // detail collapses onto one line, and the share bar gives each tile its own
  // visual weight so the eye can rank them without reading every figure.
  return (
    <Link to={`/region/${region.id}/territory/${terr.id}`} className="tt">
      <div className="tt-top">
        <span className="tt-code">{terr.code}</span>
        <span className="tt-rep">{terr.rep.name}</span>
        <span className="tt-val">{fmtCompactMoney(agg.sellInUSD)}</span>
      </div>
      <div className="tt-meta">
        <span>{fmtRate(agg.sellThruRate)} sell-through</span>
        <span className="tt-dot">·</span>
        <span>{retailerCount} retailers</span>
        <span className="tt-dot">·</span>
        <span>{agg.doorCount} doors</span>
        {agg.needsAttention.length ? (
          <>
            <span className="tt-dot">·</span>
            <span className="tt-flag">{agg.needsAttention.length} flagged</span>
          </>
        ) : null}
      </div>
      {share !== undefined ? (
        <div className="tt-share"><span style={{ width: `${Math.max(2, share * 100)}%` }} /></div>
      ) : null}
    </Link>
  )
}
