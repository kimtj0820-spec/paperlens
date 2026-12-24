// 원문의 그림·표·식을 누르면 뜨는 막대: 메모·노트에 넣기·쉽게 설명·질문하기
import { t } from '../../i18n'
import { scHint } from '../../shared/shortcuts'
import type { NoteFig, Structure } from '../../shared/types'
import { noteFigure, type FigureHit } from '../pdf/figmenu'
import { FloatingBar } from './FloatingBar'

export function FigBar({ figTool, structure, figureMemo, addToNote, figureExplain, figureQuestion, setFigTool }: {
  figTool: { hit: FigureHit; anchor: DOMRect; box: DOMRect }
  structure: Structure | null
  figureMemo: (hit: FigureHit) => void
  addToNote: (fig: NoteFig) => void
  figureExplain: (hit: FigureHit) => void
  figureQuestion: (hit: FigureHit, anchor: DOMRect) => void
  setFigTool: (v: null) => void
}) {
  return (
    <>
      <div className="region-mark" style={{ left: figTool.box.left, top: figTool.box.top, width: figTool.box.width, height: figTool.box.height }} />
      <FloatingBar anchor={figTool.anchor} width={figTool.hit.type === 'eq' ? 230 : 330}>
        <button data-sc="tool-memo" onClick={() => figureMemo(figTool.hit)} title={t('rd.figMemoTitle')(figTool.hit.type) + scHint('tool-memo')}>
          {t('rd.memo')}
        </button>
        {figTool.hit.type !== 'eq' && structure ? (
          <button
            onClick={() => {
              setFigTool(null)
              addToNote(noteFigure(structure, figTool.hit))
            }}
            data-sc="tool-note"
            title={t('rd.figNoteTitle')(figTool.hit.type) + scHint('tool-note')}
          >
            {t('rd.addToNote')}
          </button>
        ) : null}
        <span className="fb-sep" />
        <button data-sc="tool-explain" onClick={() => figureExplain(figTool.hit)} title={(figTool.hit.type === 'eq' ? t('rd.eqExplainTitle') : t('rd.figExplainTitle')) + scHint('tool-explain')}>
          {t('rd.explain')}
        </button>
        <button data-sc="tool-ask" onClick={() => figureQuestion(figTool.hit, figTool.anchor)} title={(figTool.hit.type === 'eq' ? t('rd.eqAskTitle') : t('rd.figAskTitle')) + scHint('tool-ask')}>
          {t('rd.ask')}
        </button>
      </FloatingBar>
    </>
  )
}
