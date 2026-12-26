// 원문 칸의 링크·참조·인용 묶음 찾기: 누른 자리의 참조, 미리보기를 띄울 링크, 같은 묶음 함께 칠하기
import { PDFLinkService, type PDFViewer } from 'pdfjs-dist/legacy/web/pdf_viewer.mjs'
import { citeGroup, destPoint, eqGroup, groupTarget, linkTarget, supGroup, xrefAt, xrefGroup, xrefTarget, type HoverLink } from '../linkpreview'
import { linkParts, plainOf, supCite, type RefPart, type XrefType } from '../xref'
import type { Block } from '../../shared/types'
import { caretAt, pageOf } from './pagedom'
import type { Props } from './panetypes'

/** blockAt: 쪽 위 화면 위치에 있는 문단 블록 */
export function pdfLinks(propsRef: React.RefObject<Props>, pdfViewer: React.RefObject<PDFViewer | null>, blockAt: (pageDiv: HTMLElement, cx: number, cy: number) => Block | undefined) {
  const pdfRefAt = (x: number, y: number, seg?: string | null): RefPart | null => {
    const xrefs = propsRef.current.xrefs
    const c = caretAt(x, y)
    const span = c?.node.parentElement
    if (!xrefs || !c || c.node.nodeType !== Node.TEXT_NODE || !span?.closest('.textLayer')) return null
    const own = c.node.textContent || ''
    // 위첨자 '(4)'는 그 문단의 분석 결과에 <sup>(4)</sup>로 있을 때만 참고문헌으로 본다(본문의 '(4)에서'는 식일 수 있다)
    const segText = seg ? propsRef.current.structure?.segments.find((s) => s.id === seg)?.text || '' : ''
    const supAt = own.trim() ? segText.indexOf(`<sup>${own.trim()}</sup>`) : -1
    const sup = supAt >= 0 && supCite(xrefs, plainOf(segText.slice(Math.max(0, supAt - 40), supAt)), seg) ? 'cite' : supAt >= 0
    // '식', ' ', '(1)'처럼 낱말마다 조각이 나뉘고 묶음(markedContent)도 달라질 수 있어 글자 층 순서대로 앞뒤 여섯 조각씩 붙여 본다
    const near = (back: boolean) => {
      const w = document.createTreeWalker(span.closest('.textLayer')!, NodeFilter.SHOW_TEXT)
      w.currentNode = c.node
      let s = ''
      for (let i = 0, n: globalThis.Node | null; !sup && i < 6 && (n = back ? w.previousNode() : w.nextNode()); i++) s = back ? (n.textContent || '') + s : s + (n.textContent || '')
      return s
    }
    const before = near(true)
    const text = before + own + near(false)
    const at = before.length + c.offset
    let pos = 0
    let best: RefPart | null = null
    let bestDist = Infinity
    for (const p of linkParts(text, sup)) {
      const end = pos + (typeof p === 'string' ? p : p.text).length
      const dist = Math.max(pos - at, 0, at - end)
      // 위첨자 '(1~3)'은 작아서 괄호·물결을 눌러도 가장 가까운 번호로
      if (typeof p !== 'string' && (dist === 0 || sup) && dist < bestDist && xrefs.get(p.type, p.key)) {
        best = p
        bestDist = dist
      }
      pos = end
    }
    return best
  }

  // 화면 한 점 아래 글자 층의 대괄호 인용 묶음('[33, 34]'). PDF 링크 위면 링크 층을 잠깐 비켜 글자 자리를 잰다.
  // key는 같은 줄의 같은 묶음이면 같다(묶음 안 다른 번호로 옮겨도 창을 그대로 둔다)
  const citeGroupAt = (x: number, y: number, find = citeGroup) => {
    const layer = (document.elementFromPoint(x, y) as HTMLElement | null)?.closest('.annotationLayer') as HTMLElement | null
    layer?.classList.add('pl-no-hit')
    const c = caretAt(x, y)
    layer?.classList.remove('pl-no-hit')
    const span = c?.node.parentElement
    const tl = span?.closest('.textLayer')
    if (!c || !span || !tl || c.node.nodeType !== Node.TEXT_NODE) return null
    const w = document.createTreeWalker(tl, NodeFilter.SHOW_TEXT)
    let before = ''
    let after = ''
    w.currentNode = c.node
    for (let i = 0, n: globalThis.Node | null; i < 6 && (n = w.previousNode()); i++) before = (n.textContent || '') + before
    w.currentNode = c.node
    for (let i = 0, n: globalThis.Node | null; i < 6 && (n = w.nextNode()); i++) after += n.textContent || ''
    const own = c.node.textContent || ''
    // 위첨자 번호 인용 논문에서 글자 조각 하나가 번호 묶음뿐이면('67–71') 위첨자 인용 묶음
    const g =
      find(before + own + after, before.length + c.offset) ||
      (find === citeGroup && propsRef.current.xrefs?.supCites && /^\s*\d+(?:\s*[,–—-]\s*\d+)+\s*$/.test(own) ? supGroup(own) : null)
    return g && { key: `${Math.round(span.offsetTop / 4)}:${g.nums.join(',')}`, nums: g.nums }
  }
  const linkGroups = new WeakMap<Element, ReturnType<typeof citeGroupAt>>()
  const groupOf = (sec: Element) => {
    if (!linkGroups.has(sec)) {
      const b = sec.getBoundingClientRect()
      linkGroups.set(sec, citeGroupAt(b.x + b.width / 2, b.y + b.height / 2))
    }
    return linkGroups.get(sec)!
  }
  // 원문 PDF의 인용 묶음: 묶음 안 링크에 올리면 같은 줄의 같은 묶음 링크를 함께 칠한다('[20, 21]'의 20과 21)
  let hot: Element[] = []
  const markGroup = (sec: Element | null) => {
    const g = sec && groupOf(sec)
    const top = sec?.getBoundingClientRect().top ?? 0
    const same = g
      ? [...sec!.parentElement!.querySelectorAll('section[data-internal-link]')].filter((s) => s === sec || (Math.abs(s.getBoundingClientRect().top - top) < 4 && groupOf(s)?.key === g.key))
      : []
    if (same.length === hot.length && same.every((s, i) => s === hot[i])) return
    hot.forEach((s) => s.classList.remove('pl-grp-hot'))
    hot = same
    hot.forEach((s) => s.classList.add('pl-grp-hot'))
  }
  const onLinkOver = (ev: MouseEvent) => markGroup((ev.target as Element).closest?.('.annotationLayer section[data-internal-link]') || null)
  const onLinkLeave = () => markGroup(null)

  /** PDF 링크 칸(section)의 주석: 대상(dest)과 링크 위 글자(overlaidText) */
  const annOf = async (sec: HTMLElement) => {
    const page = await pdfViewer.current?.pdfDocument?.getPage(Number(pageOf(sec)!.dataset.pageNumber))
    return (await page?.getAnnotations())?.find((a: any) => a.id === sec.dataset.annotationId)
  }
  /** 논문 안 PDF 링크를 눌렀다(Enter로 열어도): 도착점을 풀어 onLink로. pdf.js의 이동은 PdfPane이 막아 두었다 */
  const goLink = async (sec: HTMLElement) => {
    const r = sec.getBoundingClientRect()
    const from = blockAt(pageOf(sec)!, r.left + r.width / 2, r.top + r.height / 2)?.seg || null
    const ann = await annOf(sec)
    const v = pdfViewer.current
    if (!ann?.dest || !v) return // '다음 쪽' 같은 동작 링크는 pdf.js가 한다
    const st = propsRef.current.structure
    const at = st && (await destPoint(v.pdfDocument, st, ann.dest))
    if (at) propsRef.current.onLink?.({ at, name: typeof ann.dest === 'string' ? ann.dest : '', text: ann.overlaidText || '' }, from)
    else PDFLinkService.prototype.goToDestination.call(v.linkService, ann.dest) // 아직 분석하지 않은 논문
  }

  // 링크 미리보기: PDF 링크, 번역 상자 속 참조, 링크 없는 PDF의 'Fig. 2'·'[3]' 글자(누르면 이동하는 것과 같은 것들).
  // 참고문헌 번호가 대괄호 묶음 안에 있으면 묶음 전체를 한 링크로 본다
  const findLink = (ev: MouseEvent): HoverLink | null => {
    const p = propsRef.current
    const el = ev.target as HTMLElement
    const pageDiv = pageOf(el)
    const page = Number(pageDiv?.dataset.pageNumber)
    if (p.regionMode || p.memoMode || !p.structure || !pageDiv || !page) return null
    const sec = el.closest('.annotationLayer section[data-internal-link]') as HTMLElement | null
    if (sec) {
      const id = sec.dataset.annotationId
      if (!id) return null
      const grp = groupOf(sec)
      return {
        // 'Fig.'와 '1'처럼 한 링크가 조각으로 나뉜 PDF가 있어 같은 대상(href)이면 같은 링크로 본다
        id: grp ? `g${page}:${grp.key}` : `a${page}:${sec.querySelector('a')?.getAttribute('href') || id}`,
        rect: () => sec.getBoundingClientRect(),
        target: async () => {
          const pdf = pdfViewer.current?.pdfDocument
          const st = propsRef.current.structure
          const ann = st ? await annOf(sec) : null
          const t = ann?.dest ? await linkTarget(pdf, st!, propsRef.current.xrefs, ann.dest, ann.overlaidText || '') : null
          return t?.type === 'ref' && grp ? { ...t, nums: grp.nums } : t
        },
        go: () => sec.querySelector('a')?.click(),
      }
    }
    const xr = xrefAt(el)
    let ref: { type: XrefType; key: string; seg: string | null } | null = null
    let grp: { key: string; nums: string[] } | null = null
    let rect = () => xr!.getBoundingClientRect()
    if (xr?.dataset.xt && xr.dataset.xk) {
      ref = { type: xr.dataset.xt as XrefType, key: xr.dataset.xk, seg: (xr.closest('.pl-tr') as HTMLElement | null)?.dataset.seg || null }
      const g = ref.type === 'ref' || ref.type === 'eq' ? xrefGroup(xr) : null
      if (g) grp = { key: g.id, nums: g.nums }
    } else if (el.closest('.textLayer')) {
      const seg = blockAt(pageDiv, ev.clientX, ev.clientY)?.seg || null
      const r = pdfRefAt(ev.clientX, ev.clientY, seg)
      if (r) ref = { type: r.type, key: r.key, seg }
      if (r?.type === 'ref' || r?.type === 'eq') grp = citeGroupAt(ev.clientX, ev.clientY, r.type === 'eq' ? eqGroup : citeGroup)
      const line = el.getBoundingClientRect()
      const cx = ev.clientX
      rect = () => new DOMRect(cx - 8, line.top, 16, line.height)
    }
    if (!ref) return null
    const { type, key, seg } = ref
    const nums = grp?.nums
    return {
      id: grp ? `g${page}:${grp.key}` : `x${page}:${type}:${key}`,
      rect,
      target: () => groupTarget(xrefTarget(propsRef.current.xrefs, type, key), propsRef.current.xrefs, nums),
      go: () => propsRef.current.onXref?.(type, key, seg, 'pdf'),
    }
  }
  return { pdfRefAt, onLinkOver, onLinkLeave, findLink, goLink }
}
