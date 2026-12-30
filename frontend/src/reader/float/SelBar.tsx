// 고른 글 막대: 형광펜·메모·번역·쉽게 설명·질문하기·복사
import { trLang, t } from '../../i18n'
import { copyText } from '../../shared/clipboard'
import { scHint } from '../../shared/shortcuts'
import type { MarkColor, Paper, Selection } from '../../shared/types'
import type { PaintKind } from '../marks/marks'
import { FloatingBar } from './FloatingBar'
import { HlDots } from './HlDots'

export function SelBar({ selTool, hlColor, paper, highlight, memoFromSel, onTranslate, explainSel, onAsk, flash, setSelTool }: {
  selTool: { sel: Selection; anchor: DOMRect }
  hlColor: MarkColor
  paper: Paper
  highlight: (sel: Selection, color: MarkColor, kind: PaintKind) => void
  memoFromSel: (sel: Selection) => void
  onTranslate: () => void
  explainSel: (sel: Selection) => void
  onAsk: () => void
  flash: (msg: string) => void
  setSelTool: (v: null) => void
}) {
  return (
    <FloatingBar anchor={selTool.anchor}>
      {selTool.sel.at?.rects?.length || selTool.sel.at?.ko?.length ? <HlDots last={hlColor} onPick={(c, kind) => highlight(selTool.sel, c, kind)} /> : null}
      {selTool.sel.at ? (
        <button data-sc="sel-memo" onMouseDown={(e) => e.preventDefault()} onClick={() => memoFromSel(selTool.sel)} title={t('rd.selMemoTitle') + scHint('sel-memo')}>
          {t('rd.memo')}
        </button>
      ) : null}
      {selTool.sel.at ? <span className="fb-sep" /> : null}
      {!fromTranslation(selTool.sel) && paper?.translatable !== false ? (
        <button data-sc="sel-translate" title={t('rd.selTranslateTitle') + scHint('sel-translate')} onMouseDown={(e) => e.preventDefault()} onClick={onTranslate}>
          {t('rd.translate')}
        </button>
      ) : null}
      <button data-sc="sel-explain" title={t('rd.selExplainTitle') + scHint('sel-explain')} onMouseDown={(e) => e.preventDefault()} onClick={() => explainSel(selTool.sel)}>
        {t('rd.explain')}
      </button>
      <button
        data-sc="sel-ask"
        title={t('rd.selAskTitle') + scHint('sel-ask')}
        onMouseDown={(e) => e.preventDefault()}
        onClick={onAsk}
      >
        {t('rd.ask')}
      </button>
      <button
        className="sub"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          copyText(selTool.sel.text).then((ok) => flash(t(ok ? 'rd.copied' : 'rd.copyFailed')))
          setSelTool(null)
        }}
      >
        {t('c.copy')}
      </button>
    </FloatingBar>
  )
}

/** 번역 글에서 고른 것이면 '번역' 단추는 뺀다. 겹쳐 보기에서 고른 글은 출처가 늘 분명하지 않아 한국어 출력이면 한글 비율도 본다 */
function fromTranslation(sel: Selection) {
  return sel.source === 'translation' || !!sel.at?.ko?.length || (trLang() === 'ko' && mostlyKorean(sel.text))
}

function mostlyKorean(s: string) {
  const letters = s.replace(/[\s\d\p{P}\p{S}]/gu, '')
  if (!letters) return false
  const ko = (letters.match(/[\uAC00-\uD7A3\u3131-\u318E]/g) || []).length
  return ko / letters.length > 0.4
}
