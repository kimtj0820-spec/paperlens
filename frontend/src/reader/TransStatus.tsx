// 위 띠의 번역 상태: 진행률·번역한 문단 수, 번역 시작·취소 단추
import { t } from '../i18n'
import type { Job, ViewMode } from '../shared/types'

export function TransStatus({ trCount, trRun, trPct, view, keyConfigured, cancelJob, onOpenSettings, startTranslate }: {
  /** 번역할 문단·번역된 문단·'원문'으로 둔 문단 */
  trCount: { total: number; done: number; kept: number }
  /** 도는 중인 번역 작업 */
  trRun: Job | null
  trPct: number
  view: ViewMode
  keyConfigured: boolean
  cancelJob: (id: string) => void
  onOpenSettings: (tab?: string) => void
  startTranslate: () => void
}) {
  return (
    <div className="r3-status" title={(trRun ? trRun.message || t('rd.trPreparing') : t('rd.trStatusTitle')) + (trCount.kept ? t('rd.trKeptTitle')(trCount.kept) : '')}>
      {trRun ? (
        <>
          <span className="r3-st-long" role="status">
            <span className="spinner" /> {t('rd.translating')} <b>{trPct}</b>%
          </span>
          <span className="r3-st-short">
            <b>{trPct}</b>%
          </span>
        </>
      ) : (
        <>
          <span className="r3-st-long">
            {t('rd.trDone')} <b>{trCount.done}</b>/{trCount.total} {t('rd.trParas')}
            {trCount.kept ? <span className="r3-kept"> · {t('rd.keptShort')} {trCount.kept}</span> : null}
          </span>
          <span className="r3-st-short">
            <b>{trCount.done}</b>/{trCount.total}
          </span>
        </>
      )}
      <span className="r3-meter" aria-hidden="true">
        <span style={{ width: `${trPct}%` }} />
      </span>
      {/* 번역 칸이 안 보이는 보기(원문·겹쳐 보기)에서는 번역 시작·취소를 여기서 */}
      {view === 'split' || view === 'text' ? null : trRun ? (
        <button className="btn small" onClick={() => cancelJob(trRun.id)}>
          {t('c.cancel')}
        </button>
      ) : !keyConfigured ? (
        <button className="btn small primary" onClick={() => onOpenSettings('ai')} aria-label={t('rd.aiSetup')}>
          <span className="r3-ph-hide">{t('rd.aiSetup')}</span>
          <span className="r3-ph-only">{t('rd.aiSetupShort')}</span>
        </button>
      ) : trCount.done < trCount.total ? (
        <button className="btn small primary" onClick={() => startTranslate()} aria-label={trCount.done ? t('rd.trRemaining') : t('rd.trStart')}>
          <span className="r3-ph-hide">{trCount.done ? t('rd.trRemaining') : t('rd.trStart')}</span>
          <span className="r3-ph-only">{t('rd.trShort')}</span>
        </button>
      ) : null}
    </div>
  )
}
