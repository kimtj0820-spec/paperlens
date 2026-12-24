// 겹쳐 보기의 번역 상자에서 글을 끌어 고르기와 복사
import { caretAt, type Caret } from './pagedom'
import type { Props } from './panetypes'

export function trSelect(container: HTMLElement, propsRef: React.RefObject<Props>) {
  // 겹쳐 보기의 번역 상자에서 고른 글: 상자 안의 글만 문단 사이에 줄바꿈을 넣어 모은다
  // (DOM 순서로는 상자 사이에 다음 쪽의 숨은 원문 글자 층이 끼어 있어 그대로 쓰면 원문이 섞인다)
  const overlayText = (sel: globalThis.Selection): string | null => {
    if (!sel.rangeCount) return null
    const range = sel.getRangeAt(0)
    const inTr = (n: Node | null) => !!(n && (n.nodeType === 3 ? n.parentElement : (n as Element))?.closest?.('.pl-tr'))
    if (!inTr(range.startContainer) && !inTr(range.endContainer)) return null
    const parts: string[] = []
    container.querySelectorAll('.pl-tr-text').forEach((t) => {
      if (!range.intersectsNode(t)) return
      const r = document.createRange()
      r.selectNodeContents(t)
      if (range.compareBoundaryPoints(Range.START_TO_START, r) > 0) r.setStart(range.startContainer, range.startOffset)
      if (range.compareBoundaryPoints(Range.END_TO_END, r) < 0) r.setEnd(range.endContainer, range.endOffset)
      const s = r.toString().trim()
      if (s) parts.push(s)
    })
    return parts.join('\n')
  }
  const onCopy = (ev: ClipboardEvent) => {
    const sel = window.getSelection()
    const t = sel && overlayText(sel)
    if (!t || !ev.clipboardData) return
    ev.clipboardData.setData('text/plain', t)
    ev.preventDefault()
  }

  // 번역 상자에서 시작한 끌기 선택은 직접 처리한다. 브라우저에 맡기면 마우스가 상자 밖(문단 사이, 원문 수식 위 등)에
  // 있을 때 선택 끝이 그 쪽의 첫 상자로 튀거나 숨은 원문 글자로 번진다. 마우스가 상자 밖이면 가장 가까운 상자까지만 고른다.
  let trDrag: { anchor: Caret; x: number; y: number; raf: number } | null = null
  const nearestText = (x: number, y: number): Element | null => {
    let best: Element | null = null
    let bestD = Infinity
    container.querySelectorAll('.pl-tr:not(.reveal) .pl-tr-text').forEach((t) => {
      const r = t.getBoundingClientRect()
      if (!r.width || !r.height) return
      const dx = Math.max(r.left - x, 0, x - r.right)
      const dy = Math.max(r.top - y, 0, y - r.bottom)
      const dd = dx * dx + dy * dy
      if (dd < bestD) {
        bestD = dd
        best = t
      }
    })
    return best
  }
  const focusAt = (x: number, y: number): Caret | null => {
    const under = document.elementFromPoint(x, y)
    let t = under?.closest('.pl-tr-text') || null
    let px = x
    let py = y
    if (!t || t.closest('.pl-tr.reveal')) {
      t = nearestText(x, y)
      if (!t) return null
      const r = t.getBoundingClientRect()
      px = Math.min(Math.max(x, r.left + 1), r.right - 1)
      py = Math.min(Math.max(y, r.top + 1), r.bottom - 1)
    }
    const c = caretAt(px, py)
    return c && t.contains(c.node) ? c : null
  }
  const updateTrSelection = () => {
    if (!trDrag) return
    const f = focusAt(trDrag.x, trDrag.y)
    if (f) window.getSelection()?.setBaseAndExtent(trDrag.anchor.node, trDrag.anchor.offset, f.node, f.offset)
  }
  // 끌면서 칸의 위·아래 끝에 다가가면 저절로 스크롤
  const autoScroll = () => {
    if (!trDrag) return
    trDrag.raf = 0
    const cr = container.getBoundingClientRect()
    const EDGE = 28
    let dy = 0
    if (trDrag.y < cr.top + EDGE) dy = -Math.ceil((cr.top + EDGE - trDrag.y) / 2)
    else if (trDrag.y > cr.bottom - EDGE) dy = Math.ceil((trDrag.y - (cr.bottom - EDGE)) / 2)
    if (!dy) return
    container.scrollTop += Math.max(-40, Math.min(40, dy))
    updateTrSelection()
    trDrag.raf = requestAnimationFrame(autoScroll)
  }
  const onTrDown = (ev: MouseEvent) => {
    if (ev.button !== 0 || ev.detail > 1 || ev.shiftKey || propsRef.current.regionMode) return
    const t = (ev.target as Element).closest?.('.pl-tr-text')
    if (!t || t.closest('.pl-tr.reveal')) return
    container.classList.add('tr-selecting')
    const a = caretAt(ev.clientX, ev.clientY)
    if (!a || !t.contains(a.node)) {
      container.classList.remove('tr-selecting')
      return
    }
    ev.preventDefault()
    window.getSelection()?.collapse(a.node, a.offset)
    trDrag = { anchor: a, x: ev.clientX, y: ev.clientY, raf: 0 }
  }
  const onTrMove = (ev: MouseEvent) => {
    if (!trDrag) return
    if (!(ev.buttons & 1)) {
      endTrDrag()
      return
    }
    trDrag.x = ev.clientX
    trDrag.y = ev.clientY
    updateTrSelection()
    if (!trDrag.raf) trDrag.raf = requestAnimationFrame(autoScroll)
  }
  const endTrDrag = () => {
    if (trDrag?.raf) cancelAnimationFrame(trDrag.raf)
    trDrag = null
    setTimeout(() => container.classList.remove('tr-selecting'), 0)
  }
  const onTrUp = () => {
    if (trDrag) endTrDrag()
  }
  return { overlayText, onCopy, onTrDown, onTrMove, onTrUp }
}
