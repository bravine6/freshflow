import type { ReactNode } from 'react'
import { Icon } from './Icon'

export type BadgeVariant = 'success' | 'error' | 'warning' | 'status' | 'neutral'

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  success: 'bg-secondary-container text-on-secondary-container border-secondary',
  status: 'bg-secondary-container text-on-secondary-container border-secondary',
  error: 'bg-error-container text-on-error-container border-error',
  warning: 'bg-warning-container text-on-warning-container border-warning',
  neutral: 'bg-surface-container text-on-surface-variant border-outline-variant',
}

const DEFAULT_ICON: Record<BadgeVariant, string | null> = {
  success: 'check_circle',
  status: 'verified',
  error: 'block',
  warning: 'schedule',
  neutral: null,
}

export function Badge({
  variant,
  children,
  icon,
}: {
  variant: BadgeVariant
  children: ReactNode
  icon?: string | null
}) {
  const resolvedIcon = icon === undefined ? DEFAULT_ICON[variant] : icon
  return (
    <span
      role="status"
      className={`inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-sm border font-label text-label-sm ${VARIANT_CLASSES[variant]}`}
    >
      {resolvedIcon && <Icon name={resolvedIcon} className="text-label-sm" />}
      <span>{children}</span>
    </span>
  )
}
