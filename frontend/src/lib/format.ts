export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return 'null'
  return n.toLocaleString('en-US')
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return 'null'
  try {
    return new Date(iso).toISOString().replace('T', ' ').slice(0, 16) + ' UTC'
  } catch {
    return iso
  }
}

export function shaPrefix(sha256: string, len = 16): string {
  return sha256.slice(0, len)
}
