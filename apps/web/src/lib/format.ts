/**
 * Display formatting. Every amount the API sends is a decimal STRING, so we
 * format the text and never parse it into a float - that's how precision dips.
 */

const MONEY_SYMBOL = 'S/'

/**
 * Round a decimal string half-up to `places` decimals, on the digits themselves
 * (BigInt), never through a float: "70.4569047" -> "70.46", "0.005" -> "0.01".
 */
export function roundDecimal(value: string, places: number): string {
  const negative = value.trim().startsWith('-')
  const clean = value.trim().replace(/^[-+]/, '')
  const [whole = '0', fraction = ''] = clean.split('.')
  const padded = (fraction + '0'.repeat(places + 1)).slice(0, places + 1)
  let digits = BigInt((whole || '0') + padded.slice(0, places))
  if (Number(padded.charAt(places)) >= 5) digits += 1n
  const text = digits.toString().padStart(places + 1, '0')
  const rounded = places === 0 ? text : `${text.slice(0, -places)}.${text.slice(-places)}`
  const isZero = /^[0.]*$/.test(rounded)
  return `${negative && !isZero ? '-' : ''}${rounded}`
}

/**
 * "1284.5" -> "S/ 1,284.50". Amounts arrive with up to 7 decimals; they are
 * rounded half-up (not truncated) to `decimals`, 2 by default.
 */
export function formatMoney(
  value: string | null | undefined,
  symbol = MONEY_SYMBOL,
  decimals = 2,
): string {
  const source = value === null || value === undefined || value === '' ? '0' : value
  const rounded = roundDecimal(source, decimals)
  const negative = rounded.startsWith('-')
  const [whole = '0', fraction] = (negative ? rounded.slice(1) : rounded).split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const tail = fraction === undefined ? '' : `.${fraction}`
  return `${negative ? '-' : ''}${symbol} ${grouped}${tail}`.trim()
}

/** Same as above without the symbol, for inputs and tight table cells. */
export function formatAmount(value: string | null | undefined, decimals = 2): string {
  return formatMoney(value, '', decimals).trim()
}

/** "0.6563965" -> "0.6563965 %". `decimals` trims or pads the tail. */
export function formatPercent(value: string | null | undefined, decimals?: number): string {
  if (value === null || value === undefined || value === '') return '0 %'
  if (decimals === undefined) return `${value} %`
  const parsed = Number(value)
  return `${parsed.toFixed(decimals)} %`
}

/** "2026-09-19" -> "19/09/2026". Parsed by hand to dodge timezone shifts. */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const [datePart = ''] = value.split('T')
  const [year, month, day] = datePart.split('-')
  if (!year || !month || !day) return value
  return `${day}/${month}/${year}`
}

export function toIsoDate(value: Date): string {
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function todayIso(): string {
  return toIsoDate(new Date())
}

/** Day difference between two ISO dates, positive when `a` is later. */
export function daysBetween(a: string, b: string): number {
  const millis = Date.parse(`${a}T00:00:00`) - Date.parse(`${b}T00:00:00`)
  return Math.round(millis / 86_400_000)
}

export function initialsOf(name: string): string {
  const [first = '', second = ''] = name.trim().split(/\s+/)
  return `${first.charAt(0)}${second.charAt(0)}`.toUpperCase()
}
