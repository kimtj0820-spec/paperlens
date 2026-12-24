// 두 손가락으로 확대·축소(손을 뗀 뒤의 자리 셈은 pinch.ts)
import type { PDFViewer } from 'pdfjs-dist/legacy/web/pdf_viewer.mjs'
import { pinchSpot } from './pinch'

/** onCancel: 그리던 영역을 그만두기. 돌려주는 것은 touchstart를 듣는 함수 */
export function pinchZoom(container: HTMLElement, viewerRef: React.RefObject<HTMLDivElement | null>, pdfViewer: React.RefObject<PDFViewer | null>, onCancel: () => void) {
  // 두 손가락으로 확대·축소(아이폰·아이패드): 브라우저가 화면 전체를 키우지 않게 막는다.
  // 움직이는 동안에는 쪽들을 그림처럼 늘이기만 하고(CSS transform) 손을 떼면 한 번만 pdf.js 배율을 바꿔 다시 그린다.
  // 움직일 때마다 배율을 바꾸면 모든 쪽·글자 층·번역 상자를 매번 다시 배치해야 해서 아이패드에서 뚝뚝 끊긴다.
  const spread = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY)
  const makePinch = (t: TouchList) => {
    const pv = pdfViewer.current
    const v = viewerRef.current
    if (!pv?.pagesCount || !v) return null
    const x0 = (t[0].clientX + t[1].clientX) / 2
    const y0 = (t[0].clientY + t[1].clientY) / 2
    const cr = container.getBoundingClientRect()
    const ct = cr.top + container.clientTop
    let page: HTMLElement | null = null
    let best = Infinity
    let sumAll = 0
    let maxW = 0
    let sumAbove = 0
    let pageTop = 0
    for (let i = 0; i < pv.pagesCount; i++) {
      const div = pv.getPageView(i)?.div as HTMLElement | undefined
      if (!div) continue
      const r = div.getBoundingClientRect()
      const dist = Math.max(r.top - y0, 0, y0 - r.bottom)
      if (dist < best) {
        best = dist
        page = div
        sumAbove = sumAll
        pageTop = r.top - ct + container.scrollTop
      }
      sumAll += r.height
      maxW = Math.max(maxW, r.width)
    }
    if (!page) return null
    const pr = page.getBoundingClientRect()
    const vr = v.getBoundingClientRect()
    return {
      d0: spread(t),
      x0,
      y0,
      vl: vr.left, // 시작할 때 쪽들(.pdfViewer)의 화면 위치와 스크롤
      vt: vr.top,
      sl: container.scrollLeft,
      st: container.scrollTop,
      scale0: pv.currentScale,
      page, // 손가락 가운데가 놓인 쪽. 아래 값들은 pinchSpot(PinchGeo)에 쓴다
      fx: (x0 - pr.left) / pr.width,
      fy: (y0 - pr.top) / pr.height,
      cl: cr.left + container.clientLeft,
      ct,
      cw: container.clientWidth,
      ch: container.clientHeight,
      pw: pr.width,
      ph: pr.height,
      maxW,
      sumAbove,
      fixedAbove: pageTop - sumAbove,
      sumAll,
      fixedAll: container.scrollHeight - sumAll,
      s: 1,
      ax: x0, // 그 자리가 지금 보이는 화면 위치
      ay: y0,
      hold: document.createElement('div'),
      targets: Array.from(t, (x) => x.target as HTMLElement),
    }
  }
  let pinch: ReturnType<typeof makePinch> = null
  const startPinch = (t: TouchList) => {
    pinch = makePinch(t)
    if (!pinch) return
    // 줄여 보이면 스크롤할 수 있는 넓이도 줄어 브라우저가 스크롤 위치를 당긴다. 손을 뗄 때까지 처음 넓이를 붙잡아 둔다.
    Object.assign(pinch.hold.style, { position: 'absolute', left: '0', top: '0', width: `${container.scrollWidth}px`, height: `${container.scrollHeight}px`, visibility: 'hidden', pointerEvents: 'none' })
    container.appendChild(pinch.hold)
    viewerRef.current!.classList.add('pinching')
    viewerRef.current!.style.transformOrigin = '0 0'
    // 손가락이 닿은 요소에서 직접 듣는다. 확대 뒤 번역 상자를 다시 그리면 그 요소가 지워지고,
    // 지워진 요소의 터치 신호는 PDF 칸까지 올라오지 않아 확대가 멈춘 채로 남는다.
    for (const el of pinch.targets) {
      el.addEventListener('touchmove', onTouchMove, { passive: false })
      el.addEventListener('touchend', onTouchEnd)
      el.addEventListener('touchcancel', onTouchEnd)
    }
  }
  const movePinch = (t: TouchList) => {
    const p = pinch!
    const raw = spread(t) / p.d0
    // 두 손가락으로 끌기만 할 때 배율이 조금씩 바뀌지 않도록 2%까지는 그대로 둔다(넘으면 끊김 없이 이어진다)
    const k = raw > 1.02 ? raw / 1.02 : raw < 1 / 1.02 ? raw * 1.02 : 1
    const s = Math.min(25 / p.scale0, Math.max(0.1 / p.scale0, k))
    p.s = s
    ;[p.ax, p.ay] = pinchSpot(p, s, (t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2)
    const vl = p.vl + p.sl - container.scrollLeft
    const vt = p.vt + p.st - container.scrollTop
    viewerRef.current!.style.transform = `translate(${p.ax - vl - s * (p.x0 - p.vl)}px, ${p.ay - vt - s * (p.y0 - p.vt)}px) scale(${s})`
  }
  const endPinch = () => {
    const p = pinch
    pinch = null
    if (!p) return
    for (const el of p.targets) {
      el.removeEventListener('touchmove', onTouchMove)
      el.removeEventListener('touchend', onTouchEnd)
      el.removeEventListener('touchcancel', onTouchEnd)
    }
    p.hold.remove()
    const v = viewerRef.current!
    v.classList.remove('pinching')
    v.style.transform = ''
    v.style.transformOrigin = ''
    const pv = pdfViewer.current
    if (!pv) return
    if (p.s !== 1) pv.updateScale({ scaleFactor: p.s })
    // 늘여 보이던 그대로의 자리에 놓는다
    const r = p.page.getBoundingClientRect()
    container.scrollLeft += r.left + p.fx * r.width - p.ax
    container.scrollTop += r.top + p.fy * r.height - p.ay
  }
  const onTouchStart = (ev: TouchEvent) => {
    if (pinch) endPinch()
    if (ev.touches.length !== 2) return
    onCancel() // 영역을 그리다가 두 손가락이 되면 그리기를 그만둔다
    startPinch(ev.touches)
  }
  const onTouchMove = (ev: TouchEvent) => {
    if (!pinch || ev.touches.length !== 2) return
    ev.preventDefault()
    movePinch(ev.touches)
  }
  const onTouchEnd = (ev: TouchEvent) => {
    if (ev.touches.length < 2) endPinch()
  }
  return onTouchStart
}
