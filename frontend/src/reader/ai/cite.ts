// 근거 칩(쪽 번호 단추)의 미리보기: 보일 내용과, 마우스 아래의 칩을 미리보기 창에 넘기는 일
import { findSentence, sentenceRanges } from '../citeflash'
import type { HoverLink, PreviewContent } from '../linkpreview'
import type { SegLookup } from '../../shared/markdown'
import { t } from '../../i18n'

export type CiteTarget = { seg: string; quote: string }

/** 근거 칩에 마우스를 올려 두면 보이는 내용: 근거 문장(옮긴 글이 든 문장)을 칠하고 앞뒤 문장을 함께, 문장을 모르면 문단 */
export function citeContent(lookup: SegLookup | undefined, ct: CiteTarget): PreviewContent | null {
  const info = lookup?.(ct.seg)
  if (!info) return null
  const body = document.createElement('p')
  body.className = 'pl-link-pop-ref'
  const f = ct.quote ? findSentence(info.text, ct.quote) : null
  if (!f) body.textContent = info.text
  else {
    const sents = sentenceRanges(info.text)
    const from = sents[Math.max(0, f.index - 1)][0]
    const to = sents[Math.min(sents.length - 1, f.index + 1)][1]
    const mark = document.createElement('mark')
    mark.className = 'pl-link-pop-mark'
    mark.textContent = info.text.slice(f.range[0], f.range[1])
    body.append((from > 0 ? '… ' : '') + info.text.slice(from, f.range[0]), mark, info.text.slice(f.range[1], to) + (to < info.text.length ? ' …' : ''))
  }
  return { title: t('ai.citeTitle')(info.page), body }
}

/** 마우스 아래의 근거 칩(sel에 맞는 단추)을 미리보기 창에 넘길 링크로. AI 패널 답과 원문 위 카드 답이 함께 쓴다 */
export function citeLink(ev: MouseEvent, sel: string, go: (b: HTMLElement, t: CiteTarget) => void): HoverLink<CiteTarget> | null {
  const b = (ev.target as Element).closest?.(sel) as HTMLElement | null
  const seg = b?.dataset.seg
  if (!b || !seg) return null
  const t = { seg, quote: b.dataset.quote || '' }
  return { id: `c:${seg}:${t.quote}`, rect: () => b.getBoundingClientRect(), target: () => t, go: () => go(b, t) }
}
