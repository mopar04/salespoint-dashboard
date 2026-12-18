import type { Tier } from '@/types'
import { fmtDate } from '@/lib/utils'

const DOT: Record<Tier, string> = { Ultra: '#0f8a4f', Pro: '#2563eb', Standard: '#e51937' }

// Composite-over-time for a store's audits, with Pro (6.0) and Ultra (8.0) guides.
export function TrendChart({ points }: { points: { date: string; composite: number; tier: Tier }[] }) {
  if (points.length < 2) {
    return <div className="text-xs text-ink-400">Need at least two audits to chart a trend over time.</div>
  }
  const w = 480, h = 110, padX = 10, padY = 12
  const min = 0, max = 10
  const x = (i: number) => padX + (i / (points.length - 1)) * (w - 2 * padX)
  const y = (v: number) => h - padY - ((v - min) / (max - min)) * (h - 2 * padY)
  const line = points.map((p, i) => `${x(i).toFixed(1)},${y(p.composite).toFixed(1)}`).join(' ')

  return (
    <div>
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full">
        {[6, 8].map((g) => (
          <g key={g}>
            <line x1={padX} x2={w - padX} y1={y(g)} y2={y(g)} stroke="var(--color-ink-200)" strokeDasharray="3 3" strokeWidth="1" />
            <text x={w - padX} y={y(g) - 2} textAnchor="end" className="fill-ink-400" fontSize="8">{g === 8 ? 'Ultra 8.0' : 'Pro 6.0'}</text>
          </g>
        ))}
        <polyline points={line} fill="none" stroke="var(--color-spec-red)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
        {points.map((p, i) => (
          <circle key={i} cx={x(i)} cy={y(p.composite)} r="3.5" fill={DOT[p.tier]}>
            <title>{fmtDate(p.date)}: {p.composite.toFixed(2)} ({p.tier})</title>
          </circle>
        ))}
      </svg>
      <div className="mt-1 flex justify-between text-[10px] text-ink-400">
        <span>{fmtDate(points[0].date)}</span><span>{fmtDate(points[points.length - 1].date)}</span>
      </div>
    </div>
  )
}
