// 형광펜·포스트잇 메모(AI를 쓰지 않는다)
// - 원문 PDF에서 고른 글: 글자 층의 네모(쪽 크기 비율)로 저장하고 쪽 위에 칠한다(PdfPane).
// - 번역 글(번역 칸, 겹쳐 보기의 번역 상자)에서 고른 글: 문단과 그 안의 글(빈칸 뺌)로 저장하고, 화면에 그릴 때마다 그 글을 찾아
//   브라우저의 CSS Custom Highlight로 칠한다(글자 요소를 바꾸지 않으므로 React·겹쳐 보기 그리기와 부딪치지 않는다).
import { trLang, t } from '../../i18n'
import type { KoPart, Mark, MarkColor, Message, Structure } from '../../shared/types'

/** 색 이름(화면 언어로) */
export const markColorName = (c: MarkColor) => t(`mk.${c}`)
/** [색, 이름]. 이름(1번 칸)은 읽을 때마다 화면 언어로 바뀐다(예전처럼 [c, n]으로 풀어 쓰면 된다) */
const colorEntry = (c: MarkColor): [MarkColor, string] => {
  const e = [c, ''] as [MarkColor, string]
  Object.defineProperty(e, 1, { get: () => markColorName(c), enumerable: true })
  return e
}
export const MARK_COLORS: [MarkColor, string][] = (['yellow', 'green', 'blue', 'pink'] as const).map(colorEntry)

/** 글에 칠하는 표시(형광펜·밑줄): 칠한 자리(rects·ko)가 있고 접지 않는다. 밑줄은 칠하는 모양만 다르다 */
export type PaintKind = 'hl' | 'ul'
export const isPaint = (m: Pick<Mark, 'kind'>): m is Mark & { kind: PaintKind } => m.kind === 'hl' || m.kind === 'ul'

// ----- 번역 글 조각 -----
// 글자 위치는 빈칸·보이지 않는 글자를 뺀 글 기준(번역 칸과 겹쳐 보기 상자는 줄바꿈·빈칸이 달라도 같은 자리를 찾도록)
const SKIP = /[\s­​-‍⁠﻿]/
const PRE_LEN = 16

/** 요소들의 글(차례대로)과, 글자마다 (글자 노드, 그 안 위치), 그 글자가 든 요소(els의 몇 번째) */
type Flat = { text: string; pos: [Text, number][]; own: number[] }

function flatten(els: Element[]): Flat {
  const chars: string[] = []
  const pos: [Text, number][] = []
  const own: number[] = []
  els.forEach((el, e) => {
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    for (let n = w.nextNode() as Text | null; n; n = w.nextNode() as Text | null) {
      const s = n.data
      for (let i = 0; i < s.length; i++) {
        if (SKIP.test(s[i])) continue
        chars.push(s[i])
        pos.push([n, i])
        own.push(e)
      }
    }
  })
  return { text: chars.join(''), pos, own }
}

/** 고른 범위에서 문단마다 칠할 조각. groups: 문단 → 그 문단의 번역 글이 든 요소들(차례대로) */
export function koPartsOf(range: Range, groups: Map<string, Element[]>): KoPart[] {
  const out: KoPart[] = []
  groups.forEach((els, seg) => {
    if (!els.some((el) => range.intersectsNode(el))) return
    const f = flatten(els)
    let a = -1
    let b = -1
    f.pos.forEach(([n, i], k) => {
      if (range.comparePoint(n, i) === 0 && range.comparePoint(n, i + 1) === 0) {
        if (a < 0) a = k
        b = k
      }
    })
    if (a < 0) return
    let from = Math.max(0, a - PRE_LEN)
    // 수학 글자 𝑃는 JS에서 두 칸: 앞 글을 자른 곳이 그 뒤 칸이면 한 칸 뒤부터(반쪽은 UTF-8로 저장되지 않는다)
    const unit = f.text.charCodeAt(from)
    if (unit >= 0xdc00 && unit <= 0xdfff) from++
    out.push({ seg, q: f.text.slice(a, b + 1), pre: f.text.slice(from, a) })
  })
  return out
}

/** 칠한 조각이 지금 글의 어디인지(같은 글이 여러 번이면 앞 글이 맞는 것, 없으면 첫 번째) */
function locate(f: Flat, part: KoPart): [number, number] | null {
  let best = -1
  for (let i = f.text.indexOf(part.q); i >= 0; i = f.text.indexOf(part.q, i + 1)) {
    if (best < 0) best = i
    if (part.pre && f.text.slice(Math.max(0, i - part.pre.length), i) === part.pre) {
      best = i
      break
    }
  }
  return best < 0 ? null : [best, best + part.q.length]
}

