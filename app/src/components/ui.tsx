// Lightweight shadcn-style primitives (hand-rolled, no Radix dep) so the app
// runs with `npm install` + `npm run dev` out of the box. Swap for full shadcn
// later if desired — the call sites use the same prop shapes.
import React, { createContext, useContext, useState } from 'react'
import { cn } from '@/lib/utils'

export function Card({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('rounded-xl border border-[color:var(--color-line)] bg-white shadow-sm', className)} {...p} />
}
export function CardHeader({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('px-5 pt-4 pb-2', className)} {...p} />
}
export function CardTitle({ className, ...p }: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h3 className={cn('text-sm font-semibold tracking-wide text-gray-700 uppercase', className)} {...p} />
}
export function CardContent({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('px-5 pb-5', className)} {...p} />
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'outline' | 'ghost'
  size?: 'sm' | 'md'
}
export function Button({ className, variant = 'outline', size = 'md', ...p }: BtnProps) {
  const base = 'inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:pointer-events-none'
  const sizes = { sm: 'h-8 px-2.5 text-xs', md: 'h-9 px-3.5 text-sm' }
  const variants = {
    primary: 'bg-[color:var(--color-spec-red)] text-white hover:bg-[color:var(--color-spec-red-dark)]',
    outline: 'border border-[color:var(--color-line)] bg-white text-gray-700 hover:bg-gray-50',
    ghost: 'text-gray-600 hover:bg-gray-100',
  }
  return <button className={cn(base, sizes[size], variants[variant], className)} {...p} />
}

export function Badge({ className, ...p }: React.HTMLAttributes<HTMLSpanElement>) {
  return <span className={cn('inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium', className)} {...p} />
}

export function Input({ className, ...p }: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn('h-9 w-full rounded-lg border border-[color:var(--color-line)] px-3 text-sm outline-none focus:border-gray-400', className)} {...p} />
}
export function Label({ className, ...p }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn('text-xs font-medium text-gray-600', className)} {...p} />
}
export function Textarea({ className, ...p }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn('w-full rounded-lg border border-[color:var(--color-line)] p-3 text-sm outline-none focus:border-gray-400', className)} {...p} />
}

// --- Tabs (minimal controlled) ---
const TabsCtx = createContext<{ value: string; set: (v: string) => void } | null>(null)
export function Tabs({ defaultValue, children, className }: { defaultValue: string; children: React.ReactNode; className?: string }) {
  const [value, set] = useState(defaultValue)
  return <TabsCtx.Provider value={{ value, set }}><div className={className}>{children}</div></TabsCtx.Provider>
}
export function TabsList({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('inline-flex gap-1 rounded-lg bg-gray-100 p-1', className)}>{children}</div>
}
export function TabsTrigger({ value, children }: { value: string; children: React.ReactNode }) {
  const ctx = useContext(TabsCtx)!
  const active = ctx.value === value
  return (
    <button onClick={() => ctx.set(value)} className={cn('rounded-md px-3 py-1.5 text-sm font-medium transition-colors', active ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-700')}>
      {children}
    </button>
  )
}
export function TabsContent({ value, children, className }: { value: string; children: React.ReactNode; className?: string }) {
  const ctx = useContext(TabsCtx)!
  if (ctx.value !== value) return null
  return <div className={className}>{children}</div>
}

// --- Dialog (minimal modal) ---
export function Dialog({ open, onClose, children, title }: { open: boolean; onClose: () => void; children: React.ReactNode; title?: string }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative z-10 max-h-[85vh] w-full max-w-2xl overflow-auto rounded-xl bg-white shadow-xl">
        {title && <div className="border-b border-[color:var(--color-line)] px-5 py-3 text-base font-semibold">{title}</div>}
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

// --- Tooltip (CSS hover) ---
export function Tooltip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="group relative inline-flex">
      {children}
      <span className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1 hidden -translate-x-1/2 whitespace-nowrap rounded bg-gray-900 px-2 py-1 text-xs text-white group-hover:block">
        {label}
      </span>
    </span>
  )
}
