// 왼쪽 목차
import { t } from '../i18n'
import { IconClose } from '../shared/icons'
import type { Structure } from '../shared/types'
import type { PdfHandle } from './pdf/panetypes'

export function TocNav({ toc, structure, goToSeg, pdfRef, setTocOpen }: {
  toc: Structure['toc']
  structure: Structure | null
  goToSeg: (seg: string) => void
  pdfRef: React.RefObject<PdfHandle | null>
  setTocOpen: (v: false) => void
}) {
  return (
    <nav className="toc" aria-label={t('rd.toc')}>
      <div className="toc-head">
        <span>{t('rd.toc')}</span>
        <button className="x" onClick={() => setTocOpen(false)} aria-label={t('rd.tocClose')} title={t('rd.tocClose')}>
          <IconClose />
        </button>
      </div>
      {toc.length ? (
        toc.map((t, i) => (
          <button
            key={i}
            className={'toc-item l' + Math.min(4, t.level)}
            onClick={() => {
              if (t.seg) goToSeg(t.seg)
              else pdfRef.current?.goToPage(t.page)
              // 700 이하에서 목차는 화면을 덮는 판: 고르면 닫아서 옮겨 간 자리를 보여 준다
              if (matchMedia('(max-width: 700px)').matches) setTocOpen(false)
            }}
            title={t.title}
          >
            <span>{t.title}</span>
            <span className="toc-page">{t.page}</span>
          </button>
        ))
      ) : (
        <div className="muted small pad">{structure ? t('rd.tocNone') : t('rd.analyzingShort')}</div>
      )}
    </nav>
  )
}