/** 글 상자(요소)마다 나눈 범위(여러 상자에 걸친 범위 하나로 칠하면 그 사이의 다른 글까지 칠해진다).
 *  한 상자 안에서는 한 범위라 글자 노드 사이(수식 그림 앞뒤의 빈칸)도 끊기지 않는다 */
function rangesOf(f: Flat, a: number, b: number): Range[] {
  const out: Range[] = []
  for (let k = a; k < b; ) {
    const [node, start] = f.pos[k]
    let j = k
    while (j + 1 < b && f.own[j + 1] === f.own[k]) j++
    const r = document.createRange()
    r.setStart(node, start)
    r.setEnd(f.pos[j][0], f.pos[j][1] + 1)
    out.push(r)
    k = j + 1
  }
  return out
}

/** 범위에서 수식 그림 상자들(mxs, 문서 차례)을 뺀 조각들. 범위가 그림 속에서 시작·끝나면 그 그림 앞·뒤 조각은 비어서 버린다 */
function withoutMath(r: Range, mxs: Element[]): Range[] {
  const out: Range[] = []
  let cur = r
  for (const mx of mxs) {
    const a = document.createRange()
    a.setStart(cur.startContainer, cur.startOffset)
    a.setEndBefore(mx)
    if (!a.collapsed) out.push(a)
    const b = document.createRange()
    b.setStartAfter(mx)
    b.setEnd(cur.endContainer, cur.endOffset)
    if (b.collapsed) return out
    cur = b
  }
  out.push(cur)
  return out
}

/** 번역 칸의 번역 글, 겹쳐 보기 칸마다의 번역 상자(원문으로 둔 상자는 빼고). 같은 글이 두 곳에 보일 수 있어 따로 찾는다 */
function textGroups(seg: string): Element[][] {
  const groups: Element[][] = []
  const tp = Array.from(document.querySelectorAll(`.tp-seg[data-seg="${seg}"] > .tp-ko`))
  if (tp.length) groups.push(tp)
  document.querySelectorAll('.pdf-container').forEach((c) => {
    const els = Array.from(c.querySelectorAll(`.pl-tr[data-seg="${seg}"]:not(.reveal) .pl-tr-text`))
    if (els.length) groups.push(els)
  })
  return groups
}

const HL_OK = typeof CSS !== 'undefined' && 'highlights' in CSS && typeof (window as any).Highlight === 'function'
let koMarks: Mark[] = []
let owners: { range: Range; id: number }[] = []

/** 번역 글에 칠한 표시가 지금 AI 출력 언어의 번역에 칠한 것인가(번역은 언어별로 따로 있다. 언어 표시가 없으면 한국어) */
const sameLang = (m: Mark) => (m.lang || 'ko') === trLang()

/** 서버에서 받은 표시를 지금 출력 언어에 맞춘다: 다른 언어 번역에서 찾은 짝(koPair)은 버린다(보이면 이 언어로 다시 찾는다) */
export function forOutLang(list: Mark[]): Mark[] {
  return list.map((m) => (m.koPair && (m.koPairLang || 'ko') !== trLang() ? { ...m, koPair: undefined, koPairLang: undefined } : m))
}
let raf = 0

/** 읽기 화면이 지금 논문의 형광펜·밑줄을 알려 준다(번역 글에 칠한 것과, 원문에 칠한 것의 짝인 번역 글(koPair)을 여기서 그린다) */
export function setKoMarks(list: Mark[]) {
  koMarks = list.filter((m) => isPaint(m) && ((m.ko?.length && sameLang(m)) || m.koPair?.length))
  scheduleKoMarks()
}

/** 번역 글을 다시 그렸으면(겹쳐 보기 쪽, 번역 칸) 칠한 자리를 다시 찾는다(한 화면에 한 번) */
export function scheduleKoMarks() {
  if (!HL_OK || raf) return
  raf = requestAnimationFrame(() => {
    raf = 0
    applyKoMarks()
  })
}

