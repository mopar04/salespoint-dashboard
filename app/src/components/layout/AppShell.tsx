import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { Outlet } from 'react-router-dom'
import { useAtom } from 'jotai'
import { Bike, Download, Upload, RefreshCw } from 'lucide-react'
import { dbAtom } from '@/state/atoms'
import { loadLocalData, type DataFreshness } from '@/lib/localData'
import { exportJson, exportStoresCsv, parseDbJson, download } from '@/lib/export'
import { platform } from '@/lib/platform'
import { SideNav } from '@/components/SideNav'
import { Button, Badge } from '@/components/ui'

export function AppShell() {
  const [db, setDb] = useAtom(dbAtom)
  const fileRef = useRef<HTMLInputElement>(null)
  const [dataReady, setDataReady] = useState(false)

  // Always prefer the secured local feed when it exists. Do not briefly render
  // sample seed data just because a previous browser session persisted it.
  useEffect(() => {
    let mounted = true
    loadLocalData().then((loaded) => {
      if (!mounted) return
      if (loaded) setDb(loaded)
      setDataReady(true)
    })
    return () => { mounted = false }
  }, [setDb])

  async function loadRoster() {
    const r = await loadLocalData()
    if (r) setDb(r)
    else alert(platform().noDataMessage)
  }

  function onRestore(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]
    if (!f) return
    const reader = new FileReader()
    reader.onload = () => {
      try {
        setDb(parseDbJson(String(reader.result)))
        alert('Backup restored.')
      } catch (err) {
        alert('Could not restore: ' + (err as Error).message)
      }
    }
    reader.readAsText(f)
  }

  if (!dataReady) return <div className="flex min-h-[var(--app-height)] items-center justify-center bg-[color:var(--color-canvas)] text-sm text-ink-500">Loading secured dashboard data…</div>

  return (
    <div className="flex h-[var(--app-height)] overflow-hidden">
      {/* Persistent left-nav tree (dark shell) */}
      <aside className="no-print flex w-72 shrink-0 flex-col bg-ink-900 text-ink-100">
        <div className="flex items-center gap-2 border-b border-white/10 px-4 py-3.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[color:var(--color-spec-red)] text-white">
            <Bike size={17} />
          </span>
          <div>
            <div className="text-sm font-bold leading-tight text-white">SalesPoint</div>
            <div className="text-[11px] leading-tight text-ink-400">Retailer Network · PY27</div>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-2">
          <SideNav />
        </div>
        <div className="border-t border-white/10 p-3 text-[11px] text-ink-500">
          {db.meta?.source === 'local' ? 'Live data' : 'Sample data'} · {platform().footnote}
        </div>
      </aside>

      {/* Main */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="no-print flex items-center justify-between gap-3 border-b border-[color:var(--color-line)] bg-white px-6 py-3">
          <div className="flex min-w-0 flex-col gap-0.5">
            <div className="flex items-center gap-2 text-sm text-gray-500">
              <span>{db.market.name} · Brand Development · Compliance & Audit</span>
            <Badge className={db.meta?.source === 'local' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-gray-200 bg-gray-100 text-gray-500'}>
              {db.meta?.source === 'local' ? 'Live data' : 'Sample data'}
            </Badge>
            </div>
            <FreshnessLine freshness={db.freshness} salesMonths={db.salesMonths} />
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" onClick={loadRoster} title="Reload roster + sales from data/secured/">
              <RefreshCw size={14} /> Reload data
            </Button>
            <Button size="sm" onClick={() => download('retailer-scorecards.csv', exportStoresCsv(db), 'text/csv')}>
              <Download size={14} /> CSV
            </Button>
            <Button size="sm" onClick={() => download('salespoint-backup.json', exportJson(db), 'application/json')}>
              <Download size={14} /> JSON
            </Button>
            <Button size="sm" onClick={() => fileRef.current?.click()}>
              <Upload size={14} /> Restore
            </Button>
            <input ref={fileRef} type="file" accept="application/json" className="hidden" onChange={onRestore} />
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-auto bg-[color:var(--color-canvas)] p-6 print-full">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

/** Data-freshness stamp: how current the loaded data is, and when it was pulled.
 *  Renders nothing when no stamp is present, so an older data set simply shows
 *  no claim rather than a false one. */
function FreshnessLine({ freshness, salesMonths }: { freshness?: DataFreshness; salesMonths?: string[] }) {
  if (!freshness?.latestMonth && !freshness?.pullDate) return null
  // The stamp describes what the pipeline extracted; the bike panels show what
  // sales.json actually holds. Say so when the two disagree instead of letting
  // the stamp vouch for older numbers.
  const bikesStamped = freshness.domains?.find((d) => d.domain === 'B')?.latestMonth
  const bikesLoaded = salesMonths?.length ? salesMonths[salesMonths.length - 1] : undefined
  const bikesBehind = !!bikesStamped && !!bikesLoaded && bikesStamped !== bikesLoaded
  const pulled = freshness.pullDate
    ? new Date(freshness.pullDate + 'T00:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
    : null
  const detail = (freshness.domains ?? [])
    .map((d) => `${d.label}: through ${d.latestMonth ?? '—'} (${d.monthCount ?? '?'} mo)` +
      (d.sources ?? []).map((sx) => `\n   ${sx.file}${sx.pullDate ? ` · pulled ${sx.pullDate} (${sx.pullDateSource})` : ''}`).join(''))
    .join('\n')
  return (
    <div className="flex items-center gap-1.5 text-[11px] leading-tight text-gray-400" title={detail || undefined}>
      <span>
        Data updated up to <strong className="font-semibold text-gray-600">{freshness.latestMonth ?? 'unknown'}</strong>
        {pulled && <> as of data pull on <strong className="font-semibold text-gray-600">{pulled}</strong></>}
      </span>
      {bikesBehind && (
        <span className="rounded bg-amber-50 px-1 text-amber-700" title={`The latest extract runs through ${bikesStamped}, but the bike figures on screen (sales.json) end at ${bikesLoaded}. Re-run the refresh to rebuild sales.json.`}>bikes shown through {bikesLoaded}</span>
      )}
      {freshness.mixedLatestMonths && (
        <span className="rounded bg-amber-50 px-1 text-amber-700" title="Bikes and Equipment are current through different months">mixed months</span>
      )}
      {freshness.mixedPullDates && (
        <span className="rounded bg-amber-50 px-1 text-amber-700" title="Source files were pulled on different dates">mixed pulls</span>
      )}
    </div>
  )
}
