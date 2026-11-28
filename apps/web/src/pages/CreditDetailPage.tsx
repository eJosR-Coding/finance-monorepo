/** Credit terms + full amortization schedule + payment history. */

import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { GraceTag } from '@/components/GraceTag'
import { Icon } from '@/components/Icon'
import { Breadcrumb } from '@/components/PageHeader'
import { StatCard } from '@/components/StatCard'
import { CardsSkeleton, EmptyState, ErrorState } from '@/components/States'
import { StatusTag } from '@/components/Tag'
import { useCredit, usePayments } from '@/hooks/queries'
import { translateError } from '@/lib/errors'
import { formatDate, formatMoney } from '@/lib/format'

export function CreditDetailPage() {
  const { t } = useTranslation()
  const { creditId } = useParams()
  const id = Number(creditId)

  const { data: credit, isLoading, isError, error, refetch } = useCredit(id)
  const { data: payments = [] } = usePayments(id)
  // Every calculated amount can be read with its 7 decimals or rounded to cents.
  const [fullPrecision, setFullPrecision] = useState(false)
  const shown = (value: string) => formatMoney(value, 'S/', fullPrecision ? 7 : 2)

  if (isError) {
    return <ErrorState message={translateError(error, t)} onRetry={() => void refetch()} />
  }
  if (isLoading || credit === undefined) return <CardsSkeleton count={5} />

  const gracePeriods = credit.installments.filter((row) => row.grace_type !== 'none')
  const graceLabel =
    gracePeriods.length === 0
      ? t('grace.none')
      : gracePeriods
          .map((row) => `${row.installment_number}: ${t(`grace.${row.grace_type}Short`)}`)
          .join(', ')

  return (
    <>
      <Breadcrumb>
        <Link to="/clientes">{t('nav.clients')}</Link> /{' '}
        <Link to={`/clientes/${credit.client_id}`}>{credit.client_name}</Link> /{' '}
        {t('creditDetail.title', { code: credit.code })}
      </Breadcrumb>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 16,
          flexWrap: 'wrap',
          marginBottom: 6,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <h1 style={{ fontSize: 24 }}>{t('creditDetail.title', { code: credit.code })}</h1>
          <StatusTag status={credit.status} />
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          {credit.status !== 'paid' && (
            <Link to={`/creditos/${credit.id}/pagos/nuevo`} className="btn btn-primary">
              {t('creditDetail.registerPayment')}
            </Link>
          )}
          <button type="button" className="btn btn-secondary" onClick={() => window.print()}>
            <Icon name="download" size={14} />
            {t('creditDetail.download')}
          </button>
        </div>
      </div>
      <p style={{ fontSize: 13, opacity: 0.55, margin: '0 0 28px' }}>
        {t('creditDetail.createdOn', { date: formatDate(credit.created_at) })}
      </p>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
          gap: 16,
          marginBottom: 36,
        }}
      >
        <StatCard label={t('creditDetail.capital')} value={formatMoney(credit.amount)} size="sm" />
        <StatCard
          label={t('creditDetail.balance')}
          value={formatMoney(credit.outstanding_balance)}
          size="sm"
          tone={credit.status === 'overdue' ? 'alert' : 'default'}
        />
        <StatCard
          label={t('creditDetail.installment')}
          value={formatMoney(credit.installment_amount)}
          size="sm"
        />
        <StatCard
          label={t('creditDetail.totalPayment')}
          value={formatMoney(credit.total_payment)}
          size="sm"
        />
        <StatCard
          label={t('creditDetail.nextDue')}
          value={formatDate(credit.next_due_date)}
          size="sm"
        />
      </div>

      {Number(credit.overdue_amount) > 0 && (
        <div
          className="card"
          role="alert"
          style={{
            padding: '16px 20px',
            marginBottom: 32,
            borderLeft: '4px solid var(--color-accent)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
            gap: 16,
          }}
        >
          <MoraItem
            label={t('creditDetail.daysLate')}
            value={t('creditDetail.daysLateValue', { count: credit.days_late })}
          />
          <MoraItem
            label={t('creditDetail.overdueAmount')}
            value={formatMoney(credit.overdue_amount)}
          />
          <MoraItem
            label={t('creditDetail.lateInterest')}
            value={formatMoney(credit.late_interest_due)}
            accent
          />
          <MoraItem
            label={t('creditDetail.totalDueToday')}
            value={formatMoney(credit.total_due_today)}
            accent
          />
        </div>
      )}

      <h2 style={{ fontSize: 18, marginBottom: 16 }}>{t('creditDetail.terms')}</h2>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
          gap: 16,
          marginBottom: 32,
        }}
      >
        <Term label={t('creditDetail.annualRate')} value={`${credit.annual_rate} %`} />
        <Term label={t('creditDetail.periodicRate')} value={`${credit.periodic_rate_percent} %`} />
        <Term label={t('creditDetail.term')} value={`${credit.term_days} ${t('common.days')}`} />
        <Term label={t('creditDetail.installments')} value={String(credit.installments_count)} />
        <Term
          label={t('creditDetail.frequency')}
          value={`${credit.payment_frequency_days} ${t('common.days')}`}
        />
        <Term label={t('creditDetail.grace')} value={graceLabel} />
        <Term
          label={t('creditDetail.lateRate')}
          value={t('newCredit.lateRateValue', { value: credit.late_annual_rate_percent })}
        />
      </div>

      <div className="hr" />

      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          margin: '24px 0 16px',
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <h2 style={{ fontSize: 18, margin: 0 }}>{t('creditDetail.schedule')}</h2>
        <label style={{ fontSize: 13, display: 'inline-flex', gap: 6, alignItems: 'center' }}>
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
        <table className="table" style={{ marginBottom: 36 }}>
          <thead>
            <tr>
              <th>{t('creditDetail.columns.number')}</th>
              <th>{t('creditDetail.columns.grace')}</th>
              <th>{t('creditDetail.columns.date')}</th>
              <th>{t('creditDetail.columns.opening')}</th>
              <th>{t('creditDetail.columns.interest')}</th>
              <th>{t('creditDetail.columns.amortization')}</th>
              <th>{t('creditDetail.columns.installment')}</th>
              <th>{t('creditDetail.columns.closing')}</th>
              <th>{t('creditDetail.columns.daysLate')}</th>
              <th>{t('creditDetail.columns.late')}</th>
              <th>{t('creditDetail.columns.totalDue')}</th>
              <th>{t('creditDetail.columns.status')}</th>
            </tr>
          </thead>
          <tbody>
            {credit.installments.map((row) => (
              <tr key={row.id}>
                <td>{row.installment_number}</td>
                <td>
                  <GraceTag grace={row.grace_type} />
                </td>
                <td>{formatDate(row.due_date)}</td>
                <td className="num">{shown(row.opening_balance)}</td>
                <td className="num">{shown(row.interest_amount)}</td>
                <td className="num">{shown(row.amortization_amount)}</td>
                <td className="num">{shown(row.installment_amount)}</td>
                <td className="num">{shown(row.closing_balance)}</td>
                <td className="num">{row.days_late > 0 ? row.days_late : '—'}</td>
                <td
                  className="num"
                  style={
                    Number(row.late_interest) > 0
                      ? { color: 'var(--color-accent-700)', fontWeight: 700 }
                      : undefined
                  }
                >
                  {Number(row.late_interest) > 0 ? shown(row.late_interest) : '—'}
                </td>
                <td className="num">
                  {row.status === 'paid' ? '—' : formatMoney(row.total_due)}
                </td>
                <td>
                  {row.grace_type === 'total' ? (
                    <span className="tag tag-outline">{t('grace.capitalized')}</span>
                  ) : (
                    <StatusTag status={row.status} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 style={{ fontSize: 18, marginBottom: 16 }}>{t('creditDetail.paymentHistory')}</h2>
      {payments.length === 0 ? (
        <EmptyState
          message={t('creditDetail.noPayments')}
          action={
            credit.status === 'paid' ? undefined : (
              <Link to={`/creditos/${credit.id}/pagos/nuevo`} className="btn btn-primary">
                {t('creditDetail.firstPayment')}
              </Link>
            )
          }
        />
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="table">
            <thead>
              <tr>
                <th>{t('creditDetail.columns.date')}</th>
                <th>{t('creditDetail.columns.amount')}</th>
                <th>{t('creditDetail.columns.late')}</th>
                <th>{t('creditDetail.columns.interest')}</th>
                <th>{t('creditDetail.columns.capital')}</th>
                <th>{t('creditDetail.columns.balance')}</th>
                <th>{t('creditDetail.columns.method')}</th>
              </tr>
            </thead>
            <tbody>
              {payments.map((payment) => (
                <tr key={payment.id}>
                  <td>{formatDate(payment.payment_date)}</td>
                  <td className="num">{formatMoney(payment.amount_received)}</td>
                  <td className="num">{formatMoney(payment.late_interest_amount)}</td>
                  <td className="num">{formatMoney(payment.compensatory_interest_amount)}</td>
                  <td className="num">{formatMoney(payment.principal_amount)}</td>
                  <td className="num">{formatMoney(payment.remaining_balance)}</td>
                  <td>{t(`method.${payment.payment_method}`)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

function Term({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div style={{ fontSize: 11, letterSpacing: '0.06em', textTransform: 'uppercase', opacity: 0.5 }}>
        {label}
      </div>
      <div style={{ fontWeight: 700, fontSize: 14.5, marginTop: 2 }}>{value}</div>
    </div>
  )
}

function MoraItem({ label, value, accent = false }: { label: string; value: string; accent?: boolean }) {
  return (
    <div>
      <div style={{ fontSize: 11, letterSpacing: '0.06em', textTransform: 'uppercase', opacity: 0.6 }}>
        {label}
      </div>
      <div
        style={{
          fontWeight: 800,
          fontSize: 18,
          marginTop: 2,
          color: accent ? 'var(--color-accent-700)' : undefined,
        }}
      >
        {value}
      </div>
    </div>
  )
}
