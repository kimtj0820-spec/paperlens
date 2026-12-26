// '읽던 곳으로'를 띄울 자리(BackBar.tsx). 기준은 옮겨 간 곳: 근거 문장, 그림·표와 캡션, 식·참고문헌 항목, 못 찾으면 문단.
// 화면에서 재는 일은 칸마다(원문 칸은 PdfPane.backSpot, 번역 칸은 textSpot), 자리를 고르는 셈은 placeBack
import type { Structure } from '../shared/types'
import { firstRun, translatedRects } from './citeflash'
import { capLabel, figureBox } from './linkpreview'
import type { XrefTarget } from './xref'

export type Box = { left: number; top: number; right: number; bottom: number }
/** 옮겨 간 곳. box: 원문 쪽(page)에서의 영역(pt), pane: 대조에서 어느 칸 옆에 띄울지 */
export type BackTo = { seg: string; view?: string; page: number; box: number[]; pane: 'pdf' | 'text'; quote?: string }
/** 화면에서 잰 것. exact가 false면 아직 그려지지 않아 문장 대신 문단으로 쟀다(곧 다시 잰다) */
export type BackSpot = { target: Box; blocks: Box[]; pane: Box; exact: boolean }

const GAP = 8 // 기준과의 틈

/** 옮겨 간 곳의 원문 영역(pt). fig: 그림·표 참조로 옮겨 갔다(캡션이 본문으로 잡힌 논문도 그림까지) */
export function targetBox(st: Structure | null, t: XrefTarget & { fig?: boolean }): number[] {
  if (t.box) return t.box
  if (st && (t.fig || st.segments.find((s) => s.id === t.seg)?.kind === 'caption')) {
    const label = capLabel(st, t.seg)
    const f = label && figureBox(st, t.seg, label.type)
    if (f?.page === t.page) return f.box
  }
  const own = (st?.blocks || []).filter((b) => b.seg === t.seg && b.page === t.page)
  const b = own.find((x) => x.bbox[1] - 2 <= t.y + 8 && x.bbox[3] >= t.y + 8) || own[0]
  if (!b) return [t.x || 0, t.y, (t.x || 0) + 1, t.y + 12]
  // 줄마다 블록이 나뉜 식은 합친다
  if (b.kind === 'formula') return [Math.min(...own.map((x) => x.bbox[0])), Math.min(...own.map((x) => x.bbox[1])), Math.max(...own.map((x) => x.bbox[2])), Math.max(...own.map((x) => x.bbox[3]))]
  return [b.bbox[0], Math.max(t.y, b.bbox[1]), b.bbox[2], Math.min(t.y1 ?? Infinity, b.bbox[3])]
}

const union = (a: Box, b: Box): Box => ({ left: Math.min(a.left, b.left), top: Math.min(a.top, b.top), right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom) })

/** 번역 칸(scroller)에서 잰다. src: 근거 문단의 원문 글(짝인 번역 문장을 찾는다) */
export function textSpot(scroller: HTMLElement, to: BackTo, src: string): BackSpot | null {
  const at = (seg?: string) => {
    const e = seg ? scroller.querySelector(`[data-seg="${seg}"]`) : null
    return e?.closest('details:not([open])') || e // 참고문헌 묶음이 접혀 있으면 묶음으로
  }
  const el = at(to.seg)
  // 그림·표는 캡션과 함께(그림은 캡션 위 view, 표나 캡션이 위에 오는 그림은 바로 다음 문단)
  const segs = [...scroller.querySelectorAll('.tp-seg')]
  const next = el?.matches('.k-caption') && !to.view ? segs[segs.indexOf(el) + 1] : null
  const els = [el, at(to.view), next?.matches('.k-table, .k-figure') ? next : null].filter((e) => !!e)
  if (!els.length) return null
  const ko = to.quote ? el?.querySelector('.tp-ko') : null
  const r = scroller.getBoundingClientRect()
  return {
    target: (ko && firstRun(translatedRects([ko], src, to.quote!)?.[0] || [])) || els.map((e): Box => e.getBoundingClientRect()).reduce(union),
    blocks: [...scroller.querySelectorAll('.tp-seg, [open] .tp-ref, .tp-refs > summary')].map((e) => e.getBoundingClientRect()).filter((b) => b.height && b.bottom > r.top && b.top < r.bottom),
    pane: { left: r.left, top: r.top, right: r.left + scroller.clientWidth, bottom: r.bottom },
    exact: true,
  }
}

/** 번역 칸(scroller)의 지금 자리: 화면 위에서 60px 내려온 줄에 걸친 문단과, 그 문단 위끝에서 화면 위끝까지(문단 높이에 대한 비율).
 *  scrollToSeg에 넣으면 그 자리로 돌아온다 */
export function textView(scroller: HTMLElement): { seg: string; at: number } | null {
  const els = [...scroller.querySelectorAll<HTMLElement>('.tp-seg, [open] .tp-ref')]
  const el = els.find((e) => e.offsetTop + e.offsetHeight > scroller.scrollTop + 60) || els.at(-1)
  return el ? { seg: el.dataset.seg!, at: (scroller.scrollTop - el.offsetTop) / Math.max(1, el.offsetHeight) } : null
}

const overlap = (a: Box, b: Box) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top))

/** 단추(w×h)의 왼쪽 위 자리: 기준의 바로 아래 → 옆(오른쪽, 왼쪽) → 바로 위 가운데 칸 안에 들어오면서 글·그림을 가장 적게 가리는 곳(같으면 앞의 것).
 *  기준 자체를 가리는 자리는 다른 곳이 없을 때만. 기준이 칸 밖이면 그쪽 칸 가장자리. pane은 단추를 둘 수 있는 자리(여백·도구막대를 뺀 것) */
export function placeBack(target: Box, blocks: Box[], pane: Box, { w, h }: { w: number; h: number }): { x: number; y: number } {
  const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(v, hi))
  const maxY = pane.bottom - h
  const below = target.bottom + GAP
  const above = target.top - GAP - h
  // 옆: 기준보다 단추가 크면 가운데, 아니면 기준의 위아래 끝 사이에서 보이는 곳
  const th = target.bottom - target.top
  const [side0, side1] = h >= th ? [target.top + (th - h) / 2, target.top + (th - h) / 2] : [target.top, target.bottom - h]
  let best = { x: clamp(target.left, pane.left, pane.right - w), y: clamp(below, pane.top, maxY) }
  let least = Infinity
  for (const [x0, y0, y1] of [
    [target.left, below, below],
    [target.right + GAP, side0, side1],
    [target.left - GAP - w, side0, side1],
    [target.left, above, above],
  ]) {
    const want = clamp(pane.top, y0, y1)
    const y = clamp(want, pane.top, maxY)
    if (Math.abs(y - want) > GAP) continue // 칸 밖(틈만큼은 다가붙어도 된다)
    const x = clamp(x0, pane.left, pane.right - w)
    const me = { left: x, top: y, right: x + w, bottom: y + h }
    const cost = overlap(me, target) * 1000 + blocks.reduce((n, b) => n + overlap(me, b), 0)
    if (cost < least - 1) {
      least = cost
      best = { x, y }
    }
  }
  return best
}
