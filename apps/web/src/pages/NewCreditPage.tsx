/**
 * Credit simulator + granting.
 *
 * The schedule is NEVER computed here. The form gathers terms, the backend
 * returns the French schedule, and this screen only formats it. That's the
 * whole point: one engine, no drifting copies of the math.
 */

import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

import { Field } from '@/components/Field'
import { PageHeader } from '@/components/PageHeader'
import { Dialog } from '@/components/Dialog'
import { InlineError } from '@/components/States'
import { StatusTag } from '@/components/Tag'
import { ClientPicker } from '@/components/ClientPicker'
import { GracePlanEditor } from '@/components/GracePlanEditor'
import { GraceTag } from '@/components/GraceTag'
import { useToast } from '@/features/ui/ToastContext'
import { useClient, useConfig, useInvalidateAll } from '@/hooks/queries'
import { useSingleSubmit } from '@/hooks/useSingleSubmit'
import { errorCode, translateError } from '@/lib/errors'
import { formatDate, formatMoney, todayIso } from '@/lib/format'
import { decimalInput, decimalsOf, integerInput, isWholeNumber } from '@/lib/inputs'
import { creditsApi } from '@/services/api'
import type { ClientListItem, CreditTerms, GracePeriod, Simulation } from '@/types/api'

interface FormState {
  amount: string
  startDate: string
  termDays: string
  installments: string
  annualRate: string
  gracePlan: GracePeriod[]
}

type Errors = Partial<Record<keyof FormState, string>>

