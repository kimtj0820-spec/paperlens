// 겹쳐 보기: 번역문을 PDF 원문의 같은 자리에 그린다.
//
// - 문단(세그먼트)마다 원문 블록 자리(글자가 실제로 있던 영역)를 종이색 상자로 덮고 그 안에 번역을 쓴다.
// - 글자 크기는 원문 글자 크기를 넘지 않는 범위에서 상자에 다 들어가는 가장 큰 크기로 맞춘다
//   (몇 단계의 비율 중에서 고르므로 같은 쪽의 문단들은 대개 같은 크기가 된다).
// - 단이나 쪽을 넘어가는 문단은 여러 상자를 순서대로 채운다(앞 상자를 다 채우면 다음 상자로).
//   한 문단의 모든 상자는 같은 비율의 글자 크기를 쓴다.
// - 크기 계산은 실제 화면 배율에서 숨겨 둔 상자에 글을 넣어 재고, 결과는 배율별로 저장해 둔다.
import { bareCount, buildMathIndexes, fitPieces, dpiTier, mathAdjacency, mathContents, mathElement, mathSrc, type MathIndex, type MathOcc, type MathRef } from '../text/mathimg'
import { tokenize } from '../text/tokens'
import { composeAccents } from '../text/accents'
import { groupWords, nodeToPlain, parseRich, skipWord, loneOperator } from '../text/words'
import type { Block, Segment, Structure, Translation } from '../../shared/types'
import { groupCites, linkParts, supCite, type RefPart, type XrefIndex } from '../xref'
import { trLang, t as tt } from '../../i18n' // t는 이 파일에서 지역 변수 이름으로 쓴다

export type OverlayFont = 'sans' | 'serif'
export type Rect = [number, number, number, number]
type Align = 'justify' | 'left' | 'center' | 'right'

export type Part = {
  seg: string
  block: string
  page: number
  cover: Rect // 덮을 영역(pt)
  text: Rect // 글을 쓸 영역(pt)
  html: string // 이 상자에 들어갈 번역(작은 마크업)
  fs: number // 글자 크기(pt)
  lh: number // 줄 높이(글자 크기의 배수)
  align: Align
  first: boolean // 문단의 첫 상자
  last: boolean // 문단의 마지막 상자
  indent: number // 첫 줄 들여쓰기(pt)
  bold: boolean
  color: string | null
  overflow: boolean // 가장 작은 크기로도 다 들어가지 않음
  scale: number // 원문 글자 크기에 대한 비율
  occ: MathOcc[] | null // 문단 번역문의 <m> 조각마다 짝지은 원문 수식 조각
  mathStart: number // 이 상자의 첫 <m> 조각이 문단에서 몇 번째인지
  bare: (MathRef | null)[] | null // 수식 밖 □들의 원문 그림(순서대로)
  bareStart: number
  drop: number // 원문 첫 줄 기준선에 맞추려고 글을 글 영역 맨 위에서 내리는 양(pt)
  holes: Rect[] // 덮지 않을 자리(pt): 바깥에서 덮개 안으로 걸쳐 들어온 원문 그림 선
}

type Geo = {
  id: string
  page: number
  text: Rect
  cover: Rect
  fmax: number
  lh: number
  align: Align
  bold: boolean
  color: string | null
  indent: number
  base: number // 원문 첫 줄 기준선이 글 영역 맨 위에서 얼마나 아래인가(pt, 모르면 0. 이 논문의 보통 깊이까지만)
  base0: number // 위와 같되 보통 깊이로 줄이지 않은 값
  near: boolean // 바로 위 문단에 붙어 있다(첫 줄을 원문 기준선 base0에 맞춘다)
  nl: number // 원문 줄 수
  floor: number // 바로 아래 상자 덮개의 윗변(pt, 없으면 Infinity). 마지막 줄 글자가 이 위에서 끝나야 가리지 않는다
  lh0: number // 원문 줄 간격(글자 크기의 배수, 모르면 lh)
  top0: number // 첫 줄 글자 윗선이 이보다 위로 올라가면 안 된다(pt, 없으면 -Infinity): 바로 위 상자에 floor를 준 자리
  holes: Rect[]
  room: number // 한 줄짜리 블록 바로 아래의 빈 높이(pt): 번역이 한 줄에 안 들어가 글자가 많이 줄 때 한 줄 더 쓴다
}

export const OVERLAY_KINDS = new Set(['title', 'heading', 'text', 'list', 'caption', 'footnote', 'abstract'])

/** 수식이 대부분인 문단(수식 줄이 문단으로 잘못 묶였거나 알고리즘 상자 등)은 겹쳐 그리지 않고 원문을 그대로 둔다.
 *  수식을 원문 그림으로 보여 줄 수 있으면(withImages) 기준을 낮춰 수식이 절반 이상인 문단만 원문으로 둔다
 *  (줄 구조가 중요한 알고리즘 상자 등). */
export function mathHeavy(text: string, withImages = false): boolean {
  const plain = text.replace(/<[^>]+>/g, '')
  if (!plain.trim()) return false
  const inMath = mathContents(text).reduce((n, c) => n + c.replace(/<[^>]+>/g, '').length, 0)
  const ratio = inMath / plain.length
  const words = (text.replace(/<m>[\s\S]*?<\/m>/g, ' ').match(/[A-Za-z]{3,}/g) || []).length
  if (withImages) return ratio >= 0.5
  return ratio >= 0.4 || (ratio >= 0.25 && words < 12)
}

/** 문단의 수식 조각 대부분(90% 이상)의 원문 위치를 아는가 */
function mathLocated(sg: Segment): boolean {
  const n = (sg.text.match(/<m>/g) || []).length
  if (!n) return true
  const located = (sg.mb || []).filter(Boolean).length
  const bare = bareCount(sg.text)
  if (bare && (sg.ub || []).filter(Boolean).length < bare) return false
  return located >= 0.9 * n
}
/** 겹쳐 그릴 문단인가: 번역 대상이고 수식이 대부분인 문단(원문 그대로 둔다)이 아니다. 한 줄짜리 문단('where X = (…) and θᵀ = (…)')은
 *  줄 구조가 없어, 수식이 대부분이어도 수식 위치를 다 알고 영어 낱말이 있으면 수식 그림을 넣어 덮는다(원문 영어가 그대로 보이던 것).
 *  되살린 쪽(restored)은 수식 위치가 늘 없지만 읽은 수식이 온전한 글자라 글로 그려도 되므로 위치를 아는 것으로 본다 */
export function overlaid(sg: Segment, bmap: Map<string, Block>, restored = false): boolean {
  if (!sg.translatable) return false
  const located = restored || mathLocated(sg)
  if (!mathHeavy(sg.text, located)) return true
  const oneLine = sg.blocks.every((id) => (bmap.get(id)?.lay?.nl ?? 2) <= 1)
  return oneLine && located &&/[A-Za-z]{3,}/.test(sg.text.replace(/<m>[\s\S]*?<\/m>/g, ' ').replace(/<[^>]+>/g, ' '))
}
const BODY_KINDS = new Set(['text', 'list', 'abstract'])
const KEEP_KINDS = new Set(['formula', 'figure', 'table']) // 겹쳐 그리지 않고 원문 그대로 보이는 블록
const textOnly = (s: string) => s.replace(/<[^>]+>/g, '').replace(/\s+/g, '')

// 원문 크기에 대한 비율 후보(큰 것부터)
const STEPS = [1, 0.96, 0.92, 0.88, 0.85, 0.82, 0.79, 0.76, 0.73, 0.7, 0.67, 0.64, 0.61, 0.58, 0.55, 0.52, 0.49, 0.46, 0.43, 0.4]
const GLYPH = 0.9 // 한 줄에서 글자 모양이 실제로 차지하는 높이(글자 크기의 배수)
// 글자 모양 윗선(GLYPH로 잡은 자리)에서 번역 글꼴 기준선까지(글자 크기의 배수, 브라우저에서 잰 값)
const KO_BASE: Record<OverlayFont, number> = { sans: 0.78, serif: 0.88 }
// 마지막 줄 글자가 기준선 아래로 내려가는 깊이(글자 크기의 배수, 두 글꼴 모두 잰 값). 번역 언어의 글자로 본다:
// 한글은 0.15. 한국어 번역에 섞인 영문 g·p 꼬리(0.25)까지 넣으면 원문 기준선에 맞춘 한 줄 문단이 꼬리 1pt 때문에 한 단계씩 작아졌다.
// 라틴 문자 번역(영어)은 거의 모든 줄에 꼬리가 있어 0.25(원문 영어 블록도 꼬리까지 담는다)
const INK_DESC: Record<string, number> = { ko: 0.15 }
const inkDesc = () => INK_DESC[trLang()] ?? 0.25
// 줄 기준선을 잴 때 넣는 글자(번역 언어의 글자로: 대체 글꼴이 바뀌면 줄 상자가 달라진다)
const MEASURE_CH: Record<string, string> = { ko: '가' }
const measureCh = () => MEASURE_CH[trLang()] ?? 'H'

