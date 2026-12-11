import type { ReactNode } from 'react'
import { Icon } from './Icon'

export type AlertVariant = 'info' | 'success' | 'warning' | 'error'

const VARIANT_CLASSES: Record<AlertVariant, string> = {
  info: 'bg-tertiary-container text-on-tertiary-container border-tertiary',
  success: 'bg-secondary-container text-on-secondary-container border-secondary',
  warning: 'bg-warning-container text-on-warning-container border-warning',
  error: 'bg-error-container text-on-error-container border-error',
}

const DEFAULT_ICON: Record<AlertVariant, string> = {
  info: 'info',
  success: 'check_circle',
  warning: 'policy',
  error: 'block',
}

/** Matches the repeated state-banner pattern in every screen mockup: an icon, a bold
 * headline line, and a body line that names who can fix it. `role` follows the mockups'
 * own convention -- "alert" for something wrong/blocking, "status" for a calm update. */
export function Alert({
  variant,
  title,
  children,
  icon,
}: {
  variant: AlertVariant
  title: ReactNode
  children?: ReactNode
  icon?: string
}) {
  return (
    <div
      role={variant === 'error' || variant === 'warning' ? 'alert' : 'status'}
      className={`flex items-start gap-gutter-md p-gutter-md rounded-md border ${VARIANT_CLASSES[variant]}`}
    >
      <Icon name={icon ?? DEFAULT_ICON[variant]} className="text-title-md shrink-0 mt-gutter-xs" />
      <div className="flex-1 flex flex-col gap-gutter-xs">
        <span className="font-label text-label-lg">{title}</span>
        {children && <span className="font-body text-body-sm">{children}</span>}
      </div>
    </div>
  )
}
