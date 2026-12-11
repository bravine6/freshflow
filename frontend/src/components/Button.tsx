import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Icon } from './Icon'
import type { ApiError } from '../api/client'

type Variant = 'primary' | 'secondary'

export function Button({
  variant = 'primary',
  icon,
  children,
  className = '',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; icon?: string; children: ReactNode }) {
  const base =
    'inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm rounded font-label text-label-lg transition-colors duration-state-change focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:bg-surface-container disabled:text-on-surface-variant disabled:border disabled:border-outline-variant'
  const variantClass =
    variant === 'primary'
      ? 'bg-primary text-on-primary hover:bg-primary-container'
      : 'bg-surface-container-lowest text-on-surface border border-outline-variant hover:bg-surface-container'
  return (
    <button type="button" className={`${base} ${variantClass} ${className}`} {...rest}>
      {icon && <Icon name={icon} className="text-title-md" />}
      <span>{children}</span>
    </button>
  )
}

/** A button that calls a real backend mutation and shows the real result -- loading
 * state while in flight, the real error message (never swallowed) once the backend
 * answers. Used wherever a screen demonstrates that an action is genuinely
 * server-enforced rather than merely disabled in the UI (Screens 07/08/09). */
export function MutationActionButton({
  label, run, loading, error, variant = 'secondary',
}: { label: string; run: () => void; loading: boolean; error: Error | ApiError | null; variant?: Variant }) {
  return (
    <div className="flex flex-col gap-gutter-xs">
      <Button variant={variant} onClick={run} disabled={loading} className="w-full">
        {loading ? 'Calling backend…' : label}
      </Button>
      {error && <p className="font-mono text-mono-sm text-error">{error.message}</p>}
    </div>
  )
}
