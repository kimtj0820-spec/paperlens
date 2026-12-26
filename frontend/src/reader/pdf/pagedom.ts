// 원문 칸의 작은 도우미: 요소가 든 쪽, 화면 한 점의 글자 자리, 두 구간의 가장 가까운 점
export const pageOf = (el: Element | null) => el?.closest('.page[data-page-number]') as HTMLElement | null

/** 글자 층의 언어: PDF에 적힌 것(pdf.js가 .pdfViewer에 넣는다), 없으면 'en'.
 *  pdf.js는 언어 없는 캔버스로 글자 폭을 재는데, 화면의 글자가 <html lang="ko">를 물려받으면 serif·sans-serif가 다른 글꼴이 되어 자리가 밀린다(lang=""도 같다) */
export const textLayerLang = (pdfLang: string) => pdfLang || 'en'

/** 쪽에서 지금 칸에 보이는 가로 구간(쪽 왼쪽 끝에서 px, 좌우에 틈). 쪽이 칸보다 넓지 않으면 null */
export const seenSpan = (page: { left: number; width: number }, pane: { left: number; width: number }, gap = 8): [number, number] | null =>
  page.width <= pane.width ? null : [Math.ceil(pane.left + gap - page.left), Math.floor(pane.left + pane.width - gap - page.left)]

export type Caret = { node: Node; offset: number }
export const caretAt = (x: number, y: number): Caret | null => {
  const d = document as any
  const r = d.caretRangeFromPoint?.(x, y) as Range | null
  if (r) return { node: r.startContainer, offset: r.startOffset }
  const p = d.caretPositionFromPoint?.(x, y)
  return p ? { node: p.offsetNode, offset: p.offset } : null
}

/** 두 구간 [a0, a1]·[b0, b1]에서 서로 가장 가까운 두 점(겹치면 둘 다 겹친 곳의 가운데) */
export const nearest = (a0: number, a1: number, b0: number, b1: number): [number, number] => {
  const lo = Math.max(a0, b0)
  const hi = Math.min(a1, b1)
  if (lo <= hi) return [(lo + hi) / 2, (lo + hi) / 2]
  return a1 < b0 ? [a1, b0] : [a0, b1]
}