/** 번역 첫 줄 기준선을 원문 첫 줄 기준선에 맞추려고 글을 내리는 양(pt). 줄 상자 위쪽이 넉넉한 글꼴(엘스비어 Charis 등)은
 *  글 영역 맨 위에 붙이면 한글이 원문보다 떠서 바로 위 제목에 붙어 보였다. 올리지는 않는다(덮개 위로 나가지 않게) */
function dropOf(base: number, fs: number, font: OverlayFont): number {
  return Math.max(0, base - KO_BASE[font] * fs)
}
/** 위와 같되, 바로 위 문단에 붙은 블록(near)은 첫 줄을 원문 기준선(base0)에 맞추고 윗상자에 내준 자리(top0) 아래에서 시작한다:
 *  첫 줄에 높은 기호가 있어 보통 깊이까지만 내리면 번역이 떠서 그 줄의 수식 그림·글자가 윗문단 마지막 줄을 덮었다.
 *  grow: 번역 첫 줄의 높은 수식 그림이 줄을 스스로 내린 양(pt). 그만큼은 덜 내린다(두 번 내리면 글자가 괜히 작아진다) */
function dropAt(g: Geo, fs: number, font: OverlayFont, grow = 0): number {
  const d = dropOf(g.base, fs, font)
  return g.near ? Math.max(d, dropOf(g.base0, fs, font) - grow, g.top0 - g.text[1] - grow) : d
}
const PAD_X = 1.5 // 덮개를 글자 영역보다 넓히는 양(pt). 1.0이면 작게 볼 때 원문 줄 끝 글자 가장자리가 비쳤다
const PAD_Y = 0.8
const PAD_TOP = 0.3 // 위쪽은 덜 넓힌다: 문단 바로 위의 가로줄(엘스비어 'A B S T R A C T' 아래 줄 등)이 가려지지 않게. 줄 상자 위쪽은 이미 글자보다 높다

// ---------------------------------------------------------------------------
// 작은 마크업 → DOM
// ---------------------------------------------------------------------------

/** 수식 조각을 원문 그림으로 바꿀 때 필요한 것. cursor: 다음 <m> 조각의 문단 안 순번. measure=true면 크기만 있는 빈 상자로(크기 재기용). */
export type DomMath = {
  occ: MathOcc[] | null
  cursor: number
  bare: (MathRef | null)[] | null
  bcursor: number
  measure: boolean
  src?: (ref: MathRef) => string | null
  /** 줄 높이(글자 크기의 배수) — 두 줄 높이의 식이 줄 사이 여백까지 넘쳐 들어가게 */
  lh?: number
  /** 그림을 받지 않고 주소만 적어 둔다(PDF 내보내기) */
  lazy?: boolean
  /** 수식이 든 낱말의 원문 위치(MathIndex.words) */
  words?: Map<string, MathRef> | null
}

/** 본문 속 상호 참조(Fig. 3, Eq. (5) …)를 누를 수 있는 글자로. self: 지금 문단(자기 자신을 가리키는 캡션 번호는 링크로 만들지 않는다) */
export type DomRefs = { index: XrefIndex; self?: string }

function appendText(parent: Node, text: string, refs?: DomRefs, sup = false) {
  const prev = sup ? (parent as Element).previousSibling?.textContent || '' : ''
  const mode = sup && supCite(refs?.index, prev, refs?.self) ? 'cite' : sup
  // 한두 글자 기호 바로 뒤의 위첨자 '(1)'은 인용 번호가 아니라 첨자다('SS⁽¹⁾', 'x⁽¹⁾')
  if (sup && mode !== 'cite' && refs && /(^|[^A-Za-z])[A-Za-z]{1,2}$/.test(prev)) refs = undefined
  if (!refs || !text) {
    if (text) parent.appendChild(document.createTextNode(text))
    return
  }
  const linkable = (p: string | RefPart): boolean => {
    if (typeof p === 'string') return false
    const t = refs.index.get(p.type, p.key)
    return !!t && t.seg !== refs.self
  }
  const add = (to: Node, p: string | RefPart) => {
    if (typeof p === 'string' || !linkable(p)) {
      to.appendChild(document.createTextNode(typeof p === 'string' ? p : p.text))
      return
    }
    const a = document.createElement('span')
    a.className = 'xref'
    a.dataset.xt = p.type
    a.dataset.xk = p.key
    a.textContent = p.text
    to.appendChild(a)
  }
  for (const p of groupCites(linkParts(text, mode))) {
    if (typeof p === 'string' || !('group' in p)) add(parent, p)
    else if (!p.group.some(linkable)) p.group.forEach((q) => add(parent, q))
    else {
      // 인용 묶음 '20, 21'은 한 덩어리 링크로(마우스를 올리면 묶음 전체가 칠해진다)
      const g = document.createElement('span')
      g.className = 'xref-group'
      p.group.forEach((q) => add(g, q))
      parent.appendChild(g)
    }
  }
}

export function richDom(s: string, math?: DomMath, refs?: DomRefs): DocumentFragment {
  const frag = document.createDocumentFragment()
  const build = (n: any, parent: Node, inM: boolean) => {
    for (const c of n.children) {
      if (typeof c === 'string') {
        // 수식 밖의 □: 원문의 같은 순서 □ 그림으로
        if (math?.bare && !inM && c.includes('□')) {
          c.split('□').forEach((piece: string, i: number) => {
            if (i > 0) {
              const r = math.bare![math.bcursor++]
              if (r) parent.appendChild(mathElement(r, math.measure ? '' : '□', math.measure || r.absorbed ? null : math.src?.(r) || null, math.measure, !!r.absorbed, math.lh, math.lazy))
              else parent.appendChild(document.createTextNode('□'))
            }
            if (piece) appendText(parent, piece, inM ? undefined : refs)
          })
          continue
        }
        appendText(parent, c, inM ? undefined : refs, n.tag === 'sup')
        continue
      }
      // 수식이 든 낱말을 원문 그림 하나로(richtext.groupWords)
      if (c.tag === 'w' && math && c.ref && loneOperator(nodeToPlain(c))) {
        skipWord(math, c)
        appendText(parent, nodeToPlain(c))
        continue
      }
      if (c.tag === 'w' && math && c.ref) {
        skipWord(math, c)
        parent.appendChild(mathElement(c.ref, math.measure ? '' : nodeToPlain(c), math.measure ? null : math.src?.(c.ref) || null, math.measure, false, math.lh, math.lazy))
        continue
      }
      if (c.tag === 'w') {
        build(c, parent, inM)
        continue
      }
      if (c.tag === 'm' && math?.occ) {
        const o = math.occ[math.cursor++]
        if (o && !loneOperator(nodeToPlain(c))) {
          const text = nodeToPlain(c)
          o.refs.forEach((r, i) => {
            const t = i === 0 && !math.measure ? text : ''
            const hidden = o.hide[i]
            parent.appendChild(mathElement(r, t, math.measure || hidden ? null : math.src?.(r) || null, math.measure, hidden, math.lh, math.lazy))
          })
          continue
        }
      }
      if (c.tag === 'ss') {
        // 위아래로 쌓인 첨자: 위첨자를 위에, 아래첨자를 아래에(words.stackScripts)
        const el = document.createElement('span')
        el.className = 'ss'
        parent.appendChild(el)
        build({ children: [...c.children].sort((x: any) => (x.tag === 'sup' ? -1 : 1)) }, el, inM)
        continue
      }
      const el = document.createElement(c.tag === 'm' || c.tag === 'g' ? 'span' : c.tag)
      if (c.tag === 'm') el.className = 'mx'
      if (c.tag === 'g') el.className = 'mxg' // 수식이 든 낱말: 그 안에서 줄이 갈라지지 않게
      parent.appendChild(el) // (먼저 붙인다: 위첨자 안에서 앞 글자를 본다 — appendText)
      build(c, el, inM || c.tag === 'm')
    }
  }
  build(groupWords(parseRich(s), math?.words), frag, false)
  return frag
}


