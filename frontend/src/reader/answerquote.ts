// AI 답에서 고른 글을 인용해 다시 묻기(Claude 앱에서 답 일부를 골라 묻는 것과 같은 방식).
// 인용할 수 있는 답은 data-quote-msg(그 답의 대화 번호)를 단 요소다: AI 패널 질문 탭의 답, 원문 위 질문 카드의 답.
import { t } from '../i18n'

export type AnswerQuote ={ text: string; msg: number | null }

/** 인용 글 한도(서버도 4000자에서 자른다) */
export const QUOTE_MAX = 4000

/** 뺀 근거 칩 자리 표시(quoteTextOf가 넣고 tidyQuote가 지운다). 칩 바로 뒤가 문장 부호면 칩 앞 빈칸까지 지운다 */
export const CHIP_MARK = '\uE000'

/** 고른 글을 인용할 글로 다듬는다: 줄 안의 빈칸(뺀 근거 칩 자리 포함)을 하나로, 빈 줄은 하나까지, 앞뒤 빈칸을 빼고, 한도에서 자름 */
export function tidyQuote(raw: string, max = QUOTE_MAX): string {
  const s = raw
    .replace(/[ \t]*\ue000+[ \t]*(?=[.,;:!?)\]])/g, '')
    .replace(/\ue000/g, ' ')
    .replace(/\u00a0/g, ' ')
    .split('\n')
    .map((l) => l.replace(/[ \t\f\v]+/g, ' ').trim())
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  return s.length > max ? s.slice(0, max - 1).trimEnd() + '…' : s
}

/** 입력창 위·말풍선에 보이는 한 줄 인용 */
export function quotePreview(text: string, max = 160): string {
  const flat = text.replace(/\s+/g, ' ').trim()
  return flat.length > max ? flat.slice(0, max) + '…' : flat
}

/** 고른 범위의 글: 근거 칩(p.3)은 빼고, 수식은 KaTeX가 그린 글자 대신 TeX 원문($…$)으로 */
export function quoteTextOf(range: Range): string {
  const frag = range.cloneContents()
  frag.querySelectorAll('.cite').forEach((b) => b.replaceWith(CHIP_MARK))
  frag.querySelectorAll('.katex').forEach((k) => {
    const tex = k.querySelector('annotation[encoding="application/x-tex"]')?.textContent?.trim()
    if (tex) {
      const display = !!k.closest('.katex-display')
      k.replaceWith(display ? `\n$$${tex}$$\n` : `$${tex}$`)
    } else k.querySelector('.katex-mathml')?.remove() // 수식 일부만 고르면 그린 글자만 남긴다
  })
  // 문단·목록 사이는 줄을 바꾼다(textContent는 블록 사이를 붙여 버린다)
  frag.querySelectorAll('p, li, h1, h2, h3, h4, h5, h6, blockquote, pre, tr, br').forEach((b) => {
    if (b.tagName === 'BR') b.replaceWith('\n')
    else b.append('\n')
  })
  return tidyQuote(frag.textContent || '')
}

/** 지금 고른 글이 인용할 수 있는 답 안이면 {인용, 답 요소, 고른 글 끝의 네모} */
export function currentAnswerQuote(): { quote: AnswerQuote; el: HTMLElement; anchor: DOMRect } | null {
  const sel = window.getSelection()
  if (!sel || sel.isCollapsed || !sel.rangeCount) return null
  const range = sel.getRangeAt(0)
  // 고른 글이 답 하나 안에 있을 때만(여러 답에 걸치거나 답 밖이면 아님)
  const node = range.commonAncestorContainer
  const el = (node.nodeType === Node.ELEMENT_NODE ? (node as Element) : node.parentElement)?.closest('[data-quote-msg]') as HTMLElement | null
  if (!el) return null
  const text = quoteTextOf(range)
  if (!text) return null
  const msg = Number(el.dataset.quoteMsg)
  const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0)
  return { quote: { text, msg: msg > 0 ? msg : null }, el, anchor: rects[rects.length - 1] || range.getBoundingClientRect() }
}

/** 원문 위 질문 카드의 '이어서 질문하기' 칸 위에 인용을 붙인다(하나만: 새로 고르면 바꾼다). 칸에 글자 커서를 둔다 */
export function setCardQuote(card: HTMLElement, q: AnswerQuote) {
  card.querySelector(':scope > .pl-ask-quoted')?.remove()
  const box = document.createElement('div')
  box.className = 'pl-ask-quote pl-ask-quoted'
  box.innerHTML = `<span class="pl-ask-quoted-text"></span><button type="button" class="pl-ask-unquote" title="${t('aq.unquote')}" aria-label="${t('aq.unquote')}">×</button>`
  box.firstElementChild!.textContent = quotePreview(q.text) // 글은 textContent로(답의 글에 < 같은 글자가 있어도 그대로)
  box.dataset.text = box.title = q.text
  if (q.msg) box.dataset.msg = String(q.msg)
  card.insertBefore(box, card.querySelector(':scope > .pl-ask-more')) // 칸이 없으면 끝에
  ;(card.querySelector('.pl-ask-input') as HTMLTextAreaElement | null)?.focus()
}