function applyKoMarks() {
  const reg = (CSS as any).highlights
  // 이름: 형광펜은 pl-노랑…, 밑줄은 pl-ul-노랑…(styles/reader-marks.css의 ::highlight)
  const byColor = new Map<string, Range[]>()
  owners = []
  // 수식 그림에는 글자 밑줄이 그려지지 않고, 형광펜은 크롬이 그림 위에 반투명하게 덮어 수식 글자가 흐려진다.
  // 그래서 칠하는 범위에서는 그림을 빼고, 칠한 곳 안의 그림 상자에 색을 적어 두면
  // CSS(.mxw[data-hl], .mxw[data-ul])가 같은 색을 곱하기로 칠하거나 같은 줄을 긋는다
  const math = { hl: new Map<Element, string>(), ul: new Map<Element, string>() }
  for (const m of koMarks) {
    for (const part of [...(m.ko && sameLang(m) ? m.ko : []), ...(m.koPair || [])]) {
      for (const els of textGroups(part.seg)) {
        const f = flatten(els)
        const at = locate(f, part)
        if (!at) continue
        for (const r of rangesOf(f, at[0], at[1])) {
          const name = koHighlightName(m)
          if (!byColor.has(name)) byColor.set(name, [])
          const mxs = Array.from((r.commonAncestorContainer as Element).querySelectorAll?.('.mxw') || []).filter((mx) => r.intersectsNode(mx))
          byColor.get(name)!.push(...withoutMath(r, mxs))
          owners.push({ range: r, id: m.id }) // 누르는 자리는 그림까지
          for (const mx of mxs) math[m.kind as PaintKind].set(mx, m.color)
        }
      }
    }
  }
  for (const [c] of MARK_COLORS)
    for (const kind of ['hl', 'ul'] as const) {
      const name = koHighlightName({ kind, color: c })
      const rs = byColor.get(name)
      if (rs?.length) reg.set(name, new (window as any).Highlight(...rs))
      else reg.delete(name)
    }
  for (const kind of ['hl', 'ul'] as const) {
    document.querySelectorAll(`.mxw[data-${kind}]`).forEach((mx) => math[kind].has(mx) || mx.removeAttribute(`data-${kind}`))
    math[kind].forEach((c, mx) => mx.setAttribute(`data-${kind}`, c))
  }
}

/** 번역 글에 칠할 때 쓰는 CSS Highlight 이름 */
export function koHighlightName(m: Pick<Mark, 'kind' | 'color'>) {
  return m.kind === 'ul' ? `pl-ul-${m.color}` : `pl-${m.color}`
}

/** root(쪽) 안의 번역 상자에서 그 조각들이 지금 보이는 화면 네모(글을 골라 붙인 메모의 점선이 이어질 자리) */
export function koClientRects(parts: KoPart[], root: Element): DOMRect[] {
  const out: DOMRect[] = []
  for (const part of parts) {
    const els = Array.from(root.querySelectorAll(`.pl-tr[data-seg="${part.seg}"]:not(.reveal) .pl-tr-text`))
    const f = flatten(els)
    const at = els.length ? locate(f, part) : null
    if (at) for (const r of rangesOf(f, at[0], at[1])) out.push(...Array.from(r.getClientRects()).filter((c) => c.width > 0.5))
  }
  return out
}

/** 조각들이 모두 root 안에서 지금 보이는 글에 있나. sel: 그 문단의 번역 글 요소(번역 칸 '.tp-seg[data-seg] > .tp-ko') */
export const koFoundIn = (parts: KoPart[], root: Element, sel: (seg: string) => string) =>
  parts.length > 0 &&
  parts.every((p) => {
    const els = Array.from(root.querySelectorAll(sel(p.seg)))
    return els.length > 0 && !!locate(flatten(els), p)
  })

/** 화면의 한 점이 번역 글에 칠한 형광펜 위면 그 형광펜 번호 */
export function koMarkAt(x: number, y: number): number | null {
  for (const o of owners) {
    for (const r of Array.from(o.range.getClientRects())) {
      if (x >= r.left - 1 && x <= r.right + 1 && y >= r.top - 1 && y <= r.bottom + 1) return o.id
    }
  }
  return null
}

