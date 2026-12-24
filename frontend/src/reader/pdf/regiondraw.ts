// 원문 위에 네모를 그려 영역 고르기
import { pageOf } from './pagedom'
import type { Props } from './panetypes'

export function regionDraw(propsRef: React.RefObject<Props>) {
  // 영역 지정(수식·그림·표). 마우스와 손가락 모두(pointer 이벤트), 영역 모드에서는 손가락으로 끌어도 스크롤되지 않는다(CSS touch-action)
  let drag: { page: HTMLElement; x0: number; y0: number; box: HTMLDivElement } | null = null
  const onDown = (ev: MouseEvent) => {
    if (!propsRef.current.regionMode || ev.button !== 0 || drag) return
    const pageDiv = pageOf(ev.target as Element)
    if (!pageDiv) return
    ev.preventDefault()
    const box = document.createElement('div')
    box.className = 'pl-region-draft'
    document.body.appendChild(box)
    drag = { page: pageDiv, x0: ev.clientX, y0: ev.clientY, box }
    updateBox(ev)
  }
  const updateBox = (ev: MouseEvent) => {
    if (!drag) return
    const pr = drag.page.getBoundingClientRect()
    const x = Math.max(pr.left, Math.min(pr.right, ev.clientX))
    const y = Math.max(pr.top, Math.min(pr.bottom, ev.clientY))
    const l = Math.min(drag.x0, x), t = Math.min(drag.y0, y)
    Object.assign(drag.box.style, { left: `${l}px`, top: `${t}px`, width: `${Math.abs(x - drag.x0)}px`, height: `${Math.abs(y - drag.y0)}px` })
  }
  const onMove = (ev: MouseEvent) => {
    if (drag) updateBox(ev)
  }
  const onUp = () => {
    if (!drag) return
    const d = drag
    drag = null
    const br = d.box.getBoundingClientRect()
    d.box.remove()
    if (br.width < 8 || br.height < 8) return
    const pr = d.page.getBoundingClientRect()
    const page = Number(d.page.dataset.pageNumber)
    const bbox: [number, number, number, number] = [
      (br.left - pr.left) / pr.width,
      (br.top - pr.top) / pr.height,
      (br.right - pr.left) / pr.width,
      (br.bottom - pr.top) / pr.height,
    ]
    propsRef.current.onRegion({ page, bbox }, br)
  }
  const onCancel = () => {
    drag?.box.remove()
    drag = null
  }
  return { onDown, onMove, onUp, onCancel }
}
