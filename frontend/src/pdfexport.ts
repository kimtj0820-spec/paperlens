// 번역본 PDF 내보내기: 겹쳐 보기를 화면 밖에서 쪽마다 그려, 덮개 상자·글자 하나하나·글 속 수식 그림의 자리(pt)를 모은다.
// 서버(pdf_export.py)는 원문 PDF의 같은 자리에 같은 글꼴로 글자를 놓으므로 줄 나눔·글자 간격이 화면과 같다.
// '원문'으로 바꿔 둔 문단은 빠진다(원문 그대로 남는다).
import type { OverlayEngine } from './overlay'

type Run = { f: string; b: number; i: number; s: number; c: number[]; y: number; g: string[]; x: number[] }
export type ExportPage = { page: number; covers: number[][]; imgs: { r: number[]; p: number; clip: number[] }[]; runs: Run[] }

const SF = 2 // 화면 밖에서 그릴 배율(1pt = 2px). 지금 화면의 확대 비율과 상관없이 같은 결과가 나오도록 정해 둔다

export async function collectOverlayPdf(engine: OverlayEngine, onProgress?: (done: number, total: number) => void): Promise<ExportPage[]> {
  const s = engine.structure
  if (!s) return []
  await (document as any).fonts?.ready
  const host = document.createElement('div')
  host.className = 'pl-export'
  host.style.setProperty('--total-scale-factor', String(SF))
  document.body.appendChild(host)
  const ratios = new Map<string, number>()
  const out: ExportPage[] = []
  try {
    for (let n = 1; n <= s.pages.length; n++) {
      const dims = s.pages[n - 1]
      const pageDiv = document.createElement('div')
      pageDiv.style.cssText = `position:relative;width:${dims.w * SF}px;height:${dims.h * SF}px`
      const layer = document.createElement('div')
      layer.className = 'pl-tr-layer'
      pageDiv.appendChild(layer)
      host.appendChild(pageDiv)
      engine.render(layer, n, SF, false, true)
      const item = readPage(layer, pageDiv.getBoundingClientRect(), n, engine.font, ratios, host)
      if (item.covers.length) out.push(item)
      pageDiv.remove()
      onProgress?.(n, s.pages.length)
      await new Promise((r) => setTimeout(r)) // 쪽마다 한 번 쉬어 화면이 멈추지 않게
    }
  } finally {
    host.remove()
  }
  return out
}

function readPage(layer: HTMLElement, o: DOMRect, page: number, font: string, ratios: Map<string, number>, host: HTMLElement): ExportPage {
  const pt = (v: number) => Math.round((v / SF) * 100) / 100
  const rect = (r: DOMRect) => [pt(r.left - o.left), pt(r.top - o.top), pt(r.right - o.left), pt(r.bottom - o.top)]
  const item: ExportPage = { page, covers: [], imgs: [], runs: [] }
  const range = document.createRange()
  layer.querySelectorAll<HTMLElement>('.pl-tr').forEach((box) => {
    const br = box.getBoundingClientRect()
    item.covers.push(rect(br))
    box.querySelectorAll<HTMLElement>('.mxw[data-src]').forEach((w) => {
      const q = new URL(w.dataset.src!, location.href).searchParams
      item.imgs.push({ r: rect(w.getBoundingClientRect()), p: Number(q.get('page')), clip: ['x0', 'y0', 'x1', 'y1'].map((k) => Number(q.get(k))) })
    })
    // 넘쳐서 상자 밖으로 나간 글자는 화면에서도 잘려 보이지 않는다
    const clipBottom = box.classList.contains('overflow') ? br.bottom : Infinity
    const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
      const el = node.parentElement
      if (!el || el.closest('.mxt, .pl-tr-chip')) continue // 복사용으로 숨겨 둔 수식 글자
      const st = getComputedStyle(el)
      const base = {
        f: el.closest('.mx') ? 'math' : font,
        b: parseInt(st.fontWeight) >= 600 ? 1 : 0,
        i: st.fontStyle === 'normal' ? 0 : 1,
        s: pt(parseFloat(st.fontSize)),
        c: (st.color.match(/[\d.]+/g) || []).slice(0, 3).map(Number),
      }
      const ratio = baselineRatio(st, ratios, host)
      let run: Run | null = null
      let top = NaN
      // 글자 하나(받침 기호가 붙은 글자는 한 덩어리)씩 자리를 잰다
      for (const m of node.data.matchAll(/\P{M}\p{M}*/gu)) {
        range.setStart(node, m.index!)
        range.setEnd(node, m.index! + m[0].length)
        const r = range.getBoundingClientRect()
        // 줄 끝에서 접힌 빈칸처럼 그려지지 않은 글자, 넘쳐서 잘린 글자는 뺀다
        if (!r.width || r.top >= clipBottom) continue
        if (!run || Math.abs(r.top - top) > 0.5) {
          top = r.top
          run = { ...base, y: pt(r.top - o.top + ratio * r.height), g: [], x: [] }
          item.runs.push(run)
        }
        run.g.push(m[0])
        run.x.push(pt(r.left - o.left))
      }
    }
  })
  return item
}

/** 글자 상자 윗변에서 기준선까지의 거리 ÷ 글자 상자 높이. 글꼴마다 한 번만 잰다 */
function baselineRatio(st: CSSStyleDeclaration, cache: Map<string, number>, host: HTMLElement): number {
  const key = `${st.fontFamily}|${st.fontWeight}|${st.fontStyle}`
  let v = cache.get(key)
  if (v === undefined) {
    const probe = document.createElement('span')
    probe.style.cssText = 'font-size:100px;line-height:normal;white-space:nowrap'
    probe.style.fontFamily = st.fontFamily
    probe.style.fontWeight = st.fontWeight
    probe.style.fontStyle = st.fontStyle
    probe.textContent = 'H가'
    const mark = document.createElement('span') // 높이 없는 inline-block의 아래 끝 = 기준선
    mark.style.cssText = 'display:inline-block;width:0;height:0'
    probe.appendChild(mark)
    host.appendChild(probe)
    const r = document.createRange()
    r.selectNodeContents(probe.firstChild!)
    const t = r.getBoundingClientRect()
    v = t.height ? (mark.getBoundingClientRect().bottom - t.top) / t.height : 0.8
    probe.remove()
    cache.set(key, v)
  }
  return v
}
