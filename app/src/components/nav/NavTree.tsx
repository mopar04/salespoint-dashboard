import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { ChevronRight, Globe, MapPin, User, Store as StoreIcon } from 'lucide-react'
import type { Db } from '@/data'
import { cn } from '@/lib/utils'

function Row({ depth, icon, label, active, hasChildren, open, onToggle, onClick }: {
  depth: number; icon: React.ReactNode; label: string; active?: boolean
  hasChildren?: boolean; open?: boolean; onToggle?: () => void; onClick?: () => void
}) {
  return (
    <div
      className={cn('flex cursor-pointer items-center gap-1 rounded-md py-1 pr-2 text-sm text-ink-300 hover:bg-white/5', active && 'bg-[color:var(--color-spec-red)] font-medium text-white hover:bg-[color:var(--color-spec-red)]')}
      style={{ paddingLeft: depth * 12 + 4 }}
    >
      <button
        className={cn('flex h-4 w-4 shrink-0 items-center justify-center text-ink-500', !hasChildren && 'invisible')}
        onClick={(e) => { e.stopPropagation(); onToggle?.() }}
      >
        <ChevronRight size={14} className={cn('transition-transform', open && 'rotate-90')} />
      </button>
      <span className={cn('shrink-0', active ? 'text-white' : 'text-ink-500')}>{icon}</span>
      <span className="truncate" onClick={onClick}>{label}</span>
    </div>
  )
}

export function NavTree({ db }: { db: Db }) {
  const nav = useNavigate()
  const loc = useLocation()
  const [open, setOpen] = useState<Record<string, boolean>>({ ['country:US']: true })
  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }))

  const countries = db.market.countries
  return (
    <div className="select-none">
      <Row depth={0} icon={<Globe size={14} />} label={db.market.name} active={loc.pathname === '/'}
        hasChildren open onClick={() => nav('/')} onToggle={() => {}} />
      {countries.map((country) => {
        const regions = db.regions.filter((r) => r.country === country)
        const ck = `country:${country}`
        return (
          <div key={country}>
            <Row depth={1} icon={<Globe size={14} />} label={country} hasChildren open={open[ck]} onToggle={() => toggle(ck)} />
            {open[ck] && regions.map((region) => {
              const rk = `region:${region.id}`
              const terrs = db.territories.filter((t) => t.regionId === region.id)
              const regionPath = `/region/${region.id}`
              return (
                <div key={region.id}>
                  <Row depth={2} icon={<MapPin size={14} />} label={region.name} active={loc.pathname === regionPath}
                    hasChildren={terrs.length > 0} open={open[rk]} onToggle={() => toggle(rk)} onClick={() => nav(regionPath)} />
                  {open[rk] && terrs.map((t) => {
                    const tk = `terr:${t.id}`
                    const rets = db.retailers.filter((r) => r.territoryId === t.id)
                    const tPath = `/region/${region.id}/territory/${t.id}`
                    return (
                      <div key={t.id}>
                        <Row depth={3} icon={<User size={14} />} label={`${t.code} — ${t.rep.name}`} active={loc.pathname === tPath}
                          hasChildren={rets.length > 0} open={open[tk]} onToggle={() => toggle(tk)} onClick={() => nav(tPath)} />
                        {open[tk] && rets.map((r) => {
                          const rPath = `${tPath}/retailer/${r.id}`
                          return (
                            <Row key={r.id} depth={4} icon={<StoreIcon size={14} />} label={r.name}
                              active={loc.pathname === rPath} onClick={() => nav(rPath)} />
                          )
                        })}
                        {open[tk] && rets.length === 0 && (
                          <div className="py-1 text-xs italic text-ink-500" style={{ paddingLeft: 4 * 12 + 22 }}>empty book</div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )
            })}
          </div>
        )
      })}
    </div>
  )
}
