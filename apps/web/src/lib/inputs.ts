/**
 * Keystroke filters for numeric fields. They only shape what can be typed;
 * the real rules (ranges, required, decimals) live in each form's validate()
 * and, finally, in the API.
 */

/** Digits and a single decimal separator, at most `decimals` decimals. "12,5" -> "12.5". */
export function decimalInput(raw: string, decimals = 2): string {
  const normalized = raw.replace(',', '.').replace(/[^\d.]/g, '')
  const [whole = '', ...rest] = normalized.split('.')
  if (rest.length === 0) return whole.slice(0, 7)
  return `${whole.slice(0, 7)}.${rest.join('').slice(0, decimals)}`
}

/** Positive whole numbers only, up to `maxLength` digits. */
export function integerInput(raw: string, maxLength = 3): string {
  return raw.replace(/\D/g, '').slice(0, maxLength)
}

/** Letters (with accents), spaces, apostrophes and hyphens: names and surnames. */
export function nameInput(raw: string): string {
  return raw.replace(/[^\p{L}\s'-]/gu, '').replace(/\s{2,}/g, ' ')
}

/** How many decimals a typed number has. */
export function decimalsOf(value: string): number {
  const [, fraction = ''] = value.split('.')
  return fraction.length
}

export const isWholeNumber = (value: string): boolean => /^\d+$/.test(value)
