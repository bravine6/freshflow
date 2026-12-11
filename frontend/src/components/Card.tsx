import type { ReactNode } from 'react'

export function Card({ children, className = '', tone = 'lowest' }: { children: ReactNode; className?: string; tone?: 'lowest' | 'low' }) {
  const bg = tone === 'lowest' ? 'bg-surface-container-lowest' : 'bg-surface-container-low'
  return <article className={`${bg} border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md ${className}`}>{children}</article>
}

export function Field({ label, value, tone = 'normal' }: { label: ReactNode; value: ReactNode; tone?: 'normal' | 'muted' | 'error' }) {
  const valueClass = tone === 'error' ? 'text-error' : tone === 'muted' ? 'text-on-surface-variant' : 'text-on-surface'
  return (
    <div>
      <dt className="font-label text-label-sm text-on-surface-variant">{label}</dt>
      <dd className={`font-mono text-mono-sm tabular-nums mt-gutter-xs ${valueClass}`}>{value}</dd>
    </div>
  )
}
