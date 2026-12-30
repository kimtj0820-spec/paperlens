// AI 답에서 글을 고르면 뜨는 막대: 인용해 질문하기·복사
import { t } from '../../i18n'
import { copyText } from '../../shared/clipboard'
import type { AnswerQuote } from '../answerquote'
import { FloatingBar } from './FloatingBar'

export function QuoteBar({ quoteTool, quoteAnswer, flash, setQuoteTool }: {
  quoteTool: { quote: AnswerQuote; el: HTMLElement; anchor: DOMRect }
  quoteAnswer: (t: { quote: AnswerQuote; el: HTMLElement }) => void
  flash: (msg: string) => void
  setQuoteTool: (v: null) => void
}) {
  return (
    <FloatingBar anchor={quoteTool.anchor} width={150}>
      <button onMouseDown={(e) => e.preventDefault()} onClick={() => quoteAnswer(quoteTool)} title={t('rd.quoteAskTitle')}>
        {t('rd.ask')}
      </button>
      <button
        className="sub"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          copyText(quoteTool.quote.text).then((ok) => flash(t(ok ? 'rd.copied' : 'rd.copyFailed')))
          setQuoteTool(null)
        }}
      >
        {t('c.copy')}
      </button>
    </FloatingBar>
  )
}
