// 요약 근거로 옮겨 간 뒤 그 문장을 잠깐 노랗게 칠한다(서서히 사라짐).
// - 요약의 근거 표시는 [[s12:"그 문장에서 그대로 옮긴 짧은 글"]]. 그 글이 든 문장을 원문 문단에서 찾는다.
// - 원문(글자 층)에서는 그 영어 문장을, 번역(겹쳐 보기 상자·번역 칸)에서는 문장 수가 원문과 같을 때 같은 순서의 한국어 문장을 칠한다.
// - 못 찾으면 false: 부른 쪽이 문단 전체를 잠깐 칠한다.

import type { Block } from '../shared/types'

/** 문장으로 보지 않는 마침표: 'Fig.', 'Eq.', 'et al.', 'e.g.', 'i.e.' 같은 줄임말과 소수점·이름 머리글자 */
const ABBREV = /(?:\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Secs|Tab|No|Vol|al|e\.g|i\.e|cf|vs|etc|approx|resp)|\b[A-Z])\.$/

/** 글을 문장으로 나눈 [시작, 끝) 목록. 문장 끝은 '.', '?', '!', '。' 다음에 빈칸이나 글 끝이 올 때 */
export function sentenceRanges(text: string): [number, number][] {
  const out: [number, number][] = []
  let start = 0
  for (const m of text.matchAll(/[.?!。]["')\]]*(?=\s|$)/g)) {
    const end = m.index + m[0].length
    if (m[0][0] === '.' && ABBREV.test(text.slice(Math.max(0, m.index - 8), m.index + 1))) continue
    if (text.slice(start, end).trim()) out.push([start, end])
    start = end
  }
  if (text.slice(start).trim()) out.push([start, text.length])
  // 앞 빈칸은 빼고 센다
  return out.map(([s, e]) => [s + (text.slice(s, e).length - text.slice(s, e).trimStart().length), e])
}

/** 비교용: 빈칸·하이픈을 빼고 소문자로(줄 끝에서 끊긴 낱말·조판 차이를 견딘다). 원래 글의 자리도 함께 */
function squeeze(text: string): { s: string; at: number[] } {
  let s = ''
  const at: number[] = []
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (/[\s\-‐‑–­]/.test(c)) continue
    // 합자(ﬁ ﬂ ﬀ — PDF 글자 층)는 풀어서 견준다
    for (const d of /[ﬀ-ﬆ]/.test(c) ? c.normalize('NFKC') : c) {
      s += d.toLowerCase()
      at.push(i)
    }
  }
  return { s, at }
}

/** quote(문장에서 옮긴 짧은 글)가 든 문장의 [시작, 끝)과 몇 번째 문장인지. 못 찾으면 null */
export function findSentence(text: string, quote: string): { range: [number, number]; index: number } | null {
  const q = squeeze(quote).s
  if (q.length < 8) return null
  const h = squeeze(text)
  const k = h.s.indexOf(q)
  if (k < 0) return null
  const pos = h.at[k]
  const sents = sentenceRanges(text)
  const index = sents.findIndex(([s, e]) => pos >= s && pos < e)
  return index < 0 ? null : { range: sents[index], index }
}

/** 글 조각들(DOM 글 마디)을 이어 붙인 글과, 그 글의 자리 → (마디, 마디 안 자리) */
function joinNodes(nodes: Text[]) {
  let text = ''
  const starts: number[] = []
  for (const n of nodes) {
    if (text && !/\s$/.test(text)) text += ' ' // 줄·조각 사이(원문 글자 층은 조각마다 마디가 나뉜다)
    starts.push(text.length)
    text += n.data
  }
  const locate = (i: number, end = false): [Text, number] => {
    let j = starts.length - 1
    while (j > 0 && (starts[j] > i || (end && starts[j] === i))) j--
    return [nodes[j], Math.max(0, Math.min(nodes[j].data.length, i - starts[j]))]
  }
  return { text, locate }
}

/** host 안에 rects(화면 좌표)를 노랗게 잠깐 칠한다. host 크기에 대한 비율로 두어 확대·축소에도 제자리.
 *  ms가 0이면 지우지 않고 칠한 요소들을 돌려준다(부른 쪽이 지운다) */
function paint(host: HTMLElement, rects: DOMRect[], cls = 'pl-quote-flash', ms = 3200, out: HTMLElement[] = []) {
  const hb = host.getBoundingClientRect()
  if (!hb.width || !hb.height || !rects.length) return false
  // 같은 줄의 조각(원문 글자 층은 낱말마다 조각)은 한 칸으로 이어 칠한다(낱말 사이가 비지 않게)
  const lines: DOMRect[] = []
  for (const r of [...rects].filter((r) => r.width >= 1 && r.height >= 1).sort((a, b) => a.top - b.top || a.left - b.left)) {
    const l = lines.find((x) => Math.abs(x.top + x.height / 2 - (r.top + r.height / 2)) < Math.min(x.height, r.height) / 2 && r.left - x.right < r.height * 1.5)
    if (!l) lines.push(new DOMRect(r.left, r.top, r.width, r.height))
    else {
      const left = Math.min(l.left, r.left)
      const top = Math.min(l.top, r.top)
      lines[lines.indexOf(l)] = new DOMRect(left, top, Math.max(l.right, r.right) - left, Math.max(l.bottom, r.bottom) - top)
    }
  }
  for (const r of lines) {
    const d = document.createElement('div')
    d.className = cls
    d.style.left = `${((r.left - hb.left) / hb.width) * 100}%`
    d.style.top = `${((r.top - hb.top) / hb.height) * 100}%`
    d.style.width = `${(r.width / hb.width) * 100}%`
    d.style.height = `${(r.height / hb.height) * 100}%`
    host.appendChild(d)
    if (ms) setTimeout(() => d.remove(), ms)
    else out.push(d)
  }
  return true
}

function rectsOf(nodes: Text[], [s, e]: [number, number], join = joinNodes(nodes)): DOMRect[] {
  const [sn, so] = join.locate(s)
  const [en, eo] = join.locate(e, true)
  const r = document.createRange()
  r.setStart(sn, so)
  r.setEnd(en, eo)
  return [...r.getClientRects()]
}

/** 여러 묶음(쪽·번역 상자)에 이어진 글에서 [s, e) 자리의 화면 네모를 묶음마다 */
function rectsByGroup(groups: Text[][], [s, e]: [number, number], join: ReturnType<typeof joinNodes>): DOMRect[][] {
  const nodes = groups.flat()
  const [sn, so] = join.locate(s)
  const [en, eo] = join.locate(e, true)
  const [si, ei] = [nodes.indexOf(sn), nodes.indexOf(en)]
  let k = 0
  return groups.map((g) => {
    const [from, to] = [Math.max(si, k), Math.min(ei, k + g.length - 1)]
    k += g.length
    if (from > to) return []
    const r = document.createRange()
    r.setStart(nodes[from], from === si ? so : 0)
    r.setEnd(nodes[to], to === ei ? eo : nodes[to].data.length)
    return [...r.getClientRects()]
  })
}

const textNodes = (root: Node, keep: (t: Text) => boolean = () => true) => {
  const out: Text[] = []
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  for (let n = w.nextNode(); n; n = w.nextNode()) if ((n as Text).data && keep(n as Text)) out.push(n as Text)
  return out
}

/** 번역 상자(root) 안의 글 마디. 수식 그림의 대체 글(.mxt)은 뺀다 */
export const boxNodes = (root: Element) => textNodes(root, (t) => !t.parentElement?.closest('.mxt, .tp-fb-btn, .tp-stale'))

/** 글 마디들(원문 글자 층은 layerNodes, 번역 상자는 boxNodes)에서 n번째 문장(0부터, 없으면 첫 문장)을 감싸는 화면 네모. 글이 없으면 null */
export function sentenceBox(nodes: Text[], n: number): DOMRect | null {
  if (!nodes.length) return null
  const join = joinNodes(nodes)
  const sents = sentenceRanges(join.text)
  const range = sents[n] || sents[0]
  const rs = range ? rectsOf(nodes, range, join).filter((r) => r.width >= 1 && r.height >= 1) : []
  if (!rs.length) return null
  const left = Math.min(...rs.map((r) => r.left))
  const top = Math.min(...rs.map((r) => r.top))
  return new DOMRect(left, top, Math.max(...rs.map((r) => r.right)) - left, Math.max(...rs.map((r) => r.bottom)) - top)
}

/** 원문 글자 층의 마디들(그 문단 자리의 것, 쪽마다 한 묶음)에서 quote가 든 문장의 화면 자리(묶음마다). 못 찾으면 null */
export function sourceRects(groups: Text[][], quote: string): DOMRect[][] | null {
  const join = joinNodes(groups.flat())
  const f = findSentence(join.text, quote)
  return f && rectsByGroup(groups, f.range, join)
}

/** 번역 글(roots에 이어진 글)에서 원문(src)의 quote 문장과 같은 순서인 문장의 화면 자리(root마다). 두 글의 문장 수가 다르면 짝을 알 수 없어 null */
export function translatedRects(roots: Element[], src: string, quote: string): DOMRect[][] | null {
  const f = findSentence(src, quote)
  if (!f) return null
  const groups = roots.map(boxNodes)
  const join = joinNodes(groups.flat())
  const ko = sentenceRanges(join.text)
  return ko.length === sentenceRanges(src).length ? rectsByGroup(groups, ko[f.index], join) : null
}

/** 여러 쪽에 걸친 문단에서 quote가 든 문장이 있을 블록. 문장이 글의 어디쯤인지를 블록 넓이로 나누어 어림한다
 *  (빗나가면 PdfPane의 flashQuote가 글자 층에서 찾은 자리로 옮긴다) */
export function quoteBlock(blocks: Block[], src: string, quote: string): Block {
  const f = blocks.at(-1)!.page > blocks[0].page && findSentence(src, quote)
  if (!f) return blocks[0]
  const area = (b: Block) => (b.bbox[2] - b.bbox[0]) * (b.bbox[3] - b.bbox[1])
  let left = ((f.range[0] + f.range[1]) / 2 / src.length) * blocks.reduce((a, b) => a + area(b), 0)
  return blocks.find((b) => (left -= area(b)) <= 0) || blocks[0]
}

/** 문장 자리(rects)를 잠깐 칠한다. 자리가 없으면 false */
export const flashRects = (host: HTMLElement, rects: DOMRect[] | null): boolean => !!rects && paint(host, rects)

/** 문장 자리를 감싸는 네모. 다음 단으로 이어진 문장은 첫 단에 든 부분만. 자리가 없으면 null */
export function firstRun(rects: DOMRect[]): DOMRect | null {
  const all = rects.filter((r) => r.width >= 1 && r.height >= 1)
  if (!all.length) return null
  let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity]
  for (const r of all) {
    if (r.top < top - r.height && top < Infinity) break
    left = Math.min(left, r.left)
    top = Math.min(top, r.top)
    right = Math.max(right, r.right)
    bottom = Math.max(bottom, r.bottom)
  }
  return new DOMRect(left, top, right - left, bottom - top)
}