export function NewCreditPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { notify } = useToast()
  const invalidateAll = useInvalidateAll()
  const [searchParams] = useSearchParams()
  const { data: config } = useConfig()
  const submitOnce = useSingleSubmit()

  const presetClientId = Number(searchParams.get('clientId') ?? '0')
  const { data: presetClient } = useClient(presetClientId)

  const [client, setClient] = useState<ClientListItem | null>(null)
  const [form, setForm] = useState<FormState>({
    amount: '140.00',
    startDate: todayIso(),
    termDays: '14',
    installments: '2',
    annualRate: '40.00',
    gracePlan: [],
  })
  const [errors, setErrors] = useState<Errors>({})
  const [simulation, setSimulation] = useState<Simulation | null>(null)
  const [apiError, setApiError] = useState<string | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  // The API refused an accidental resubmit; the user can still insist.
  const [duplicateWarning, setDuplicateWarning] = useState<string | null>(null)

  // Arriving from a client's page preselects them.
  useEffect(() => {
    if (presetClient !== undefined && client === null) setClient(presetClient)
  }, [presetClient, client])

  // Default the rate to whatever the backend suggests.
  useEffect(() => {
    if (config !== undefined) {
      setForm((current) => ({ ...current, annualRate: config.default_annual_rate }))
    }
  }, [config])

  const maxAmount = config?.max_credit_amount ?? '200.00'
  const maxTerm = config?.max_term_days ?? 150
  // Installments are always weekly; the backend owns the number.
  const weekDays = config?.payment_frequency_days ?? 7
  const maxLegalRate = config?.max_legal_annual_rate ?? '114.13'
  const lateRate =
    simulation?.late_annual_rate_percent ?? config?.late_annual_rate_percent ?? '60.00'
  const minRate = config?.min_annual_rate ?? '15.00'
  const maxRate = config?.max_annual_rate ?? '35.00'
  // Show every calculated amount with its 7 decimals, or rounded to cents.
  const [fullPrecision, setFullPrecision] = useState(false)
  const shown = (value: string) => formatMoney(value, 'S/', fullPrecision ? 7 : 2)
  // Tight table cells: no currency symbol (it goes in the header).
  const cell = (value: string) => formatMoney(value, '', fullPrecision ? 7 : 2)
  const blocked = client?.credit_status === 'blocked'

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }))
    setErrors((current) => ({ ...current, [key]: undefined }))
    setSimulation(null) // terms changed, the old schedule is stale
  }

  const validate = (): boolean => {
    const found: Errors = {}
    const amount = Number(form.amount)
    const term = Number(form.termDays)
    const installments = Number(form.installments)
    const frequency = weekDays
    const rate = Number(form.annualRate)

    if (form.amount.trim() === '') found.amount = t('validation.required')
    else if (!Number.isFinite(amount) || amount <= 0) found.amount = t('validation.amountPositive')
    else if (decimalsOf(form.amount) > 2) found.amount = t('validation.maxTwoDecimals')
    else if (amount > Number(maxAmount)) {
      found.amount = t('validation.amountMax', { amount: formatMoney(maxAmount) })
    }

    if (form.startDate === '') found.startDate = t('validation.required')
    else if (form.startDate > todayIso()) found.startDate = t('validation.dateNotFuture')

    if (!isWholeNumber(form.termDays) || term < 1 || term > maxTerm) {
      found.termDays = t('validation.termRange', { max: maxTerm })
    }
    if (!isWholeNumber(form.installments) || installments < 1) {
      found.installments = t('validation.installmentsMin')
    }

    if (form.annualRate.trim() === '') found.annualRate = t('validation.required')
    else if (!Number.isFinite(rate) || rate < 0) found.annualRate = t('validation.rateNegative')
    else if (decimalsOf(form.annualRate) > 2) found.annualRate = t('validation.maxTwoDecimals')
    else if (rate < Number(minRate) || rate > Number(maxRate)) {
      found.annualRate = t('validation.rateRange', { min: minRate, max: maxRate })
    } else if (rate > Number(maxLegalRate)) {
      found.annualRate = t('validation.rateAboveLegal', { rate: maxLegalRate })
    }

    if (
      found.installments === undefined &&
      form.gracePlan.length > 0 &&
      form.gracePlan.length >= installments
    ) {
      found.gracePlan = t('validation.graceTooLong', { max: Math.max(installments - 1, 0) })
    }

    const lastDay = installments * frequency
    if (
      found.termDays === undefined &&
      found.installments === undefined &&
      Number.isFinite(lastDay) &&
      lastDay > term
    ) {
      found.installments = t('validation.tooManyWeeks', {
        max: Math.max(Math.floor(term / frequency), 0),
        term,
      })
    }

    setErrors(found)
    return Object.keys(found).length === 0
  }

  const terms = useMemo<CreditTerms | null>(() => {
    if (client === null) return null
    return {
      client_id: client.id,
      amount: form.amount,
      annual_rate: form.annualRate,
      start_date: form.startDate,
      term_days: Number(form.termDays),
      installments_count: Number(form.installments),
      payment_frequency_days: weekDays,
      grace_plan: form.gracePlan,
    }
  }, [client, form, weekDays])

  const simulateMutation = useMutation({
    mutationFn: () => {
      const payload = {
        client_id: client?.id ?? null,
        amount: form.amount,
        annual_rate: form.annualRate,
        start_date: form.startDate,
        term_days: Number(form.termDays),
        installments_count: Number(form.installments),
        payment_frequency_days: weekDays,
        grace_plan: form.gracePlan,
      }
      return creditsApi.simulate(payload)
    },
    onSuccess: setSimulation,
    onError: (caught) => {
      setSimulation(null)
      setApiError(translateError(caught, t))
    },
  })

  const createMutation = useMutation({
    mutationFn: (payload: CreditTerms) => creditsApi.create(payload),
    onSuccess: (credit) => {
      invalidateAll()
      notify(t('newCredit.success'))
      navigate(`/creditos/${credit.id}`)
    },
    onError: (caught) => {
      setConfirmOpen(false)
      if (errorCode(caught) === 'DUPLICATE_CREDIT') {
        setDuplicateWarning(translateError(caught, t))
        return
      }
      setApiError(translateError(caught, t))
    },
  })

  const onSimulate = () => {
    setApiError(null)
    if (!validate()) return
    simulateMutation.mutate()
  }

  const onConfirm = () => {
    if (terms === null) {
      setApiError(t('newCredit.selectClient'))
      return
    }
    submitOnce(() => createMutation.mutateAsync(terms))
  }

  return (
    <>
      <PageHeader title={t('newCredit.title')} subtitle={t('newCredit.subtitle')} />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 1.3fr) minmax(300px, 1fr)',
          gap: 40,
          alignItems: 'start',
        }}
      >
        <div>
          <p className="sectitle">{t('newCredit.sectionClient')}</p>
          <Field label={t('newCredit.client')}>
            <ClientPicker selected={client} onSelect={setClient} />
          </Field>
          {client !== null && (
            <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}>
              <StatusTag status={client.credit_status} />
              {blocked && (
                <span style={{ fontSize: 12.5, color: 'var(--color-accent-700)', fontWeight: 600 }}>
                  {t('clientDetail.blockedNotice')}
                </span>
              )}
            </div>
          )}

          <div className="hr" style={{ marginTop: 28 }} />
          <p className="sectitle">{t('newCredit.sectionTerms')}</p>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
            <Field
              label={t('newCredit.amount')}
              htmlFor="amount"
              tip={t('newCredit.amountTip', { amount: formatMoney(maxAmount) })}
              error={errors.amount}
              hint={t('newCredit.maxAmount', { amount: formatMoney(maxAmount) })}
            >
              <input
                id="amount"
                className={errors.amount ? 'input input-invalid' : 'input'}
                inputMode="decimal"
                value={form.amount}
                onChange={(event) => set('amount', decimalInput(event.target.value))}
              />
            </Field>
            <Field
              label={t('newCredit.startDate')}
              htmlFor="startDate"
              tip={t('newCredit.startDateTip')}
              error={errors.startDate}
            >
              <input
                id="startDate"
                type="date"
                className={errors.startDate ? 'input input-invalid' : 'input'}
                max={todayIso()}
                value={form.startDate}
                onChange={(event) => set('startDate', event.target.value)}
              />
            </Field>
          </div>

          <div
            style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 16, marginTop: 16 }}
          >
            <Field
              label={t('newCredit.term')}
              htmlFor="termDays"
              tip={t('newCredit.termTip', { days: maxTerm })}
              error={errors.termDays}
              hint={t('newCredit.maxTerm', { days: maxTerm })}
            >
              <input
                id="termDays"
                className={errors.termDays ? 'input input-invalid' : 'input'}
                inputMode="numeric"
                value={form.termDays}
                onChange={(event) => set('termDays', integerInput(event.target.value))}
              />
            </Field>
            <Field
              label={t('newCredit.installments')}
              htmlFor="installments"
              tip={t('newCredit.installmentsTip')}
              error={errors.installments}
              hint={
                isWholeNumber(form.termDays)
                  ? t('newCredit.maxWeeks', {
                      count: Math.floor(Number(form.termDays) / weekDays),
                    })
                  : undefined
              }
            >
              <input
                id="installments"
                className={errors.installments ? 'input input-invalid' : 'input'}
                inputMode="numeric"
                value={form.installments}
                onChange={(event) => set('installments', integerInput(event.target.value))}
              />
            </Field>
            <Field
              label={t('newCredit.frequency')}
              htmlFor="frequency"
              tip={t('newCredit.frequencyTip')}
              hint={t('newCredit.frequencySuffix', { days: weekDays })}
            >
              <input
                id="frequency"
                className="input"
                value={t('newCredit.weekly')}
                readOnly
                disabled
              />
            </Field>
          </div>

          <div className="hr" style={{ marginTop: 24 }} />
          <p className="sectitle">{t('newCredit.sectionRate')}</p>
          <Field
            label={`${t('newCredit.rate')} (%)`}
            htmlFor="annualRate"
            error={errors.annualRate}
            tip={t('newCredit.teaTip')}
            hint={t('newCredit.rateRange', { min: minRate, max: maxRate })}
            className="max-w-[260px]"
          >
            <input
              id="annualRate"
              className={errors.annualRate ? 'input input-invalid' : 'input'}
              inputMode="decimal"
              value={form.annualRate}
              onChange={(event) => set('annualRate', decimalInput(event.target.value))}
            />
          </Field>

          <div className="hr" style={{ marginTop: 24 }} />
          <p className="sectitle">{t('newCredit.sectionGrace')}</p>
          <p className="field-hint" style={{ margin: '-4px 0 12px' }}>
            {t('newCredit.graceHelp')}
          </p>
          <GracePlanEditor
            value={form.gracePlan}
            onChange={(plan) => set('gracePlan', plan)}
            maxPeriods={Math.max(Number(form.installments) - 1, 0)}
            error={errors.gracePlan}
          />

          <div className="hr" style={{ marginTop: 24 }} />
          <p className="sectitle">{t('newCredit.sectionLate')}</p>
          <Field
            label={t('newCredit.lateRate')}
            tip={t('newCredit.lateRateTip')}
            className="max-w-[260px]"
          >
            <input
              className="input"
              value={t('newCredit.lateRateValue', { value: lateRate })}
              readOnly
              disabled
            />
          </Field>

          <div style={{ display: 'flex', gap: 12, marginTop: 28 }}>
            <Link to="/creditos" className="btn btn-secondary">
              {t('common.cancel')}
            </Link>
            <button
              type="button"
              className="btn btn-primary"
              onClick={onSimulate}
              disabled={simulateMutation.isPending}
            >
              {simulateMutation.isPending ? t('newCredit.simulating') : t('newCredit.simulate')}
            </button>
          </div>

          {apiError !== null && <InlineError message={apiError} />}
        </div>

        <div style={{ position: 'sticky', top: 88 }}>
          <div className="card elev-md" style={{ padding: 20 }}>
            <p className="sectitle" style={{ marginBottom: 16 }}>
              {t('newCredit.summary')}
            </p>

            {simulation === null ? (
              <p className="muted" style={{ fontSize: 13, margin: 0 }}>
                {t('newCredit.emptyState')}
              </p>
            ) : (
              <>
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: 14,
                    marginBottom: 16,
                  }}
                >
                  <SummaryItem label={t('newCredit.capital')} value={formatMoney(simulation.amount)} />
                  <SummaryItem
                    label={t('newCredit.termLabel')}
                    value={`${simulation.term_days} ${t('common.days')}`}
                  />
                  <SummaryItem
                    label={t('newCredit.installmentsLabel')}
                    value={String(simulation.installments_count)}
                  />
                  <SummaryItem
                    label={t('newCredit.periodicRate')}
                    value={`${simulation.periodic_rate_percent} %`}
                  />
                  <SummaryItem
                    label={t('newCredit.gracePeriods')}
                    value={String(simulation.grace_periods)}
                  />
                  <SummaryItem
                    label={t('newCredit.financedPrincipal')}
                    value={formatMoney(simulation.financed_principal, 'S/', 7)}
                  />
                </div>

                <div className="hr" style={{ margin: '12px 0' }} />

                <Row
                  label={t('newCredit.estimatedInstallment')}
                  value={formatMoney(simulation.installment_amount)}
                  tip={t('newCredit.installmentTip')}
                  emphasis
                />
                <p className="field-hint" style={{ margin: '-4px 0 8px', textAlign: 'right' }}>
                  {t('newCredit.exactValue', {
                    value: formatMoney(simulation.installment_amount, 'S/', 7),
                  })}
                </p>
                <Row label={t('newCredit.totalInterest')} value={shown(simulation.total_interest)} />
                <Row label={t('newCredit.totalPayment')} value={shown(simulation.total_payment)} />

                <div className="hr" style={{ margin: '14px 0' }} />
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    marginBottom: 10,
                  }}
                >
                  <p className="sectitle" style={{ margin: 0 }}>
                    {t('newCredit.schedule')}
                  </p>
                  <label style={{ fontSize: 12, display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                    <input
                      type="checkbox"
                      checked={fullPrecision}
                      onChange={(event) => setFullPrecision(event.target.checked)}
                      style={{ accentColor: 'var(--color-accent)' }}
                    />
                    {t('newCredit.showSevenDecimals')}
                  </label>
                </div>
                <div style={{ overflowX: 'auto' }}>
                  <table className="table" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                    <caption className="field-hint" style={{ captionSide: 'bottom', textAlign: 'left' }}>
                      {t('newCredit.amountsInSoles')}
                    </caption>
                    <thead>
                      <tr>
                        <th>{t('newCredit.columns.number')}</th>
                        <th>{t('newCredit.columns.grace')}</th>
                        <th>{t('newCredit.columns.date')}</th>
                        <th>{t('newCredit.columns.interest')}</th>
                        <th>{t('newCredit.columns.capital')}</th>
                        <th>{t('newCredit.columns.installment')}</th>
                        <th>{t('newCredit.columns.balance')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {simulation.schedule.map((row) => (
                        <tr key={row.installment_number}>
                          <td>{row.installment_number}</td>
                          <td>
                            <GraceTag grace={row.grace_type} />
                          </td>
                          <td>{formatDate(row.due_date)}</td>
                          <td className="num">{cell(row.interest)}</td>
                          <td className="num">{cell(row.amortization)}</td>
                          <td className="num">{cell(row.installment)}</td>
                          <td className="num">{cell(row.closing_balance)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: 12.5,
                    opacity: 0.65,
                    margin: '10px 0 20px',
                  }}
                >
                  <span>{t('newCredit.finalBalance')}</span>
                  <span style={{ fontWeight: 700 }}>
                    {formatMoney(simulation.final_balance, 'S/', 7)}
                  </span>
                </div>

                <button
                  type="button"
                  className="btn btn-primary btn-block"
                  disabled={client === null || blocked || createMutation.isPending}
                  onClick={() => setConfirmOpen(true)}
                >
                  {createMutation.isPending ? t('newCredit.confirming') : t('newCredit.confirm')}
                </button>
                {client === null && (
                  <p className="field-hint" style={{ textAlign: 'center' }}>
                    {t('newCredit.selectClient')}
                  </p>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      <Dialog
        open={confirmOpen}
        title={t('newCredit.confirmTitle')}
        body={
          simulation === null ? (
            ''
          ) : (
            <div>
              <p style={{ margin: '0 0 10px' }}>
                {t('newCredit.confirmBody', {
                  amount: formatMoney(simulation.amount),
                  client: client?.full_name ?? '',
                  count: simulation.installments_count,
                })}
              </p>
              <table className="table" style={{ fontSize: 12.5 }}>
                <tbody>
                  {[
                    [t('newCredit.capital'), formatMoney(simulation.amount)],
                    [t('newCredit.rate'), `${simulation.annual_rate} %`],
                    [t('newCredit.periodicRate'), `${simulation.periodic_rate_percent} %`],
                    [
                      t('newCredit.installmentsLabel'),
                      t('newCredit.weeksValue', { count: simulation.installments_count }),
                    ],
                    [t('newCredit.gracePeriods'), gracePlanLabel(simulation.schedule, t)],
                    [
                      t('newCredit.estimatedInstallment'),
                      `${formatMoney(simulation.installment_amount)} (${formatMoney(
                        simulation.installment_amount,
                        'S/',
                        7,
                      )})`,
                    ],
                    [t('newCredit.totalInterest'), formatMoney(simulation.total_interest, 'S/', 7)],
                    [t('newCredit.totalPayment'), formatMoney(simulation.total_payment, 'S/', 7)],
                    [
                      t('newCredit.lateRate'),
                      t('newCredit.lateRateValue', { value: simulation.late_annual_rate_percent }),
                    ],
                  ].map(([label, value]) => (
                    <tr key={label}>
                      <td style={{ opacity: 0.7 }}>{label}</td>
                      <td className="num" style={{ fontWeight: 700 }}>
                        {value}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
        confirmLabel={t('newCredit.confirm')}
        cancelLabel={t('common.cancel')}
        busy={createMutation.isPending}
        onConfirm={onConfirm}
        onCancel={() => setConfirmOpen(false)}
      />

      <Dialog
        open={duplicateWarning !== null}
        title={t('duplicate.title')}
        body={duplicateWarning ?? ''}
        confirmLabel={t('duplicate.confirm')}
        cancelLabel={t('common.cancel')}
        busy={createMutation.isPending}
        onConfirm={() => {
          setDuplicateWarning(null)
          if (terms === null) return
          submitOnce(() => createMutation.mutateAsync({ ...terms, allow_duplicate: true }))
        }}
        onCancel={() => setDuplicateWarning(null)}
      />
    </>
  )
}

function SummaryItem({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div style={{ fontSize: 11, opacity: 0.55 }}>{label}</div>
      <div style={{ fontWeight: 700, fontSize: 15 }}>{value}</div>
    </div>
  )
}

function Row({
  label,
  value,
  emphasis = false,
  tip,
}: {
  label: string
  value: string
  emphasis?: boolean
  tip?: string
}) {
  return (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'baseline',
        marginBottom: emphasis ? 10 : 6,
      }}
    >
      <span style={{ fontSize: 13, opacity: 0.65 }} title={tip}>
        {label}
      </span>
      <span
        style={
          emphasis
            ? { fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: 22 }
            : { fontSize: 13, fontWeight: 700 }
        }
      >
        {value}
      </span>
    </div>
  )
}

function gracePlanLabel(
  rows: Simulation['schedule'],
  t: (key: string, options?: Record<string, unknown>) => string,
): string {
  const letters = rows.filter((row) => row.grace_type !== 'none')
  if (letters.length === 0) return t('grace.none')
  return letters
    .map((row) => `${row.installment_number}: ${t(`grace.${row.grace_type}Short`)}`)
    .join(', ')
}