// ---------------------------------------------------------------------------
// 크기 재기
// ---------------------------------------------------------------------------

class Measurer {
  root: HTMLDivElement
  el: HTMLDivElement
  mark: HTMLSpanElement
  grow = 0 // 마지막으로 잰 글의 첫 줄 기준선이 높은 수식 그림 때문에 보통보다 내려간 양(px)
  private plain = new Map<string, number>()
  constructor() {
    // 폭·높이 없는 inline-block은 줄 기준선에 놓인다: 첫 줄 기준선 자리를 잰다
    this.mark = document.createElement('span')
    this.mark.style.cssText = 'display:inline-block;width:0;height:0'
    this.root = document.createElement('div')
    this.root.className = 'pl-tr-measure'
    this.el = document.createElement('div')
    this.el.lang = trLang() // 번역 상자와 같은 언어로 잰다(글꼴 고르기·줄바꿈)
    // 전환 효과가 걸리면 글자 크기·폭을 바꾼 직후에 옛 값으로 재므로, 어떤 스타일 규칙이 와도 끈다
    // (요소에 직접 단 !important는 스타일시트의 !important보다 앞선다)
    for (const e of [this.root, this.el]) {
      e.style.setProperty('transition', 'none', 'important')
      e.style.setProperty('animation', 'none', 'important')
    }
    this.root.appendChild(this.el)
    document.body.appendChild(this.root)
  }
  /** 주어진 폭에 글을 넣었을 때의 높이(px) */
  height(
    html: string,
    o: { w: number; fpx: number; lh: number; bold: boolean; indentPx: number; font: OverlayFont },
    math?: { occ: MathOcc[] | null; start: number; bare: (MathRef | null)[] | null; bstart: number; words?: Map<string, MathRef> | null },
  ): number {
    const el = this.el
    el.className = 'pl-tr-text f-' + o.font
    el.style.width = `${o.w}px`
    el.style.fontSize = `${o.fpx}px`
    el.style.lineHeight = String(o.lh)
    el.style.fontWeight = o.bold ? '700' : '400'
    el.style.textIndent = o.indentPx ? `${o.indentPx}px` : '0'
    const key = `${o.font}|${o.fpx}|${o.lh}|${o.bold}`
    if (!this.plain.has(key)) {
      el.replaceChildren(this.mark, measureCh())
      this.plain.set(key, this.mark.getBoundingClientRect().top - el.getBoundingClientRect().top)
    }
    el.replaceChildren(
      this.mark,
      richDom(html, math ? { occ: math.occ, cursor: math.start, bare: math.bare, bcursor: math.bstart, measure: true, lh: o.lh, words: math.words } : undefined),
    )
    const r = el.getBoundingClientRect()
    this.grow = Math.max(0, this.mark.getBoundingClientRect().top - r.top - this.plain.get(key)!)
    // 줄이 갈라지지 않게 묶은 낱말이 폭보다 길면 옆으로 넘친다: 들어가지 않는 것으로 본다(더 작은 글자로)
    if (el.scrollWidth > el.clientWidth + 1) return Infinity
    return r.height
  }
  destroy() {
    this.root.remove()
  }
}

// ---------------------------------------------------------------------------
// 블록 위치·크기 정보
// ---------------------------------------------------------------------------

function textRect(b: Block): Rect {
  const tb = b.lay?.tb
  return (tb && tb.length === 4 ? [...tb] : [...b.bbox]) as Rect
}

function estimateFs(kind: string, h: number, body: number): number {
  if (kind === 'title') return Math.min(h / 1.15, body * 2.4)
  if (kind === 'heading') return Math.min(h / 1.15, body * 1.6)
  if (kind === 'caption' || kind === 'footnote') return Math.min(body * 0.92, h / 1.05)
  return Math.min(body, h / 1.05)
}

