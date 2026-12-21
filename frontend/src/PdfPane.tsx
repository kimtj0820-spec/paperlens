import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef } from 'react'
// 'legacy' 빌드: 아직 최신 JS 기능이 없는 브라우저에서도 동작하도록 호환 코드가 포함된 판
import * as pdfjsLib from 'pdfjs-dist/legacy/build/pdf.mjs'
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'
import { EventBus, LinkTarget, PDFFindController, PDFLinkService, PDFViewer } from 'pdfjs-dist/legacy/web/pdf_viewer.mjs'
import 'pdfjs-dist/legacy/web/pdf_viewer.css'
import { boxNodes, flashSourceSentence, flashTranslatedSentence, layerNodes, markSourceSentence, sentenceBox } from './citeflash'
import { BODY_KINDS, type TourCandidate } from './tourtarget'
import { cardQuote, flashEl, quotePreview, revealQuote, type AnswerQuote } from './answerquote'
import { attachLinkPreview, citeGroup, eqGroup, groupTarget, linkTarget, makePreviewer, supGroup, xrefAt, xrefGroup, xrefTarget, type HoverLink, type PreviewContent, type PreviewTarget } from './linkpreview'
import { figureAt, type FigureHit } from './figmenu'
import { citeContent, citeLink } from './AiPanel'
import { BACK_SVG, BULB_SVG, CLOSE_SVG, QUESTION_SVG } from './icons'
import { hidePartialMarker, renderAnswer, type SegLookup } from './markdown'
import { askThread, turnLabel, isExplain, isPaint, koClientRects, koMarkAt, koPartsOf, MARK_COLORS, pdfRectsOf, scheduleKoMarks, segUnderRect, SKIP_KINDS } from './marks'
import { OverlayEngine, makeChip, type OverlayFont } from './overlay'
import { collectOverlayPdf, type ExportPage } from './pdfexport'
import { pinchSpot } from './pinch'
import { onTouchSelect } from './touch'
import type { Block, Mark, Message, Region, Selection, Structure, Translation } from './types'
import { linkParts, plainOf, supCite, type RefPart, type XrefIndex, type XrefType } from './xref'
import { t as tt } from './i18n' // t는 이 파일에서 지역 변수 이름으로 쓴다

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl

export type PdfHandle = {
  goToPage: (page: number) => void
  goToSeg: (seg: string) => void
  /** 문단(seg)의 page 쪽 블록 중 y(pt)가 든 것의 화면 위치(없으면 null). '읽던 곳으로'를 옮겨 간 자리 바로 아래에 띄울 때 쓴다 */
  targetRect: (seg: string, page: number, y: number) => DOMRect | null
  zoomIn: () => void
  zoomOut: () => void
  setScale: (v: string) => void
  find: (query: string, opts?: { again?: boolean; previous?: boolean }) => void
  clearFind: () => void
  /** 다른 칸과 같은 자리로 옮긴다(원문 나란히 보기). 이렇게 옮긴 스크롤은 다시 보고하지 않는다. */
  syncTo: (page: number, offset: number, x?: number) => void
  /** 쪽의 한 지점(y pt)이 화면 위쪽에 오도록 옮기고, 문단을 잠깐 표시한다(그림·표·식으로 이동). x(pt)가 화면 밖이면 옆으로도 옮긴다 */
  goToPoint: (page: number, y: number, flashSeg?: string, x?: number) => void
  /** 예전 위치(쪽·쪽 안 비율, 가로 스크롤 비율)로 돌아간다 */
  goToView: (page: number, offset: number, x?: number) => void
  /** 지금 보고 있는 자리(goToView로 되돌아올 때 쓴다) */
  getView: () => { page: number; offset: number; x: number } | null
  /** 겹쳐 보기를 PDF로 내보낼 자리(상자·글자·수식 그림)를 모든 쪽에서 모은다 */
  collectPdf: (onProgress?: (done: number, total: number) => void) => Promise<ExportPage[]>
  /** 메모를 고치는 칸을 연다(새로 붙였을 때) */
  editMemo: (id: number) => void
  /** 링크 미리보기 내용(번역 칸의 링크도 이 PDF에서 그린다) */
  preview: (t: PreviewTarget, signal: AbortSignal) => Promise<PreviewContent | null>
  /** 문단의 근거 문장(quote가 든 문장)을 잠깐 칠한다. 못 찾으면 문단 전체를 */
  flashQuote: (seg: string, quote: string) => void
  /** 근거를 가려 잠깐 물음표·전구로 줄여 둔 카드들을 펼친다(읽던 스크롤 그대로) */
  showCards: (ids: number[]) => void
  /** 빠른 안내가 가리킬 문장의 화면 자리: 후보(tourCandidates) 중 화면에 다 보이는 첫 것, 없으면 화면에 보이는 첫 본문 문단의 첫 문장.
   *  겹쳐 보기면 번역 상자 글, 아니면 원문 글자 층에서 잰다. 아직 그려지지 않았거나 못 찾으면 null */
  tourTarget: (cands: TourCandidate[]) => DOMRect | null
  /** 빠른 안내의 첫 후보(초록, 없으면 서론) 문장이 화면에 다 보이지 않으면 그 문단으로 바로 옮긴다. 옮겼으면 true */
  tourReveal: (c: TourCandidate) => boolean
}

type Props = {
  pdfUrl: string
  structure: Structure | null
  initial?: { page: number; offset: number; scale: string } | null
  hoverSeg: string | null
  /** 대조 화면에서 마우스를 올린 번역 문장과 짝인 원문 문장(들): 원문 글자 층에서 칠한다 */
  hoverSent?: { seg: string; src: string } | null
  activeSeg: string | null
  regionMode: boolean
  /** 겹쳐 보기: 번역을 원문 자리에 그린다 */
  overlay: boolean
  translations: Record<string, Translation>
  overlayFont: OverlayFont
  /** 겹쳐 보기 중 잠깐 원문 보기 */
  peek?: boolean
  /** 겹쳐 보기에서 '원문'으로 바꿔 둔 문단(논문마다 기억한다) */
  revealed?: string[]
  onRevealed?: (segs: string[]) => void
  /** 다른 칸을 따라가는 칸(원문 나란히 보기의 왼쪽): 사용자가 이 칸을 직접 움직일 때만 위치를 보고한다 */
  follower?: boolean
  /** 번역 상자 속 상호 참조(Fig. 3, Eq. (5) …) */
  xrefs?: XrefIndex | null
  onXref?: (type: XrefType, key: string, fromSeg: string | null, from?: 'pdf' | 'text') => void
  /** 형광펜·포스트잇 메모(따라가는 칸에는 원문에 칠한 형광펜만 그린다) */
  marks?: Mark[]
  /** 메모 붙이기: 쪽을 누르면 그 자리(쪽 비율)에 새 메모 */
  memoMode?: boolean
  onPlaceMemo?: (page: number, x: number, y: number) => void
  /** 칠한 형광펜을 눌렀을 때(색 바꾸기·지우기 막대를 띄운다) */
  onMarkClick?: (id: number, anchor: DOMRect) => void
  /** 메모 내용·색·접기를 바꾸거나 끌어 옮겼을 때 */
  onMemoChange?: (id: number, fields: Partial<Mark>) => void
  /** 메모 고치기를 마쳤을 때(비었으면 지운다) */
  onMemoDone?: (id: number) => void
  onMemoDelete?: (id: number) => void
  /** 질문 표시를 눌렀을 때(그 질문의 대화 번호) */
  onAskOpen?: (msg: number) => void
  /** 원문에서 고른 글의 표시(형광펜·밑줄·메모·질문)가 번역 상자에 덮였는데 짝인 번역 글(koPair)을 모를 때: 찾아서 marks를 고쳐 준다
   *  (같은 표시·같은 번역 글은 부른 쪽이 한 번만 묻는다) */
  onKoPair?: (id: number) => void
  /** 번역 글에서 고른 표시가 원문으로 보이는데 짝인 원문 자리(enPair)를 모를 때(한 번만 묻는 것은 부른 쪽이) */
  onEnPair?: (id: number) => void
  /** 질문 카드에서 이어 묻기(보냈으면 true). historyIds는 그 카드 대화의 질문 번호들 */
  /** quote: 카드의 답에서 골라 인용한 글(있으면) */
  onAskMore?: (mark: Mark, question: string, historyIds: number[], quote?: AnswerQuote | null) => boolean
  /** 이 논문의 AI 대화(질문 표시를 펼치면 그 자리의 질문과 답을 대화로 보인다) */
  messages?: Message[]
  /** 질문 카드 답의 근거 칩: 문단 → 쪽·글 */
  segLookup?: SegLookup
  /** 카드의 근거 칩을 눌렀을 때. covered는 근거를 가려 잠깐 줄인 카드들('읽던 곳으로'에서 showCards로 되돌린다) */
  onCite?: (seg: string, quote: string | undefined, covered: number[]) => void
  onSelectText: (sel: Selection | null, anchor: DOMRect | null) => void
  onRegion: (r: Region, anchor: DOMRect) => void
  /** 그림·표를 눌렀을 때(메모·쉽게 설명·질문 막대). anchor는 누른 자리, box는 그 그림·표 영역(화면 좌표) */
  onFigure?: (hit: FigureHit, anchor: DOMRect, box: DOMRect) => void
  /** 문단을 눌렀을 때. 문단이 없는 빈 곳을 누르면 null(문단 표시를 지운다) */
  onClickSeg: (seg: string | null) => void
  onView: (v: { page: number; offset: number; scale: string; topSeg: string | null; x: number }) => void
  onPages: (n: number) => void
  onScale: (scale: number, preset: string) => void
  onFindStatus: (s: { current: number; total: number; state: string }) => void
  onError: (msg: string) => void
}

/** 휴대폰에서 받은 PDF를 보관하는 곳(브라우저 Cache Storage) */
export const PDF_CACHE = 'pl-pdf'
const pidOf = (pdfUrl: string) => pdfUrl.match(/\/api\/papers\/([^/]+)\/pdf/)?.[1] || ''
const VIEW_REF_PX = 60 // 현재 위치를 셀 때 기준으로 삼는, 화면 위에서 내려온 거리
const ASK_OUT_PX = 18 // 접은 질문 표시(36px)가 쪽 오른쪽 밖으로 나가도 되는 폭(여백이 좁아도 글을 가리지 않게, 반까지)
/** 두 구간 [a0, a1]·[b0, b1]에서 서로 가장 가까운 두 점(겹치면 둘 다 겹친 곳의 가운데) */
const nearest = (a0: number, a1: number, b0: number, b1: number): [number, number] => {
  const lo = Math.max(a0, b0)
  const hi = Math.min(a1, b1)
  if (lo <= hi) return [(lo + hi) / 2, (lo + hi) / 2]
  return a1 < b0 ? [a1, b0] : [a0, b1]
}

