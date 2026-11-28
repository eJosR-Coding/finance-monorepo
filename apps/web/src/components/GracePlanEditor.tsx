/**
 * Grace plan: the first periods of a credit, each one total (T) or partial (P).
 * Every period after the plan is a regular one (S) with the constant installment.
 */

import { useTranslation } from 'react-i18next'

import { Segmented } from '@/components/Segmented'
import type { GracePeriod } from '@/types/api'

interface GracePlanEditorProps {
  value: GracePeriod[]
  onChange: (plan: GracePeriod[]) => void
  /** At least one regular period must remain: max = installments - 1. */
  maxPeriods: number
  error?: string
}

export function GracePlanEditor({ value, onChange, maxPeriods, error }: GracePlanEditorProps) {
  const { t } = useTranslation()
  const canAdd = value.length < maxPeriods

  const update = (index: number, grace: GracePeriod) =>
    onChange(value.map((current, k) => (k === index ? grace : current)))

  return (
    <div>
      {value.length === 0 ? (
        <p className="muted" style={{ fontSize: 13, margin: '0 0 12px' }}>
          {t('grace.noPlan')}
        </p>
      ) : (
        <div style={{ display: 'grid', gap: 8, marginBottom: 12 }}>
          {value.map((grace, index) => (
            <div
              key={index}
              style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}
            >
              <span style={{ fontSize: 13, fontWeight: 700, minWidth: 92 }}>
                {t('grace.period', { number: index + 1 })}
              </span>
              <Segmented
                ariaLabel={t('grace.period', { number: index + 1 })}
                value={grace}
                onChange={(next) => update(index, next)}
                options={[
                  { value: 'total', label: t('grace.totalShort') },
                  { value: 'partial', label: t('grace.partialShort') },
                ]}
              />
              {index === value.length - 1 && (
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => onChange(value.slice(0, -1))}
                  aria-label={t('grace.remove')}
                  style={{ fontSize: 12.5 }}
                >
                  {t('grace.remove')}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      <button
        type="button"
        className="btn btn-secondary"
        onClick={() => onChange([...value, 'total'])}
        disabled={!canAdd}
        style={{ fontSize: 13 }}
      >
        {t('grace.add')}
      </button>
      {error !== undefined && <p className="field-error">{error}</p>}
    </div>
  )
}
