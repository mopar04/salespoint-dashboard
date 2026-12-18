import { Link } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'

export interface Crumb { label: string; to?: string }

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  return (
    <nav className="mb-4 flex flex-wrap items-center gap-1 text-sm text-gray-500">
      {items.map((c, i) => (
        <span key={i} className="flex items-center gap-1">
          {c.to ? <Link to={c.to} className="hover:text-[color:var(--color-spec-red)]">{c.label}</Link>
            : <span className="font-medium text-gray-800">{c.label}</span>}
          {i < items.length - 1 && <ChevronRight size={14} className="text-gray-300" />}
        </span>
      ))}
    </nav>
  )
}
