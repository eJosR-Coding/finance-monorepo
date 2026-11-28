/** T / P / S letter for a period of the grace plan, with its full name on hover. */

import { useTranslation } from 'react-i18next'

import type { GraceType } from '@/types/api'

const LETTER: Record<GraceType, string> = { total: 'T', partial: 'P', none: 'S' }

export function GraceTag({ grace }: { grace: GraceType }) {
  const { t } = useTranslation()
  const label = t(`grace.${grace}`)
  return (
    <span
      className={grace === 'none' ? 'tag' : 'tag tag-warning'}
      title={label}
      aria-label={label}
      style={{
        minWidth: 22,
        justifyContent: 'center',
        ...(grace === 'none' ? { opacity: 0.55, background: 'transparent' } : {}),
      }}
    >
      {LETTER[grace]}
    </span>
  )
}
