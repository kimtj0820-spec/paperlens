// 원문 칸의 작은 도우미: 요소가 든 쪽, 화면 한 점의 글자 자리, 두 구간의 가장 가까운 점
export const pageOf = (el: Element | null) => el?.closest('.page[data-page-number]') as HTMLElement | null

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
