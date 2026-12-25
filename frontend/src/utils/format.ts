const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const inr2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export const rupees = (v: number | string | null | undefined, paise = false) =>
  v === null || v === undefined || v === '' ? '—' : (paise ? inr2 : inr).format(Number(v))

export const pct = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? '—' : `${(v * 100).toFixed(digits)}%`

/** The API stores UTC: a bare "2026-12-22T07:03:25" (no offset) means UTC, not local time. */
export const toDate = (iso: string) =>
  new Date(/T\d{2}:\d{2}/.test(iso) && !/(Z|[+-]\d{2}:?\d{2})$/.test(iso) ? iso + 'Z' : iso)

export const ago = (iso: string) => {
  const s = (Date.now() - toDate(iso).getTime()) / 1000
  if (s < 60) return `${Math.max(0, Math.round(s))}s`
  if (s < 3600) return `${Math.round(s / 60)}m`
  if (s < 86400) return `${(s / 3600).toFixed(1)}h`
  return `${(s / 86400).toFixed(1)}d`
}

export const hours = (h: number | null | undefined) =>
  h === null || h === undefined ? '—' : h < 1 ? `${Math.round(h * 60)}m` : h < 48 ? `${h.toFixed(1)}h` : `${(h / 24).toFixed(1)}d`

export const dateFmt = (iso: string | null | undefined) => {
  if (!iso) return '—'
  const d = iso.length === 10 ? new Date(iso + 'T00:00:00') : toDate(iso)
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

export const timeFmt = (iso: string) =>
  toDate(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export const ms = (v: number | null | undefined) => {
  if (v === null || v === undefined) return '—'
  if (v < 1000) return `${Math.round(v)} ms`
  if (v < 60000) return `${(v / 1000).toFixed(v < 10000 ? 2 : 1)} s`
  if (v < 3600000) return `${Math.floor(v / 60000)}m ${Math.round((v % 60000) / 1000)}s`
  if (v < 86400000) return `${Math.floor(v / 3600000)}h ${Math.round((v % 3600000) / 60000)}m`
  return `${Math.floor(v / 86400000)}d ${Math.round((v % 86400000) / 3600000)}h`
}

export const cost = (v: number | null | undefined) => {
  if (v === null || v === undefined) return '—'
  if (v === 0) return '₹0'
  if (v < 0.01) return `₹${v.toFixed(4)}`
  if (v < 100) return `₹${v.toFixed(2)}`
  return `₹${inr.format(v)}`
}

export const num = (v: number | null | undefined) => (v === null || v === undefined ? '—' : inr.format(v))

export const clock = (iso: string) =>
  toDate(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