/** 원문 쪽(page) 글자 층에서 문단 블록(쪽 비율 [x0, y0, x1, y1]) 안의 글 마디 */
export function layerNodes(layer: Element, boxes: number[][]): Text[] {
  const lb = layer.getBoundingClientRect()
  return textNodes(layer, (t) => {
    const b = t.parentElement?.getBoundingClientRect()
    if (!b || !lb.width) return false
    const cx = (b.left + b.width / 2 - lb.left) / lb.width
    const cy = (b.top + b.height / 2 - lb.top) / lb.height
    return boxes.some((x) => cx >= x[0] - 0.005 && cx <= x[2] + 0.005 && cy >= x[1] - 0.005 && cy <= x[3] + 0.005)
  })
}

/** 문장 앞뒤 몇 낱말(비교용으로 줄인 글): 글자 층에서 문장의 시작·끝을 찾는 데 쓴다 */
function edgeQuotes(sentence: string): [string, string] {
  // 원문 글자 층과 글자가 같을 낱말(로마자·숫자·문장 부호만)이 잇달아 놓인 첫·마지막 묶음에서 6낱말까지
  // (수식·악센트가 든 낱말은 글자 층에서 달리 적혀 있어 건너뛴다. 낱말을 골라 빼면 이어진 글로 찾지 못한다)
  const words = sentence.split(/\s+/).filter(Boolean)
  const clean = (w: string) => /^[A-Za-z0-9.,;:()'’"“”\-–]+$/.test(w)
  const run = (ws: string[]) => {
    for (let i = 0; i < ws.length; i++) {
      let j = i
      while (j < ws.length && j - i < 6 && clean(ws[j])) j++
      if (j - i >= 3 || (j - i >= 1 && j === ws.length)) return ws.slice(i, j)
    }
    return []
  }
  return [run(words).join(' '), run([...words].reverse()).reverse().join(' ')]
}

/** 원문 쪽 글자 층의 마디들(nodes)에서 원문 문장(들) sentence 자리를 계속 칠한다(쪽을 넘는 문장은 그 쪽에 든 부분만).
 *  칠한 요소를 out에 넣는다. 못 찾으면 false */
export function markSourceSentence(nodes: Text[], host: HTMLElement, sentence: string, out: HTMLElement[]): boolean {
  if (!nodes.length) return false
  const join = joinNodes(nodes)
  const h = squeeze(join.text)
  const [head, tail] = edgeQuotes(sentence).map((q) => squeeze(q).s)
  if (head.length < 6 || tail.length < 6) return false
  const a = h.s.indexOf(head)
  const b = h.s.indexOf(tail, Math.max(0, a))
  if (a < 0 && b < 0) return false
  const start = a >= 0 ? h.at[a] : 0
  const end = b >= 0 ? h.at[b + tail.length - 1] + 1 : join.text.length
  if (end <= start) return false
  return paint(host, rectsOf(nodes, [start, end], join), 'pl-sent-mark', 0, out)
}

/** 번역 글 root에서 (x, y) 자리의 문장 번호와 문장 글들(문장은 sentenceRanges로 나눈다). 글 위가 아니면 null */
export function sentenceAtPoint(root: Element, x: number, y: number): { index: number; sentences: string[]; range: Range } | null {
  const doc = document as Document & { caretRangeFromPoint?: (x: number, y: number) => Range | null }
  const cr = doc.caretRangeFromPoint?.(x, y)
  if (!cr || !root.contains(cr.startContainer)) return null
  const nodes = boxNodes(root)
  if (!nodes.length) return null
  const join = joinNodes(nodes)
  let node = cr.startContainer
  let off = cr.startOffset
  if (node.nodeType !== Node.TEXT_NODE || !nodes.includes(node as Text)) {
    // 수식 그림 위: 그 앞의 가장 가까운 글 마디 끝으로
    const prev = nodes.filter((n) => n.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING || n === node)
    if (!prev.length) return null
    node = prev[prev.length - 1]
    off = (node as Text).data.length
  }
  // joinNodes와 같은 방식으로 센다(마디 사이 빈칸)
  let pos = 0
  {
    let text = ''
    for (const n of nodes) {
      if (text && !/\s$/.test(text)) text += ' '
      if (n === node) {
        pos = text.length + off
        break
      }
      text += n.data
    }
  }
  const sents = sentenceRanges(join.text)
  const index = sents.findIndex(([s, e]) => pos >= s && pos <= e)
  if (index < 0) return null
  const range = document.createRange()
  const [sn, so] = join.locate(sents[index][0])
  const [en, eo] = join.locate(sents[index][1], true)
  range.setStart(sn, so)
  range.setEnd(en, eo)
  return { index, sentences: sents.map(([s, e]) => join.text.slice(s, e)), range }
}