export function buildGeometry(structure: Structure): Map<string, Geo> {
  const out = new Map<string, Geo>()
  const body = structure.stats?.bodySize || 10
  const byPage = new Map<number, Block[]>()
  for (const b of structure.blocks) {
    if (!byPage.has(b.page)) byPage.set(b.page, [])
    byPage.get(b.page)!.push(b)
  }
  // 이 논문의 보통 '줄 상자 위에서 첫 줄 기준선까지'(글자 크기의 배수). 이보다 깊은 블록은 첫 줄에 큰 수식 등이 있어 줄 상자가 높다
  const depths = structure.blocks.flatMap((b) => (b.lay?.bl && b.lay.tb && b.lay.fs > 1 ? [(b.lay.bl - b.lay.tb[1]) / b.lay.fs] : [])).sort((a, b) => a - b)
  const depth = depths.length ? depths[depths.length >> 1] : 0
  for (const b of structure.blocks) {
    if (!b.seg || !OVERLAY_KINDS.has(b.kind)) continue
    const lay = b.lay
    const page = structure.pages[b.page - 1]
    const pageW = page?.w || 612
    let text = textRect(b)
    const h = Math.max(1, text[3] - text[1])
    const fmax = lay?.fs && lay.fs > 1 ? lay.fs : estimateFs(b.kind, h, body)
    // 수식·그림·표에 걸친 아주 좁은 조각(수식의 큰 괄호가 문단에 잘못 붙은 것)은 덮지 않는다: 덮으면 수식 일부가 가려진다
    if (text[2] - text[0] < 2 * fmax && overlapsKeep(text, byPage.get(b.page) || [])) continue
    const nl = lay?.nl ?? Math.max(1, Math.round(h / (fmax * 1.2)))
    let lh = 1.3
    if (lay?.lp && nl >= 2 && fmax > 0) lh = Math.min(1.5, Math.max(1.24, lay.lp / fmax))
    const lh0 = lay?.lp && nl >= 2 && fmax > 0 ? Math.min(lh, Math.max(1.1, lay.lp / fmax)) : lh
    let align: Align = 'left'
    if (lay?.al === 'j') align = 'justify'
    else if (lay?.al === 'c') align = 'center'
    else if (lay?.al === 'r') align = 'right'
    else if (!lay?.al && nl >= 2 && b.kind !== 'heading' && b.kind !== 'title') align = 'justify'
    if (nl <= 1) {
      // 한 줄짜리(소제목·짧은 캡션 등)는 번역이 조금 길어도 한 줄에 들어가도록 옆의 빈 곳까지 넓힌다
      const ex = expandSingleLine(b, text, byPage.get(b.page) || [], pageW)
      text = ex.rect
      if (ex.centered && align === 'left') align = 'center'
    }
    const base = lay?.bl ? lay.bl - text[1] : 0
    const usual = Math.min(base, depth * fmax)
    // 줄 상자 위쪽이 넉넉한 글꼴은 줄 상자가 윗줄 글자 아래(제목의 p·g 꼬리)까지 올라간다: 기준선에서 글자 크기만큼 위까지만 덮는다.
    // 첫 줄에 큰 수식 등이 있는 블록(보통보다 깊음)은 그 윗부분이 비치지 않게 줄 상자 위까지 그대로 덮는다
    const top = lay?.bl && base <= usual + 0.5 ? Math.max(text[1] - PAD_TOP, lay.bl - fmax) : text[1] - PAD_TOP
    const cover: Rect = [text[0] - PAD_X, top, text[2] + PAD_X, text[3] + PAD_Y]
    // 덮개가 바로 위아래의 수식·그림·표 블록을 물지 않게 한다: 글자 영역을 꼬리·높은 글자 끝까지 잡으면서 바로 아래 식의
    // 합 기호 위 첨자나 바로 위 식의 쉼표 꼬리가 가려졌다(그 블록이 이 글을 통째로 품고 있을 때는 그대로)
    // (경계에 살짝 걸친 블록만: 그림 영역이 옆면 워터마크 글자 때문에 아래로 길어져 문단 안으로 몇 줄씩 들어온 경우까지 자르면
    //  그 줄들이 덮이지 않아 원문이 번역 밑으로 비친다)
    const mid = (text[1] + text[3]) / 2
    for (const o of byPage.get(b.page) || []) {
      if (!KEEP_KINDS.has(o.kind) || Math.min(o.bbox[2], cover[2]) <= Math.max(o.bbox[0], cover[0])) continue
      // (끝줄의 g·p·ξ 꼬리까지는 덮는다: 아래 식 상자의 윗변이 큰 괄호의 글꼴 상자 때문에 실제 글자보다 높아, 덮개가 그 앞에서 멈춰
      //  원문 끝줄의 'p' 꼬리가 번역 아래에 점으로 남던 것. 끝줄 아래 글자 영역은 기준선에서 글자 크기의 0.3배 넘게 잡혀 있다)
      if (o.bbox[1] >= mid && cover[3] > o.bbox[1] && text[3] - o.bbox[1] <= 0.6 * fmax) cover[3] = Math.max(o.bbox[1], text[3] - 0.06 * fmax)
      if (o.bbox[3] <= mid && cover[1] < o.bbox[3] && o.bbox[3] - text[1] <= 0.6 * fmax) cover[1] = o.bbox[3]
    }
    // 덮개가 더 덮을 곳: 첫 줄 뒤의 이름표 색 상자(SAE 'FIGURE 1', 끝이 덮개 끝과 꼭 맞아 가는 줄로 남았다),
    // 끝줄 꼬리에 붙어 피할 수 없는 구분선의 덮개 밖 끝(캡션 끝에 짧은 선으로 남았다)
    for (const e of lay?.ex || []) {
      cover[0] = Math.min(cover[0], e[0])
      cover[1] = Math.min(cover[1], e[1])
      cover[2] = Math.max(cover[2], e[2])
      cover[3] = Math.max(cover[3], e[3])
    }
    // 한 줄짜리 본문·캡션 바로 아래 빈 곳(다음 블록 윗변까지, 한 줄 높이까지): 번역이 원문 한 줄보다 길면 줄여 넣지 않고 한 줄 더 쓴다
    let room = 0
    if (nl <= 1 && (BODY_KINDS.has(b.kind) || b.kind === 'caption')) {
      let next = Infinity
      for (const o of byPage.get(b.page) || []) {
        if (o.id === b.id || Math.min(o.bbox[2], text[2]) <= Math.max(o.bbox[0], text[0])) continue
        const ot = o.lay?.tb ? Math.min(o.bbox[1], o.lay.tb[1]) : o.bbox[1]
        if (ot >= text[3] - 0.5) next = Math.min(next, ot)
      }
      room = Math.max(0, Math.min(next - 1, (page?.h || 792) - 18) - cover[3])
      room = Math.min(room, fmax * lh)
    }
    const holes = (lay?.holes || [])
      .map((h) => [Math.max(h[0], cover[0]), Math.max(h[1], cover[1]), Math.min(h[2], cover[2]), Math.min(h[3], cover[3])] as Rect)
      .filter((h) => h[2] - h[0] > 0.2 && h[3] - h[1] > 0.2)
    out.set(b.id, {
      id: b.id,
      page: b.page,
      text,
      cover,
      fmax,
      lh,
      align,
      bold: lay ? !!lay.b : b.kind === 'heading' || b.kind === 'title',
      color: lay?.c || null,
      indent: lay?.ind || 0,
      base: usual,
      base0: base,
      near: false,
      nl,
      floor: Infinity,
      top0: -Infinity,
      lh0,
      holes,
      room,
    })
  }
  // 문단 사이 간격 없이 붙은 논문(SAE 등)은 아래 문단 덮개가 윗문단 글 영역 안에서 시작한다. 뒤에 그려진 그 덮개가
  // 윗문단 마지막 줄 아래쪽을 가리지 않게 그 윗변을 적어 둔다(글 영역 아래 절반에서 시작하고 가로로 겹치는 상자만)
  out.forEach((g) => {
    out.forEach((o) => {
      if (o === g || o.page !== g.page || Math.min(o.cover[2], g.cover[2]) - Math.max(o.cover[0], g.cover[0]) <= 2) return
      if (o.cover[1] <= (g.text[1] + g.text[3]) / 2) return
      // 아래 상자의 첫 줄에 높은 수식(큰 괄호·위첨자)이 있으면 그 덮개가 이 상자의 마지막 줄 기준선보다 위에서 시작한다. 그대로 두면
      // 어떤 크기로도 그 위에 들어갈 수 없어 글자가 가장 작은 크기(40%)까지 줄어든다: 아래 덮개를 이 상자의 마지막 줄 한글이
      // 내려가는 깊이 아래로 내린다(글 영역 아래 끝은 마지막 기준선에서 글자 크기의 0.3배 넘게 아래다. 한글은 0.15배까지 내려간다)
      o.cover[1] = Math.max(o.cover[1], g.text[3] - 0.1 * g.fmax)
      g.floor = Math.min(g.floor, o.cover[1])
      o.near = true
      o.top0 = Math.max(o.top0, o.cover[1])
    })
  })
  return out
}

/** 수식·그림·표 블록과 겹치는가. edge: 블록이 r의 위나 아래에 걸친 경우만(r이 블록 높이 안에 통째로 들면 빼고) */
function overlapsKeep(r: Rect, pageBlocks: Block[], edge = false): boolean {
  return pageBlocks.some((o) => {
    const [a0, b0, a1, b1] = o.bbox
    if (!KEEP_KINDS.has(o.kind) || Math.min(a1, r[2]) <= Math.max(a0, r[0]) || Math.min(b1, r[3]) <= Math.max(b0, r[1])) return false
    return !edge || b0 > r[1] || b1 < r[3]
  })
}

/** 한 줄짜리 블록: 단(본문 블록들이 차지한 가로 범위)을 찾아, 왼쪽 정렬이면 오른쪽으로,
 *  가운데 정렬이면 양옆으로 넓힌다. 같은 높이의 다른 블록은 넘지 않는다. */
function expandSingleLine(b: Block, r: Rect, pageBlocks: Block[], pageW: number): { rect: Rect; centered: boolean } {
  const [x0, y0, x1, y1] = r
  // 수식·그림·표의 위나 아래에 걸친 줄은 넓히지 않는다: 넓히면 수식을 가린다.
  // 수식 영역 안에 통째로 든 줄(분석기가 떼어 낸 설명 문장)은 그 줄을 혼자 차지하므로 넓혀도 된다.
  // 수식 영역 끝에 1~2pt만 닿은 줄(식 바로 아래의 한 줄 문단)은 걸친 것이 아니다: 넓히지 않으면 번역이 글자 크기 40%까지 줄어든다
  const tol = Math.min(3, 0.3 * (y1 - y0)) // (식 영역 윗변이 줄의 g·y 꼬리에 2pt 넘게 걸친 'where the Jacobian J is given by,')
  if (overlapsKeep([x0, y0 + tol, x1, y1 - tol], pageBlocks, true)) return { rect: r, centered: false }
  const GAP = 5
  let leftLimit = 18
  let rightLimit = pageW - 18
  const narrow = x1 - x0 < 0.5 * pageW
  const peers: Rect[] = []
  const widePeers: Rect[] = []
  for (const o of pageBlocks) {
    if (o.id === b.id) continue
    const ob = textRect(o)
    if (!(ob[3] <= y0 + 0.5 || ob[1] >= y1 - 0.5)) {
      if (ob[0] >= x1 - 1) rightLimit = Math.min(rightLimit, ob[0] - GAP)
      else if (ob[2] <= x0 + 1) leftLimit = Math.max(leftLimit, ob[2] + GAP)
    }
    if (!BODY_KINDS.has(o.kind) && o.kind !== 'reference') continue
    if (Math.min(ob[2], x1) - Math.max(ob[0], x0) <= 0) continue
    if (narrow && ob[2] - ob[0] > 0.6 * pageW) widePeers.push(ob)
    else peers.push(ob)
  }
  // 좁은 줄의 단은 좁은 본문 블록들로 잡지만(두 단 쪽의 한 단), 그 블록들이 이 줄보다 넓지 않으면(한 단 쪽에서 짧은 줄끼리만 겹친 것)
  // 단이 아니다: 넓은 본문 블록들로 잡는다. 그러지 않으면 넓힐 곳이 없어 번역이 한 줄에 들어가도록 글자만 줄어든다
  const span = (rs: Rect[]) => Math.max(...rs.map((p) => p[2])) - Math.min(...rs.map((p) => p[0]))
  const ps = peers.length && (!widePeers.length || span(peers) > x1 - x0 + 2 * (b.lay?.fs || 10)) ? peers : widePeers.length ? widePeers : peers
  const cx = (x0 + x1) / 2
  if (ps.length) {
    const colLeft = Math.min(...ps.map((p) => p[0]))
    const colRight = Math.max(...ps.map((p) => p[2]))
    const lim0 = Math.max(leftLimit, colLeft)
    const lim1 = Math.min(rightLimit, colRight)
    const colCenter = (colLeft + colRight) / 2
    // 본문 한 줄이 문단 첫 줄 들여쓰기만큼만 들어가 있으면(우연히 가운데처럼 보이는 짧은 줄) 가운데 정렬이 아니다
    const minSlack = b.kind === 'text' ? 2.2 * (b.lay?.fs || 10) : 2.5
    // 같은 문단의 다른 블록과 왼쪽 끝이 맞으면 왼쪽 정렬이다(표의 이름표 'Table 3' 아래의 설명 줄이 우연히 단 가운데에 놓인 것)
    const leftMate = pageBlocks.some((o) => o.id !== b.id && !!o.seg && o.seg === b.seg && Math.abs(textRect(o)[0] - x0) < 1.5)
    if (!leftMate && x0 - colLeft > minSlack && Math.abs(cx - colCenter) <= Math.max(3, 0.02 * (colRight - colLeft))) {
      const half = Math.max((x1 - x0) / 2, Math.min(cx - lim0, lim1 - cx))
      return { rect: [cx - half, y0, cx + half, y1], centered: true }
    }
    return { rect: [x0, y0, Math.max(x1, lim1), y1], centered: false }
  }
  // 기댈 본문이 없으면: 쪽 가운데에 놓였으면 가운데 정렬로 양옆, 아니면 오른쪽으로 조금
  if (Math.abs(cx - pageW / 2) <= 0.03 * pageW) {
    const half = Math.max((x1 - x0) / 2, Math.min(cx - leftLimit, rightLimit - cx))
    return { rect: [cx - half, y0, cx + half, y1], centered: true }
  }
  const grow = Math.max(0, Math.min(rightLimit - x1, Math.max(40, (x1 - x0) * 0.6)))
  return { rect: [x0, y0, x1 + grow, y1], centered: false }
}