// ----- 원문 PDF의 네모 -----
/** 원문 글자 층에서 고른 범위를 쪽마다 줄 단위 네모로([쪽, x0, y0, x1, y1], 쪽 크기 비율). 글자가 있는 부분만 */
export function pdfRectsOf(range: Range): number[][] {
  const root = range.commonAncestorContainer
  const top = root.nodeType === Node.TEXT_NODE ? root.parentNode! : root
  const raw: number[][] = []
  const w = document.createTreeWalker(top, NodeFilter.SHOW_TEXT)
  for (let n = w.nextNode() as Text | null; n; n = w.nextNode() as Text | null) {
    if (!n.data.trim() || !range.intersectsNode(n)) continue
    const el = n.parentElement
    const pageDiv = el?.closest('.textLayer') ? (el.closest('.page[data-page-number]') as HTMLElement | null) : null
    if (!pageDiv) continue
    const r = document.createRange()
    r.selectNodeContents(n)
    if (n === range.startContainer) r.setStart(n, range.startOffset)
    if (n === range.endContainer) r.setEnd(n, range.endOffset)
    const pr = pageDiv.getBoundingClientRect()
    const page = Number(pageDiv.dataset.pageNumber)
    for (const cr of Array.from(r.getClientRects())) {
      if (cr.width < 0.5 || cr.height < 0.5) continue
      raw.push([page, (cr.left - pr.left) / pr.width, (cr.top - pr.top) / pr.height, (cr.right - pr.left) / pr.width, (cr.bottom - pr.top) / pr.height])
    }
  }
  return mergeLines(raw).map(([p, ...xy]) => [p, ...xy.map((v) => Math.round(Math.min(1, Math.max(0, v)) * 1e5) / 1e5)])
}

/** 같은 줄에서 붙어 있거나 겹친 네모는 하나로 */
export function mergeLines(rs: number[][]): number[][] {
  rs.sort((a, b) => a[0] - b[0] || a[2] - b[2] || a[1] - b[1])
  const out: number[][] = []
  for (const r of rs) {
    const h = r[4] - r[2]
    const same = out.find((o) => {
      if (o[0] !== r[0]) return false
      const oh = o[4] - o[2]
      const overlapY = Math.min(o[4], r[4]) - Math.max(o[2], r[2])
      return overlapY > 0.5 * Math.min(h, oh) && r[1] <= o[3] + 0.8 * Math.max(h, oh) && r[3] >= o[1] - 0.8 * Math.max(h, oh)
    })
    if (same) {
      same[1] = Math.min(same[1], r[1])
      same[2] = Math.min(same[2], r[2])
      same[3] = Math.max(same[3], r[3])
      same[4] = Math.max(same[4], r[4])
    } else out.push([...r])
  }
  return out
}

// ----- 자리와 문단 -----
/** 본문이 아닌 블록(머리말·꼬리말·여백): 문단 찾기와 원문 위 칠하기에서 뺀다 */
export const SKIP_KINDS = new Set(['header', 'footer', 'margin'])

type Blk = Structure['blocks'][number]

/** 원문 네모(쪽 비율 [x0, y0, x1, y1])의 가운데가 든 본문 블록의 문단. blocks: 그 쪽의 블록들, dims: 쪽 크기(pt) */
export function segUnderRect(blocks: Blk[], dims: { w: number; h: number }, r: number[]): string | null {
  const cx = ((r[0] + r[2]) / 2) * dims.w
  const cy = ((r[1] + r[3]) / 2) * dims.h
  return blocks.find((b) => b.seg && !SKIP_KINDS.has(b.kind) && cx >= b.bbox[0] - 2 && cx <= b.bbox[2] + 2 && cy >= b.bbox[1] - 2 && cy <= b.bbox[3] + 2)?.seg || null
}

/** 원문에서 고른 글의 네모들([쪽, x0, y0, x1, y1])이 든 문단들(문단 차례대로. 서버 _segs_under처럼) */
export function segsUnder(structure: Structure, rects: number[][]): string[] {
  const hit = new Set<string>()
  for (const [p, ...r] of rects) {
    const dims = structure.pages[p - 1]
    const s = dims ? segUnderRect(structure.blocks.filter((b) => b.page === p), dims, r) : null
    if (s) hit.add(s)
  }
  return structure.segments.filter((s) => hit.has(s.id)).map((s) => s.id)
}

/** 쪽 위의 한 점(쪽 비율)에 가장 가까운 본문 블록(문단이 있는 것, 머리말·꼬리말은 빼고) */
function nearestBlock(structure: Structure | null, page: number, x: number, y: number): Structure['blocks'][number] | null {
  const dims = structure?.pages[page - 1]
  if (!structure || !dims) return null
  const px = x * dims.w
  const py = y * dims.h
  let best: Structure['blocks'][number] | null = null
  let bestD = Infinity
  for (const b of structure.blocks) {
    if (b.page !== page || !b.seg || SKIP_KINDS.has(b.kind)) continue
    const dx = Math.max(b.bbox[0] - px, 0, px - b.bbox[2])
    const dy = Math.max(b.bbox[1] - py, 0, py - b.bbox[3])
    const d = dx * dx + dy * dy
    if (d < bestD) {
      bestD = d
      best = b
    }
  }
  return best
}

