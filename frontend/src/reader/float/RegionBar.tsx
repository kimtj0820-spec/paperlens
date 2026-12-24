// 그린 네모(영역) 막대: 노트에 넣기·쉽게 설명·질문하기, 레이아웃 신고 칸
import { t } from '../../i18n'
import { REPORTS } from '../../release'
import { scHint } from '../../shared/shortcuts'
import type { Region } from '../../shared/types'
import { FloatingBar } from './FloatingBar'

export function RegionBar({ regionTool, reportNote, setReportNote, saveReport, onNote, onExplain, onAsk, setRegionTool }: {
  regionTool: { region: Region; anchor: DOMRect }
  /** 신고에 적는 한 줄(null = 보통 단추들) */
  reportNote: string | null
  setReportNote: (v: string | null) => void
  saveReport: () => void
  onNote: () => void
  onExplain: () => void
  onAsk: () => void
  setRegionTool: (v: null) => void
}) {
  return (
    <>
      <div
        className="region-mark"
        style={{ left: regionTool.anchor.left, top: regionTool.anchor.top, width: regionTool.anchor.width, height: regionTool.anchor.height }}
      />
      {reportNote !== null ? (
        <FloatingBar anchor={regionTool.anchor}>
          <input
            className="fb-input"
            autoFocus
            value={reportNote}
            maxLength={300}
            placeholder={t('rd.reportPlaceholder')}
            aria-label={t('rd.reportNote')}
            onChange={(e) => setReportNote(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                e.preventDefault()
                saveReport()
              }
            }}
          />
          <button onClick={saveReport}>
            {t('rd.report')}
          </button>
          <button className="sub" onClick={() => setReportNote(null)}>
            {t('c.cancel')}
          </button>
        </FloatingBar>
      ) : (
      <FloatingBar anchor={regionTool.anchor}>
        <button
          onClick={onNote}
          data-sc="tool-note"
          title={t('rd.regionNoteTitle') + scHint('tool-note')}
        >
          {t('rd.addToNote')}
        </button>
        <span className="fb-sep" />
        <button
          data-sc="tool-explain"
          title={t('rd.regionExplainTitle') + scHint('tool-explain')}
          onClick={onExplain}
        >
          {t('rd.explainThis')}
        </button>
        <button
          data-sc="tool-ask"
          title={t('rd.regionAskTitle') + scHint('tool-ask')}
          onClick={onAsk}
        >
          {t('rd.ask')}
        </button>
        <span className="fb-sep" />
        {REPORTS ? <button data-sc="tool-report" title={t('rd.reportTitle') + scHint('tool-report')} onClick={() => setReportNote('')}>
          {t('rd.reportBtn')}
        </button> : null}
        <button className="sub" onClick={() => setRegionTool(null)}>
          {t('c.cancel')}
        </button>
      </FloatingBar>
      )}
    </>
  )
}