// ---------------------------------------------------------------------------
// 배치
// ---------------------------------------------------------------------------

type Ctx = {
  m: Measurer
  sf: number
  font: OverlayFont
  math?: MathIndex
  occ?: MathOcc[] | null
  mPrefix?: number[]
  bare?: (MathRef | null)[] | null
  bPrefix?: number[]
}

function fits(ctx: Ctx, g: Geo, html: string, s: number, first: boolean, start = 0, bstart = 0): boolean {
  const fpx = g.fmax * s * ctx.sf
  // 화면 배율의 반올림 차이로 줄이 달리 나뉘지 않도록 폭을 아주 조금 좁혀서 잰다
  const w = (g.text[2] - g.text[0]) * ctx.sf - 0.5
  const words = ctx.math?.words
  const h = ctx.m.height(
    html,
    { w, fpx, lh: g.lh, bold: g.bold, indentPx: first ? g.indent * ctx.sf : 0, font: ctx.font },
    ctx.occ || ctx.bare || words ? { occ: ctx.occ || null, start, bare: ctx.bare || null, bstart, words } : undefined,
  )
  // 마지막 줄은 글자 높이만큼만 있으면 된다(줄 높이의 위아래 여백은 덮개 밖으로 나가도 된다).
  // 아래 상자 덮개가 가까우면 마지막 줄 글자(기준선 아래 꼬리까지)가 그 윗변 위에서 끝나야 한다
  const bottom = Math.min(g.text[3] + PAD_Y, g.floor - (KO_BASE[ctx.font] + inkDesc() - GLYPH) * g.fmax * s)
  const avail = (bottom - g.text[1] - dropAt(g, g.fmax * s, ctx.font, ctx.m.grow / ctx.sf)) * ctx.sf + (g.lh - GLYPH) * fpx
  return h <= avail + 0.5
}

function join(tokens: string[], a: number, b: number) {
  return tokens.slice(a, b).join(' ')
}

/** 앞 상자부터 차례로 채운다. 다 들어가면 상자별 [시작, 끝] 목록, 아니면 null */
function flow(ctx: Ctx, geos: Geo[], tokens: string[], s: number, force = false, from = 0): [number, number][] | null {
  const out: [number, number][] = []
  let pos = from
  for (let i = 0; i < geos.length; i++) {
    const g = geos[i]
    const first = i === 0
    const st = ctx.mPrefix ? ctx.mPrefix[pos] : 0
    const bst = ctx.bPrefix ? ctx.bPrefix[pos] : 0
    if (i === geos.length - 1) {
      if (!force && pos < tokens.length && !fits(ctx, g, join(tokens, pos, tokens.length), s, first, st, bst)) return null
      out.push([pos, tokens.length])
      pos = tokens.length
      break
    }
    const rest = tokens.length - pos
    let k: number
    if (rest === 0) k = 0
    else if (fits(ctx, g, join(tokens, pos, tokens.length), s, first, st, bst)) k = rest
    else {
      let lo = 0
      let hi = rest - 1
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1
        if (fits(ctx, g, join(tokens, pos, pos + mid), s, first, st, bst)) lo = mid
        else hi = mid - 1
      }
      k = lo
    }
    out.push([pos, pos + k])
    pos += k
  }
  return out
}

/** 앞 상자에 다 들어가 뒤 상자가 비었을 때(번역이 원문보다 짧으면 흔하다): 글 길이를 상자 넓이에 맞춰 나눠 담는다.
 *  나눈 글이 같은 크기로 모든 상자에 들어갈 때만 [시작, 끝] 목록, 아니면 null(앞에서부터 채운 대로 둔다).
 *  넓이 비율 몫이 뒤 상자에 넘치면(다음 단의 두 줄짜리 칸 등) 뒤 상자들의 몫을 줄여 다시 해 본다 */
export function balance(ctx: Ctx, geos: Geo[], tokens: string[], s: number): [number, number][] | null {
  for (const k of [1, 0.6, 0.3]) {
    const r = balanceBy(ctx, geos, tokens, s, k)
    if (r) return r
  }
  return null
}

function balanceBy(ctx: Ctx, geos: Geo[], tokens: string[], s: number, k: number): [number, number][] | null {
  const area = geos.map((g, i) => (i ? k : 1) * Math.max(0, g.text[2] - g.text[0]) * Math.max(0, g.text[3] - g.text[1]))
  const total = area.reduce((a, b) => a + b, 0)
  const len = [0]
  for (const t of tokens) len.push(len[len.length - 1] + t.replace(/<[^>]+>/g, '').length + 1)
  if (!total || !len[tokens.length]) return null
  const out: [number, number][] = []
  let pos = 0
  let acc = 0
  for (let i = 0; i < geos.length; i++) {
    acc += area[i]
    let end = tokens.length
    if (i < geos.length - 1) {
      const want = (len[tokens.length] * acc) / total
      end = pos
      while (end < tokens.length && len[end + 1] <= want) end++
    }
    if (end <= pos) return null
    const st = ctx.mPrefix ? ctx.mPrefix[pos] : 0
    const bst = ctx.bPrefix ? ctx.bPrefix[pos] : 0
    if (!fits(ctx, geos[i], join(tokens, pos, end), s, i === 0, st, bst)) return null
    out.push([pos, end])
    pos = end
  }
  return out
}

const CAPTION_LABEL = /^(?:Table|TABLE|Tab\.|Fig\.|FIG\.|Figure|FIGURE|Algorithm)\s+[0-9A-Za-z.]+[.:]?(?=\s)/

