// AI 패널의 분석 정보 탭: 분석 결과·확인할 쪽·신고·사용량·다시 분석
import { fmtUsd } from '../../shared/api'
import { IS_WEB, REPORTS } from '../../release'
import { t } from '../../i18n'
import { shownWarnings, warnDetail, warnText } from '../warnings'
import type { Props } from './props'

const taskLabel = (k: string): string | undefined =>
  ({ translate: t('ai.task.translate'), glossary: t('ai.task.glossary'), summary: t('ai.task.summary'), qa: t('ai.task.qa'), folder: t('ai.task.folder'), chat: t('ai.task.chat'), pair: t('ai.task.pair'), vision: t('ai.task.vision') })[k]

export function InfoTab(p: Props) {
  const clearTr = p.onClearTranslations
  const s = p.structure
  if (!s) return <div className="empty">{t('ai.info.none')}</div>
  const k = s.stats.kinds
  // 이 논문을 분석한 모델과 새 논문을 분석할 모델('pymupdf' = 예전 모델 PyMuPDF Layout)
  const used = s.layout?.engine === 'own' ? s.layout.model : 'pymupdf'
  const L = p.latestLayout
  const latest = !L || (L.engine === 'own' && !L.ready) ? null : L.engine === 'own' ? L.model : 'pymupdf'
  const modelName = (m: string) => (m === 'pymupdf' ? t('ai.info.oldModel') : m)
  const restored = s.pages.flatMap((pg, i) => (pg.restored ? [i + 1] : []))
  return (
    <div className="info">
      <h4>{t('ai.info.status')}</h4>
      <ul className="facts">
        <li>
          {t('ai.info.counts')(s.pageCount, s.stats.translatableSegments, s.stats.translatableChars.toLocaleString())}
        </li>
        <li>
          {t('ai.info.kinds')(k)}
        </li>
        <li>{t('ai.info.seconds')(s.stats.seconds)}</li>
        <li>
          {t('ai.info.layout')(modelName(used))}
          {latest && latest !== used ? t('ai.info.newPapers')(modelName(latest)) : ''}
        </li>
      </ul>
      <h4>{t('ai.info.scope')}</h4>
      {s.warnings.length ? (
        shownWarnings(s.warnings).map((w) =>
          w.code === 'check_pages' && w.pages ? (
            <div key={w.code} className="banner info">
              <div>
                {t('ai.info.check')}
                {REPORTS ? t('ai.info.checkReport') : ''}
              </div>
              <ul className="report-list">
                {w.pages.map((pg) => (
                  <li key={pg}>
                    <button className="rp-go" title={t('ai.info.goPage')(pg)} onClick={() => p.onGoPage(pg)}>
                      p.{pg} · {warnDetail(w.detail?.[pg])}
                    </button>
                    {!REPORTS ? null : p.reports.some((r) => r.page === pg) ? (
                      <span className="muted small">{t('ai.info.reported')}</span>
                    ) : (
                      <button className="btn small" title={t('ai.info.reportPage')} onClick={() => p.onReportPage(pg, t('ai.info.checkNote')(w.detail?.[pg] || ''))}>
                        {t('ai.info.report')}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <div key={w.code} className={'banner ' + w.level}>
              {warnText(w)}
            </div>
          ),
        )
      ) : (
        <p className="muted small">{t('ai.info.noIssues')}</p>
      )}
      {restored.length ? <p className="muted small">{t('ai.info.restored')(restored.join(', '))}</p> : null}
      {p.vision === 'declined' || p.vision === 'few' || p.vision === 'partial' ? (
        <button className="btn small" onClick={p.onVision}>
          {t('ai.info.visionStart')}
        </button>
      ) : null}
      {REPORTS ? <h4>{t('ai.info.reports')}</h4> : null}
      {!REPORTS ? null : p.reports.length ? (
        <ul className="report-list">
          {p.reports.map((r) => (
            <li key={r.id}>
              <button className="rp-go" title={t('ai.info.goPage')(r.page)} onClick={() => p.onGoPage(r.page)}>
                p.{r.page} · {r.note || t('ai.info.noNote')}
              </button>
              <button className="btn small" onClick={() => p.onDeleteReport(r.id)}>
                {t('c.delete')}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted small">{t('ai.info.noReports')}</p>
      )}
      <h4>{t('ai.info.usage')}</h4>
      {p.usage && p.usage.items.length ? (
        <table className="usage">
          <thead>
            <tr>
              <th>{t('ai.info.colTask')}</th>
              <th>{t('ai.info.colModel')}</th>
              <th>{t('ai.info.colIn')}</th>
              <th>{t('ai.info.colOut')}</th>
              <th>{t('ai.info.colCost')}</th>
            </tr>
          </thead>
          <tbody>
            {p.usage.items.map((u, i) => (
              <tr key={i}>
                <td>{taskLabel(u.task) || u.task}</td>
                <td>{u.model.replace('claude-', '')}</td>
                <td>{(u.input + u.cacheWrite + u.cacheRead).toLocaleString()}</td>
                <td>{u.output.toLocaleString()}</td>
                <td>{u.costUsd ? fmtUsd(u.costUsd) : t('ai.info.sub')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted small">{t('ai.info.noUsage')}</p>
      )}
      {p.usage?.items.length ? (
        <p className="muted small">
          {IS_WEB ? (
            t('ai.info.demoNote')
          ) : (
            <>
              {p.usage.totalCostUsd ? t('ai.info.total')(fmtUsd(p.usage.totalCostUsd)) : ''}
              {t('ai.info.subNote')}
            </>
          )}
        </p>
      ) : null}
      {clearTr ? (
        <>
          <h4>{t('ai.info.manage')}</h4>
          <div className="row gap wrap">
            {/* 다시 분석은 체험판 서버가 막는다(paperlens/demo.py ALLOW) */}
            {IS_WEB ? null : (
              <>
                <button className="btn small" onClick={() => confirm(t('ai.info.reanalyzeConfirm')) && p.onReanalyze()}>
                  {t('ai.info.reanalyze')}
                </button>
                {latest && latest !== used ? (
                  <button
                    className="btn small"
                    title={t('ai.info.latestTitle')}
                    onClick={() => confirm(t('ai.info.latestConfirm')(modelName(latest))) && p.onReanalyze(true)}
                  >
                    {t('ai.info.latest')}
                  </button>
                ) : null}
              </>
            )}
            <button className="btn small danger" onClick={() => confirm(t('ai.info.clearTrConfirm')) && clearTr()}>
              {t('ai.info.clearTr')}
            </button>
          </div>
        </>
      ) : null}
    </div>
  )
}
