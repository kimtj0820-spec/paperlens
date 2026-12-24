// 원문 위 질문 카드의 안쪽: 대화 그리기, 인용한 답으로 옮겨 갔다 돌아오기, 이어 묻기
import { cardQuote, flashEl, quotePreview, revealQuote } from '../answerquote'
import { askThread, isExplain, turnLabel } from '../marks/marks'
import { BACK_SVG, CLOSE_SVG } from '../../shared/icons'
import { hidePartialMarker, renderAnswer } from '../../shared/markdown'
import type { Mark, Message } from '../../shared/types'
import { t as tt } from '../../i18n' // t는 이 파일에서 지역 변수 이름으로 쓴다
import type { Props } from './panetypes'

/** 질문 표시의 대화(내 질문 말풍선 + AI 답)를 다시 그린다. 답이 오는 중에도 불리므로 바뀐 것이 없으면 그대로 두고, 읽던 스크롤은 지킨다 */
export function paintAsk(propsRef: React.RefObject<Props>, el: HTMLElement, m: Mark, folded: boolean) {
  const turns = askThread(m, propsRef.current.messages || [])
  const explain = isExplain(m)
  const hint = explain ? tt('pdf.explainHint')(m.quote ? quotePreview(m.quote, 200) : '') : tt('pdf.askHint')(turns.map((t) => turnLabel(t.q)).join('\n'))
  el.title = folded ? hint : ''
  const n = turns.length
  const title = el.querySelector('.pl-ask-title')
  if (title?.lastChild) title.lastChild.textContent = explain ? tt('pdf.explain') : tt('pdf.askN')(n)
  const body = el.querySelector(':scope > .pl-ask-body') as HTMLElement | null
  const key = JSON.stringify(turns.map((t) => [t.id, t.q, t.quote, t.quoteMsg, t.a?.id, t.a?.content, !!t.a?.streaming, t.a?.payload?.citations]))
  if (!body || body.dataset.key === key) return
  body.dataset.key = key
  const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const answer = (a: Message | null) =>
    // 근거 표시([[s12]]·[[c:1]])는 AI 패널처럼 쪽 칩으로(쓰는 중 덜 온 표시는 감춘다)
    // data-quote-msg: 답의 글을 골라 인용해 다시 물을 수 있다(answerquote.ts)
    a?.content ? `<div class="answer pl-ask-a"${a.id > 0 ? ` data-quote-msg="${a.id}"` : ''}>${renderAnswer(a.streaming ? hidePartialMarker(a.content) : a.content, a.payload?.citations || [], propsRef.current.segLookup)}</div>` :`<div class="pl-ask-a pending">${a?.streaming ? tt('pdf.writing') : tt('pdf.noAnswer')}</div>`
  const top = body.scrollTop
  const atEnd = top > 0 && top + body.clientHeight >= body.scrollHeight - 4
  // 인용한 답의 번호가 있으면 눌러서 그 답으로 옮겨 간다(onMemoClick → jumpToQuote)
  const quoted = (t: { quote?: string; quoteMsg?: number }) =>
    t.quote ? `<div class="pl-ask-q-quote"${t.quoteMsg ? ` data-quote-of="${t.quoteMsg}" title="${tt('ai.toQuoted')}"` : ''}>${esc(quotePreview(t.quote, 200))}</div>` : ''
  body.innerHTML = turns.map((t) => `<div class="pl-ask-q" data-msg="${t.id}" title="${tt('pdf.toPanelQ')}">${quoted(t)}${esc(turnLabel(t.q))}</div>${answer(t.a)}`).join('')
  body.scrollTop = atEnd ? body.scrollHeight : top
}

/** 카드 말풍선의 인용을 누르면: 그 답이 이 카드에 있으면 카드 안에서 그 답으로 옮겨 가 인용한 부분을 칠하고
 *  카드 아래에 '질문으로 돌아가기'를 띄운다. 이 카드에 없는 답(AI 패널에서 인용한 답)이면 AI 패널의 그 답으로 */
export const jumpToQuote = (propsRef: React.RefObject<Props>, el: HTMLElement, q: HTMLElement) => {
  const msg = Number(q.dataset.quoteOf)
  const qid = Number((q.closest('.pl-ask-q') as HTMLElement | null)?.dataset.msg)
  const body = el.querySelector(':scope > .pl-ask-body') as HTMLElement | null
  const ans = body?.querySelector(`.pl-ask-a[data-quote-msg="${msg}"]`) as HTMLElement | null
  if (!body || !ans) {
    if (msg) propsRef.current.onAskOpen?.(msg)
    return
  }
  const text = (propsRef.current.messages || []).find((m) => m.id === qid)?.payload?.answerQuote?.text || q.textContent || ''
  el.querySelector(':scope > .pl-ask-back')?.remove()
  const bar = document.createElement('div')
  bar.className = 'xref-back pl-ask-back'
  bar.dataset.top = String(body.scrollTop)
  bar.dataset.msg = String(qid)
  bar.innerHTML = `<button type="button" class="btn small pl-ask-back-go" title="${tt('ai.backTitle')}">${BACK_SVG}${tt('ai.back')}</button><button type="button" class="btn icon small pl-ask-back-x" title="${tt('c.close')}" aria-label="${tt('c.close')}">${CLOSE_SVG}</button>`
  el.insertBefore(bar, body.nextSibling)
  revealQuote(body, ans, text)
}
export const askGoBack = (el: HTMLElement) => {
  const bar = el.querySelector(':scope > .pl-ask-back') as HTMLElement | null
  const body = el.querySelector(':scope > .pl-ask-body') as HTMLElement | null
  if (!bar || !body) return
  body.scrollTop = Number(bar.dataset.top) || 0
  flashEl(body.querySelector(`.pl-ask-q[data-msg="${bar.dataset.msg}"]`))
  bar.remove()
}
/** 질문 카드 아래 칸의 질문을 보낸다(보냈으면 칸을 비우고 대화 끝으로) */
export const askMore = (propsRef: React.RefObject<Props>, memoById: (id: number) => Mark | null, el: HTMLElement) => {
  const ta = el.querySelector('.pl-ask-input') as HTMLTextAreaElement | null
  const m = memoById(Number(el.dataset.memo))
  const q = ta?.value.trim()
  if (!ta || !m || !q) return
  const ids = askThread(m, propsRef.current.messages || []).map((t) => t.id)
  if (!propsRef.current.onAskMore?.(m, q, ids, cardQuote(el))) return
  ta.value = ''
  el.querySelector(':scope > .pl-ask-quoted')?.remove()
  el.querySelector(':scope > .pl-ask-back')?.remove()
  const body = el.querySelector('.pl-ask-body') as HTMLElement | null
  if (body) requestAnimationFrame(() => (body.scrollTop = body.scrollHeight))
}