/** 캡션의 첫 블록이 이름표 한 줄이고 설명이 바로 아래 블록에서 이어질 때, 번역 앞의 이름표가 차지하는 토큰 수(아니면 0) */
function labelTokens(seg: Segment, geos: Geo[], tokens: string[]): number {
  if (seg.kind !== 'caption' || geos.length < 2 || geos[0].page !== geos[1].page) return 0
  const [a, b] = geos
  const oneLine = a.nl <= 1 // 높이로 재면 줄 상자가 높은 글꼴(Charis)의 한 줄이 두 줄로 보인다
  const below = b.text[1] >= a.text[1] + 0.5 * a.fmax && b.text[1] - a.text[3] < 14 && Math.min(a.text[2], b.text[2]) > Math.max(a.text[0], b.text[0])
  const src = CAPTION_LABEL.exec((seg.plain || '').trim())
  const m = CAPTION_LABEL.exec(tokens.join(' '))
  if (!oneLine || !below || !src || !m || (seg.plain || '').trim().length <= src[0].length + 1) return 0
  let n = 0
  for (let len = 0; n < tokens.length && len < m[0].length; n++) len += tokens[n].length + 1
  return n < tokens.length ? n : 0
}

export function layoutSegment(ctx: Ctx, seg: Segment, geos: Geo[], ko: string): Part[] {
  const composed = ctx.math ? ctx.math.fit(composeAccents(ko)) : fitPieces(composeAccents(ko), () => false, [], null)
  const tokens = tokenize(composed)
  // 번역문의 수식 조각마다 원문 수식 그림을 짝지어 둔다(그림 크기도 배치에 들어간다)
  if (ctx.math) {
    ctx.occ = ctx.math.assign(mathContents(composed), mathAdjacency(composed))
    const pre = [0]
    for (const t of tokens) pre.push(pre[pre.length - 1] + (t.split('<m>').length - 1))
    ctx.mPrefix = pre
    // 수식 밖 □: 번역문에서도 개수가 같으면 순서대로 원문 그림으로
    if (ctx.math.bare && bareCount(composed) === ctx.math.bare.length) {
      ctx.bare = ctx.math.bare
      const bp = [0]
      for (const t of tokens) bp.push(bp[bp.length - 1] + bareCount(t))
      ctx.bPrefix = bp
    }
  }
  let chosen = -1
  let ranges: [number, number][] | null = null
  // 캡션의 첫 블록이 이름표('Table 2') 한 줄뿐이면 번역도 이름표만 그 줄에 두고 설명은 아래 블록부터 흘린다
  // (그대로 흘리면 설명의 앞부분이 굵은 이름표 줄에 붙는다)
  const lead = labelTokens(seg, geos, tokens)
  const fill = (s: number, force = false): [number, number][] | null => {
    if (!lead) return flow(ctx, geos, tokens, s, force)
    const rest = flow(ctx, geos.slice(1), tokens, s, force, lead)
    return rest && [[0, lead], ...rest]
  }
  const tryStep = (i: number) => fill(STEPS[i])
  ranges = tryStep(0)
  if (ranges) chosen = 0
  else {
    // 들어가는 가장 큰 비율을 이분 탐색으로 찾는다
    let lo = 1
    let hi = STEPS.length - 1
    let best: [number, number][] | null = null
    let bestI = -1
    while (lo <= hi) {
      const mid = (lo + hi) >> 1
      const r = tryStep(mid)
      if (r) {
        best = r
        bestI = mid
        hi = mid - 1
      } else lo = mid + 1
    }
    if (best) {
      ranges = best
      chosen = bestI
    }
  }
  // 원문 줄 간격이 좁은 논문(1.24배 미만)에서 넓은 간격으로는 글자를 줄여야 들어가면, 원문 줄 간격으로 더 큰 글자에 들어가는지 먼저 본다
  // (번역이 원문보다 조금 길 뿐인데 다음 문단 바로 위에서 막혀 한 문단만 작게 보이던 것: SAE 'In 1993, Kompella …')
  if (chosen !== 0 && !lead && geos.some((g) => g.lh0 < g.lh)) {
    const tight = geos.map((g) => ({ ...g, lh: g.lh0 }))
    for (let i = 0; i < (chosen < 0 ? STEPS.length : chosen); i++) {
      const r = flow(ctx, tight, tokens, STEPS[i])
      if (r) {
        geos = tight
        ranges = r
        chosen = i
        break
      }
    }
  }
  // 한 줄짜리 블록에 번역이 들어가지 않아 많이 줄었으면(85% 아래) 바로 아래 빈 곳까지 한 줄 더 써 본다
  if (geos.length === 1 && geos[0].room > 0 && !lead && (chosen < 0 || STEPS[chosen] < 0.85)) {
    const g = geos[0]
    const tall: Geo = { ...g, text: [g.text[0], g.text[1], g.text[2], g.text[3] + g.room], cover: [g.cover[0], g.cover[1], g.cover[2], g.cover[3] + g.room], nl: 2 }
    const upTo = chosen < 0 ? STEPS.length : chosen
    for (let i = 0; i < upTo; i++) {
      const r = flow(ctx, [tall], tokens, STEPS[i])
      if (r) {
        geos = [tall]
        ranges = r
        chosen = i
        break
      }
    }
  }
  let overflow = false
  if (!ranges) {
    chosen = STEPS.length - 1
    ranges = fill(STEPS[chosen], true)!
    overflow = true
  }
  const s = STEPS[chosen]
  // 빈 칸이 생기면 칸마다 나눠 담는다(단·쪽을 넘는 문단). 같은 단에서 바로 아래에 붙은 칸(한 문단이 위아래 두 영역으로 잡힌 것)은
  // 비어도 된다: 나눠 담으면 윗칸이 다 차지 않아 문단 한가운데에 빈 줄들이 생긴다
  const stacked = (i: number) => i > 0 && geos[i - 1].page === geos[i].page && Math.abs(geos[i - 1].text[0] - geos[i].text[0]) < 4 && geos[i].text[1] > geos[i - 1].text[1] && geos[i].text[1] - geos[i - 1].text[3] < 1.5 * geos[i].fmax
  if (!overflow && !lead && geos.length > 1 && ranges.some(([a, b], i) => a === b && !stacked(i))) ranges = balance(ctx, geos, tokens, s) || ranges
  // 원문 줄 간격이 좁은 논문(1.24배 미만)에서 번역이 원문 줄 수를 다 채우고 바로 아래에 다른 문단이 붙어 있으면 원문 줄 간격으로 쓴다:
  // 넓은 간격으로 쓰면 줄마다 조금씩 내려가 마지막 줄이 아래 문단 첫 줄에 바짝 붙었다(같은 크기로 들어가므로 줄 나눔은 그대로).
  // 첫 줄 내림(drop)은 그 줄 간격으로 실제 그렸을 때 첫 줄의 높은 수식이 줄을 내린 양을 재서 정한다
  const finish = (g: Geo, html: string, i: number) => {
    const fpx = g.fmax * s * ctx.sf
    const words = ctx.math?.words
    const st = ctx.mPrefix ? ctx.mPrefix[ranges![i][0]] : 0
    const bst = ctx.bPrefix ? ctx.bPrefix[ranges![i][0]] : 0
    const meas = (lh: number) =>
      ctx.m.height(
        html,
        { w: (g.text[2] - g.text[0]) * ctx.sf - 0.5, fpx, lh, bold: g.bold, indentPx: i === 0 ? g.indent * ctx.sf : 0, font: ctx.font },
        ctx.occ || ctx.bare || words ? { occ: ctx.occ || null, start: st, bare: ctx.bare || null, bstart: bst, words } : undefined,
      )
    let lh = g.lh
    if (html && g.lh0 < g.lh && g.floor !== Infinity && Math.round(meas(g.lh) / (g.lh * fpx)) >= g.nl) lh = g.lh0
    let grow = 0
    if (html && g.near) {
      meas(lh)
      grow = ctx.m.grow / ctx.sf
    }
    return { lh, drop: dropAt(g, g.fmax * s, ctx.font, grow) }
  }
  const fin = geos.map((g, i) => finish(g, join(tokens, ranges![i][0], ranges![i][1]), i))
  const parts: Part[] = geos.map((g, i) => ({
    seg: seg.id,
    block: g.id,
    page: g.page,
    cover: g.cover,
    text: g.text,
    html: join(tokens, ranges![i][0], ranges![i][1]),
    fs: +(g.fmax * s).toFixed(3),
    lh: fin[i].lh,
    align: g.align,
    first: i === 0,
    last: i === geos.length - 1,
    indent: i === 0 ? g.indent : 0,
    bold: g.bold,
    color: g.color,
    overflow: overflow && i === geos.length - 1,
    scale: s,
    occ: ctx.occ || null,
    mathStart: ctx.mPrefix ? ctx.mPrefix[ranges![i][0]] : 0,
    bare: ctx.bare || null,
    bareStart: ctx.bPrefix ? ctx.bPrefix[ranges![i][0]] : 0,
    drop: fin[i].drop,
    holes: g.holes,
  }))
  // 같은 단 바로 아래에 붙은 칸(문단 마지막 짧은 줄이 따로 잡힌 블록)이나 다음 줄 머리의 작은 조각('as' 한 낱말)이 비면
  // 빈 덮개를 따로 그리지 않고 윗칸 덮개를 그 칸까지 넓힌다
  const lineHead = (i: number) => {
    const [a, b] = [geos[i - 1], geos[i]]
    return a.page === b.page && b.text[2] - b.text[0] < 3 * b.fmax && b.text[1] >= a.text[1] && b.text[1] - a.text[3] < 1.5 * b.fmax && b.text[0] >= a.text[0] - 2.5 * b.fmax && b.text[2] <= a.text[2]
  }
  for (let i = parts.length - 1; i > 0; i--) {
    if (parts[i].html || !(stacked(i) || lineHead(i))) continue
    const [a, b] = [parts[i - 1], parts[i]]
    a.cover = [Math.min(a.cover[0], b.cover[0]), Math.min(a.cover[1], b.cover[1]), Math.max(a.cover[2], b.cover[2]), Math.max(a.cover[3], b.cover[3])]
    a.holes = [...a.holes, ...b.holes]
    a.last = b.last
    parts.splice(i, 1)
  }
  return parts
}

