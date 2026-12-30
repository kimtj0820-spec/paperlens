// 칠한 형광펜·밑줄을 누르면 뜨는 막대: 색 바꾸기·메모·복사·삭제
import { t } from '../../i18n'
import { copyText } from '../../shared/clipboard'
import { scHint } from '../../shared/shortcuts'
import type { Mark, MarkColor } from '../../shared/types'
import { MARK_COLORS } from '../marks/marks'
import { FloatingBar } from './FloatingBar'

export function MarkBar({ markTool, marks, updateMark, setHlColor, memoForMark, flash, deleteMark, setMarkTool }: {
  markTool: { id: number; anchor: DOMRect }
  marks: Mark[]
  updateMark: (id: number, fields: Partial<Mark>) => void
  setHlColor: (c: MarkColor) => void
  memoForMark: (h: Mark) => void
  flash: (msg: string) => void
  deleteMark: (id: number) => void
  setMarkTool: (v: null) => void
}) {
  const m = marks.find((x) => x.id === markTool.id)
  if (!m) return null
  const ul = m.kind === 'ul'
  return (
    <FloatingBar anchor={markTool.anchor}>
      <span className="fb-dots" role="group" aria-label={t('rd.markColors')(ul)}>
        {MARK_COLORS.map(([c, n]) => (
          <button
            key={c}
            className={`${ul ? 'ul-dot' : 'hl-dot'} c-${c}${m.color === c ? ' on' : ''}`}
            data-sc={`mark-${c}`}
            title={t('rd.toColor')(n) + scHint(`mark-${c}`)}
            aria-label={t('rd.toColor')(n)}
            aria-pressed={m.color === c}
            onClick={() => {
              updateMark(m.id, { color: c })
              if (m.kind === 'hl') setHlColor(c)
              setMarkTool(null)
            }}
          />
        ))}
      </span>
      <button data-sc="mark-memo" onClick={() => memoForMark(m)} title={t('rd.markMemoTitle')(ul) + scHint('mark-memo')}>
        {t('rd.addMemo')}
      </button>
      <span className="fb-sep" />
      <button
        className="sub"
        data-sc="mark-copy"
        title={t('c.copy') + scHint('mark-copy')}
        onClick={() => {
          copyText(m.quote).then((ok) => flash(t(ok ? 'rd.copied' : 'rd.copyFailed')))
          setMarkTool(null)
        }}
      >
        {t('c.copy')}
      </button>
      <button className="sub" data-sc="mark-delete" title={t('c.delete') + scHint('mark-delete')} onClick={() => deleteMark(m.id)}>
        {t('c.delete')}
      </button>
    </FloatingBar>
  )
}
