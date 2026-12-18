import type { Tier } from '@/types'

// Minimal classnames helper (keeps the shadcn-style ergonomics without a dep).
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ')
}

export function tierColorVar(tier: Tier): string {
  return tier === 'Ultra' ? 'var(--color-ultra)'
    : tier === 'Pro' ? 'var(--color-pro)'
    : 'var(--color-standard)'
}

export function tierClasses(tier: Tier): string {
  return tier === 'Ultra' ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
    : tier === 'Pro' ? 'bg-blue-50 text-blue-700 border-blue-200'
    : 'bg-gray-100 text-gray-600 border-gray-200'
}

// Red accent for decline / at-risk states (composite below the Pro floor).
export function scoreToneClass(composite: number | null, proFloor = 6.0): string {
  if (composite === null) return 'text-gray-400'
  return composite < proFloor ? 'text-[color:var(--color-spec-red)]' : 'text-[color:var(--color-ink)]'
}

export function fmtScore(n: number | null): string {
  return n === null ? '—' : n.toFixed(1)
}

export function fmtPct(n: number): string {
  return `${Math.round(n)}%`
}

export function fmtMoney(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—'
  return n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
}

export function fmtDate(iso: string): string {
  const d = new Date(iso + 'T00:00:00')
  return d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })
}

// Erik's-style 4-letter store code derived from the name (feed has no abbrev column).
export function abbrev(name: string): string {
  return (name.replace(/[^A-Za-z]/g, '').slice(0, 4) || '----').toUpperCase()
}

export function fmtCompactMoney(n: number | null | undefined): string {
  if (n == null) return '—'
  if (Math.abs(n) >= 1e6) return `$${(n / 1e6).toFixed(1)}M`
  if (Math.abs(n) >= 1e3) return `$${(n / 1e3).toFixed(0)}K`
  return `$${Math.round(n)}`
}

export function fmtRate(rate: number | null | undefined): string {
  return rate == null ? '—' : `${Math.round(rate * 100)}%`
}