// ---------------------------------------------------------------------------
// 색: 원문 종이색(배경)을 캔버스에서 읽는다
// ---------------------------------------------------------------------------

type Colors = { bg: string; dark: boolean }

type PageImage = { data: Uint8ClampedArray; w: number; h: number }

/** 쪽 캔버스를 작게 줄여 한 번에 읽는다(여러 번 읽으면 느리다) */
function readPage(canvas: HTMLCanvasElement): PageImage | null {
  const cw = canvas.width
  const ch = canvas.height
  if (!cw || !ch) return null
  const w = Math.min(cw, 800)
  const h = Math.max(1, Math.round((ch * w) / cw))
  try {
    const off = document.createElement('canvas')
    off.width = w
    off.height = h
    const ctx = off.getContext('2d', { willReadFrequently: true })
    if (!ctx) return null
    // 가까운 화소를 그대로 가져온다(평균을 내면 촘촘한 글자 영역이 회색으로 잡힌다)
    ctx.imageSmoothingEnabled = false
    ctx.drawImage(canvas, 0, 0, w, h)
    return { data: ctx.getImageData(0, 0, w, h).data, w, h }
  } catch {
    return null
  }
}

function sampleBg(img: PageImage, r: Rect, dims: { w: number; h: number }): Colors | null {
  const x = Math.max(0, Math.floor((r[0] / dims.w) * img.w))
  const y = Math.max(0, Math.floor((r[1] / dims.h) * img.h))
  const w = Math.min(img.w - x, Math.ceil(((r[2] - r[0]) / dims.w) * img.w))
  const h = Math.min(img.h - y, Math.ceil(((r[3] - r[1]) / dims.h) * img.h))
  if (w < 1 || h < 1) return null
  const data = img.data
  const stride = Math.max(1, Math.floor(Math.sqrt((w * h) / 4000)))
  const counts = new Map<number, number>()
  const sums = new Map<number, [number, number, number]>()
  for (let yy = 0; yy < h; yy += stride) {
    for (let xx = 0; xx < w; xx += stride) {
      const i = ((y + yy) * img.w + (x + xx)) * 4
      const R = data[i]
      const G = data[i + 1]
      const B = data[i + 2]
      const key = ((R >> 4) << 8) | ((G >> 4) << 4) | (B >> 4)
      counts.set(key, (counts.get(key) || 0) + 1)
      const sm = sums.get(key)
      if (sm) {
        sm[0] += R
        sm[1] += G
        sm[2] += B
      } else sums.set(key, [R, G, B])
    }
  }
  let bestK = -1
  let bestN = 0
  counts.forEach((n, k) => {
    if (n > bestN) {
      bestN = n
      bestK = k
    }
  })
  if (bestK < 0) return null
  const [sr, sg, sb] = sums.get(bestK)!
  const R = Math.round(sr / bestN)
  const G = Math.round(sg / bestN)
  const B = Math.round(sb / bestN)
  const lum = (0.2126 * R + 0.7152 * G + 0.0722 * B) / 255
  return { bg: `rgb(${R}, ${G}, ${B})`, dark: lum < 0.42 }
}

// ---------------------------------------------------------------------------
// 엔진
// ---------------------------------------------------------------------------

export class OverlayEngine {
  structure: Structure | null = null
  translations: Record<string, Translation> = {}
  font: OverlayFont = 'sans'
  revealed = new Set<string>()
  xrefs: XrefIndex | null = null // 본문 속 상호 참조를 누를 수 있게
  private geos = new Map<string, Geo>()
  private segById = new Map<string, Segment>()
  private segsByPage = new Map<number, string[]>()
  private cache = new Map<string, Part[]>() // 문단|번역|글꼴|배율 → 배치
  private latest = new Map<string, Part[]>() // 문단|번역|글꼴 → 가장 최근 배치(배율 무관)
  private colors = new Map<string, Colors>()
  private measurer: Measurer | null = null
  private mathIdx = new Map<string, MathIndex>()
  private minTier = 0 // 수식 그림 해상도: 한 번 올라가면 내리지 않는다(확대·축소 때 다시 받지 않도록)
  pid = ''

  setStructure(s: Structure | null) {
    this.structure = s
    this.geos = s ? buildGeometry(s) : new Map()
    this.segById = new Map()
    this.segsByPage = new Map()
    this.cache.clear()
    this.latest.clear()
    this.colors.clear()
    this.mathIdx = buildMathIndexes(s)
    if (!s) return
    const bmap = new Map(s.blocks.map((b) => [b.id, b]))
    for (const sg of s.segments) {
      if (!overlaid(sg, bmap, s.pages[sg.page - 1]?.restored)) continue
      this.segById.set(sg.id, sg)
      const pages = new Set<number>()
      for (const bid of sg.blocks) {
        const b = bmap.get(bid)
        if (b && this.geos.has(bid)) pages.add(b.page)
      }
      pages.forEach((p) => {
        if (!this.segsByPage.has(p)) this.segsByPage.set(p, [])
        this.segsByPage.get(p)!.push(sg.id)
      })
    }
  }

  /** 번역을 바꾸고, 그려진 결과가 달라지는 쪽 번호들을 돌려준다 */
  setTranslations(t: Record<string, Translation>): Set<number> {
    const prev = this.translations
    this.translations = t || {}
    const pages = new Set<number>()
    const ids = new Set([...Object.keys(prev), ...Object.keys(this.translations)])
    ids.forEach((id) => {
      if ((prev[id]?.ko || '') === (this.translations[id]?.ko || '') && !!prev[id]?.stale === !!this.translations[id]?.stale) return
      this.pagesOf(id).forEach((p) => pages.add(p))
    })
    return pages
  }

  setFont(f: OverlayFont) {
    if (f === this.font) return false
    this.font = f
    return true
  }

  pagesOf(seg: string): number[] {
    const out: number[] = []
    this.segsByPage.forEach((ids, p) => {
      if (ids.includes(seg)) out.push(p)
    })
    return out
  }

  private geosOf(seg: Segment): Geo[] {
    return seg.blocks.map((id) => this.geos.get(id)).filter(Boolean) as Geo[]
  }

  private layout(seg: Segment, ko: string, sf: number, quick: boolean): Part[] {
    const base = `${seg.id}|${this.font}|${ko}`
    const key = `${base}|${sf.toFixed(3)}`
    const hit = this.cache.get(key)
    if (hit) return hit
    if (quick) {
      // 확대·축소 중에는 다른 배율에서 잰 결과를 잠깐 쓴다(글자 크기는 pt 단위라 배율이 바뀌어도 거의 맞다)
      const near = this.latest.get(base)
      if (near) return near
    }
    if (!this.measurer) this.measurer = new Measurer()
    const parts = layoutSegment({ m: this.measurer, sf, font: this.font, math: this.mathIdx.get(seg.id) }, seg, this.geosOf(seg), ko)
    if (this.cache.size > 3000) this.cache.clear()
    this.cache.set(key, parts)
    this.latest.set(base, parts)
    return parts
  }