/** 질문 카드에 붙은 인용(없으면 null) */
export function cardQuote(card: HTMLElement): AnswerQuote | null {
  const box = card.querySelector(':scope > .pl-ask-quoted') as HTMLElement | null
  if (!box?.dataset.text) return null
  const msg = Number(box.dataset.msg)
  return { text: box.dataset.text, msg: msg > 0 ? msg : null }
}

// ----- 인용한 답으로 옮겨 가기(말풍선의 인용을 누르면) -----

/** 인용 글이 답의 글 마디들(근거 칩·수식 빼고) 어디에 있는지. 빈칸은 무시하고 인용을 수식($…$) 밖 조각들로 나눠,
 *  가장 긴 조각으로 자리를 잡은 뒤 앞뒤 조각을 가까이 있을 때만 붙인다. 못 찾으면 null. 자리는 [마디 번호, 마디 안 자리] */
export function locateQuote(texts: string[], quote: string): { start: [number, number]; end: [number, number] } | null {
  const pos: [number, number][] = []
  let flat = ''
  texts.forEach((t, i) => {
    for (let o = 0; o < t.length; o++)
      if (!/\s/.test(t[o])) {
        pos.push([i, o])
        flat += t[o]
      }
  })
  const parts = quote
    .split(/\$\$?[^$]*\$\$?/)
    .map((s) => s.replace(/\s+/g, ''))
    .filter(Boolean)
  if (!parts.length) return null
  // 가장 긴 조각으로 자리를 잡는다('$\theta$와 …'의 '와'처럼 짧은 조각은 답의 다른 곳에도 있을 수 있다).
  // 긴 조각은 앞 30자로 찾고 뒤 30자로 끝을 정한다
  const k = parts.reduce((b, x, i) => (x.length > parts[b].length ? i : b), 0)
  const anchor = parts[k]
  const long = anchor.length > 60
  let start = flat.indexOf(long ? anchor.slice(0, 30) : anchor)
  if (start < 0) return null
  let end = start + anchor.length
  if (long) {
    const t = flat.indexOf(anchor.slice(-30), start)
    end = t >= 0 ? t + 30 : start + 30
  }
  // 앞뒤 조각은 수식 하나만큼 떨어진 가까운 곳에 있을 때만 붙인다(없으면 거기까지)
  const GAP = 40
  for (let i = k - 1; i >= 0; i--) {
    const at = start - parts[i].length
    const j = at < 0 ? -1 : flat.lastIndexOf(parts[i], at)
    if (j < 0 || start - (j + parts[i].length) > GAP) break
    start = j
  }
  for (let i = k + 1; i < parts.length; i++) {
    const j = flat.indexOf(parts[i], end)
    if (j < 0 || j - end > GAP) break
    end = j + parts[i].length
  }
  const [ei, eo] = pos[end - 1]
  return { start: pos[start], end: [ei, eo + 1] }
}

const HL_NAME = 'pl-answer-quote'
let hlTimer: any = null

/** scroller 안의 그 답으로 스크롤하고 인용한 부분을 잠깐 칠한다(칠하기를 못 하면 답을 깜박임) */
export function revealQuote(scroller: HTMLElement, answer: HTMLElement, quote: string) {
  const nodes: Text[] = []
  const w = document.createTreeWalker(answer, NodeFilter.SHOW_TEXT)
  for (let n = w.nextNode(); n; n = w.nextNode()) if (!n.parentElement?.closest('.cite, .katex')) nodes.push(n as Text)
  const loc = locateQuote(
    nodes.map((n) => n.data),
    quote,
  )
  let range: Range | null = null
  if (loc) {
    range = document.createRange()
    range.setStart(nodes[loc.start[0]], loc.start[1])
    range.setEnd(nodes[loc.end[0]], loc.end[1])
    // 인용이 수식으로 시작하거나 끝나면 바로 붙은 수식도 칠한다(수식 글자는 찾을 때 뺐다)
    const katexNear = (n: Node, side: 'previousSibling' | 'nextSibling') => {
      const sib = n[side]
      return sib instanceof Element && sib.classList.contains('katex') ? sib : sib instanceof Element ? sib.querySelector(':scope > .katex') : null
    }
    if (/^\s*\$/.test(quote) && loc.start[1] === 0) {
      const k = katexNear(nodes[loc.start[0]], 'previousSibling')
      if (k) range.setStartBefore(k)
    }
    if (/\$\s*$/.test(quote) && loc.end[1] >= nodes[loc.end[0]].data.trimEnd().length) {
      const k = katexNear(nodes[loc.end[0]], 'nextSibling')
      if (k) range.setEndAfter(k)
    }
  }
  const at = (range || answer).getBoundingClientRect()
  const sb = scroller.getBoundingClientRect()
  scroller.scrollTop += at.top - sb.top - Math.min(80, sb.height / 4)
  const H = (window as any).Highlight
  const reg = typeof CSS !== 'undefined' ? (CSS as any).highlights : null
  if (range && H && reg) {
    reg.set(HL_NAME, new H(range))
    clearTimeout(hlTimer)
    hlTimer = setTimeout(() => reg.delete(HL_NAME), 2800)
  } else flashEl(answer)
}

/** 돌아간 질문(말풍선)을 깜박인다 */
export function flashEl(el: Element | null | undefined) {
  if (!el) return
  el.classList.remove('flash')
  void (el as HTMLElement).offsetWidth
  el.classList.add('flash')
}