/** 쪽 위의 한 점(쪽 비율)에 가장 가까운 문단 */
export const segAt = (structure: Structure | null, page: number, x: number, y: number): string | null => nearestBlock(structure, page, x, y)?.seg || null

/** 문단 첫 블록의 오른쪽 위(번역 칸에서 붙인 메모를 원문에 둘 자리) */
export function segPoint(structure: Structure | null, seg: string): { page: number; x: number; y: number } | null {
  const b = structure?.blocks.find((x) => x.seg === seg)
  const dims = b && structure?.pages[b.page - 1]
  if (!b || !dims) return null
  return { page: b.page, x: Math.min(0.98, b.bbox[2] / dims.w), y: Math.max(0, b.bbox[1] / dims.h) }
}

/** 글을 골라 물은 뒤 붙는 질문 표시(접으면 물음표)의 자리: 고른 글이 든 문단 블록 바깥 여백(높이는 고른 글의 줄).
 *  왼쪽 단 문단이면 쪽 왼쪽 여백, 오른쪽 단이나 한 단 문단이면 오른쪽 여백. 문단을 못 찾으면 받은 자리 그대로.
 *  icon·gap은 물음표 너비·띄울 틈(쪽 너비 비율, 화면에 그린 쪽 너비로 셈). 여백이 물음표보다 좁으면 쪽 밖으로 조금 나간다.
 *  (문단 안에 생기면 글을 가려 사용자가 매번 옆으로 옮겨야 했다) */
export function askPoint(structure: Structure | null, page: number, x: number, y: number, icon = 0.06, gap = 0.006): { x: number; y: number } {
  const best = nearestBlock(structure, page, x, y)
  const dims = structure?.pages[page - 1]
  if (!best || !dims) return { x, y }
  const left = best.bbox[0] / dims.w
  const right = best.bbox[2] / dims.w
  // 쪽 가운데를 크게 넘지 않는 블록은 왼쪽 단
  // (자리는 0~1로 저장하므로 왼쪽 여백이 물음표보다 좁으면 쪽 왼쪽 끝. 오른쪽은 쪽 밖으로 조금 나가도 PdfPane이 그린다)
  return right < 0.6 ? { x: Math.max(0, left - gap - icon), y } : { x: Math.min(1, right + gap), y }
}

/** 질문 표시 중 '쉽게 설명'(전구): 물은 말(note)이 없다 */
export const isExplain = (m: Mark) => m.kind === 'ask' && !m.note

/** 새 질문 표시의 자리가 다른 질문 표시에 가리면 한 칸씩 아래로(같은 글의 물음표와 전구는 askPoint가 같은 자리를 준다).
 *  w는 표시 너비, h는 표시 높이 + 틈(쪽 비율) */
export function freeSpot(marks: Mark[], page: number, spot: { x: number; y: number }, w = 0.06, h = 0.045) {
  const taken = (y: number) => marks.some((m) => m.kind === 'ask' && m.page === page && Math.abs(m.x - spot.x) < w && Math.abs(m.y - y) < h * 0.9)
  let y = spot.y
  while (y + h < 1 && taken(y)) y += h
  return { x: spot.x, y }
}

/** 질문 표시를 펼쳤을 때 보이는 대화의 한 차례: 내 질문(q)과 그 답(a, 아직 없으면 null). id는 질문 메시지 번호 */
/** quote: 그 질문이 인용한 앞 답의 글(답에서 골라 물은 질문), quoteMsg: 그 답의 번호 */
export type AskTurn = { id: number; q: string; a: Message | null; quote?: string; quoteMsg?: number }

/** 글을 다시 고르지 않고 AI 패널에 친 질문(앞 대화를 이어 묻는 질문)인가 */
const isFollowUp = (m: Message) => m.role === 'user' && m.action === 'ask' && !m.payload?.selection?.text && !m.payload?.cropUrl && !m.payload?.region

/** 질문 표시가 물은 자리: 그 질문 메시지에 저장된 고른 글·쪽·문단(표시의 seg는 예전에 끌어 옮기면 바뀌었으므로 메시지를 먼저 본다) */
export function askSpot(mark: Mark, messages: Message[]): { text: string; page: number; segIds: string[] } {
  const s = messages.find((m) => m.id === mark.msg)?.payload?.selection
  const segIds: string[] = s?.segIds?.length ? s.segIds : mark.seg ? [mark.seg] : []
  return { text: mark.quote, page: s?.page || mark.page, segIds }
}

