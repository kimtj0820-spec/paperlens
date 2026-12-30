// AI 패널의 요약 탭
import { fmtDate, fmtUsd } from '../../shared/api'
import { hidePartialMarker } from '../../shared/markdown'
import { IS_WEB } from '../../release'
import { t } from '../../i18n'
import { Answer } from './Answer'
import type { Props } from './props'

export function SummaryTab(p: Props) {
  const job = p.summaryJob && p.summaryJob.status === 'running' ? p.summaryJob : null
  if (!p.keyConfigured)
    return (
      <div className="empty">
        <p>{t('ai.sum.needAi')}</p>
        <button className="btn primary" onClick={() => p.onOpenSettings('ai')}>
          {t('ai.setupAi')}
        </button>
      </div>
    )
  if (job) {
    const partial = job.partial
    return (
      <div className="summary">
        <div className="job-line">
          <span className="spinner" /> {job.message || t('ai.sum.working')}
          <button className="btn small" onClick={() => p.onCancelJob(job.id)}>
            {t('c.cancel')}
          </button>
        </div>
        {partial?.markdown ? <Answer md={hidePartialMarker(partial.markdown)} citations={partial.citations || []} onCite={p.onCite} lookup={p.segLookup} /> : null}
      </div>
    )
  }
  const failed = p.summaryJob?.status === 'error' ? <p className="error-text">{p.summaryJob.error}</p> : null
  if (!p.summary)
    return (
      <div className="empty">
        <p>{t('ai.sum.intro')}</p>
        {failed}
        <button className="btn primary" onClick={() => p.onMakeSummary(false)}>
          {t('ai.sum.make')}
        </button>
        <p className="muted small">
          {t('ai.model')(p.models.summary)} · {IS_WEB ? t('ai.sum.costDemo') : p.engine === 'api' ? t('ai.sum.costApi') : t('ai.sum.costSub')}
        </p>
      </div>
    )
  return (
    <div className="summary">
      <Answer md={p.summary.markdown} citations={p.summary.citations} onCite={p.onCite} lookup={p.segLookup} />
      <div className="meta-line">
        <span>
          {p.summary.model} · {fmtDate(p.summary.createdAt)}
          {p.summary.usage ? (p.summary.usage.costUsd ? t('ai.approxCost')(fmtUsd(p.summary.usage.costUsd)) : t('ai.subUsageTokens')((p.summary.usage.input + p.summary.usage.output).toLocaleString())) : ''}
        </span>
        <button
          className="btn small"
          onClick={() => {
            if (confirm(t('ai.sum.remakeConfirm'))) p.onMakeSummary(true)
          }}
        >
          {t('ai.sum.remake')}
        </button>
      </div>
      {failed}
      <p className="muted small">
        {t('ai.sum.note')}
      </p>
    </div>
  )
}