  /** 이 쪽에 그릴 상자들. 정확한 배율의 배치가 아직 없으면 needExact=true */
  partsForPage(page: number, sf: number, quick: boolean): { parts: Part[]; needExact: boolean } {
    const out: Part[] = []
    let needExact = false
    for (const id of this.segsByPage.get(page) || []) {
      const tr = this.translations[id]
      const seg = this.segById.get(id)
      // 번역이 원문과 같으면(참고문헌, 수식에서 떨어져 나온 괄호·기호 조각 등) 덮지 않고 원문을 그대로 보인다
      if (!tr?.ko || !seg || textOnly(tr.ko) === textOnly(seg.text)) continue
      const parts = this.layout(seg, tr.ko, sf, quick)
      if (quick && !this.cache.has(`${seg.id}|${this.font}|${tr.ko}|${sf.toFixed(3)}`)) needExact = true
      for (const p of parts) if (p.page === page) out.push(p)
    }
    return { parts: out, needExact }
  }

  /** 렌더링이 끝난 쪽의 캔버스에서 블록별 배경색을 읽어 둔다 */
  sampleColors(page: number, canvas: HTMLCanvasElement | null) {
    if (!canvas || !this.structure) return
    const dims = this.structure.pages[page - 1]
    if (!dims) return
    let img: PageImage | null | undefined
    this.geos.forEach((g) => {
      if (g.page !== page || this.colors.has(g.id)) return
      if (img === undefined) img = readPage(canvas)
      if (!img) return
      const c = sampleBg(img, g.cover, dims)
      if (c) this.colors.set(g.id, c)
    })
  }

  hasColors(page: number) {
    let any = false
    let all = true
    this.geos.forEach((g) => {
      if (g.page !== page) return
      any = true
      if (!this.colors.has(g.id)) all = false
    })
    return !any || all
  }

  /** 한 쪽의 겹쳐 보기 층을 다시 그린다. forExport: PDF로 내보낼 자리를 재려고 화면 밖에 그린다(원문으로 둔 문단은 빼고, 수식 그림은 받지 않음) */
  render(layer: HTMLElement, page: number, sf: number, quick: boolean, forExport = false): boolean {
    const dims = this.structure?.pages[page - 1]
    if (!dims) {
      layer.replaceChildren()
      return false
    }
    const { parts, needExact } = this.partsForPage(page, sf, quick)
    const frag = document.createDocumentFragment()
    // 원문으로 둔 문단의 '번역 보기' 단추: 첫 조각과, 다음 단 위로 이어지는 조각마다(아래 단에서 다시 첫 조각까지 내려가지 않게)
    const chipBottom = new Map<string, number>()
    for (const p of parts) {
      const revealed = this.revealed.has(p.seg)
      if (forExport && revealed) continue
      const box = document.createElement('div')
      const tr = this.translations[p.seg]
      box.className = 'pl-tr' + (revealed ? ' reveal' : '') + (tr?.stale ? ' stale' : '') + (p.overflow ? ' overflow' : '')
      box.dataset.seg = p.seg
      box.dataset.block = p.block
      const [cx0, cy0, cx1, cy1] = p.cover
      box.style.left = `${(cx0 / dims.w) * 100}%`
      box.style.top = `${(cy0 / dims.h) * 100}%`
      box.style.width = `${((cx1 - cx0) / dims.w) * 100}%`
      box.style.height = `${((cy1 - cy0) / dims.h) * 100}%`
      if (p.holes.length) {
        // 바깥에서 걸쳐 들어온 원문 그림 선 자리는 덮지 않는다(구멍: evenodd)
        const px = (x: number) => `${(((x - cx0) / (cx1 - cx0)) * 100).toFixed(2)}%`
        const py = (y: number) => `${(((y - cy0) / (cy1 - cy0)) * 100).toFixed(2)}%`
        const pts = ['0% 0%', '100% 0%', '100% 100%', '0% 100%', '0% 0%']
        for (const [hx0, hy0, hx1, hy1] of p.holes) pts.push(`${px(hx0)} ${py(hy0)}`, `${px(hx1)} ${py(hy0)}`, `${px(hx1)} ${py(hy1)}`, `${px(hx0)} ${py(hy1)}`, `${px(hx0)} ${py(hy0)}`, '0% 0%')
        box.style.clipPath = `polygon(evenodd, ${pts.join(', ')})`
      }
      const col = this.colors.get(p.block)
      if (col) box.style.backgroundColor = col.bg
      if (col?.dark) box.classList.add('dark')
      box.style.color = col?.dark ? '#f4f4f4' : p.color || ''
      if (tr?.stale) box.title = tt('ov.stale')
      const clip = document.createElement('div')
      clip.className = 'pl-tr-clip'
      const t = document.createElement('div')
      t.className = 'pl-tr-text f-' + this.font
      t.lang = trLang() // 번역 글의 언어(글꼴 고르기·줄바꿈이 그 언어를 따른다)
      const shift = ((p.lh - GLYPH) / 2) * p.fs
      t.style.left = `calc(var(--total-scale-factor) * ${(p.text[0] - cx0).toFixed(2)}px)`
      t.style.top = `calc(var(--total-scale-factor) * ${(p.text[1] - cy0 - shift + p.drop).toFixed(2)}px)`
      t.style.width = `calc(var(--total-scale-factor) * ${(p.text[2] - p.text[0]).toFixed(2)}px)`
      t.style.fontSize = `calc(var(--total-scale-factor) * ${p.fs}px)`
      t.style.lineHeight = String(p.lh)
      t.style.textAlign = p.align
      if (p.indent) t.style.textIndent = `calc(var(--total-scale-factor) * ${p.indent}px)`
      if (p.bold) t.style.fontWeight = '700'
      const structure = this.structure!
      const dpr = window.devicePixelRatio || 1
      const words = this.mathIdx.get(p.seg)?.words
      t.appendChild(
        richDom(
          p.html,
          p.occ || p.bare || words
            ? {
                occ: p.occ,
                cursor: p.mathStart,
                bare: p.bare,
                bcursor: p.bareStart,
                measure: false,
                lh: p.lh,
                lazy: forExport,
                words,
                src: (ref) => {
                  if (!forExport) this.minTier = Math.max(this.minTier, dpiTier(((p.fs * sf) / (ref.fs || p.fs)) * dpr))
                  return this.pid ? mathSrc(this.pid, structure, ref, this.minTier) : null
                },
              }
            : undefined,
          this.xrefs ? { index: this.xrefs, self: p.seg } : undefined,
        ),
      )
      clip.appendChild(t)
      box.appendChild(clip)
      if (revealed) {
        const prev = chipBottom.get(p.seg)
        if (prev === undefined || cy0 < prev - 1) box.appendChild(makeChip(p.seg, true))
        chipBottom.set(p.seg, cy1)
      }
      frag.appendChild(box)
    }
    layer.replaceChildren(frag)
    return needExact
  }

  /** 점검용: 모든 문단을 배치해 글자 크기 비율 분포를 돌려준다 */
  debugStats(sf: number) {
    const hist: Record<string, number> = {}
    const low: { seg: string; kind: string; scale: number; page: number }[] = []
    this.segById.forEach((seg, id) => {
      const tr = this.translations[id]
      if (!tr?.ko || !this.geosOf(seg).length) return
      const parts = this.layout(seg, tr.ko, sf, false)
      const sc = parts[0].scale
      const k = `${seg.kind}:${sc}`
      hist[k] = (hist[k] || 0) + 1
      if (sc < 0.85) low.push({ seg: id, kind: seg.kind, scale: sc, page: seg.page })
    })
    return { hist, low }
  }

  destroy() {
    this.measurer?.destroy()
    this.measurer = null
  }
}

export function makeChip(seg: string, revealed: boolean): HTMLButtonElement {
  const b = document.createElement('button')
  b.type = 'button'
  b.className = 'pl-tr-chip'
  b.dataset.seg = seg
  b.textContent = revealed ? tt('ov.showTr') : tt('ov.original')
  b.title = revealed ? tt('ov.coverTitle') : tt('ov.revealTitle')
  return b
}