/** 고른 글이 그 표시가 물은 자리(같은 문단의 같은 글)인지 가리는 함수 */
function spotMatcher(mark: Mark, messages: Message[]) {
  const flat = (s?: string) => (s || '').replace(/\s+/g, '')
  const q = flat(mark.quote)
  const spot = askSpot(mark, messages).segIds
  return (s?: { text?: string; segIds?: string[] } | null) => !!q && flat(s?.text) === q && (!spot.length || !s?.segIds?.length || s.segIds.some((x) => spot.includes(x)))
}

/** 고른 글에 이미 붙어 있는 전구(다시 '쉽게 설명'을 누르면 새로 붙이지 않는다) */
export const explainCard = (marks: Mark[], messages: Message[], sel: { text: string; segIds: string[] }) =>
  marks.find((m) => isExplain(m) && spotMatcher(m, messages)(sel))

/** 대화 차례의 질문을 화면에 보일 글로: askThread는 질문 없는 설명을 표지값 '쉽게 설명'으로 두므로(비교에 씀) 보일 때만 화면 언어로 */
export const turnLabel = (q: string) => (q === '쉽게 설명' ? t('pdf.explain') : q)

/** 질문 표시의 대화(차례대로): 같은 자리(같은 문단의 같은 글)에서 한 질문·쉽게 설명들과 그 답(다른 질문 표시, 카드 안에서 이어 물은 질문),
 *  그리고 각 질문 뒤에 글을 고르지 않고 AI 패널에 이어서 친 질문들. 다른 글·영역을 골라 묻거나 번역·설명을 부르면 거기서 끊는다.
 *  대화에서 그 질문을 못 찾으면 질문만 보인다 */
export function askThread(mark: Mark, messages: Message[]): AskTurn[] {
  const sameSpot = spotMatcher(mark, messages)
  // 그림·표를 눌러 물은 표시(첫 질문이 영역 질문): 카드에서 이어 물은 것도 같은 영역으로 보내므로 같은 영역의 영역 질문을 잇는다
  const reg = messages.find((m) => m.id === mark.msg)?.payload?.region
  const sameRegion = (m: Message) => !!reg?.bbox && m.payload?.region?.page === reg.page && String(m.payload.region.bbox) === String(reg.bbox)
  const starts = [
    ...(mark.msg ? [mark.msg] : []),
    ...messages.filter((m) => m.role === 'user' && (((m.action === 'ask' || m.action === 'explain') && sameSpot(m.payload?.selection)) || (m.action === 'region' && sameRegion(m)))).map((m) => m.id),
  ]
  const at = new Map(messages.map((m, i) => [m.id, i]))
  const turns = new Map<number, AskTurn>()
  for (const s of starts) {
    let i = at.get(s)
    if (i === undefined || messages[i].role !== 'user') continue
    while (i < messages.length) {
      const u = messages[i]
      const a = messages[i + 1]?.role === 'assistant' ? messages[i + 1] : null
      const aq = u.payload?.answerQuote
      const quote = aq?.text ? { quote: aq.text as string, ...(aq.msg ? { quoteMsg: aq.msg as number } : {}) } : {}
      // 질문 없이 부른 설명·영역 질문은 '쉽게 설명'(내용은 고른 글·캡션이라 말풍선에 보이지 않는다)
      turns.set(u.id, { id: u.id, q: u.payload?.question || (u.action === 'region' || u.action === 'explain' ? '쉽게 설명' : u.content), a, ...quote })
      i += a ? 2 : 1
      if (!messages[i] || !isFollowUp(messages[i])) break
    }
  }
  if (!turns.size) return [{ id: mark.msg || 0, q: mark.note || '쉽게 설명', a: null }]
  // 대화 차례대로(답을 받기 전의 임시 번호는 음수라 번호로 줄 세우지 않는다)
  const list = [...turns.values()].sort((x, y) => at.get(x.id)! - at.get(y.id)!)
  // 쉽게 설명을 다시 누르면 저장해 둔 같은 답이 대화에 또 쌓인다: 카드에는 한 번만
  return list.filter((t, i) => t.q !== '쉽게 설명' || !t.a?.content || list.findIndex((o) => o.q === t.q && o.a?.content === t.a!.content) === i)
}
