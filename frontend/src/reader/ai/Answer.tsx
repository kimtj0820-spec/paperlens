// AI 답 하나: 마크다운과 근거 칩(요약 탭·질문 탭이 함께 쓴다)
import { useEffect, useMemo, useRef } from 'react'
import { attachLinkPreview } from '../linkpreview'
import { renderAnswer, type SegLookup } from '../../shared/markdown'
import { useLang } from '../../i18n'
import { citeContent, citeLink, type CiteTarget } from './cite'

/** msg: 이 답의 대화 번호. 주면 답의 글을 골라 인용해 다시 물을 수 있다(data-quote-msg, answerquote.ts) */
export function Answer({ md, citations, onCite, lookup, msg }: { md: string; citations: any[]; onCite: (seg: string, quote?: string) => void; lookup?: SegLookup; msg?: number }) {
  const lang = useLang() // 근거 칩의 aria-label·'논문 밖 정보' 이름표가 화면 언어를 따르게
  const html = useMemo(() => renderAnswer(md, citations, lookup), [md, citations, lookup, lang])
  const ref = useRef<HTMLDivElement>(null)
  const latest = useRef({ lookup, onCite })
  latest.current = { lookup, onCite }
  // 근거 칩에 마우스를 올려 두면 링크 미리보기와 같은 창으로 근거 문장을 보여 준다
  useEffect(() => {
    const ctl = attachLinkPreview<CiteTarget>(
      ref.current!,
      (ev) => citeLink(ev, 'button.cite', (_, t) => latest.current.onCite(t.seg, t.quote || undefined)),
      async (t) => citeContent(latest.current.lookup, t),
    )
    return ctl.destroy
  }, [])
  return (
    <div
      ref={ref}
      className="answer"
      data-quote-msg={msg}
      dangerouslySetInnerHTML={{ __html: html }}
      onClick={(e) => {
        const b = (e.target as HTMLElement).closest('.cite') as HTMLElement | null
        if (b?.dataset.seg) onCite(b.dataset.seg, b.dataset.quote || undefined)
      }}
    />
  )
}
