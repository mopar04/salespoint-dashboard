import { NavLink } from 'react-router-dom'
import { Globe, MapPin } from 'lucide-react'
import { cn } from '@/lib/utils'

const ITEMS = [
  { to: '/', label: 'NorAm Overview', icon: Globe, end: true },
  { to: '/market/US', label: 'US', icon: MapPin, end: false },
  { to: '/market/Canada', label: 'Canada', icon: MapPin, end: false },
  { to: '/market/Mexico', label: 'Mexico', icon: MapPin, end: false },
]

export function SideNav() {
  return (
    <nav className="space-y-1">
      <div className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wider text-ink-500">Markets</div>
      {ITEMS.map((it) => (
        <NavLink key={it.to} to={it.to} end={it.end}
          className={({ isActive }) => cn(
            'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
            isActive ? 'bg-[color:var(--color-spec-red)] text-white' : 'text-ink-300 hover:bg-white/5 hover:text-white',
          )}>
          <it.icon size={16} /> {it.label}
        </NavLink>
      ))}
    </nav>
  )
}
