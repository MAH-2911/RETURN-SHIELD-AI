export function formatINR(amount: number | null | undefined): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return '₹0'
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount)
}

export function formatDateDDMMMYYYY(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

export function formatDateTimeIST(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  const datePart = d.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'Asia/Kolkata',
  })
  const timePart = d.toLocaleTimeString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'Asia/Kolkata',
  })
  return `${datePart} · ${timePart} IST`
}

export function getInitials(name: string | undefined): string {
  if (!name) return 'RS'
  const parts = name.trim().split(/\s+/)
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

export function riskBadgeClasses(category?: string | null): string {
  switch (category) {
    case 'Critical':
      return 'bg-risk-critical-bg text-risk-critical-text border border-border'
    case 'High':
      return 'bg-risk-high-bg text-risk-high-text border border-border'
    case 'Medium':
      return 'bg-risk-medium-bg text-risk-medium-text border border-border'
    case 'Low':
      return 'bg-risk-low-bg text-risk-low-text border border-border'
    default:
      return 'bg-surface-secondary text-text-secondary border border-border'
  }
}