export const PdfPane = forwardRef<PdfHandle, Props>(function PdfPane(props, ref) {
  const containerRef = useRef<HTMLDivElement>(null)
  const viewerRef = useRef<HTMLDivElement>(null)
  const pdfViewer = useRef<PDFViewer | null>(null)
  const eventBus = useRef<EventBus | null>(null)
  const propsRef = useRef(props)
  propsRef.current = props
  const flashSeg = useRef<{ seg: string; until: number } | null>(null)
  const lastFindQuery = useRef('')
  // 다른 칸에 맞춰 옮긴 스크롤은 되돌려 보고하지 않는다(두 칸이 서로를 끝없이 따라가지 않도록)
  const ignoreScrollUntil = useRef(0)
  // 마지막으로 사용자가 이 칸을 직접 움직인 때(따라가는 칸은 이때만 위치를 보고한다). 검색으로 옮긴 것도 포함.
  const lastInput = useRef(0)
  // 처음 열 때 읽던 위치를 붙잡는 동안 다른 칸이 옮기면 붙잡기를 그만둔다
  const cancelRestore = useRef<(() => void) | null>(null)
  // 링크 미리보기 내용(같은 대상은 메모리에 두었다가 다시 쓴다). pdf.js는 배율 1에서 PDF 1pt를 96/72 px로 그린다
  const preview = useMemo(
    () => makePreviewer(() => pdfViewer.current?.pdfDocument, () => propsRef.current.structure, () => (pdfViewer.current?.currentScale || 1) * (96 / 72)),
    [],
  )

  // 블록 색인: 세그먼트 → 블록 목록, 페이지 → 블록 목록
  const index = useRef<{ bySeg: Map<string, Block[]>; byPage: Map<number, Block[]> }>({ bySeg: new Map(), byPage: new Map() })
  useEffect(() => {
    const bySeg = new Map<string, Block[]>()
    const byPage = new Map<number, Block[]>()
    for (const b of props.structure?.blocks || []) {
      if (!byPage.has(b.page)) byPage.set(b.page, [])
      byPage.get(b.page)!.push(b)
      if (b.seg) {
        if (!bySeg.has(b.seg)) bySeg.set(b.seg, [])
        bySeg.get(b.seg)!.push(b)
      }
    }
    index.current = { bySeg, byPage }
    const eng = engineRef()
    eng.setStructure(props.structure)
    eng.xrefs = props.xrefs || null
    eng.setTranslations(props.translations)
    paintAll()
    paintAllTr()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.structure])

  useEffect(() => {
    const eng = engineRef()
    if (eng.xrefs === (props.xrefs || null)) return
    eng.xrefs = props.xrefs || null
    paintAllTr()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.xrefs])

  // ----- 겹쳐 보기(번역을 원문 자리에) -----
  const engine = useRef<OverlayEngine | null>(null)
  function engineRef() {
    if (!engine.current) {
      engine.current = new OverlayEngine()
      engine.current.font = propsRef.current.overlayFont
      engine.current.pid = pidOf(propsRef.current.pdfUrl)
      if (!propsRef.current.follower) (window as any).__plOverlay = engine.current // 점검용
    }
    return engine.current
  }
  useEffect(() => () => engine.current?.destroy(), [])

  function pageDivOf(pageNum: number) {
    return viewerRef.current?.querySelector(`.page[data-page-number="${pageNum}"]`) as HTMLElement | null
  }

  // pdf.js 화면 배율(PDF 1pt가 몇 px인가)
  function scaleOf(pageNum: number) {
    const pv: any = pdfViewer.current?.getPageView(pageNum - 1)
    const s = pv?.viewport?.scale
    if (s) return s
    const div = pageDivOf(pageNum)
    const dims = pageDims(pageNum)
    return div && dims ? div.clientWidth / dims.w : 1
  }

  const exactTimer = useRef<any>(null)
  const exactPages = useRef<Set<number>>(new Set())
  function paintTr(pageNum: number, quick = false) {
    const pageDiv = pageDivOf(pageNum)
    if (!pageDiv) return
    let layer = pageDiv.querySelector(':scope > .pl-tr-layer') as HTMLElement | null
    if (!propsRef.current.overlay || !propsRef.current.structure) {
      if (layer) {
        layer.remove()
        paintMemoLinks(pageNum) // 번역 글을 골라 붙인 메모는 이제 그 문단까지만 잇는다
      }
      askEnPairs(pageNum) // 번역 글에 칠한 것은 이제 원문으로 보이니 짝인 원문 자리를
      return
    }
    // 아직 그리지 않은 쪽(화면 밖)은 건너뛴다
    if (!pageDiv.querySelector('.canvasWrapper')) return
    if (!layer) {
      layer = document.createElement('div')
      layer.className = 'pl-tr-layer'
      pageDiv.appendChild(layer)
    }
    const eng = engineRef()
    // 덮개 색: 다 그려진 원문 캔버스에서 종이색을 읽는다(쪽마다 한 번)
    if (!quick && !eng.hasColors(pageNum)) {
      const pv: any = pdfViewer.current?.getPageView(pageNum - 1)
      const canvas = pageDiv.querySelector('.canvasWrapper canvas:not(.detailView)') as HTMLCanvasElement | null
      if (canvas && pv?.renderingState === 3) eng.sampleColors(pageNum, canvas)
    }
    const t0 = performance.now()
    const needExact = eng.render(layer, pageNum, scaleOf(pageNum), quick)
    scheduleKoMarks() // 번역 상자를 새로 그렸으니 번역 글에 칠한 형광펜을 다시 찾는다
    paintMemoLinks(pageNum) // 번역 글을 골라 붙인 메모의 점선도
    askPairs(pageNum) // 원문에 칠한 것이 덮였으면 짝인 번역 글을, 번역 글에 칠한 것이 '원문'으로 보이면 짝인 원문 자리를
    // 성능 점검용(개발자 도구에서 window.__plTr로 볼 수 있다)
    const st = ((window as any).__plTr ||= { calls: 0, ms: 0, max: 0 })
    const dt = performance.now() - t0
    st.calls++
    st.ms += dt
    st.max = Math.max(st.max, dt)
    if (needExact) {
      // 확대·축소가 끝나면 정확한 배율로 다시 잰다
      exactPages.current.add(pageNum)
      clearTimeout(exactTimer.current)
      exactTimer.current = setTimeout(() => {
        const ps = Array.from(exactPages.current)
        exactPages.current.clear()
        ps.forEach((p) => paintTr(p, false))
      }, 250)
    }
  }

  function paintAllTr() {
    const root = viewerRef.current
    if (!root) return
    root.querySelectorAll('.page[data-page-number]').forEach((el) => paintTr(Number((el as HTMLElement).dataset.pageNumber)))
  }

  useEffect(() => {
    const pages = engineRef().setTranslations(props.translations)
    if (props.overlay) pages.forEach((p) => paintTr(p))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.translations])

  useEffect(() => {
    engineRef().setFont(props.overlayFont)
    paintAllTr()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.overlay, props.overlayFont])

  useEffect(() => {
    const eng = engineRef()
    const next = new Set(props.revealed || [])
    if (next.size === eng.revealed.size && [...next].every((s) => eng.revealed.has(s))) return
    eng.revealed = next
    paintAllTr()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.revealed])

  // 잠깐 원문 보기는 번역 상자를 CSS로만 숨긴다: 메모·질문의 밑줄을 영어 ↔ 짝인 한글로 다시 긋고, 번역 글에 칠한 것의 원문 자리를 모르면 찾게 한다
  useEffect(() => {
    viewerRef.current?.querySelectorAll<HTMLElement>('.page[data-page-number]').forEach((el) => {
      paintMemoLinks(Number(el.dataset.pageNumber))
      askEnPairs(Number(el.dataset.pageNumber))
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.peek])

  const pageDims = (page: number) => {
    const p = propsRef.current.structure?.pages?.[page - 1]
    return p ? { w: p.w, h: p.h } : null
  }

  // ----- 겹쳐 그리기(하이라이트) -----
  function overlayFor(pageDiv: HTMLElement): HTMLElement {
    let ov = pageDiv.querySelector(':scope > .pl-overlay') as HTMLElement | null
    if (!ov) {
      ov = document.createElement('div')
      ov.className = 'pl-overlay'
      pageDiv.appendChild(ov)
    }
    return ov
  }

  function paintPage(pageNum: number) {
    markSentPage(pageNum)
    const pageDiv = pageDivOf(pageNum)
    if (!pageDiv) return
    const ov = overlayFor(pageDiv)
    ov.innerHTML = ''
    const dims = pageDims(pageNum)
    if (!dims) return
    const { hoverSeg, activeSeg } = propsRef.current
    const flash = flashSeg.current && flashSeg.current.until > Date.now() ? flashSeg.current.seg : null
    const blocks = index.current.byPage.get(pageNum) || []
    for (const b of blocks) {
      if (!b.seg || SKIP_KINDS.has(b.kind)) continue
      const cls: string[] = []
      if (b.seg === flash) cls.push('flash')
      if (b.seg === hoverSeg) cls.push('hover')
      if (b.seg === activeSeg) cls.push('active')
      if (!cls.length) continue
      const d = document.createElement('div')
      d.className = 'pl-hl ' + cls.join(' ')
      const [x0, y0, x1, y1] = b.bbox
      d.style.left = `${(x0 / dims.w) * 100 - 0.4}%`
      d.style.top = `${(y0 / dims.h) * 100 - 0.25}%`
      d.style.width = `${((x1 - x0) / dims.w) * 100 + 0.8}%`
      d.style.height = `${((y1 - y0) / dims.h) * 100 + 0.5}%`
      ov.appendChild(d)
    }
  }

  function segPages(seg: string | null) {
    if (!seg) return [] as number[]
    return Array.from(new Set((index.current.bySeg.get(seg) || []).map((b) => b.page)))
  }

  /** 문단을 잠깐 빛나게 한다(paintPage가 until까지 칠하고, 끝난 뒤 한 번 더 칠해 지운다) */
  function flashSegment(seg: string) {
    flashSeg.current = { seg, until: Date.now() + 1800 }
    segPages(seg).forEach((p) => paintPage(p))
    setTimeout(() => segPages(seg).forEach((p) => paintPage(p)), 1900)
  }

  function paintAll() {
    const root = viewerRef.current
    if (!root) return
    root.querySelectorAll('.page[data-page-number]').forEach((el) => {
      const n = Number((el as HTMLElement).dataset.pageNumber)
      paintPage(n)
    })
  }

  // ----- 형광펜(원문에 칠한 네모)·포스트잇 메모 -----
  // 형광펜·밑줄은 원문 그림 바로 위(번역 상자 아래, 글자 층과 같은 높이)에 곱하기 섞기로 칠하고, 메모는 맨 위에 붙인다.
  // 번역 글에 칠한 것도 짝인 원문 자리(enPair)를 알면 여기에 칠한다: 번역 상자 아래라 원문으로 볼 때만 보인다
  type PaintRect = { id: number; color: string; ul: boolean; r: number[] }
  const marksIdx = useRef<{ rects: Map<number, PaintRect[]>; memos: Map<number, Mark[]> }>({ rects: new Map(), memos: new Map() })
  useEffect(() => {
    const rects = new Map<number, PaintRect[]>()
    const memos = new Map<number, Mark[]>()
    for (const m of props.marks || []) {
      if (isPaint(m))
        for (const r of m.rects || m.enPair || []) {
          if (!rects.has(r[0])) rects.set(r[0], [])
          rects.get(r[0])!.push({ id: m.id, color: m.color, ul: m.kind === 'ul', r })
        }
      else if (!props.follower) {
        if (!memos.has(m.page)) memos.set(m.page, [])
        memos.get(m.page)!.push(m)
      }
    }
    const pages = new Set([...marksIdx.current.rects.keys(), ...marksIdx.current.memos.keys(), ...rects.keys(), ...memos.keys()])
    marksIdx.current = { rects, memos }
    pages.forEach((p) => {
      paintMarks(p)
      paintMemos(p)
    })
    // 새로 칠했거나 짝을 받은 표시: 보이는 쪽마다 아직 모르는 짝이 있으면 찾게 한다(그린 쪽만 본다)
    viewerRef.current?.querySelectorAll<HTMLElement>('.page[data-page-number]').forEach((el) => askPairs(Number(el.dataset.pageNumber)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.marks])
  // 문단 색인이 바뀌면(구조가 카드보다 늦게 옴, 다시 분석) 근거 칩까지 다시
  useEffect(() => {
    viewerRef.current?.querySelectorAll<HTMLElement>('.pl-ask-body').forEach((b) => delete b.dataset.key)
  }, [props.segLookup])
  // 대화가 바뀌면(새 답이 오는 중) 질문 표시의 대화만 다시 그린다
  useEffect(() => {
    viewerRef.current?.querySelectorAll<HTMLElement>('.pl-memo.pl-ask').forEach((el) => {
      const m = memoById(Number(el.dataset.memo))
      if (m) paintAsk(el, m, el.classList.contains('folded'))
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.messages, props.segLookup])
  // 근거를 보는 동안의 카드(저장 안 함): 잠깐 줄인 카드, 칩을 누를 때 보던 스크롤·비켜 둔 자리(pdf.js가 쪽을 다시 만들면 카드도 새로 만들어진다)
  const tucked = useRef(new Set<number>())
  const cardView = useRef(new Map<number, { top: number; aside?: string }>())

  function paintMarks(pageNum: number) {
    const pageDiv = pageDivOf(pageNum)
    if (!pageDiv) return
    const list = marksIdx.current.rects.get(pageNum)
    let layer = pageDiv.querySelector(':scope > .pl-mark-layer') as HTMLElement | null
    if (!list?.length) {
      layer?.remove()
      return
    }
    if (!layer) {
      layer = document.createElement('div')
      layer.className = 'pl-mark-layer'
      pageDiv.appendChild(layer)
    }
    layer.replaceChildren(
      ...list.map(({ id, color, ul, r }) => {
        const d = document.createElement('div')
        d.className = `pl-mk c-${color}` + (ul ? ' ul' : '')
        d.dataset.mark = String(id)
        d.style.left = `${r[1] * 100}%`
        d.style.top = `${r[2] * 100}%`
        d.style.width = `${(r[3] - r[1]) * 100}%`
        d.style.height = `${(r[4] - r[2]) * 100}%`
        return d
      }),
    )
  }

  const memoById = (id: number) => (propsRef.current.marks || []).find((m) => m.id === id && !isPaint(m)) || null // 메모·질문 표시

  /** 쪽의 메모를 지금 목록에 맞춘다(고치는 중인 메모는 글을 덮어쓰지 않는다) */
  function paintMemos(pageNum: number) {
    const pageDiv = pageDivOf(pageNum)
    if (!pageDiv) return
    const list = marksIdx.current.memos.get(pageNum)
    let layer = pageDiv.querySelector(':scope > .pl-memo-layer') as HTMLElement | null
    if (!list?.length) {
      layer?.remove()
      return
    }
    if (!layer) {
      layer = document.createElement('div')
      layer.className = 'pl-memo-layer'
      pageDiv.appendChild(layer)
    }
    const keep = new Set<Element>()
    for (const m of list) {
      let el = layer.querySelector(`:scope > [data-memo="${m.id}"]`) as HTMLElement | null
      const made = !el
      if (!el) {
        el = document.createElement('div')
        el.dataset.memo = String(m.id)
        // 질문 표시(ask)도 메모처럼 옮기고 접는다. 펼치면 링크 미리보기 창 모양(머리줄 + 본문)으로 그 자리의 질문과 답을 대화로 보인다
        const icon = isExplain(m) ? BULB_SVG : QUESTION_SVG
        el.innerHTML =
          m.kind === 'ask'
            ? `<div class="pl-memo-bar pl-link-pop-head" title="${tt('pdf.drag')}"><span class="pl-ask-title">${icon}${tt('pdf.ask')}</span><span class="grow"></span><button type="button" class="pl-ask-open" title="${tt('pdf.openPanelTitle')}">${tt('pdf.openPanel')}</button><button type="button" class="pl-memo-fold" title="${tt('pdf.fold')}" aria-label="${tt('pdf.fold')}"></button></div><div class="pl-link-pop-body pl-ask-body"></div><div class="pl-ask-more"><textarea class="pl-ask-input" rows="1" placeholder="${tt('pdf.askMorePh')}" aria-label="${tt('pdf.askMore')}"></textarea><button type="button" class="pl-ask-send">${tt('c.send')}</button></div><span class="pl-ask-icon">${icon}</span>`
            : `<div class="pl-memo-bar" title="${tt('pdf.drag')}"><button type="button" class="pl-memo-fold" title="${tt('pdf.fold')}" aria-label="${tt('pdf.fold')}"></button></div><div class="pl-memo-text"></div>`
        layer.appendChild(el)
      }
      const view = made ? cardView.current.get(m.id) : undefined
      if (view?.aside) el.dataset.aside = view.aside
      updateMemo(el, m)
      if (view) el.querySelector('.pl-ask-body')?.scrollTo({ top: view.top })
      keep.add(el)
    }
    layer.querySelectorAll(':scope > .pl-memo').forEach((el) => {
      if (!keep.has(el)) el.remove()
    })
    paintMemoLinks(pageNum)
  }

  /** 덮인 문단의 짝인 번역 글을 아직 모르면(처음, 다시 번역해 글이 바뀜) 찾게 한다(같은 표시·같은 번역 글은 Reader가 한 번만 묻는다) */
  const askKoPair = (m: Mark) => propsRef.current.onKoPair?.(m.id)

  /** 원문 네모(쪽 비율 [x0, y0, x1, y1])의 가운데가 든 본문 블록의 문단 */
  function segUnder(pageNum: number, r: number[]) {
    const dims = pageDims(pageNum)
    return dims ? segUnderRect(index.current.byPage.get(pageNum) || [], dims, r) : null
  }

  /** 이 쪽에서 원문에서 고른 글(rects)이 번역 상자에 덮인 문단들('원문'으로 둔 상자는 빼고) */
  function coveredSegs(m: Mark, pageNum: number, pageDiv: HTMLElement) {
    const out = new Set<string>()
    for (const r of m.rects || []) {
      const s = r[0] === pageNum ? segUnder(pageNum, r.slice(1)) : null
      if (s && pageDiv.querySelector(`.pl-tr[data-seg="${s}"]:not(.reveal)`)) out.add(s)
    }
    return out
  }

  /** 원문에 칠한 형광펜·밑줄이 번역 상자에 덮였는데 짝인 번역 글을 아직 모르면 찾게 한다(칠하기는 marks.ts가 그 번역 상자에).
   *  잠깐 원문 보기는 상자를 숨길 뿐이라 덮인 것으로 본다 */
  function askPaintPairs(pageNum: number) {
    const pageDiv = pageDivOf(pageNum)
    if (!pageDiv || !propsRef.current.overlay) return
    for (const m of propsRef.current.marks || []) {
      if (!isPaint(m) || !m.rects?.some((r) => r[0] === pageNum)) continue
      const covered = coveredSegs(m, pageNum, pageDiv)
      if (covered.size && !koClientRects((m.koPair || []).filter((k) => covered.has(k.seg)), pageDiv).length) askKoPair(m)
    }
  }

  /** 번역 글에서 고른 표시(형광펜·밑줄·메모·질문)의 문단이 이 쪽에 원문으로 보이는데(겹쳐 보기가 아님, '원문'으로 둠, 잠깐 원문 보기)
   *  짝인 원문 자리(enPair)를 아직 모르면 찾게 한다. 그린 쪽만(번역 상자를 아직 그리지 않은 쪽에서 덮인 문단을 원문으로 잘못 보지 않게) */
  function askEnPairs(pageNum: number) {
    const p = propsRef.current
    const pageDiv = pageDivOf(pageNum)
    if (!p.onEnPair || !pageDiv?.querySelector(':scope > .canvasWrapper')) return
    const here = new Set((index.current.byPage.get(pageNum) || []).map((b) => b.seg))
    const shown = (s: string) => here.has(s) && (!p.overlay || p.peek || !!pageDiv.querySelector(`.pl-tr[data-seg="${s}"].reveal`))
    for (const m of p.marks || []) if (m.ko?.length && m.enPair === undefined && m.ko.some((k) => shown(k.seg))) p.onEnPair(m.id)
  }

  /** 이 쪽에서 원문↔번역의 짝을 몰라 칠하지 못하는 표시가 있으면 찾게 한다 */
  function askPairs(pageNum: number) {
    askPaintPairs(pageNum)
    askEnPairs(pageNum)
  }

  /** 글을 골라 붙인 메모·질문 표시: 고른 글에 줄마다 밑줄(실선)을 긋고 메모까지 점선으로 잇는다(메모를 옮기거나 접어도 어디에 쓴 메모인지 보이게).
   *  쪽 비율(%)로 그려 확대·축소해도 맞는다. 번역 상자에서 그 글을 찾지 못하면(원문만 보기, 다시 번역해 글이 바뀜) 그 문단까지만 잇는다.
   *  원문에서 고른 글이 번역 상자에 덮였으면(겹쳐 보기, '원문'으로 두지 않음, 잠깐 원문 보기가 아님) 그 문단은 짝인 번역 글(koPair)에 긋는다 */
  function paintMemoLinks(pageNum: number) {
    const pageDiv = pageDivOf(pageNum)
    const layer = pageDiv?.querySelector(':scope > .pl-memo-layer')
    if (!pageDiv || !layer) return
    const pr = pageDiv.getBoundingClientRect()
    const frac = (c: DOMRect) => [(c.left - pr.left) / pr.width, (c.top - pr.top) / pr.height, (c.right - pr.left) / pr.width, (c.bottom - pr.top) / pr.height]
    const pct = (v: number) => `${(v * 100).toFixed(3)}%`
    const line = (x1: number, y1: number, x2: number, y2: number, cls = '') => `<line class="${cls}" x1="${pct(x1)}" y1="${pct(y1)}" x2="${pct(x2)}" y2="${pct(y2)}"/>`
    const dims = pageDims(pageNum)
    const blocks = index.current.byPage.get(pageNum) || []
    const showTr = propsRef.current.overlay && !propsRef.current.peek
    const groups: string[] = []
    for (const m of pr.width ? marksIdx.current.memos.get(pageNum) || [] : []) {
      const el = layer.querySelector(`:scope > [data-memo="${m.id}"]`)
      if (!el || (!m.rects?.length && !m.ko?.length)) continue
      let text: number[][]
      let lost = new Set<string>() // 글을 못 찾아 그 문단까지만 이을 문단
      if (m.rects) {
        const own = m.rects.filter((r) => r[0] === pageNum).map((r) => r.slice(1))
        const covered = showTr ? coveredSegs(m, pageNum, pageDiv) : new Set<string>()
        const ko = covered.size && m.koPair ? koClientRects(m.koPair.filter((k) => covered.has(k.seg)), pageDiv).map(frac) : []
        if (covered.size && !ko.length) {
          lost = covered
          askKoPair(m)
        }
        text = [...own.filter((r) => !covered.has(segUnder(pageNum, r) || '')), ...ko]
      } else {
        // 번역 글에서 고른 글: 번역이 보이면 그 글에, 원문으로 보이면(잠깐 원문 보기 포함) 짝인 원문 자리(enPair, askEnPairs가 찾게 한다)에
        text = showTr ? koClientRects(m.ko!, pageDiv).map(frac) : []
        if (!text.length) text = (m.enPair || []).filter((r) => r[0] === pageNum).map((r) => r.slice(1))
        if (!text.length) lost = new Set(m.ko!.map((k) => k.seg))
      }
      const found = text.length > 0
      if (!found && lost.size && dims) text = blocks.filter((b) => b.seg && lost.has(b.seg)).map((b) => [b.bbox[0] / dims.w, b.bbox[1] / dims.h, b.bbox[2] / dims.w, b.bbox[3] / dims.h])
      if (!text.length) continue
      // 밑줄은 글자 네모 높이의 90%(글자 바닥선 조금 아래). 네모 아래 끝에 그으면 다음 줄 위에 그은 것처럼 보인다
      const under = (r: number[]) => r[1] + 0.9 * (r[3] - r[1])
      // 메모 테두리와 밑줄(밑줄이 없으면 그 문단 블록)에서 서로 가장 가까운 두 점을 잇는다. 메모가 글 위에 있어도 밑줄에 닿게
      const mb = frac(el.getBoundingClientRect())
      let best = [0, 0, 0, 0]
      let bestD = Infinity
      for (const r of text) {
        const [mx, tx] = nearest(mb[0], mb[2], r[0], r[2])
        const [my, ty] = found ? nearest(mb[1], mb[3], under(r), under(r)) : nearest(mb[1], mb[3], r[1], r[3])
        const d = Math.hypot((mx - tx) * pr.width, (my - ty) * pr.height)
        if (d < bestD) {
          bestD = d
          best = [mx, my, tx, ty]
        }
      }
      const parts = found ? text.map((r) => line(r[0], under(r), r[2], under(r), 'under')) : []
      if (bestD > 10) parts.push(line(best[0], best[1], best[2], best[3])) // 글 바로 옆에 붙은 메모는 잇지 않는다
      if (parts.length) groups.push(`<g class="c-${m.kind === 'ask' ? 'ask' : m.color}">${parts.join('')}</g>`)
    }
    let svg = layer.querySelector(':scope > .pl-memo-links')
    if (!groups.length) return svg?.remove()
    if (!svg) {
      svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
      svg.setAttribute('class', 'pl-memo-links')
      layer.prepend(svg)
    }
    svg.innerHTML = groups.join('')
  }

  function updateMemo(el: HTMLElement, m: Mark) {
    const editing = el.classList.contains('editing')
    const folded = (!!m.folded || tucked.current.has(m.id)) && !editing
    el.className = `pl-memo c-${m.color}` + (m.kind === 'ask' ? ' pl-ask' : '') + (folded ? ' folded' : '') + (editing ? ' editing' : '') + (el.classList.contains('dragging') ? ' dragging' : '')
    if (m.folded) {
      delete el.dataset.aside // 접으면 비켜 둔 카드 자리는 버리고 물음표 자리로
      cardView.current.delete(m.id)
    }
    if (!el.classList.contains('dragging')) {
      const aside = folded ? undefined : el.dataset.aside?.split('|')
      if (aside) {
        el.style.left = aside[0]
        el.style.top = aside[1]
      } else {
        // 쪽 오른쪽·아래 끝을 넘지 않게(배율이 바뀌어도 CSS가 맞춘다)
        const fw = m.kind === 'ask' ? '38px' : '26px' // 접은 표시 크기 + 여유
        const x = `${(m.x * 100).toFixed(3)}%`
        // 접은 물음표는 문단 바깥 여백에 두므로, 오른쪽 여백이 좁으면 쪽 밖으로 반까지 나가도 된다(x는 0~1이라 왼쪽은 쪽 끝까지)
        el.style.left = `min(${x}, calc(100% - ${m.kind === 'ask' && folded ? `${ASK_OUT_PX}px` : folded ? fw : 'var(--memo-w)'}))`
        el.style.top = `min(${(m.y * 100).toFixed(3)}%, calc(100% - ${fw}))`
      }
    }
    if (m.kind === 'ask') return paintAsk(el, m, folded)
    el.title = folded ? m.note || tt('pdf.memo') : ''
    const t = el.querySelector(':scope > .pl-memo-text') as HTMLElement | null
    if (t) {
      t.textContent = m.note
      t.title = tt('pdf.clickToEdit')
    }
  }

  /** 질문 표시의 대화(내 질문 말풍선 + AI 답)를 다시 그린다. 답이 오는 중에도 불리므로 바뀐 것이 없으면 그대로 두고, 읽던 스크롤은 지킨다 */
  function paintAsk(el: HTMLElement, m: Mark, folded: boolean) {
    const turns = askThread(m, propsRef.current.messages || [])
    const explain = isExplain(m)
    const hint = explain ? tt('pdf.explainHint')(m.quote ? quotePreview(m.quote, 200) : '') : tt('pdf.askHint')(turns.map((t) => turnLabel(t.q)).join('\n'))
    el.title = folded ? hint : ''
    const n = turns.length
    const title = el.querySelector('.pl-ask-title')
    if (title?.lastChild) title.lastChild.textContent = explain ? tt('pdf.explain') : tt('pdf.askN')(n)
    const body = el.querySelector(':scope > .pl-ask-body') as HTMLElement | null
    const key = JSON.stringify(turns.map((t) => [t.id, t.q, t.quote, t.quoteMsg, t.a?.id, t.a?.content, !!t.a?.streaming, t.a?.payload?.citations]))
    if (!body || body.dataset.key === key) return
    body.dataset.key = key
    const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    const answer = (a: Message | null) =>
      // 근거 표시([[s12]]·[[c:1]])는 AI 패널처럼 쪽 칩으로(쓰는 중 덜 온 표시는 감춘다)
      // data-quote-msg: 답의 글을 골라 인용해 다시 물을 수 있다(answerquote.ts)
      a?.content ? `<div class="answer pl-ask-a"${a.id > 0 ? ` data-quote-msg="${a.id}"` : ''}>${renderAnswer(a.streaming ? hidePartialMarker(a.content) : a.content, a.payload?.citations || [], propsRef.current.segLookup)}</div>` :`<div class="pl-ask-a pending">${a?.streaming ? tt('pdf.writing') : tt('pdf.noAnswer')}</div>`
    const top = body.scrollTop
    const atEnd = top > 0 && top + body.clientHeight >= body.scrollHeight - 4
    // 인용한 답의 번호가 있으면 눌러서 그 답으로 옮겨 간다(onMemoClick → jumpToQuote)
    const quoted = (t: { quote?: string; quoteMsg?: number }) =>
      t.quote ? `<div class="pl-ask-q-quote"${t.quoteMsg ? ` data-quote-of="${t.quoteMsg}" title="${tt('ai.toQuoted')}"` : ''}>${esc(quotePreview(t.quote, 200))}</div>` : ''
    body.innerHTML = turns.map((t) => `<div class="pl-ask-q" data-msg="${t.id}" title="${tt('pdf.toPanelQ')}">${quoted(t)}${esc(turnLabel(t.q))}</div>${answer(t.a)}`).join('')
    body.scrollTop = atEnd ? body.scrollHeight : top
  }

  /** 근거 문단을 가리는 펼친 질문 카드를 접은 모양으로 잠깐 줄인다(접힘은 저장하지 않는다). 줄인 카드들을 돌려준다 */
  function tuckCards(seg: string) {
    const targets = (index.current.bySeg.get(seg) || []).flatMap((b) => {
      const d = pageDims(b.page)
      const r = pageDivOf(b.page)?.getBoundingClientRect()
      if (!d || !r) return []
      return [{ left: r.left + (b.bbox[0] / d.w) * r.width, right: r.left + (b.bbox[2] / d.w) * r.width, top: r.top + (b.bbox[1] / d.h) * r.height, bottom: r.top + (b.bbox[3] / d.h) * r.height }]
    })
    const covered: Mark[] = []
    viewerRef.current?.querySelectorAll<HTMLElement>('.pl-memo.pl-ask:not(.folded)').forEach((el) => {
      const m = memoById(Number(el.dataset.memo))
      if (!m) return
      cardView.current.set(m.id, { top: el.querySelector('.pl-ask-body')?.scrollTop || 0, aside: el.dataset.aside })
      const c = el.getBoundingClientRect()
      if (targets.some((t) => t.left < c.right && t.right > c.left && t.top < c.bottom && t.bottom > c.top)) covered.push(m)
    })
    covered.forEach((m) => tucked.current.add(m.id))
    new Set(covered.map((m) => m.page)).forEach(paintMemos)
    return covered.map((m) => m.id)
  }

  function showCards(ids: number[]) {
    for (const id of ids) {
      if (!tucked.current.delete(id)) continue
      const m = memoById(id)
      if (!m) continue
      paintMemos(m.page)
      viewerRef.current?.querySelector(`.pl-memo[data-memo="${id}"] .pl-ask-body`)?.scrollTo({ top: cardView.current.get(id)?.top || 0 })
    }
  }

  function startEdit(el: HTMLElement) {
    const ta0 = el.querySelector(':scope > textarea') as HTMLTextAreaElement | null
    if (ta0) {
      ta0.focus()
      return
    }
    const id = Number(el.dataset.memo)
    const m = memoById(id)
    if (!m) return
    el.classList.add('editing')
    el.classList.remove('folded')
    if (m.folded) propsRef.current.onMemoChange?.(id, { folded: false })
    el.querySelector(':scope > .pl-memo-text')?.remove()
    const ta = document.createElement('textarea')
    ta.className = 'pl-memo-edit'
    ta.value = m.note
    ta.placeholder = tt('pdf.memoPh')
    ta.setAttribute('aria-label', tt('pdf.memoAria'))
    const tools = document.createElement('div')
    tools.className = 'pl-memo-tools'
    tools.innerHTML =
      MARK_COLORS.map(([c, n]) => `<button type="button" class="pl-memo-color c-${c}${m.color === c ? ' on' : ''}" data-color="${c}" title="${n}" aria-label="${n}"></button>`).join('') +
      `<span class="grow"></span><button type="button" class="pl-memo-del" title="${tt('pdf.memoDel')}">${tt('c.delete')}</button><button type="button" class="pl-memo-ok" title="${tt('pdf.memoDone')}">${tt('c.close')}</button>`
    el.append(ta, tools)
    updateMemo(el, { ...m, folded: false })
    paintMemoLinks(m.page)
    ta.focus()
    ta.setSelectionRange(ta.value.length, ta.value.length)
  }

  function endEdit(el: HTMLElement) {
    if (!el.classList.contains('editing')) return
    el.classList.remove('editing')
    el.querySelector(':scope > textarea')?.remove()
    el.querySelector(':scope > .pl-memo-tools')?.remove()
    const t = document.createElement('div')
    t.className = 'pl-memo-text'
    el.appendChild(t)
    const id = Number(el.dataset.memo)
    const m = memoById(id)
    if (m) {
      updateMemo(el, m)
      paintMemoLinks(m.page)
    }
    propsRef.current.onMemoDone?.(id)
  }

  // 번역 문장에 마우스를 올리는 동안 짝인 원문 문장을 칠한다(쪽을 넘는 문장은 쪽마다 그 쪽에 든 부분)
  // (쪽이 다시 그려지면 pdf.js가 쪽 안을 비우므로 그릴 때마다 다시 칠한다: paintPage에서 부른다)
  const sentMarks = useRef<HTMLElement[]>([])
  function markSentPage(page: number) {
    const div = pageDivOf(page)
    sentMarks.current = sentMarks.current.filter((d) => {
      if (d.isConnected && d.parentElement !== div) return true
      d.remove()
      return false
    })
    const h = propsRef.current.hoverSent
    if (!h || propsRef.current.overlay || !div) return
    const blocks = (index.current.bySeg.get(h.seg) || []).filter((b) => b.page === page)
    const layer = div.querySelector(':scope > .textLayer')
    const dims = pageDims(page)
    if (!blocks.length || !layer?.childElementCount || !dims) return
    const boxes = blocks.map((b) => [b.bbox[0] / dims.w, b.bbox[1] / dims.h, b.bbox[2] / dims.w, b.bbox[3] / dims.h])
    markSourceSentence(layerNodes(layer, boxes), div, h.src, sentMarks.current)
  }
  useEffect(() => {
    sentMarks.current.forEach((d) => d.remove())
    sentMarks.current = []
    const h = props.hoverSent
    if (h) new Set((index.current.bySeg.get(h.seg) || []).map((b) => b.page)).forEach((p) => markSentPage(p))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.hoverSent, props.overlay])

  // 하이라이트 대상이 바뀌면 관련 페이지만 다시 그린다
  const prevMarked = useRef<number[]>([])
  useEffect(() => {
    const pages = new Set<number>([...prevMarked.current, ...segPages(props.hoverSeg), ...segPages(props.activeSeg), ...segPages(flashSeg.current?.seg || null)])
    pages.forEach((p) => paintPage(p))
    prevMarked.current = [...segPages(props.hoverSeg), ...segPages(props.activeSeg), ...segPages(flashSeg.current?.seg || null)]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.hoverSeg, props.activeSeg])

  // ----- pdf.js 초기화 -----
  useEffect(() => {
    const container = containerRef.current!
    const bus = new EventBus()
    eventBus.current = bus
    const linkService = new PDFLinkService({ eventBus: bus, externalLinkTarget: LinkTarget.BLANK, externalLinkRel: 'noopener noreferrer nofollow' } as any)
    const findController = new PDFFindController({ eventBus: bus, linkService })
    const viewer = new PDFViewer({
      container,
      viewer: viewerRef.current!,
      eventBus: bus,
      linkService,
      findController,
      removePageBorders: false,
      // 성능: 너무 큰 캔버스는 피한다
      maxCanvasPixels: 2 ** 25,
    } as any)
    linkService.setViewer(viewer)
    pdfViewer.current = viewer
    let destroyed = false
    let restored = false

    // 마지막으로 읽던 위치 복원.
    // 처음 열 때는 화면 배치(옆 칸·패널 크기)가 몇 프레임에 걸쳐 정해지므로, 한 번 스크롤하고 끝내면
    // 맨 앞으로 되돌아가는 일이 있다. 그래서 잠시(약 1.5초) 동안 목표 위치를 유지하고, 사용자가 직접
    // 스크롤하거나 누르면 바로 멈춘다.
    function restorePosition(init: { page: number; offset: number }) {
      let userMoved = false
      let silent = false
      const onUser = () => {
        userMoved = true
      }
      cancelRestore.current = () => {
        userMoved = true
        silent = true
      }
      const evs = ['wheel', 'pointerdown', 'keydown', 'touchstart'] as const
      evs.forEach((ev) => container.addEventListener(ev, onUser, { passive: true }))
      // 탭이 뒤에서 열린 경우(보이지 않는 동안)에는 화면이 보이기 시작한 뒤부터 시간을 잰다.
      // requestAnimationFrame은 보이지 않는 탭에서 멈추므로 setTimeout으로 반복한다.
      let visibleSince = document.hidden ? 0 : performance.now()
      const onVis = () => {
        if (!document.hidden && !visibleSince) visibleSince = performance.now()
      }
      document.addEventListener('visibilitychange', onVis)
      const step = () => {
        if (destroyed) return
        const pv = viewer.getPageView(init.page - 1)
        if (!userMoved && pv?.div && pv.div.clientHeight > 0) {
          // reportView()는 화면 위에서 60px 내려온 지점을 기준으로 저장하므로 같은 기준으로 되돌린다
          const target = Math.max(0, pv.div.offsetTop + (init.offset || 0) * pv.div.clientHeight - VIEW_REF_PX)
          if (Math.abs(container.scrollTop - target) > 2) {
            if (viewer.currentPageNumber !== init.page) viewer.currentPageNumber = init.page
            container.scrollTop = target
          }
        }
        if (userMoved || (visibleSince && performance.now() - visibleSince > 1500)) {
          evs.forEach((ev) => container.removeEventListener(ev, onUser))
          document.removeEventListener('visibilitychange', onVis)
          cancelRestore.current = null
          restored = true
          if (!silent && !propsRef.current.follower) reportView()
          return
        }
        setTimeout(step, 50)
      }
      step()
    }

    bus.on('pagesinit', () => {
      const init = propsRef.current.initial
      viewer.currentScaleValue = init?.scale || 'page-width'
      propsRef.current.onPages(viewer.pagesCount)
      if (init && init.page > 0 && init.page <= viewer.pagesCount) restorePosition(init)
      else restored = true
    })

    // 칸 크기가 바뀌면(창 크기, 대조 막대, AI 패널) '폭 맞춤' 같은 배율을 다시 계산한다.
    // pdf.js는 배율을 바꿀 때 보고 있던 위치를 유지한다.
    let lastWidth = 0
    const ro = new ResizeObserver(() => {
      const w = container.clientWidth
      if (!w || Math.abs(w - lastWidth) < 2) return
      lastWidth = w
      const v = String(viewer.currentScaleValue || '')
      if (viewer.pagesCount && ['page-width', 'page-fit', 'auto'].includes(v)) viewer.currentScaleValue = v
    })
    ro.observe(container)
    bus.on('pagerender', (e: any) => paintTr(e.pageNumber, true))
    bus.on('pagerendered', (e: any) => {
      paintPage(e.pageNumber)
      if (!pageDivOf(e.pageNumber)?.querySelector(':scope > .pl-mark-layer')) paintMarks(e.pageNumber)
      if (!pageDivOf(e.pageNumber)?.querySelector(':scope > .pl-memo-layer')) paintMemos(e.pageNumber)
      else paintMemoLinks(e.pageNumber) // 배율이 바뀌면 메모(크기는 그대로)와 글 사이 점선을 다시 잇는다
      if (!propsRef.current.overlay) askEnPairs(e.pageNumber) // 원문으로 보는 쪽을 처음 그렸으면 번역 글에 칠한 것의 원문 자리를(겹쳐 보기는 paintTr이)
      if (!propsRef.current.overlay || e.cssTransform || e.isDetailView) return
      paintTr(e.pageNumber, false)
    })
    bus.on('textlayerrendered', (e: any) => paintPage(e.pageNumber))
    // pdf.js는 배율을 바꿀 때 쪽 안의 다른 층을 지운다. 지워지는 즉시 다시 붙여 원문이 깜박이지 않게 한다.
    const mo = new MutationObserver((records) => {
      const seen = new Set<HTMLElement>()
      for (const r of records) {
        const div = r.target as HTMLElement
        if (seen.has(div) || !div.dataset?.pageNumber) continue
        seen.add(div)
        const n = Number(div.dataset.pageNumber)
        if (propsRef.current.overlay && div.querySelector(':scope > .canvasWrapper') && !div.querySelector(':scope > .pl-tr-layer')) paintTr(n, true)
        if (!div.querySelector(':scope > .pl-overlay')) paintPage(n)
        if (marksIdx.current.rects.has(n) && !div.querySelector(':scope > .pl-mark-layer')) paintMarks(n)
        if (marksIdx.current.memos.has(n) && !div.querySelector(':scope > .pl-memo-layer')) paintMemos(n)
      }
    })
    bus.on('pagesinit', () => {
      for (let i = 0; i < viewer.pagesCount; i++) {
        const div = viewer.getPageView(i)?.div
        if (div) mo.observe(div, { childList: true })
      }
    })
    bus.on('scalechanging', (e: any) => propsRef.current.onScale(e.scale, e.presetValue || String(e.scale)))
    bus.on('updatefindmatchescount', (e: any) => {
      propsRef.current.onFindStatus({ current: e.matchesCount?.current || 0, total: e.matchesCount?.total || 0, state: 'count' })
    })
    bus.on('updatefindcontrolstate', (e: any) => {
      const states = ['found', 'notfound', 'wrapped', 'pending']
      propsRef.current.onFindStatus({ current: e.matchesCount?.current || 0, total: e.matchesCount?.total || 0, state: states[e.state] || 'found' })
    })

    // 휴대폰처럼 이 PC가 아닌 곳(https)에서는 한 번 받은 PDF를 기기에 보관해 두었다가 다음부터 바로 연다.
    // 논문 번호가 파일 내용의 해시라 같은 주소의 PDF는 바뀌지 않는다.
    const pdfUrl = propsRef.current.pdfUrl
    const keep = location.protocol === 'https:' && 'caches' in window
    let task: any = null
    ;(async () => {
      const hit = keep ? await caches.open(PDF_CACHE).then((c) => c.match(pdfUrl)).catch(() => undefined) : undefined
      const data = hit ? new Uint8Array(await hit.arrayBuffer()) : null
      if (destroyed) return
      task = pdfjsLib.getDocument({
        ...(data ? { data } : { url: pdfUrl }),
        cMapUrl: '/pdfjs/cmaps/',
        cMapPacked: true,
        standardFontDataUrl: '/pdfjs/standard_fonts/',
        wasmUrl: '/pdfjs/wasm/',
        iccUrl: '/pdfjs/iccs/',
        isEvalSupported: false,
        // 보이는 쪽에 필요한 부분만 나눠 받는다. 파일 전체를 뒤에서 미리 받으면 휴대폰(Tailscale 중계로 느릴 때)에서
        // 지금 볼 쪽을 받을 몫까지 써 버려 논문이 늦게 열린다. 이 PC에서는 어느 쪽이든 바로 받는다.
        disableStream: true,
        disableAutoFetch: true,
      } as any)
      task.promise.then(
        (pdf: any) => {
          if (destroyed) return
          viewer.setDocument(pdf)
          linkService.setDocument(pdf, null)
          if (!keep || data) return
          // 첫 쪽이 보인 뒤 나머지를 마저 받아 기기에 보관한다(이미 받은 부분은 다시 받지 않는다)
          bus.on(
            'pagerendered',
            () =>
              setTimeout(async () => {
                try {
                  if (destroyed) return
                  const all = await pdf.getData()
                  await (await caches.open(PDF_CACHE)).put(pdfUrl, new Response(all, { headers: { 'Content-Type': 'application/pdf' } }))
                } catch {
                  /* 보관하지 못하면 다음에 다시 받는다 */
                }
              }, 3000),
            { once: true },
          )
        },
        // 이미 치운 칸(원문 나란히를 빠르게 끄고 켬)의 'Loading aborted'는 알리지 않는다
        (err: any) => !destroyed && propsRef.current.onError(tt('pdf.openFailed')(err?.message || String(err))),
      )
    })()

    // 스크롤 → 현재 위치 보고(동기화·위치 저장)
    let raf = 0
    const onInput = () => {
      lastInput.current = performance.now()
    }
    const inputEvs = ['wheel', 'pointerdown', 'keydown', 'touchstart', 'touchmove'] as const
    inputEvs.forEach((ev) => container.addEventListener(ev, onInput, { passive: true }))
    const onScroll = () => {
      if (raf) return
      raf = requestAnimationFrame(() => {
        raf = 0
        if (!restored || performance.now() < ignoreScrollUntil.current) return
        if (propsRef.current.follower && performance.now() - lastInput.current > 1000) return
        reportView()
      })
    }
    container.addEventListener('scroll', onScroll, { passive: true })

    return () => {
      destroyed = true
      ro.disconnect()
      mo.disconnect()
      container.removeEventListener('scroll', onScroll)
      inputEvs.forEach((ev) => container.removeEventListener(ev, onInput))
      try {
        viewer.setDocument(null as any)
      } catch {
        /* empty */
      }
      task?.destroy()
      pdfViewer.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.pdfUrl])

  /** 지금 보고 있는 자리: 화면 위쪽에서 조금 내려온 지점의 쪽 번호·쪽 안 비율, 가로 스크롤 비율 */
  function computeView(): { page: number; offset: number; x: number } | null {
    const viewer = pdfViewer.current
    const container = containerRef.current
    if (!viewer || !container || !viewer.pagesCount) return null
    const top = container.scrollTop + VIEW_REF_PX // 화면 위쪽에서 조금 내려온 지점 기준
    let page = viewer.currentPageNumber || 1
    // 정확한 페이지: offsetTop 기준
    for (let i = 0; i < viewer.pagesCount; i++) {
      const div = viewer.getPageView(i)?.div
      if (!div) continue
      if (div.offsetTop <= top && top < div.offsetTop + div.clientHeight + 12) {
        page = i + 1
        break
      }
    }
    const div = viewer.getPageView(page - 1)?.div
    const offset = div ? Math.max(0, Math.min(1, (top - div.offsetTop) / Math.max(1, div.clientHeight))) : 0
    const maxX = container.scrollWidth - container.clientWidth
    const x = maxX > 0 ? container.scrollLeft / maxX : 0
    return { page, offset, x }
  }

  function reportView() {
    const viewer = pdfViewer.current
    const v = computeView()
    if (!viewer || !v) return
    const { page, offset, x } = v
    // 이 지점에 걸친(또는 바로 아래의) 첫 블록
    let topSeg: string | null = null
    const dims = pageDims(page)
    if (dims) {
      const y = offset * dims.h
      const blocks = (index.current.byPage.get(page) || []).filter((b) => b.seg && !SKIP_KINDS.has(b.kind))
      const candidates = blocks.filter((b) => b.bbox[3] >= y)
      // 읽기 순서상 앞쪽 단부터 보지 않도록 '세로 위치'로 고른다
      candidates.sort((a, b) => a.bbox[1] - b.bbox[1])
      topSeg = candidates[0]?.seg || blocks[blocks.length - 1]?.seg || null
    }
    propsRef.current.onView({ page, offset, scale: String(viewer.currentScaleValue || viewer.currentScale), topSeg, x })
  }

  // ----- 텍스트 선택 / 클릭 / 영역 지정 -----
  useEffect(() => {
    const container = containerRef.current!

    const pageOf = (el: Element | null) => el?.closest('.page[data-page-number]') as HTMLElement | null

    const segsInRects = (rects: { page: number; nb: number[] }[]) => {
      const out: string[] = []
      for (const r of rects) {
        const dims = pageDims(r.page)
        if (!dims) continue
        const bx = [r.nb[0] * dims.w, r.nb[1] * dims.h, r.nb[2] * dims.w, r.nb[3] * dims.h]
        for (const b of index.current.byPage.get(r.page) || []) {
          if (!b.seg || SKIP_KINDS.has(b.kind)) continue
          const ix = Math.min(bx[2], b.bbox[2]) - Math.max(bx[0], b.bbox[0])
          const iy = Math.min(bx[3], b.bbox[3]) - Math.max(bx[1], b.bbox[1])
          if (ix > 0 && iy > 0 && !out.includes(b.seg)) out.push(b.seg)
        }
      }
      return out
    }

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

    const onMouseUp = () => {
      if (propsRef.current.regionMode) return
      setTimeout(reportSelection, 0)
    }
    const reportSelection = () => {
      const sel = window.getSelection()
      if (!sel || sel.isCollapsed || !sel.rangeCount) {
        propsRef.current.onSelectText(null, null)
        return
      }
      const range = sel.getRangeAt(0)
      if (!container.contains(range.commonAncestorContainer)) return
      // 메모·질문 카드 안에서 고른 글(메모를 고치는 칸, 카드의 답)은 원문 선택이 아니다(카드의 답은 Reader가 answerquote로 '질문하기'를 띄운다).
      // 예전에는 글자 커서가 메모 안에 있는지로 봤는데, 카드 칸에 커서를 둔 채 번역 상자의 글을 고르면(상자는 mousedown을 막아 커서가 그대로) 막대가 안 떴다
      const common = range.commonAncestorContainer
      if ((common.nodeType === Node.ELEMENT_NODE ? (common as Element) : common.parentElement)?.closest('.pl-memo')) return
      const trText = overlayText(sel)
      const text = (trText ?? sel.toString()).replace(/\s+\n/g, '\n').trim()
      if (!text) return
      const rects: { page: number; nb: number[] }[] = []
      let firstPage = 0
      for (const cr of Array.from(range.getClientRects())) {
        if (cr.width < 1 || cr.height < 1) continue
        const el = document.elementFromPoint(cr.left + Math.min(2, cr.width / 2), cr.top + cr.height / 2)
        const pageDiv = pageOf(el)
        if (!pageDiv) continue
        const pr = pageDiv.getBoundingClientRect()
        const page = Number(pageDiv.dataset.pageNumber)
        if (!firstPage) firstPage = page
        rects.push({ page, nb: [(cr.left - pr.left) / pr.width, (cr.top - pr.top) / pr.height, (cr.right - pr.left) / pr.width, (cr.bottom - pr.top) / pr.height] })
      }
      if (!firstPage) {
        const p = pageOf(range.startContainer.parentElement)
        firstPage = p ? Number(p.dataset.pageNumber) : 1
      }
      const all = Array.from(range.getClientRects()).filter((r) => r.width > 0)
      const anchor = all.length ? all[all.length - 1] : range.getBoundingClientRect()
      const segIds = segsInRects(rects)
      // 겹쳐 보기의 번역 상자에서 고른 경우: 상자에 적힌 문단 번호가 가장 정확하다
      container.querySelectorAll('.pl-tr[data-seg]').forEach((el) => {
        const id = (el as HTMLElement).dataset.seg!
        if (sel.containsNode(el, true) && !segIds.includes(id)) segIds.push(id)
      })
      propsRef.current.onSelectText({ text, page: firstPage, segIds, source: 'pdf', at: markSpot(range, anchor, trText !== null) }, anchor)
    }
    /** 형광펜·메모를 붙일 자리: 번역 상자에서 고른 글은 문단마다의 번역 글 조각, 원문 글자 층에서 고른 글은 쪽 위 네모.
     *  메모는 고른 글 끝의 오른쪽에 붙인다 */
    const markSpot = (range: Range, end: DOMRect, inTr: boolean): Selection['at'] => {
      const endNode = range.endContainer.nodeType === Node.ELEMENT_NODE ? (range.endContainer as Element) : range.endContainer.parentElement
      const endPage = pageOf(endNode) || pageOf(document.elementFromPoint(end.left + 1, end.top + end.height / 2))
      if (!endPage) return undefined
      const pr = endPage.getBoundingClientRect()
      const point = { page: Number(endPage.dataset.pageNumber), x: Math.min(1, Math.max(0, (end.right - pr.left) / pr.width + 0.006)), y: Math.min(1, Math.max(0, (end.top - pr.top) / pr.height)) }
      if (inTr) {
        const groups = new Map<string, Element[]>()
        container.querySelectorAll('.pl-tr[data-seg]:not(.reveal)').forEach((box) => {
          const seg = (box as HTMLElement).dataset.seg!
          const t = box.querySelector('.pl-tr-text')
          if (!t) return
          if (!groups.has(seg)) groups.set(seg, [])
          groups.get(seg)!.push(t)
        })
        const ko = koPartsOf(range, groups)
        return ko.length ? { ko, ...point } : undefined
      }
      const rects = pdfRectsOf(range)
      return rects.length ? { rects, ...point } : undefined
    }
    const stopTouchSelect = onTouchSelect(container, () => {
      if (!propsRef.current.regionMode) reportSelection()
    })

    /** 쪽 위 화면 위치에 있는 문단 블록(머리말·꼬리말 빼고) */
    const blockAt = (pageDiv: HTMLElement, cx: number, cy: number) => {
      const page = Number(pageDiv.dataset.pageNumber)
      const dims = pageDims(page)
      if (!dims) return undefined
      const pr = pageDiv.getBoundingClientRect()
      const x = ((cx - pr.left) / pr.width) * dims.w
      const y = ((cy - pr.top) / pr.height) * dims.h
      return (index.current.byPage.get(page) || []).find(
        (b) => b.seg && !SKIP_KINDS.has(b.kind) && x >= b.bbox[0] - 2 && x <= b.bbox[2] + 2 && y >= b.bbox[1] - 2 && y <= b.bbox[3] + 2,
      )
    }

    const onClick = (ev: MouseEvent) => {
      figVerdict = 'skip' // 그림 막대는 아래에서 'ok'로 바꾼 자리에서만(링크·형광펜·메모를 누른 것은 아님)
      if (propsRef.current.regionMode) return
      const target = ev.target as HTMLElement
      if (target.closest('.pl-memo')) return // 메모는 onMemoClick에서
      // 메모 붙이기: 누른 자리에 새 메모
      if (propsRef.current.memoMode) {
        const pageDiv = pageOf(target)
        if (!pageDiv) return
        const pr = pageDiv.getBoundingClientRect()
        const f = (v: number) => Math.min(1, Math.max(0, v))
        propsRef.current.onPlaceMemo?.(Number(pageDiv.dataset.pageNumber), f((ev.clientX - pr.left) / pr.width), f((ev.clientY - pr.top) / pr.height))
        return
      }
      const sel = window.getSelection()
      if (sel && !sel.isCollapsed) return
      if (target.closest('a, .annotationLayer section')) return
      const trBox = target.closest('.pl-tr') as HTMLElement | null
      // 번역 속 'Fig. 3', 'Eq. (5)' 같은 참조를 누르면 그 자리로(인용 묶음의 쉼표면 첫 번호로)
      const xr = xrefAt(target)
      if (xr?.dataset.xt && xr.dataset.xk) {
        propsRef.current.onXref?.(xr.dataset.xt as XrefType, xr.dataset.xk, trBox?.dataset.seg || null, 'pdf')
        return
      }
      // 칠한 형광펜을 누르면 색 바꾸기·지우기 막대
      const spot = new DOMRect(ev.clientX - 1, ev.clientY - 10, 2, 20)
      const km = trBox ? koMarkAt(ev.clientX, ev.clientY) : null
      if (km !== null) {
        propsRef.current.onMarkClick?.(km, spot)
        return
      }
      if (trBox?.dataset.seg) {
        figVerdict = 'ok'
        propsRef.current.onClickSeg(trBox.dataset.seg)
        return
      }
      const pageDiv = pageOf(target)
      if (!pageDiv) {
        propsRef.current.onClickSeg(null) // 쪽 바깥(회색 바탕)
        return
      }
      const pr = pageDiv.getBoundingClientRect()
      const page = Number(pageDiv.dataset.pageNumber)
      const nx = (ev.clientX - pr.left) / pr.width
      const ny = (ev.clientY - pr.top) / pr.height
      const mk = (marksIdx.current.rects.get(page) || []).find(({ r }) => nx >= r[1] && nx <= r[3] && ny >= r[2] - 0.002 && ny <= r[4] + 0.002)
      if (mk) {
        propsRef.current.onMarkClick?.(mk.id, spot)
        return
      }
      if (!pageDims(page)) return
      const hit = blockAt(pageDiv, ev.clientX, ev.clientY)
      // PDF 안에 링크가 없는 논문(Word로 만든 것 등): 원문 글자 'Fig. 2', '식 (1)', '[3]', 위첨자 '(4)'를 누르면 그리로 간다
      const ref = pdfRefAt(ev.clientX, ev.clientY, hit?.seg)
      if (ref) {
        propsRef.current.onXref?.(ref.type, ref.key, hit?.seg || null, 'pdf')
        return
      }
      figVerdict = 'ok'
      propsRef.current.onClickSeg(hit?.seg || null)
    }
    // 그림·표 막대는 제자리에서 누르고 뗀 것(mouseup)으로 정한다: 본문 글을 한 번 누른 뒤에는 pdf.js가 글자 층 끝 요소(endOfContent)를
    // 옮겨 그다음 누름의 click이 오지 않을 때가 있다. click이 오면(mouseup 바로 뒤) 그 판단(figVerdict)을 따르고, 안 오면 메모·링크가 아닌지만 본다
    let figVerdict: 'none' | 'ok' | 'skip' = 'none'
    let figDown: { x: number; y: number } | null = null
    const onFigDown = (ev: PointerEvent) => {
      figDown = ev.button === 0 ? { x: ev.clientX, y: ev.clientY } : null
    }
    const onFigUp = (ev: MouseEvent) => {
      const d = figDown
      figDown = null
      if (!d || ev.button !== 0 || Math.hypot(ev.clientX - d.x, ev.clientY - d.y) > 5) return
      figVerdict = 'none'
      setTimeout(() => {
        const p = propsRef.current
        const t = ev.target as Element
        const lost = figVerdict === 'none' && !p.regionMode && !p.memoMode && !t.closest?.('.pl-memo, a, .annotationLayer section') && !xrefAt(t) && !onRectMark(ev)
        if (figVerdict === 'ok' || lost) {
          const s = window.getSelection()
          if (!s || s.isCollapsed) reportFigure(ev)
        }
      }, 0)
    }
    /** 원문에 칠한 형광펜·밑줄 위인가(click을 놓쳤을 때 그 막대 대신 그림 막대를 띄우지 않게) */
    const onRectMark = (ev: MouseEvent) => {
      const pageDiv = pageOf(document.elementFromPoint(ev.clientX, ev.clientY))
      if (!pageDiv) return false
      const pr = pageDiv.getBoundingClientRect()
      const nx = (ev.clientX - pr.left) / pr.width
      const ny = (ev.clientY - pr.top) / pr.height
      return (marksIdx.current.rects.get(Number(pageDiv.dataset.pageNumber)) || []).some(({ r }) => nx >= r[1] && nx <= r[3] && ny >= r[2] - 0.002 && ny <= r[4] + 0.002)
    }
    /** 그림·표(캡션 포함)를 한 번 누르면 그 영역과 화면 위치를 알린다(Reader가 메모·쉽게 설명·질문 막대를 띄운다).
     *  두 번 눌러 낱말을 고르거나 Shift로 넓히는 것은 글 고르기라 띄우지 않는다 */
    const reportFigure = (ev: MouseEvent) => {
      const p = propsRef.current
      if (!p.onFigure || !p.structure || ev.detail > 1 || ev.shiftKey) return
      const pageDiv = pageOf(ev.target as Element) || pageOf(document.elementFromPoint(ev.clientX, ev.clientY))
      if (!pageDiv) return
      const page = Number(pageDiv.dataset.pageNumber)
      const dims = pageDims(page)
      if (!dims) return
      const pr = pageDiv.getBoundingClientRect()
      const sx = pr.width / dims.w
      const sy = pr.height / dims.h
      const hit = figureAt(p.structure, page, (ev.clientX - pr.left) / sx, (ev.clientY - pr.top) / sy)
      if (!hit) return
      const box = new DOMRect(pr.left + hit.box[0] * sx, pr.top + hit.box[1] * sy, (hit.box[2] - hit.box[0]) * sx, (hit.box[3] - hit.box[1]) * sy)
      p.onFigure(hit, new DOMRect(ev.clientX - 1, ev.clientY - 10, 2, 20), box)
    }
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
            const ann = pdf && st ? (await (await pdf.getPage(page)).getAnnotations()).find((a: any) => a.id === id) : null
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
    const linkPop = attachLinkPreview(container, findLink, preview)
    eventBus.current?.on('scalechanging', linkPop.close)
    // 질문 카드 답의 근거 칩: AI 패널처럼 근거 문장을 미리 보고, 누르면 그리로
    const citePop = attachLinkPreview(
      container,
      (ev) => citeLink(ev, '.pl-ask-a button.cite', (b) => cite(b)),
      async (t) => citeContent(propsRef.current.segLookup, t),
    )
    const cite = (b: HTMLElement) => {
      citePop.close() // 단추는 pointerdown을 막아 mousedown으로 닫히지 않는다
      const seg = b.dataset.seg
      if (seg) propsRef.current.onCite?.(seg, b.dataset.quote || undefined, tuckCards(seg))
    }
    eventBus.current?.on('scalechanging', citePop.close)
    container.addEventListener('mouseover', onLinkOver)
    container.addEventListener('mouseleave', onLinkLeave)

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
    const noGesture = (ev: Event) => ev.preventDefault() // Safari의 두 손가락 동작(화면 전체 확대)

    // 겹쳐 보기: 문단 위에 올리면 같은 문단의 상자(다른 단·쪽에 이어지는 부분 포함)를 함께 표시하고
    // '원문' 단추를 띄운다. 단추를 누르면 그 문단만 원문을 보여 준다.
    let hoverBox: HTMLElement | null = null
    let hoverTimer: any = null
    const clearHover = () => {
      clearTimeout(hoverTimer)
      if (!hoverBox) return
      const seg = hoverBox.dataset.seg
      hoverBox.querySelector(':scope > .pl-tr-chip.hover-chip')?.remove()
      container.querySelectorAll(`.pl-tr[data-seg="${seg}"]`).forEach((el) => el.classList.remove('hov'))
      hoverBox = null
    }
    const onOver = (ev: MouseEvent) => {
      const box = (ev.target as Element).closest?.('.pl-tr') as HTMLElement | null
      if (box === hoverBox) return
      clearHover()
      // 글을 끌어 고르는 중에는 띄우지 않는다
      if (!box || box.classList.contains('reveal') || propsRef.current.regionMode || ev.buttons & 1) return
      hoverBox = box
      // 마우스가 지나가기만 할 때 깜박이지 않도록 조금 머문 뒤에 표시한다
      hoverTimer = setTimeout(() => {
        if (hoverBox !== box || !box.isConnected) return
        container.querySelectorAll(`.pl-tr[data-seg="${box.dataset.seg}"]`).forEach((el) => el.classList.add('hov'))
        const chip = makeChip(box.dataset.seg!, false)
        chip.classList.add('hover-chip')
        box.appendChild(chip)
      }, 220)
    }
    const onOut = (ev: MouseEvent) => {
      const to = ev.relatedTarget as Element | null
      if (hoverBox && (!to || !hoverBox.contains(to))) clearHover()
    }
    const onChip = (ev: MouseEvent) => {
      const chip = (ev.target as Element).closest?.('.pl-tr-chip') as HTMLElement | null
      if (!chip) return
      ev.preventDefault()
      ev.stopPropagation()
      if (ev.type !== 'click') return
      const seg = chip.dataset.seg!
      const eng = engineRef()
      if (eng.revealed.has(seg)) eng.revealed.delete(seg)
      else eng.revealed.add(seg)
      clearHover()
      eng.pagesOf(seg).forEach((p) => paintTr(p))
      propsRef.current.onRevealed?.(Array.from(eng.revealed))
    }
    // 번역 상자에서 시작한 끌기 선택은 직접 처리한다. 브라우저에 맡기면 마우스가 상자 밖(문단 사이, 원문 수식 위 등)에
    // 있을 때 선택 끝이 그 쪽의 첫 상자로 튀거나 숨은 원문 글자로 번진다. 마우스가 상자 밖이면 가장 가까운 상자까지만 고른다.
    type Caret = { node: Node; offset: number }
    let trDrag: { anchor: Caret; x: number; y: number; raf: number } | null = null
    const caretAt = (x: number, y: number): Caret | null => {
      const d = document as any
      const r = d.caretRangeFromPoint?.(x, y) as Range | null
      if (r) return { node: r.startContainer, offset: r.startOffset }
      const p = d.caretPositionFromPoint?.(x, y)
      return p ? { node: p.offsetNode, offset: p.offset } : null
    }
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

    // 포스트잇 메모: 위 막대를 끌어 옮기고(접힌 메모는 통째로), 글을 누르면 그 자리에서 고친다
    let memoDrag: { el: HTMLElement; page: HTMLElement; id: number; pointer: number; dx: number; dy: number; x0: number; y0: number; moved: boolean } | null = null
    let memoDragged = 0 // 끌기를 마친 때(바로 뒤따르는 click은 누른 것으로 치지 않는다)
    const onMemoDown = (ev: PointerEvent) => {
      const t = ev.target as Element
      const el = t.closest?.('.pl-memo') as HTMLElement | null
      if (!el) {
        // 메모 밖을 누르면 쓰기를 마친다(번역 상자는 글 고르기를 직접 처리하느라 글 칸의 커서가 그대로 남는다)
        container.querySelectorAll('.pl-memo.editing').forEach((m) => endEdit(m as HTMLElement))
        return
      }
      if (t.closest('button')) {
        ev.preventDefault() // 고치는 칸의 글자 커서를 그대로 둔다
        return
      }
      if (ev.button !== 0 || (!t.closest('.pl-memo-bar') && !el.classList.contains('folded'))) return
      const page = pageOf(el)
      if (!page) return
      ev.preventDefault()
      const r = el.getBoundingClientRect()
      memoDrag = { el, page, id: Number(el.dataset.memo), pointer: ev.pointerId, dx: ev.clientX - r.left, dy: ev.clientY - r.top, x0: ev.clientX, y0: ev.clientY, moved: false }
      el.setPointerCapture(ev.pointerId)
    }
    const onMemoMove = (ev: PointerEvent) => {
      const d = memoDrag
      if (!d || ev.pointerId !== d.pointer) return
      if (!d.moved && Math.hypot(ev.clientX - d.x0, ev.clientY - d.y0) < 4) return
      d.moved = true
      d.el.classList.add('dragging')
      const pr = d.page.getBoundingClientRect()
      const out = d.el.classList.contains('pl-ask') && d.el.classList.contains('folded') ? ASK_OUT_PX : 0
      const left = Math.min(Math.max(0, ev.clientX - d.dx - pr.left), Math.max(0, pr.width - d.el.offsetWidth + out))
      const top = Math.min(Math.max(0, ev.clientY - d.dy - pr.top), Math.max(0, pr.height - d.el.offsetHeight))
      d.el.style.left = `${(100 * left) / pr.width}%`
      d.el.style.top = `${(100 * top) / pr.height}%`
      paintMemoLinks(Number(d.page.dataset.pageNumber))
    }
    const onMemoUp = (ev: PointerEvent) => {
      const d = memoDrag
      if (!d || ev.pointerId !== d.pointer) return
      memoDrag = null
      if (!d.moved) return
      memoDragged = performance.now()
      d.el.classList.remove('dragging')
      if (ev.type === 'pointercancel') {
        const m = memoById(d.id)
        if (m) {
          updateMemo(d.el, m)
          paintMemoLinks(m.page)
        }
        return
      }
      // 펼친 질문 카드는 잠깐 비켜 두기만 한다(자리는 접은 물음표의 것. 큰 카드는 쪽 안으로 당겨 그리므로 그 자리를 저장하면 접었을 때 물음표가 엉뚱한 곳으로 간다)
      if (d.el.classList.contains('pl-ask') && !d.el.classList.contains('folded')) {
        d.el.dataset.aside = `${d.el.style.left}|${d.el.style.top}`
        return
      }
      const pr = d.page.getBoundingClientRect()
      const r = d.el.getBoundingClientRect()
      const f = (v: number) => Math.min(1, Math.max(0, v))
      propsRef.current.onMemoChange?.(d.id, { x: f((r.left - pr.left) / pr.width), y: f((r.top - pr.top) / pr.height) })
    }
    const onMemoClick = (ev: MouseEvent) => {
      const t = ev.target as Element
      const el = t.closest?.('.pl-memo') as HTMLElement | null
      if (!el) return
      if (performance.now() - memoDragged < 300) return
      const id = Number(el.dataset.memo)
      const btn = t.closest('button') as HTMLElement | null
      const p = propsRef.current
      if (btn?.classList.contains('pl-memo-fold')) {
        const m = memoById(id)
        endEdit(el)
        if (m && memoById(id)) p.onMemoChange?.(id, { folded: !m.folded })
      } else if (btn?.dataset.color) {
        el.querySelectorAll('.pl-memo-color').forEach((b) => b.classList.toggle('on', b === btn))
        p.onMemoChange?.(id, { color: btn.dataset.color as Mark['color'] })
      } else if (btn?.classList.contains('pl-memo-del')) p.onMemoDelete?.(id)
      else if (btn?.classList.contains('pl-memo-ok')) endEdit(el)
      else if (el.classList.contains('folded')) {
        if (tucked.current.has(id)) showCards([id])
        else p.onMemoChange?.(id, { folded: false })
      } else if (btn?.classList.contains('cite')) cite(btn)
      else if (btn?.classList.contains('pl-ask-back-go')) askGoBack(el)
      else if (btn?.classList.contains('pl-ask-back-x')) el.querySelector(':scope > .pl-ask-back')?.remove()
      else if (t.closest('.pl-ask-q-quote[data-quote-of]')) jumpToQuote(el, t.closest('.pl-ask-q-quote') as HTMLElement)
      else if (btn?.classList.contains('pl-ask-unquote')) {
        btn.closest('.pl-ask-quoted')?.remove()
        ;(el.querySelector('.pl-ask-input') as HTMLTextAreaElement | null)?.focus()
      } else if (btn?.classList.contains('pl-ask-open')) {
        const m = memoById(id)
        if (m?.msg) p.onAskOpen?.(m.msg)
      } else if (btn?.classList.contains('pl-ask-send')) askMore(el)
      else if (t.closest('.pl-ask-q')) p.onAskOpen?.(Number((t.closest('.pl-ask-q') as HTMLElement).dataset.msg))
      else if (t.closest('.pl-memo-text')) startEdit(el)
    }
    const onMemoInput = (ev: Event) => {
      const ta = ev.target as HTMLTextAreaElement
      const el = ta.classList?.contains('pl-memo-edit') ? (ta.closest('.pl-memo') as HTMLElement | null) : null
      if (el) propsRef.current.onMemoChange?.(Number(el.dataset.memo), { note: ta.value })
    }
    const onMemoBlur = (ev: FocusEvent) => {
      const el = (ev.target as Element).closest?.('.pl-memo') as HTMLElement | null
      if (!el || !el.classList.contains('editing')) return
      const to = ev.relatedTarget as Node | null
      // 다른 창으로 갔다 오는 경우는 고치던 그대로 둔다
      if ((to && el.contains(to)) || !document.hasFocus()) return
      endEdit(el)
    }
    /** 카드 말풍선의 인용을 누르면: 그 답이 이 카드에 있으면 카드 안에서 그 답으로 옮겨 가 인용한 부분을 칠하고
     *  카드 아래에 '질문으로 돌아가기'를 띄운다. 이 카드에 없는 답(AI 패널에서 인용한 답)이면 AI 패널의 그 답으로 */
    const jumpToQuote = (el: HTMLElement, q: HTMLElement) => {
      const msg = Number(q.dataset.quoteOf)
      const qid = Number((q.closest('.pl-ask-q') as HTMLElement | null)?.dataset.msg)
      const body = el.querySelector(':scope > .pl-ask-body') as HTMLElement | null
      const ans = body?.querySelector(`.pl-ask-a[data-quote-msg="${msg}"]`) as HTMLElement | null
      if (!body || !ans) {
        if (msg) propsRef.current.onAskOpen?.(msg)
        return
      }
      const text = (propsRef.current.messages || []).find((m) => m.id === qid)?.payload?.answerQuote?.text || q.textContent || ''
      el.querySelector(':scope > .pl-ask-back')?.remove()
      const bar = document.createElement('div')
      bar.className = 'xref-back pl-ask-back'
      bar.dataset.top = String(body.scrollTop)
      bar.dataset.msg = String(qid)
      bar.innerHTML = `<button type="button" class="btn small pl-ask-back-go" title="${tt('ai.backTitle')}">${BACK_SVG}${tt('ai.back')}</button><button type="button" class="btn icon small pl-ask-back-x" title="${tt('c.close')}" aria-label="${tt('c.close')}">${CLOSE_SVG}</button>`
      el.insertBefore(bar, body.nextSibling)
      revealQuote(body, ans, text)
    }
    const askGoBack = (el: HTMLElement) => {
      const bar = el.querySelector(':scope > .pl-ask-back') as HTMLElement | null
      const body = el.querySelector(':scope > .pl-ask-body') as HTMLElement | null
      if (!bar || !body) return
      body.scrollTop = Number(bar.dataset.top) || 0
      flashEl(body.querySelector(`.pl-ask-q[data-msg="${bar.dataset.msg}"]`))
      bar.remove()
    }
    /** 질문 카드 아래 칸의 질문을 보낸다(보냈으면 칸을 비우고 대화 끝으로) */
    const askMore = (el: HTMLElement) => {
      const ta = el.querySelector('.pl-ask-input') as HTMLTextAreaElement | null
      const m = memoById(Number(el.dataset.memo))
      const q = ta?.value.trim()
      if (!ta || !m || !q) return
      const ids = askThread(m, propsRef.current.messages || []).map((t) => t.id)
      if (!propsRef.current.onAskMore?.(m, q, ids, cardQuote(el))) return
      ta.value = ''
      el.querySelector(':scope > .pl-ask-quoted')?.remove()
      el.querySelector(':scope > .pl-ask-back')?.remove()
      const body = el.querySelector('.pl-ask-body') as HTMLElement | null
      if (body) requestAnimationFrame(() => (body.scrollTop = body.scrollHeight))
    }
    const onMemoKey = (ev: KeyboardEvent) => {
      const ta = ev.target as HTMLElement
      if (ta.classList?.contains('pl-ask-input')) {
        ev.stopPropagation() // 읽기 화면의 단축키로 가지 않게
        if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) {
          ev.preventDefault()
          askMore(ta.closest('.pl-memo') as HTMLElement)
        } else if (ev.key === 'Escape') (ta as HTMLTextAreaElement).blur()
        return
      }
      if (!ta.classList?.contains('pl-memo-edit')) return
      ev.stopPropagation() // 읽기 화면의 단축키(Ctrl+F, Esc)로 가지 않게
      if (ev.key === 'Escape' || (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey))) {
        ev.preventDefault()
        endEdit(ta.closest('.pl-memo') as HTMLElement)
      }
    }
    container.addEventListener('pointerdown', onMemoDown)
    container.addEventListener('pointermove', onMemoMove)
    container.addEventListener('pointerup', onMemoUp)
    container.addEventListener('pointercancel', onMemoUp)
    container.addEventListener('click', onMemoClick)
    container.addEventListener('input', onMemoInput)
    container.addEventListener('focusout', onMemoBlur)
    container.addEventListener('keydown', onMemoKey)
    container.addEventListener('mousedown', onTrDown)
    container.addEventListener('copy', onCopy)
    window.addEventListener('mousemove', onTrMove)
    window.addEventListener('mouseup', onTrUp)
    container.addEventListener('mouseover', onOver)
    container.addEventListener('mouseout', onOut)
    container.addEventListener('click', onChip, true)
    container.addEventListener('mousedown', onChip, true)
    container.addEventListener('mouseup', onMouseUp)
    container.addEventListener('click', onClick)
    container.addEventListener('pointerdown', onFigDown, true)
    container.addEventListener('mouseup', onFigUp)
    container.addEventListener('pointerdown', onDown)
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
    container.addEventListener('touchstart', onTouchStart, { passive: true })
    container.addEventListener('gesturestart', noGesture)
    return () => {
      stopTouchSelect()
      linkPop.destroy()
      eventBus.current?.off('scalechanging', linkPop.close)
      citePop.destroy()
      eventBus.current?.off('scalechanging', citePop.close)
      container.removeEventListener('mouseover', onLinkOver)
      container.removeEventListener('mouseleave', onLinkLeave)
      container.removeEventListener('pointerdown', onMemoDown)
      container.removeEventListener('pointermove', onMemoMove)
      container.removeEventListener('pointerup', onMemoUp)
      container.removeEventListener('pointercancel', onMemoUp)
      container.removeEventListener('click', onMemoClick)
      container.removeEventListener('input', onMemoInput)
      container.removeEventListener('focusout', onMemoBlur)
      container.removeEventListener('keydown', onMemoKey)
      window.removeEventListener('pointercancel', onCancel)
      container.removeEventListener('touchstart', onTouchStart)
      container.removeEventListener('gesturestart', noGesture)
      container.removeEventListener('mousedown', onTrDown)
      container.removeEventListener('copy', onCopy)
      window.removeEventListener('mousemove', onTrMove)
      window.removeEventListener('mouseup', onTrUp)
      container.removeEventListener('mouseover', onOver)
      container.removeEventListener('mouseout', onOut)
      container.removeEventListener('click', onChip, true)
      container.removeEventListener('mousedown', onChip, true)
      container.removeEventListener('mouseup', onMouseUp)
      container.removeEventListener('click', onClick)
      container.removeEventListener('pointerdown', onFigDown, true)
      container.removeEventListener('mouseup', onFigUp)
      container.removeEventListener('pointerdown', onDown)
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // ----- 빠른 안내(Onboarding의 ReaderTour)가 가리킬 문장 -----
  /** 화면에 다 보이는가(아래 도구 막대는 안내 중 늘 떠 있어 그만큼 뺀다) */
  function tourShown(r: DOMRect) {
    const c = containerRef.current?.getBoundingClientRect()
    return !!c && r.top >= c.top && r.bottom <= c.bottom - 56 && r.left >= c.left - 1 && r.right <= c.right + 1
  }
  /** 문단의 n번째 문장 자리(문단이 처음 나오는 쪽에서). 겹쳐 보기면 번역 상자 글, 아니면 원문 글자 층. 아직 그리지 않았으면 null */
  function tourSentence(seg: string, n: number): DOMRect | null {
    const blocks = index.current.bySeg.get(seg)
    const page = blocks?.[0]?.page
    const div = page ? pageDivOf(page) : null
    const dims = page ? pageDims(page) : null
    if (!blocks || !div || !dims) return null
    const p = propsRef.current
    if (p.overlay && !p.peek) {
      if (!div.querySelector(':scope > .pl-tr-layer')) return null // 번역 상자를 아직 그리지 않은 쪽
      const box = div.querySelector(`.pl-tr[data-seg="${seg}"]:not(.reveal) .pl-tr-text`)
      if (box) return sentenceBox(boxNodes(box), n)
      // 번역이 없거나 '원문'으로 바꿔 둔 문단은 원문 글자 층에서
    }
    const layer = div.querySelector(':scope > .textLayer')
    if (!layer?.childElementCount) return null
    const boxes = blocks.filter((b) => b.page === page).map((b) => [b.bbox[0] / dims.w, b.bbox[1] / dims.h, b.bbox[2] / dims.w, b.bbox[3] / dims.h])
    return sentenceBox(layerNodes(layer, boxes), n)
  }

  useImperativeHandle(ref, () => ({
    goToPage(page: number) {
      const v = pdfViewer.current
      if (!v || page < 1 || page > v.pagesCount) return
      const div = v.getPageView(page - 1)?.div
      if (div && containerRef.current) containerRef.current.scrollTo({ top: div.offsetTop - 8, behavior: 'auto' })
      else v.currentPageNumber = page
    },
    targetRect(seg: string, page: number, y: number) {
      const blocks = (index.current.bySeg.get(seg) || []).filter((b) => b.page === page)
      const dims = pageDims(page)
      const div = pdfViewer.current?.getPageView(page - 1)?.div as HTMLElement | undefined
      if (!blocks.length || !dims || !div) return null
      const b = blocks.find((x) => x.bbox[1] - 2 <= y + 8 && x.bbox[3] >= y + 8) || blocks[0]
      const r = div.getBoundingClientRect()
      const sx = r.width / dims.w
      const sy = r.height / dims.h
      return new DOMRect(r.left + b.bbox[0] * sx, r.top + b.bbox[1] * sy, (b.bbox[2] - b.bbox[0]) * sx, (b.bbox[3] - b.bbox[1]) * sy)
    },
    goToSeg(seg: string) {
      const v = pdfViewer.current
      const container = containerRef.current
      const blocks = index.current.bySeg.get(seg)
      if (!v || !container || !blocks?.length) return
      const b = blocks[0]
      const dims = pageDims(b.page)
      const div = v.getPageView(b.page - 1)?.div
      if (!dims || !div) return
      const y = div.offsetTop + (b.bbox[1] / dims.h) * div.clientHeight
      container.scrollTo({ top: Math.max(0, y - container.clientHeight * 0.18), behavior: 'smooth' })
      flashSegment(seg)
    },
    zoomIn() {
      pdfViewer.current?.increaseScale()
    },
    zoomOut() {
      pdfViewer.current?.decreaseScale()
    },
    setScale(v: string) {
      if (pdfViewer.current) pdfViewer.current.currentScaleValue = v
    },
    find(query: string, opts = {}) {
      const bus = eventBus.current
      if (!bus) return
      const again = opts.again && query === lastFindQuery.current
      lastFindQuery.current = query
      // 검색 결과로 옮겨 가는 스크롤은 사용자가 옮긴 것으로 친다(나란히 보기에서 다른 칸도 따라오도록)
      lastInput.current = performance.now() + 1500
      bus.dispatch('find', {
        source: null,
        type: again ? 'again' : '',
        query,
        caseSensitive: false,
        entireWord: false,
        highlightAll: true,
        findPrevious: !!opts.previous,
        matchDiacritics: false,
      })
    },
    clearFind() {
      lastFindQuery.current = ''
      eventBus.current?.dispatch('findbarclose', { source: null })
    },
    goToPoint(page: number, y: number, flash?: string, x?: number) {
      const v = pdfViewer.current
      const container = containerRef.current
      const dims = pageDims(page)
      if (!v || !container || !dims || page < 1 || page > v.pagesCount) return
      const div = v.getPageView(page - 1)?.div
      if (!div) return
      const top = div.offsetTop + (Math.max(0, y) / dims.h) * div.clientHeight - Math.min(48, container.clientHeight * 0.06)
      // 쪽이 칸보다 넓게 확대돼 있으면, 목표가 보이도록 옆으로도 옮긴다
      let left = container.scrollLeft
      if (typeof x === 'number' && container.scrollWidth > container.clientWidth + 2) {
        const xPx = div.offsetLeft + (x / dims.w) * div.clientWidth
        if (xPx < left + 8 || xPx > left + container.clientWidth * 0.55) left = Math.max(0, xPx - 24)
      }
      cancelRestore.current?.()
      container.scrollTo({ top: Math.max(0, top), left, behavior: 'smooth' })
      if (flash) flashSegment(flash)
    },
    goToView(page: number, offset: number, x?: number) {
      const v = pdfViewer.current
      const container = containerRef.current
      if (!v || !container || page < 1 || page > v.pagesCount) return
      const div = v.getPageView(page - 1)?.div
      if (!div) return
      const maxX = container.scrollWidth - container.clientWidth
      const left = typeof x === 'number' && maxX > 0 ? x * maxX : container.scrollLeft
      cancelRestore.current?.()
      container.scrollTo({ top: Math.max(0, div.offsetTop + offset * div.clientHeight - VIEW_REF_PX), left, behavior: 'smooth' })
    },
    getView() {
      return computeView()
    },
    collectPdf(onProgress) {
      return collectOverlayPdf(engineRef(), onProgress)
    },
    editMemo(id: number) {
      const m = memoById(id)
      if (!m) return
      let el = viewerRef.current?.querySelector(`.pl-memo[data-memo="${id}"]`) as HTMLElement | null
      if (!el) {
        paintMemos(m.page)
        el = viewerRef.current?.querySelector(`.pl-memo[data-memo="${id}"]`) as HTMLElement | null
      }
      if (el) startEdit(el)
    },
    preview,
    showCards,
    flashQuote(seg: string, quote: string) {
      const blocks = index.current.bySeg.get(seg)
      if (!blocks?.length) return
      const page = blocks[0].page
      const src = propsRef.current.structure?.segments.find((s) => s.id === seg)?.plain || ''
      let tries = 0
      // 옮겨 간 쪽이 그려지기를 기다린다(겹쳐 보기면 번역 상자 층, 아니면 글자 층)
      const go = () => {
        const div = pageDivOf(page)
        const layer = div?.querySelector(':scope > .textLayer')
        const overlay = propsRef.current.overlay
        if (!div || !(overlay ? div.querySelector(':scope > .pl-tr-layer') : layer?.childElementCount)) {
          if (tries++ < 30) setTimeout(go, 150)
          else flashSegment(seg)
          return
        }
        const box = overlay ? div.querySelector(`.pl-tr[data-seg="${seg}"]:not(.reveal) .pl-tr-text`) : null
        let ok = false
        if (box) ok = flashTranslatedSentence(box, div, src, quote)
        else if (layer) {
          const dims = pageDims(page)
          const boxes = dims ? blocks.filter((b) => b.page === page).map((b) => [b.bbox[0] / dims.w, b.bbox[1] / dims.h, b.bbox[2] / dims.w, b.bbox[3] / dims.h]) : []
          ok = flashSourceSentence(layerNodes(layer, boxes), div, quote)
        }
        if (!ok) flashSegment(seg)
      }
      setTimeout(go, 300)
    },
    tourReveal(c: TourCandidate) {
      const v = pdfViewer.current
      const container = containerRef.current
      const b = index.current.bySeg.get(c.seg)?.[0]
      const dims = b ? pageDims(b.page) : null
      const div = b ? v?.getPageView(b.page - 1)?.div : null
      if (!container || !b || !dims || !div) return false
      const r = tourSentence(c.seg, c.sentence)
      if (r && tourShown(r)) return false
      // 바로 옮긴다(부드럽게 옮기면 옮겨 가는 동안 강조가 지나가는 문단마다 옮겨 다닌다)
      cancelRestore.current?.()
      container.scrollTop = Math.max(0, div.offsetTop + (b.bbox[1] / dims.h) * div.clientHeight - container.clientHeight * 0.18)
      return true
    },
    tourTarget(cands: TourCandidate[]) {
      const container = containerRef.current
      const segs = propsRef.current.structure?.segments
      if (!container || !segs) return null
      const c = container.getBoundingClientRect()
      for (const k of cands) {
        const r = tourSentence(k.seg, k.sentence)
        if (r && tourShown(r)) return r
      }
      // 화면에 보이는 첫 본문 문단의 첫 문장. 블록 자리로 먼저 걸러 화면 밖 문단은 글자 층을 훑지 않는다
      for (const s of segs) {
        if (!s.translatable || !BODY_KINDS.has(s.kind)) continue
        const b = index.current.bySeg.get(s.id)?.[0]
        const div = b ? pageDivOf(b.page) : null
        const dims = b ? pageDims(b.page) : null
        if (!b || !div || !dims) continue
        const pr = div.getBoundingClientRect()
        if (pr.top + (b.bbox[3] / dims.h) * pr.height < c.top || pr.top + (b.bbox[1] / dims.h) * pr.height > c.bottom) continue
        const r = tourSentence(s.id, 0)
        if (r && tourShown(r)) return r
      }
      return null
    },
    syncTo(page: number, offset: number, x?: number) {
      const v = pdfViewer.current
      const container = containerRef.current
      if (!v || !container || page < 1 || page > v.pagesCount) return
      const div = v.getPageView(page - 1)?.div
      if (!div || !div.clientHeight) return
      const top = Math.max(0, div.offsetTop + offset * div.clientHeight - VIEW_REF_PX)
      const maxX = container.scrollWidth - container.clientWidth
      const left = typeof x === 'number' && maxX > 0 ? x * maxX : container.scrollLeft
      cancelRestore.current?.()
      if (Math.abs(container.scrollTop - top) < 1 && Math.abs(container.scrollLeft - left) < 1) return
      ignoreScrollUntil.current = performance.now() + 120
      container.scrollTop = top
      container.scrollLeft = left
    },
  }))

  return (
    <div
      className={
        'pdf-pane' + (props.regionMode ? ' region-mode' : '') + (props.memoMode ? ' memo-mode' : '') + (props.overlay && props.peek ? ' overlay-peek' : '')
      }
    >
      <div ref={containerRef} className="pdf-container">
        <div ref={viewerRef} className="pdfViewer" />
      </div>
    </div>
  )
})
