// 링크 미리보기: 논문 속 그림·표·참고문헌 링크에 마우스를 잠시 올려 두면 그 내용을 링크 아래 작은 창으로 보여 준다.
//
// - 링크 종류는 (1) PDF 링크 대상 이름의 접두어(figure.3, tbl2, cite.Kim …), (2) 링크 위 글자('Fig. 3', '[12]', 'Kim et al., 2020'),
//   (3) 대상 자리의 문서 구조(캡션·그림·표·참고문헌 블록) 순서로 정한다.
// - 그림·표는 분석해 둔 캡션과 그 위아래의 그림·표 블록을 합친 영역만 pdf.js로 그리고, 참고문헌은 그 쪽 글자 줄에서 항목 하나를 잘라 낸다.
// - 대상이 애매하면 아무것도 띄우지 않는다. 만든 내용은 메모리에만 둔다(논문을 닫으면 사라진다).
// - 지금은 그림·표·식·참고문헌만 미리 본다. 절도 보이려면 PreviewTarget에 종류를 더하고 makePreviewer에서 그리면 된다.
import { pref } from '../shared/theme.ts'
import type { Block, Structure } from '../shared/types'
import { t as tt } from '../i18n' // t는 이 파일에서 지역 변수 이름으로 쓴다
// 값을 가져오는 곳은 확장자까지 쓴다(node --test가 이 파일을 바로 읽는다)
import { captionSide, keyOf, LABEL_START, plainOf, splitRefs, type XrefIndex, type XrefTarget, type XrefType } from './xref.ts'

/** 링크 위에 이만큼 머물면 미리보기를 띄운다 */
export const HOVER_DELAY_MS = 1000
/** 링크에서 창으로 마우스를 옮기는 동안 닫지 않고 기다리는 시간 */
const GRACE_MS = 180
/** 설정 '링크 미리보기'(이 브라우저에 저장, 기본 켬) */
export const LINK_PREVIEW_PREF = 'pl.linkPreview'
/** 창 안 그림 크기: 원문 칸에 보이는 크기에 곱하는 값(식은 원문과 같게, 그림은 조금 작게) */
const EQ_ZOOM = 1
const FIGURE_ZOOM = 0.85
/** 캔버스 한 장의 최대 픽셀 수(크게 확대한 화면에서 메모리를 너무 쓰지 않게, 넘으면 해상도만 낮춘다) */
const MAX_CANVAS_PX = 2 ** 24

/** 미리 볼 대상: 그림·표는 캡션 문단, 참고문헌은 항목이 시작하는 자리(문서 구조 좌표, pt). num은 링크 글자의 번호,
 *  alt는 그 자리에서 못 찾을 때 볼 곳(분석해 둔 참고문헌 목록의 같은 번호), nums는 대괄호 묶음('[33, 34]', '[33–36]')의 번호들. 식은 그 자리와 번호(key), 알면 수식 문단(seg) */
export type PreviewTarget =
  | { type: 'fig' | 'table'; seg: string }
  | { type: 'ref'; page: number; x: number | null; y: number; num?: string; alt?: Point; nums?: string[] }
  | { type: 'eq'; page: number; x: number | null; y: number; key?: string; seg?: string; alt?: Point & { seg: string }; group?: EqTarget[] }
/** 식 하나. group은 범위로 쓴 식 참조('Eqs. (7–9)', '(13)–(16)')의 사이 식까지 모두(차례로 쌓아 보여 준다) */
type EqTarget = { type: 'eq'; page: number; x: number | null; y: number; key?: string; seg?: string; alt?: Point & { seg: string } }
export type PreviewContent = { title: string; body: HTMLElement }
/** 글자 한 줄(문서 구조 좌표). kind는 그 줄이 든 블록의 종류 */
export type Line = { page: number; x0: number; x1: number; top: number; bottom: number; text: string; kind?: string }
type Point = { page: number; x: number | null; y: number }

// ---------------------------------------------------------------------------
// 종류 판별
// ---------------------------------------------------------------------------

/** (1) PDF 링크 대상 이름의 접두어. 짧아서 뜻이 갈리는 이름(f1, b12, lt3 …)은 null로 두고 다음 단계에 맡긴다 */
export function destKind(name: string): XrefType | null {
  const n = name.toLowerCase()
  if (/^(fig|webfig)/.test(n)) return 'fig' // figure.caption.3, fig3, webFig1
  if (/^(table|tbl(?!fn)|tab[\d.]|webtable)/.test(n)) return 'table' // tblfn(표 각주)은 아님
  if (/^(cite\.|bib|ref)/.test(n)) return 'ref'
  if (/^(equation|eqn?[\d.]|webeq)/.test(n)) return 'eq'
  if (/^(section|subsection|sec[\d.]|websec|appendix|chapter)/.test(n)) return 'sec'
  return null
}

/** (2) 링크 위 글자: 'Fig. 3'·'Table 2'는 그 번호, '[12]'는 참고문헌 번호, 'Kim et al., 2020'·'2020a'는 저자-연도식 참고문헌.
 *  번호만 있는 '12'는 그림 번호일 수도 있어 정하지 않는다 */
export function textKind(text: string): { type: XrefType; key?: string } | null {
  const t = text.replace(/\s+/g, ' ').trim()
  if (!t) return null
  const first = splitRefs(t).find((p) => typeof p !== 'string')
  if (first && typeof first !== 'string') return { type: first.type, key: first.key }
  const num = /^\[\s*(\d{1,4})\s*(?:[,–-]\s*\d+\s*)*\][.,;:)]*$/.exec(t)
  if (num) return { type: 'ref', key: num[1] }
  if (/^\(\s*(?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?\s*\)$/.test(t)) return { type: 'eq', key: keyOf('eq', t) } // '(33)'은 식 번호
  if (/\bet al\b|(?<!\d)(?:1[89]|20)\d\d[a-z]?(?!\d)/.test(t)) return { type: 'ref' }
  return null
}

/** 캡션의 이름('Fig. 3'). bare: 이름만 따로 잡힌 캡션('Fig. A.24.'만, 설명은 다른 블록) */
export const capLabel = (st: Structure, seg: string): { type: 'fig' | 'table'; key: string; label: string; bare: boolean } | null => {
  const s = st.segments.find((x) => x.id === seg)
  const plain = s ? plainOf(s.text || '').trim() : ''
  const m = LABEL_START.exec(plain)
  if (!m || /^alg/i.test(m[1])) return null
  const type = /^tab/i.test(m[1]) ? 'table' : 'fig'
  return { type, key: keyOf(type, m[2]), label: m[0], bare: plain.length <= m[0].length + 2 }
}

/** 참고문헌 항목이 들 수 있는 블록 종류(분석에서 참고문헌이 '목록'·'본문'·'각주'로 잡히기도 한다) */
const REF_KINDS = new Set(['reference', 'text', 'list', 'footnote'])
const REF_HEADING = /^(?:[\dIVX]+\.?\s*)?(references?|bibliography|literature cited|works cited|참\s*고\s*문\s*헌)\b/i

/** 그 자리를 덮거나 바로 아래(reach pt 안)에 있는 블록 */
function blockNear(st: Structure, at: Point, reach: number, segOnly = false): Block | undefined {
  const below = (b: Block) => Math.max(0, b.bbox[1] - at.y)
  return st.blocks
    .filter((b) => b.page === at.page && (b.seg || !segOnly) && b.bbox[3] >= at.y - 2 && b.bbox[1] <= at.y + reach && (at.x == null || (at.x >= b.bbox[0] - 20 && at.x <= b.bbox[2])))
    .sort((a, c) => below(a) - below(c))[0]
}

/** (3) 대상 자리의 문서 구조: 그 자리를 덮거나 바로 아래(30pt 안)에 있는 블록이 캡션·그림·표·수식·참고문헌인가.
 *  참고문헌이 '목록'·'본문'·'각주'로 잡힌 논문도 있어 'References' 제목 뒤의 글이면 참고문헌으로 본다 */
export function areaKind(st: Structure, at: Point): XrefType | null {
  const b = blockNear(st, at, 30)
  if (!b) return null
  if (b.kind === 'reference') return 'ref'
  if (b.kind === 'formula') return 'eq'
  if (b.kind === 'figure') return 'fig'
  if (b.kind === 'table') return 'table'
  if (b.kind === 'code') {
    // 코드 상자는 캡션 이름('Table 1', 'Fig. 11')을 따른다: 그 쪽에서 가장 가까운 이름 있는 캡션
    const gap = (c: Block) => Math.max(c.bbox[1] - b.bbox[3], b.bbox[1] - c.bbox[3], 0)
    const cap = st.blocks.filter((c) => c.page === b.page && c.kind === 'caption' && c.seg && capLabel(st, c.seg)).sort((p, q) => gap(p) - gap(q))[0]
    return cap ? capLabel(st, cap.seg!)!.type : null
  }
  if (b.kind === 'caption') return b.seg ? capLabel(st, b.seg)?.type || null : null
  if (!REF_KINDS.has(b.kind)) return null
  for (let i = st.blocks.indexOf(b) - 1; i >= 0; i--) {
    const h = st.blocks[i]
    if (h.kind !== 'heading') continue
    const s = st.segments.find((x) => x.id === h.seg)
    return s && REF_HEADING.test(plainOf(s.text || '').trim()) ? 'ref' : null
  }
  return null
}

/** 대상 자리에 가장 가까운 그 종류의 캡션 문단. 그림 링크는 보통 그림 맨 위를, 표 링크는 캡션을 가리켜서 아래쪽 캡션을 먼저 본다
 *  (위쪽 캡션은 아래에 없을 때만: 그림 맨 위의 바로 위는 앞 그림의 캡션이다).
 *  이름만 따로 잡힌 캡션은 설명이 붙은 같은 캡션이 없을 때만 */
export function captionNear(st: Structure, page: number, y: number, type: 'fig' | 'table', key?: string): string | null {
  let best: string | null = null
  let bestD = Infinity
  for (const b of st.blocks) {
    if (b.page !== page || b.kind !== 'caption' || !b.seg) continue
    const lab = capLabel(st, b.seg)
    if (!lab || lab.type !== type || (key && lab.key !== key)) continue
    const d = (b.bbox[1] >= y - 12 ? b.bbox[1] - y : 1000 + y - b.bbox[3]) + (lab.bare ? 5000 : 0)
    if (d < bestD) {
      bestD = d
      best = b.seg
    }
  }
  return best
}

/** 번역 속 링크('Fig. 3', '[12]')의 대상: 누르면 가는 곳과 같은 자리 */
export function xrefTarget(xrefs: XrefIndex | null | undefined, type: XrefType, key: string): PreviewTarget | null {
  const t = xrefs?.get(type, key)
  if (!t) return null
  if (type === 'fig' || type === 'table') return { type, seg: t.seg }
  if (type === 'eq') return { type, page: t.page, x: t.x ?? null, y: t.y, key, seg: t.seg }
  // 저자·연도 열쇠('soize2000')는 항목 첫 줄의 번호로 확인할 수 없어 자리만 넘긴다
  return type === 'ref' ? { type, page: t.page, x: t.x ?? null, y: t.y, num: /^\d+$/.test(key) ? key : undefined } : null
}

/** 한 묶음에서 보여 줄 참고문헌 수의 상한('[1–60]' 같은 넓은 범위) */
const MAX_GROUP = 20

/** 글(text)의 at 자리를 감싼 대괄호 인용 묶음의 번호들: '[33, 34]' → 33, 34, '[33–36]' → 33~36, '[2, 5–7]' → 2, 5, 6, 7.
 *  번호가 하나뿐이거나 묶음이 아니면 null. start는 묶음이 시작하는 자리 */
export function citeGroup(text: string, at: number): { start: number; nums: string[] } | null {
  for (const m of text.matchAll(/\[\s*\d+(?:\s*[,–—~-]\s*\d+)*\s*\]/g)) {
    if (at < m.index || at > m.index + m[0].length) continue
    const nums: string[] = []
    for (const item of m[0].slice(1, -1).split(',')) {
      const r = /^\s*(\d+)\s*(?:[–—~-]\s*(\d+))?\s*$/.exec(item)
      if (!r) return null
      const a = Number(r[1])
      const b = r[2] ? Number(r[2]) : a
      if (b < a) return null
      for (let k = a; k <= b && nums.length < MAX_GROUP; k++) nums.push(String(k))
    }
    return nums.length > 1 ? { start: m.index, nums } : null
  }
  return null
}

/** 위첨자 인용('¹²⁻¹⁵', '⁴⁷,⁴⁸', '⁽⁴,⁵⁾')의 글자 전체를 대괄호 묶음처럼 펼친다 */
export const supGroup = (sup: string) => citeGroup(`[${sup.replace(/[()]/g, '')}]`, 1)

/** 한 창에 쌓아 보여 줄 식 수의 상한 */
const MAX_EQ_GROUP = 8

// 식 번호 = 앞부분('5.', 'A.') + 끝 숫자. 범위는 앞부분이 같을 때만 끝 숫자를 센다
const EQG_N = '((?:[A-Z]\\.)?(?:\\d+\\.)*)(\\d+)'
const EQG_TO = '\\s*(?:[–—~-]|to)\\s*'
const EQG_RES = [
  `\\(\\s*${EQG_N}\\s*[–—~-]\\s*${EQG_N}\\s*\\)`,
  `\\(\\s*${EQG_N}\\s*\\)${EQG_TO}\\(\\s*${EQG_N}\\s*\\)`,
  // 괄호 없는 번호는 식 표기 바로 뒤에서만('Equations 5.32–5.35': 교재)
  `(?<![A-Za-z가-힣])(?:Eqs?\\.|Equations?|수?식)\\s*${EQG_N}${EQG_TO}${EQG_N}`,
].map((s) => new RegExp(s, 'g'))

/** 글(text)의 at 자리를 감싼 식 번호 범위: 'Eqs. (7–9)' → 7, 8, 9, '(13)–(16)' → 13~16, 'Equations 5.32–5.35' → 5.32~5.35. 범위가 아니면 null */
export function eqGroup(text: string, at: number): { start: number; nums: string[] } | null {
  for (const re of EQG_RES) {
    for (const m of text.matchAll(re)) {
      if (at < m.index || at > m.index + m[0].length) continue
      const [, pa, a, pb, b] = m
      if (pa !== pb || +b <= +a || +b - +a >= MAX_EQ_GROUP) return null
      return { start: m.index, nums: Array.from({ length: +b - +a + 1 }, (_, i) => pa + (+a + i)) }
    }
  }
  return null
}

/** 묶음(참고문헌 '[33–36]', 식 '(7–9)')의 번호들을 미리 볼 대상에 붙인다. 식은 번호마다 색인의 자리로 */
export function groupTarget(t: PreviewTarget | null, xrefs: XrefIndex | null | undefined, nums?: string[]): PreviewTarget | null {
  if (!t || !nums) return t
  if (t.type === 'ref') return { ...t, nums }
  if (t.type !== 'eq') return t
  const group = nums.map((k) => xrefTarget(xrefs, 'eq', k)).filter((g): g is EqTarget => g?.type === 'eq')
  return group.length > 1 ? { ...t, group } : t
}

/** 마우스 아래의 번역 글 참조(.xref). 인용 묶음의 쉼표 위면 그 묶음의 첫 번호 */
export const xrefAt = (el: Element | null) => (el?.closest?.('.xref') || el?.closest?.('.xref-group')?.querySelector('.xref') || null) as HTMLElement | null

/** 번역 글의 참고문헌 링크(.xref)가 든 대괄호 묶음·위첨자 묶음, 식 링크가 든 번호 범위. id는 같은 묶음의 다른 번호에서도 같다 */
export function xrefGroup(el: HTMLElement): { id: string; nums: string[] } | null {
  const box = el.closest('.pl-tr-text, .tp-ko, .tp-src') || el.parentElement
  if (!box) return null
  const eq = el.dataset.xt === 'eq'
  const sup = eq ? null : el.closest('sup')
  const r = document.createRange()
  r.setStart(box, 0)
  r.setEndBefore(sup || el)
  const pre = r.toString().length
  // 식 링크 'Eqs. (7'은 표기부터 시작해서 링크의 끝 글자 자리로 범위를 찾는다
  const g = sup ? supGroup(sup.textContent || '') : (eq ? eqGroup : citeGroup)(box.textContent || '', pre + (eq ? Math.max(0, (el.textContent || '').length - 1) : 0))
  return g && { id: `${(box.closest('[data-seg]') as HTMLElement | null)?.dataset.seg}:${sup ? pre : g.start}`, nums: g.nums }
}

// ---------------------------------------------------------------------------
// 그림·표 영역
// ---------------------------------------------------------------------------

/** 본문 블록(글 60자 넘는 본문·목록 문단, 제목, 식): 그림 블록이 넓게 잡혀 덮고 있어도 그림이 아니다.
 *  그림 속 짧은 이름('(a) Aerodynamic noise …')과 캡션 문단의 글 블록은 아니다 */
export function bodyBlock(st: Structure, b: Block): boolean {
  if (!b.seg || !['text', 'list', 'abstract', 'heading', 'formula'].includes(b.kind)) return false
  const s = st.segments.find((x) => x.id === b.seg)
  return !!s && (s.kind === 'heading' || s.kind === 'formula' || (['text', 'list', 'abstract'].includes(s.kind) && plainOf(s.text || '').length > 60))
}

/** 쪽 머리글·꼬리말 자리: 이 쪽의 머리글·꼬리말 블록과, 다른 쪽들에서 같은 자리(반올림한 위끝·아래끝)에 두 번 넘게 잡힌 것
 *  (머리글이 그림 블록에 묻히거나 그림으로 잡힌 쪽에서도 자리를 안다). 세 쪽 넘게 똑같은 자리에 되풀이되는, 쪽 위·아래 12% 안의
 *  그림 블록(학술지 로고)도 머리글·꼬리말 자리로 본다(로고가 블록으로 잡히지 않은 쪽에서도. 쪽 전체 그림인 스캔 쪽은 아니다) */
function edgeBlocks(st: Structure, page: number): Block[] {
  const all = st.blocks.filter((b) => b.kind === 'header' || b.kind === 'footer' || b.kind === 'figure')
  const key = (b: Block) => (b.kind === 'figure' ? b.bbox.map(Math.round).join(',') : `${b.kind}:${Math.round(b.bbox[1])}:${Math.round(b.bbox[3])}`)
  const n = new Map<string, number>()
  for (const b of all) n.set(key(b), (n.get(key(b)) ?? 0) + 1)
  const h = st.pages[page - 1]?.h ?? 0
  return all.flatMap((b) => {
    const k = n.get(key(b)) ?? 0
    if (b.kind !== 'figure') return b.page === page || k >= 2 ? [b] : []
    if (k < 3 || (b.bbox[3] > 0.12 * h && b.bbox[1] < 0.88 * h)) return []
    return [{ ...b, kind: b.bbox[3] <= 0.12 * h ? 'header' : 'footer' }]
  })
}

/** 표 블록이 바로 아래 그림까지 덮은 PDF(A Three-Dimensional Ring Model … 18쪽: Table 3 블록이 Fig. 7 그래프까지): 블록 바로 아래가
 *  그림 캡션이고 블록 안에서 그림 블록이 시작하면, 그 그림 블록 위끝에서 나눠 아래쪽은 그림 블록으로 본다 */
function splitSwallowed(st: Structure, blocks: Block[]): Block[] {
  const overlapX = (a: Block, b: Block) => Math.min(a.bbox[2], b.bbox[2]) > Math.max(a.bbox[0], b.bbox[0]) - 2
  return blocks.flatMap((t) => {
    if (t.kind !== 'table') return [t]
    const capBelow = blocks.some((c) => c.kind === 'caption' && !!c.seg && capLabel(st, c.seg)?.type === 'fig' && c.bbox[1] >= t.bbox[3] - 4 && c.bbox[1] - t.bbox[3] <= 15 && overlapX(c, t))
    const f = blocks.filter((g) => g.kind === 'figure' && g.bbox[1] > t.bbox[1] + 20 && g.bbox[1] < t.bbox[3] - 20 && overlapX(g, t)).sort((a, b) => a.bbox[1] - b.bbox[1])[0]
    if (!capBelow || !f) return [t]
    const y = f.bbox[1] - 6
    return [
      { ...t, bbox: [t.bbox[0], t.bbox[1], t.bbox[2], y] as Block['bbox'] },
      { ...t, kind: 'figure', bbox: [t.bbox[0], y, t.bbox[2], t.bbox[3]] as Block['bbox'] },
    ]
  })
}

/** 캡션이 든 단의 좌우: 캡션 가운데를 지나는 가장 좁은 본문 블록(두 단에 걸친 본문이 있는 쪽도 있다)과 캡션을 합친 너비 */
function columnX(blocks: Block[], cap: number[]): [number, number] {
  const cx = (cap[0] + cap[2]) / 2
  const col = blocks.filter((b) => b.kind === 'text' && b.bbox[0] <= cx && b.bbox[2] >= cx).sort((a, b) => a.bbox[2] - a.bbox[0] - (b.bbox[2] - b.bbox[0]))[0]
  return col ? [Math.min(cap[0], col.bbox[0]), Math.max(cap[2], col.bbox[2])] : [cap[0], cap[2]]
}

const bodySizes = new WeakMap<Structure, number>()
/** 논문의 본문 글자 크기(글 블록에서 줄 수가 가장 많은 크기) */
function bodySize(st: Structure): number {
  let size = bodySizes.get(st)
  if (size !== undefined) return size
  const n = new Map<number, number>()
  for (const b of st.blocks) if (b.kind === 'text' && b.lay?.fs) n.set(b.lay.fs, (n.get(b.lay.fs) ?? 0) + (b.lay.nl ?? 1))
  size = [...n].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 0
  bodySizes.set(st, size)
  return size
}

/** 쪽 위에 뜬 그림의 조각들(이름표·범례가 글·제목으로 잡힌 PDF: Uncertainty optimization … Fig. 9·11): 그림 캡션 위로 쪽 맨 위까지
 *  그림 블록과, 본문과 크기가 다른 짧은 글(제목은 본문보다 작은 것만)뿐이면 그것이 모두 그 그림이다. 아니면 빈 목록 */
export function topFigure(st: Structure, seg: string): Block[] {
  const c = st.blocks.find((b) => b.seg === seg)
  if (!c || c.page < 2 || capLabel(st, seg)?.type !== 'fig') return [] // 1쪽 위는 제목·저자·초록
  const body = bodySize(st)
  if (!body) return []
  const rest = st.blocks.filter((b) => b.page === c.page && b.seg !== seg && !['margin', 'header', 'footer'].includes(b.kind))
  const [x0, x1] = columnX(rest, c.bbox)
  const above = rest.filter((b) => b.bbox[3] <= c.bbox[1] + 4 && b.bbox[0] < x1 && b.bbox[2] > x0)
  const label = (b: Block) => {
    const { fs, nl = 99 } = b.lay ?? {}
    if (!fs || nl > 6) return false
    if (b.kind === 'heading') return fs < body * 0.94
    return (b.kind === 'text' || b.kind === 'list') && Math.abs(fs / body - 1) > 0.06
  }
  if (!above.some((b) => b.kind === 'figure') || !above.some(label) || !above.every((b) => b.kind === 'figure' || label(b))) return []
  return captionSide(st, 'figure') === 'above' ? [] : above
}

/** 그림·표로 다루는 블록: 캡션 번호가 'Table 1'·'Fig. 11'인 코드 상자도 */
export const isFigure = (b: Block) => b.kind === 'figure' || b.kind === 'table' || b.kind === 'code'

/** 캡션과, 그 위(그림) 또는 아래(표)로 붙은 그림·표 블록을 합친 영역. 다른 그림·표의 캡션이나 본문을 만나면 멈춘다.
 *  그림·표 블록도, 캡션 옆의 넓은 빈 자리도 없으면 null(캡션만 보여 주지 않는다) */
export function figureBox(st: Structure, seg: string, type: 'fig' | 'table'): { page: number; box: [number, number, number, number] } | null {
  const own = st.blocks.filter((b) => b.seg === seg)
  if (!own.length) return null
  const page = own[0].page
  const edges = edgeBlocks(st, page)
  // 쪽 머리글 띠에 든 그림 블록(학술지 로고, 그림으로 잡힌 머리글 '38 S. Marburg')은 그림이 아니다
  const deco = (b: Block) =>
    b.kind === 'figure' && edges.some((h) => (h.kind === 'header' ? b.bbox[1] < h.bbox[3] && b.bbox[3] <= h.bbox[3] + 30 : b.bbox[3] > h.bbox[1] && b.bbox[1] >= h.bbox[1] - 30))
  const box: [number, number, number, number] = [Infinity, Infinity, -Infinity, -Infinity]
  const grow = (b: { bbox: number[] }) => {
    box[0] = Math.min(box[0], b.bbox[0])
    box[1] = Math.min(box[1], b.bbox[1])
    box[2] = Math.max(box[2], b.bbox[2])
    box[3] = Math.max(box[3], b.bbox[3])
  }
  own.filter((b) => b.page === page).forEach(grow)
  const cap = [...box]
  const others = splitSwallowed(st, st.blocks.filter((b) => b.page === page && b.kind !== 'margin' && !deco(b))).filter((b) => b.seg !== seg)
  // 캡션이 든 단(그 쪽 본문 블록 중 캡션 가운데를 지나는 것들)의 너비: 그림·표는 단 밖으로 나가지 않아 이 너비로 보여 준다(조각만 잡힌 그림의 옆이 잘리지 않게)
  const colX = columnX(others, cap)
  const overlapX = (b: number[], c: number[]) => Math.min(b[2], c[2]) - Math.max(b[0], c[0]) > 0.3 * Math.min(b[2] - b[0], c[2] - c[0])
  const sameCol = (b: Block) => overlapX(b.bbox, cap)
  const labelled = (b: Block) => b.kind === 'caption' && !!b.seg && !!capLabel(st, b.seg)
  const dims = st.pages[page - 1]
  const pad = 4
  // 나란한 두 그림·표(단마다 같은 종류의 캡션): 두 단을 함께 잡은 블록은 옆 캡션 앞에서 자른다
  const sideCaps = others.filter((o) => o.seg && st.segments.find((x) => x.id === o.seg)?.kind === 'caption' && capLabel(st, o.seg)?.type === type && o.bbox[1] < cap[3] + 2 && o.bbox[3] > cap[1] - 2 && (o.bbox[0] >= cap[2] || o.bbox[2] <= cap[0]))
  // (두 캡션이 쪽 가운데의 양쪽에 있으면 쪽 가운데(두 단 사이), 아니면 두 캡션 사이의 가운데: 그림·표가 캡션보다 넓을 수 있다)
  const mid = (dims?.w ?? 0) / 2
  const xmin = Math.max(-Infinity, ...sideCaps.filter((o) => o.bbox[2] <= cap[0]).map((o) => (o.bbox[2] <= mid && cap[0] >= mid ? mid : (o.bbox[2] + cap[0]) / 2)))
  const xmax = Math.min(Infinity, ...sideCaps.filter((o) => o.bbox[0] >= cap[2]).map((o) => (cap[2] <= mid && o.bbox[0] >= mid ? mid : (o.bbox[0] + cap[2]) / 2)))
  /** up: 그림·표를 캡션 위(true)·아래(false)에서 찾았으면 더할 조각도 그쪽에서만(반대쪽은 다음·앞 그림이다) */
  const padded = (up?: boolean): { page: number; box: [number, number, number, number] } => {
    // 한 그림이 블록 여럿으로 나뉜 PDF(패널마다 블록, 아래 단으로 내려간 패널: A Programmable Dual-RNA… Fig. 5): 영역에서 40pt 안의
    // 같은 종류 블록을 더한다. 다른 이름 있는 캡션이 30pt 안에 붙은 블록(그 그림·표의 것)과, 더하면 본문·다른 캡션을 덮게 되는 블록은 빼고
    const caps = others.filter(labelled)
    const stops = others.filter((o) => labelled(o) || bodyBlock(st, o))
    const near = (b: number[]) => b[0] < box[2] + 40 && b[2] > box[0] - 40 && b[1] < box[3] + 40 && b[3] > box[1] - 40
    const gap = (a: number[], b: number[]) => Math.max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0)
    const inBox = (b: Block) => b.bbox[0] >= box[0] - 1 && b.bbox[1] >= box[1] - 1 && b.bbox[2] <= box[2] + 1 && b.bbox[3] <= box[3] + 1
    // (다른 그림 블록이 더 가까운 조각(옆 단 그림의 세로 축 이름)은 그 그림의 것)
    const owned = (b: Block) =>
      caps.some((c) => overlapX(c.bbox, b.bbox) && Math.max(c.bbox[1] - b.bbox[3], b.bbox[1] - c.bbox[3]) <= 30) ||
      others.some((o) => o !== b && isFigure(o) && !inBox(o) && gap(o.bbox, b.bbox) < gap(box, b.bbox))
    for (let more = true; more; ) {
      more = false
      for (const b of others) {
        if (!isFigure(b) || (b.kind !== 'code' && (b.kind === 'table') !== (type === 'table')) || !near(b.bbox) || owned(b)) continue
        if (up !== undefined && (up ? b.bbox[3] > cap[1] + 4 : b.bbox[1] < cap[3] - 4)) continue
        const part = [Math.max(b.bbox[0], xmin), b.bbox[1], Math.min(b.bbox[2], xmax), b.bbox[3]]
        const u = [Math.min(box[0], part[0]), Math.min(box[1], part[1]), Math.max(box[2], part[2]), Math.max(box[3], part[3])]
        if (u.every((v, i) => v === box[i]) || stops.some((o) => (o.bbox[0] + o.bbox[2]) / 2 > u[0] && (o.bbox[0] + o.bbox[2]) / 2 < u[2] && (o.bbox[1] + o.bbox[3]) / 2 > u[1] && (o.bbox[1] + o.bbox[3]) / 2 < u[3])) continue
        grow({ bbox: part })
        more = true
      }
    }
    // 쪽 가장자리의 여백 글자(세로로 쓴 내려받기 표기 등)는 넣지 않는다(그림 블록이 쪽 끝까지 잡힌 PDF).
    // 그 쪽에서는 여백 글자가 그림 블록에 묻혀도 다른 쪽에서 잡힌 같은 자리의 여백 블록으로 안다
    for (const m of st.blocks) {
      if (m.kind !== 'margin' || m.bbox[1] >= box[3] || m.bbox[3] <= box[1]) continue
      if (m.bbox[2] <= cap[0] && m.bbox[2] + pad > box[0]) box[0] = m.bbox[2] + 1 + pad
      else if (m.bbox[0] >= cap[2] && m.bbox[0] - pad < box[2]) box[2] = m.bbox[0] - 1 - pad
    }
    // 쪽 머리글·꼬리말 줄도 넣지 않는다(그림 블록이 머리글까지 감싼 PDF, 그림 바로 위에 붙은 머리글)
    for (const h of edges) {
      if (Math.min(h.bbox[2], box[2]) <= Math.max(h.bbox[0], box[0])) continue
      if (h.kind === 'header' && h.bbox[3] <= cap[1] && h.bbox[3] + pad > box[1]) box[1] = h.bbox[3] + 1 + pad
      else if (h.kind === 'footer' && h.bbox[1] >= cap[3] && h.bbox[1] - pad < box[3]) box[3] = h.bbox[1] - 1 - pad
    }
    return {
      page,
      box: [Math.max(0, box[0] - pad), Math.max(0, box[1] - pad), Math.min(dims?.w ?? box[2] + pad, box[2] + pad), Math.min(dims?.h ?? box[3] + pad, box[3] + pad)],
    }
  }
  // 캡션이 그림 옆에 붙은 논문(JASA): 캡션과 높이가 겹치고 바로 옆에 붙어 캡션의 단 안까지 들어온 그림 블록.
  // 캡션이 블록 여럿이면(그림 오른쪽에서 아래로 이어진 캡션: A Programmable Dual-RNA… Fig. 5) 블록마다도 본다
  const besideOf = (c: number[]) => {
    const cx = c === cap ? colX : columnX(others, c)
    return others.find((b) => {
      if (!isFigure(b) || overlapX(b.bbox, c) || Math.min(b.bbox[3], c[3]) - Math.max(b.bbox[1], c[1]) < 0.5 * (c[3] - c[1])) return false
      // (세로로 선 캡션(눕혀 찍은 표의 'Table 3.2', 교재)은 단 안까지 들어왔는지 보지 않는다: 그 쪽엔 가로 글 단이 없다)
      const noCol = c[3] - c[1] > 2 * (c[2] - c[0])
      if (b.bbox[2] <= c[0] + 4) return c[0] - b.bbox[2] <= 40 && (noCol || b.bbox[2] > cx[0] + 10)
      return b.bbox[0] >= c[2] - 4 && b.bbox[0] - c[2] <= 40 && (noCol || b.bbox[0] < cx[1] - 10)
    })
  }
  const beside = besideOf(cap) || (own.length > 1 ? own.filter((b) => b.page === page).map((b) => besideOf(b.bbox)).find(Boolean) : undefined)
  if (beside) {
    grow(beside)
    return padded()
  }
  // 그림을 블록으로 못 잡은 옆 캡션(JASA FIG. 4): 단 너비의 0.6배보다 좁은 그림 캡션이 글 영역의 오른쪽(왼쪽) 끝에 붙어 있고 캡션 높이의
  // 왼쪽(오른쪽)이 150pt 넘게 비어 있으면, 그 빈 자리를 위아래 블록에 닿을 때까지 그림으로 본다(캡션의 단만 보여 주면 왼쪽 그림이 빠졌다).
  // 아래 walk가 그림 블록을 못 찾아 빈 자리를 쓸 때만 본다
  const sideSpace = (): number[] | null => {
    const body = others.filter((b) => ['text', 'list', 'heading', 'abstract'].includes(b.kind))
    if (type !== 'fig' || !body.length || cap[2] - cap[0] >= 0.6 * (colX[1] - colX[0])) return null
    const textL = Math.min(...body.map((b) => b.bbox[0]))
    const textR = Math.max(...body.map((b) => b.bbox[2]))
    const band = cap[2] >= textR - 6 ? [textL, cap[0] - 4] : cap[0] <= textL + 6 ? [cap[2] + 4, textR] : null
    if (!band || band[1] - band[0] < 150 || others.some((b) => b.bbox[0] < band[1] && b.bbox[2] > band[0] && b.bbox[1] < cap[3] && b.bbox[3] > cap[1])) return null
    const xs = [Math.min(band[0], cap[0]), Math.max(band[1], cap[2])]
    const over = (b: Block) => b.bbox[0] < xs[1] && b.bbox[2] > xs[0]
    const top = Math.max((dims?.h ?? 0) * 0.05, ...others.filter((b) => over(b) && b.bbox[3] <= cap[1] + 2).map((b) => b.bbox[3]))
    const bottom = Math.min((dims?.h ?? Infinity) * 0.95, ...others.filter((b) => over(b) && b.bbox[1] >= cap[3] - 2).map((b) => b.bbox[1]))
    return bottom - top >= Math.max(60, cap[3] - cap[1] + 30) ? [xs[0], top + 1 + pad, xs[1], bottom - 1 - pad] : null
  }
  // 한 단 쪽에 나란한 두 그림은 단 너비로 넓혀도 옆 그림까지는 가지 않게(둘이 같은 영역이 된다)
  const spanX = [Math.max(colX[0], xmin), Math.min(colX[1], xmax)]
  const floating = type === 'fig' && !sideCaps.length ? topFigure(st, seg) : []
  if (floating.length) {
    // 이름표보다 위에서 시작하는 선 그림까지: 머리글 바로 밑부터
    const head = edges.filter((h) => h.kind === 'header' && h.bbox[3] <= cap[1]).map((h) => h.bbox[3] + 1 + pad)
    floating.forEach(grow)
    grow({ bbox: [spanX[0], Math.min(box[1], head.length ? Math.max(...head) : (dims?.h ?? 0) * 0.05), spanX[1], box[3]] })
    return padded(true)
  }
  /** 이어 가던 조각이 실은 옆의 것: 표 제목 바로 밑(30pt 안)의 조각은 그 표, 그림 캡션 바로 위의 조각은 그 그림(둘 다 그림 블록으로 잡힌 쪽) */
  const ofNext = (b: Block, up: boolean) => {
    if (up !== (type === 'fig')) return false
    if (captionSide(st, up ? 'table' : 'figure') === (up ? 'below' : 'above')) return false
    const far = others
      .filter((o) => o !== b && Math.min(o.bbox[2], b.bbox[2]) > Math.max(o.bbox[0], b.bbox[0]) && (up ? o.bbox[3] <= b.bbox[1] + 2 : o.bbox[1] >= b.bbox[3] - 2))
      .sort((p, q) => (up ? q.bbox[3] - p.bbox[3] : p.bbox[1] - q.bbox[1]))
    for (const o of far) {
      if (o.kind !== 'caption' || (up ? b.bbox[1] - o.bbox[3] : o.bbox[1] - b.bbox[3]) > 30) return false
      const lab = o.seg ? capLabel(st, o.seg) : null
      if (lab) return lab.type === (up ? 'table' : 'fig')
    }
    return false
  }
  const walk = (up: boolean) => {
    const near = others
      // 캡션에 걸치거나 캡션을 품은 그림·표 블록(그림 셋을 블록 하나로 잡은 PDF, 위끝이 캡션에 조금 걸친 그림)은 이쪽 부분만
      .map((b) =>
        isFigure(b) && (up ? b.bbox[1] < cap[1] - 4 && b.bbox[3] > cap[1] + 4 : b.bbox[3] > cap[3] + 4 && b.bbox[1] < cap[3] - 4)
          ? { ...b, bbox: (up ? [b.bbox[0], b.bbox[1], b.bbox[2], cap[1]] : [b.bbox[0], cap[3], b.bbox[2], b.bbox[3]]) as Block['bbox'] }
          : b,
      )
      .filter((b) => sameCol(b) && (up ? b.bbox[3] <= cap[1] + 4 : b.bbox[1] >= cap[3] - 4))
      .sort((a, b) => (up ? b.bbox[3] - a.bbox[3] : a.bbox[1] - b.bbox[1]))
    let found = false
    let kind = '' // 그림이면 그림 블록만, 표면 표 블록만 잇는다(표 아래의 그림, 그림 위의 표는 다른 것)
    let edge = up ? cap[1] : cap[3]
    const loose: Block[] = [] // 캡션 바로 옆의 짧은 글(표 제목의 둘째 줄, 표 위 주석): 뒤에 그림·표가 이어질 때만 넣는다
    for (const b of near) {
      if (b.kind === 'caption' && b.seg && capLabel(st, b.seg)) break // 다른 그림·표의 캡션('(a) …' 같은 작은 이름은 지나간다)
      if (isFigure(b) || b.kind === 'caption') {
        if (b.kind !== 'caption' && kind && (b.kind !== kind || ofNext(b, up))) break
        if (b.kind !== 'caption') kind = b.kind
        found = true
        loose.splice(0).forEach(grow)
        // 두 그림을 블록 하나로 잡은 PDF(캡션·그림·다음 캡션·다음 그림): 블록 속 다른 그림·표의 캡션 앞에서 자른다.
        // 그림 블록이 본문까지 덮은 PDF는 블록 속 본문 앞에서 자른다
        const cut =
          b.kind === 'caption'
            ? undefined
            : others
                .filter((o) => ((o.kind === 'caption' && !!o.seg && !!capLabel(st, o.seg)) || bodyBlock(st, o)) && sameCol(o) && o.bbox[0] < b.bbox[2] && o.bbox[2] > b.bbox[0] && o.bbox[1] > b.bbox[1] && o.bbox[3] < b.bbox[3] && (up ? o.bbox[3] <= cap[1] + 4 : o.bbox[1] >= cap[3] - 4))
                .sort((p, q) => (up ? q.bbox[3] - p.bbox[3] : p.bbox[1] - q.bbox[1]))[0]
        // 둘레 여백(4pt)을 더해도 그 캡션 글자가 비치지 않게 조금 띄운다
        const part = { bbox: cut ? (up ? [b.bbox[0], cut.bbox[3] + 6, b.bbox[2], b.bbox[3]] : [b.bbox[0], b.bbox[1], b.bbox[2], cut.bbox[1] - 6]) : [...b.bbox] }
        if (b.kind !== 'caption') [part.bbox[0], part.bbox[2]] = [Math.max(part.bbox[0], xmin), Math.min(part.bbox[2], xmax)]
        grow(part)
        edge = up ? Math.min(edge, part.bbox[1]) : Math.max(edge, part.bbox[3])
        if (cut) break
      } else if (up ? b.bbox[3] > edge - 2 : b.bbox[1] < edge + 2) continue // 그림 옆(다른 단)의 조각
      else if (!found && loose.length < 2 && (up ? edge - b.bbox[3] : b.bbox[1] - edge) <= 16 && b.bbox[3] - b.bbox[1] <= 40) {
        loose.push(b)
        edge = up ? b.bbox[1] : b.bbox[3]
      } else break
    }
    if (found) return true
    // 표 내용이 글·수식 블록으로 잡힌 표(A hybrid methodology … TABLE IV의 단계 설명): 캡션 아래로 이어지는 짧은 블록(세 줄 이하 글, 식)이
    // 셋 넘으면 그 블록들까지. 네 줄 넘는 문단·제목·캡션·그림·표나 30pt 넘는 틈에서 멈춘다
    if (type === 'table' && !up) {
      const rows: Block[] = []
      let e = cap[3]
      for (const b of near) {
        if (b.bbox[1] - e > 30 || !['text', 'list', 'formula'].includes(b.kind) || (b.kind !== 'formula' && (b.lay?.nl ?? 4) > 3)) break
        rows.push(b)
        e = Math.max(e, b.bbox[3])
      }
      if (rows.length > 3) {
        rows.forEach(grow)
        return true
      }
    }
    // 그림을 블록으로 못 잡은 PDF: 캡션 옆이 50pt 넘게 비어 있으면 그 빈 자리를 그림으로 본다.
    // 그림 속 눈금 글자 같은 좁은 블록은 지나가고, 빈 자리 너머가 다른 캡션이면 어느 쪽 그림인지 몰라 쓰지 않는다
    const stop = near.find((b) => !(up ? b.bbox[3] > cap[1] - 2 : b.bbox[1] < cap[3] + 2) && (labelled(b) || b.bbox[2] - b.bbox[0] >= 0.5 * (cap[2] - cap[0])))
    // (이 논문의 캡션이 늘 한쪽에 오면 다음 캡션까지의 빈 자리는 이 그림이다: 그림을 블록으로 못 잡은 SAE 논문)
    if (stop && labelled(stop) && !side) return false
    const h = st.pages[page - 1]?.h ?? 0
    const limit = stop ? (up ? stop.bbox[3] + 4 : stop.bbox[1] - 4) : up ? h * 0.05 : h * 0.95
    const sp = sideSpace()
    if (sp) {
      grow({ bbox: sp })
      return true
    }
    if ((up ? cap[1] - limit : limit - cap[3]) < 50) return false
    grow({ bbox: [spanX[0], up ? limit : cap[3], spanX[1], up ? cap[1] : limit] })
    return true
  }
  // 캡션 문단이 그림을 감싼 경우('Fig. A.24.'는 위, 설명은 아래)는 그대로
  const inside = others.some((b) => isFigure(b) && sameCol(b) && b.bbox[1] >= box[1] - 2 && b.bbox[3] <= box[3] + 2)
  // 그림은 캡션 위로, 표는 아래로 먼저. 이 논문의 캡션이 늘 한쪽에 오면 그쪽만 본다(캡션이 그림 위인 논문에서 위쪽은 앞 그림이다)
  const side = captionSide(st, type === 'fig' ? 'figure' : 'table')
  let dir: boolean | undefined
  const go = (up: boolean) => walk(up) && ((dir = up), true)
  const found = side ? go(side === 'below') : type === 'fig' ? go(true) || go(false) : go(false) || go(true)
  if (!inside && !found) return null
  grow({ bbox: [spanX[0], box[1], spanX[1], box[3]] })
  return padded(dir)
}

// ---------------------------------------------------------------------------
// 식 영역
// ---------------------------------------------------------------------------

/** 줄 끝의 식 번호 '(5)', '(A.1)', '(14a)'. 괄호를 'ð5Þ'처럼 다른 글자로 그린 PDF(엘스비어·스프링어 옛 수식 글꼴)도 */
const EQ_NUM = /\(\s*((?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?)\s*\)\s*$/
const eqNumOf = (l: Line) => EQ_NUM.exec(l.text.replace(/ð/g, '(').replace(/Þ/g, ')'))?.[1].replace(/\s+/g, '') ?? null

/** 식 둘레 여백(pt): 수식 상자가 정답보다 조금(0.5pt쯤) 작게 잡혀도 잘리지 않게(새 레이아웃 모델에서 3pt면 83%, 5pt면 92%가 통째로 보였다) */
export const EQ_PAD = 5

/** 영역 둘레에 여백 pad를 두되 쪽 밖으로, 옆 블록(영역과 겹치지 않고 그쪽에 있는 블록) 안으로는 넘지 않는다(옆 글줄이 딸려 오지 않게) */
export function padBox(st: Structure, page: number, box: number[], pad: number): [number, number, number, number] {
  const dims = st.pages[page - 1]
  const out: [number, number, number, number] = [Math.max(0, box[0] - pad), Math.max(0, box[1] - pad), Math.min(dims?.w ?? Infinity, box[2] + pad), Math.min(dims?.h ?? Infinity, box[3] + pad)]
  for (const { page: p, bbox: [l, t, r, d] } of st.blocks) {
    if (p !== page) continue
    if (Math.min(d, box[3]) > Math.max(t, box[1])) {
      if (r <= box[0]) out[0] = Math.max(out[0], r)
      else if (l >= box[2]) out[2] = Math.min(out[2], l)
    }
    if (Math.min(r, box[2]) > Math.max(l, box[0])) {
      if (d <= box[1]) out[1] = Math.max(out[1], d)
      else if (t >= box[3]) out[3] = Math.min(out[3], t)
    }
  }
  return out
}

/** 식 영역: 그 식이 든 수식 문단(seg를 알면 그 문단, 아니면 그 번호 줄이 든 수식 블록이나 대상 자리의 수식 블록).
 *  한 블록에 번호 붙은 식이 여럿이면 그 번호 줄 둘레만(이웃 번호 줄과의 가운데까지). 수식 블록으로 잡히지 않은 식은
 *  대상 자리 가까이에서 그 번호로 끝나는 줄 둘레. lines는 그 쪽 글자 줄. 찾은 번호(num)도 돌려준다 */
export function equationBox(
  st: Structure,
  at: Point,
  key: string | undefined,
  lines: Line[],
  seg?: string,
): { page: number; box: [number, number, number, number]; num: string | null } | null {
  const nums = lines.filter((l) => l.page === at.page && eqNumOf(l) != null)
  const inBox = (l: Line, b: number[]) => (l.x0 + l.x1) / 2 >= b[0] - 2 && (l.x0 + l.x1) / 2 <= b[2] + 2 && (l.top + l.bottom) / 2 >= b[1] - 2 && (l.top + l.bottom) / 2 <= b[3] + 2
  const dist = (b: Block) => Math.max(b.bbox[1] - at.y, 0, at.y - b.bbox[3])
  const formulas = st.blocks.filter((b) => b.page === at.page && b.kind === 'formula')
  // 그 번호이거나 그 번호에 딸린 식('5'에 '5a', '5b')
  const isKey = (n: string | null) => !!key && !!n && (n === key || (n.startsWith(key) && /^[a-z]$/.test(n.slice(key.length))))
  let block: Block | undefined
  if (seg) block = formulas.find((b) => b.seg === seg)
  // 색인이 고른 수식에 다른 번호만 있으면(식 속 '(4)'를 번호로 잘못 읽은 것) 그 쪽에서 그 번호를 다시 찾는다
  if (block && key && nums.some((l) => inBox(l, block!.bbox)) && !nums.some((l) => inBox(l, block!.bbox) && isKey(eqNumOf(l)))) block = undefined
  if (!block && key) block = formulas.filter((b) => nums.some((l) => inBox(l, b.bbox) && eqNumOf(l) === key)).sort((a, b) => dist(a) - dist(b))[0]
  if (!block && !key)
    block = formulas
      .filter((b) => b.bbox[3] >= at.y - 2 && b.bbox[1] <= at.y + 30 && (at.x == null || (at.x >= b.bbox[0] - 20 && at.x <= b.bbox[2])))
      .sort((a, b) => dist(a) - dist(b))[0]
  const out = (b: number[], num: string | null) => ({ page: at.page, box: padBox(st, at.page, b, EQ_PAD), num })
  if (!block) {
    // 수식 블록으로 잡히지 않은 식(본문 블록 속): 그 번호로 끝나는 줄과 위아래 한 줄쯤(분수·첨자), 너비는 그 줄이 든 블록
    const l = nums.filter((n) => (key ? eqNumOf(n) === key : true) && Math.abs(n.top - at.y) < 40).sort((a, b) => Math.abs(a.top - at.y) - Math.abs(b.top - at.y))[0]
    const host = l && st.blocks.find((b) => b.page === at.page && inBox(l, b.bbox))
    if (!l || !host) return null
    const h = l.bottom - l.top
    return out([host.bbox[0], l.top - h, host.bbox[2], l.bottom + 0.6 * h], eqNumOf(l))
  }
  // 같은 문단의 블록을 합친다(줄마다 블록이 나뉜 식)
  const box = [...block.bbox]
  for (const b of formulas)
    if (block.seg && b.seg === block.seg) {
      box[0] = Math.min(box[0], b.bbox[0])
      box[1] = Math.min(box[1], b.bbox[1])
      box[2] = Math.max(box[2], b.bbox[2])
      box[3] = Math.max(box[3], b.bbox[3])
    }
  const own = nums.filter((l) => inBox(l, box)).sort((a, b) => a.top - b.top)
  // 번호를 알면 그 번호 줄, 모르면 대상 자리 바로 아래의 번호 줄(식 대상은 식 맨 위에 찍힌다)
  const i = key ? own.findIndex((l) => eqNumOf(l) === key) : own.findIndex((l) => l.bottom >= at.y + 4)
  if (own.length > 1 && i >= 0) {
    // 두 번호 줄 가운데 사이에서 어느 줄(글자 꼬리 포함)도 지나지 않는 높이 중 한가운데에 가장 가까운 곳에서 자른다(없으면 한가운데)
    const all = lines.filter((l) => l.page === at.page && inBox(l, box))
    const low = (l: Line) => l.bottom + 0.25 * (l.bottom - l.top)
    const covered = (y: number) => all.some((l) => y > l.top - 0.5 && y < low(l))
    const cut = (a: Line, b: Line) => {
      const lo = (a.top + a.bottom) / 2
      const hi = (b.top + b.bottom) / 2
      const mid = (lo + hi) / 2
      if (!covered(mid)) return mid
      const free = all.flatMap((l) => [l.top - 0.5, low(l) + 0.5]).filter((y) => y > lo && y < hi && !covered(y))
      return free.sort((p, q) => Math.abs(p - mid) - Math.abs(q - mid))[0] ?? mid
    }
    // 자른 쪽은 여백을 1pt만(이웃 식의 첨자가 비치지 않게)
    if (i > 0) box[1] = cut(own[i - 1], own[i]) + EQ_PAD - 1
    if (i < own.length - 1) box[3] = cut(own[i], own[i + 1]) - EQ_PAD + 1
  }
  return out(box, i >= 0 ? eqNumOf(own[i]) : own.length === 1 ? eqNumOf(own[0]) : null)
}

// ---------------------------------------------------------------------------
// 참고문헌 항목
// ---------------------------------------------------------------------------

/** pdf.js 글자 조각(getTextContent의 items)을 줄로 묶는다. m: PDF 좌표 → 문서 구조 좌표(왼쪽 위 원점, pt) 변환 행렬 */
// shortcut: 가로쓰기만 본다(세로·회전된 글은 줄이 어긋난다), 회전된 쪽의 참고문헌에서 틀리면 그때 고친다
export function linesOf(items: { str?: string; transform?: number[]; width?: number }[], m: number[], page: number): Line[] {
  const out: Line[] = []
  let cur: Line | null = null
  let base = 0
  for (const it of items) {
    if (!it.str || !it.transform) continue
    const [, , c, d, e, f] = it.transform
    const h = Math.hypot(c, d) * Math.abs(m[3]) || 1
    const x = m[0] * e + m[2] * f + m[4]
    const y = m[1] * e + m[3] * f + m[5] // 기준선
    const w = (it.width || 0) * Math.abs(m[0])
    // 단 사이 여백(보통 글자 1.5개 넘게)을 건너 다른 단의 줄과 잇지 않는다
    if (cur && Math.abs(y - base) < h * 0.5 && x > cur.x1 - h && x - cur.x1 < h * 1.5) {
      if (x - cur.x1 > h * 0.15 && !/\s$/.test(cur.text) && !/^\s/.test(it.str)) cur.text += ' '
      cur.text += it.str
      cur.x1 = Math.max(cur.x1, x + w)
      cur.top = Math.min(cur.top, y - h)
      cur.bottom = Math.max(cur.bottom, y)
    } else {
      cur = { page, x0: x, x1: x + w, top: y - h, bottom: y, text: it.str }
      base = y
      out.push(cur)
    }
  }
  // 항목 번호('13.')가 글과 따로 그려진 PDF: 같은 기준선에서 바로 오른쪽에 있는 줄의 앞에 붙인다
  for (const n of out) {
    if (!/^\s*(?:\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}\.)\s*$/.test(n.text)) continue
    const h = n.bottom - n.top
    const t = out.find((l) => l !== n && l.text && Math.abs(l.bottom - n.bottom) < h * 0.5 && l.x0 >= n.x1 - 1 && l.x0 - n.x1 < h * 3)
    if (!t) continue
    t.text = n.text.trim() + ' ' + t.text
    t.x0 = n.x0
    t.top = Math.min(t.top, n.top)
    n.text = ''
  }
  return out.map((l) => ({ ...l, text: l.text.trim() })).filter((l) => l.text)
}

/** 줄을 문서 구조의 읽는 순서(블록 순서, 블록 안에서는 왼쪽 단부터 위에서 아래)로 늘어놓는다. 머리말·꼬리말과 어느 블록에도 들지 않는 줄은 뺀다.
 *  두 단에 걸쳐 잡힌 블록도 있어, 블록 가운데보다 오른쪽에서 시작하는 줄은 오른쪽 단으로 본다 */
export function orderLines(lines: Line[], blocks: Block[]): Line[] {
  const keyed: [number, number, Line][] = []
  for (const l of lines) {
    const cx = (l.x0 + l.x1) / 2
    const cy = (l.top + l.bottom) / 2
    const i = blocks.findIndex((b) => b.page === l.page && cx >= b.bbox[0] - 2 && cx <= b.bbox[2] + 2 && cy >= b.bbox[1] - 2 && cy <= b.bbox[3] + 2)
    if (i < 0 || ['header', 'footer', 'margin'].includes(blocks[i].kind)) continue
    const b = blocks[i].bbox
    keyed.push([i, l.x0 >= (b[0] + b[2]) / 2 - 5 ? 1 : 0, { ...l, kind: blocks[i].kind }])
  }
  return keyed.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2].top - b[2].top || a[2].x0 - b[2].x0).map((k) => k[2])
}

const NUM_START = /^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})\.(?=\s))/
const numOf = (s: string) => {
  const m = NUM_START.exec(s)
  return m ? m[1] || m[2] || m[3] : null
}
// 위첨자 번호로 시작하는 항목('¹ Marburg, S. …'은 글자 줄로 '1 Marburg, S. …')
const SUP_START = /^\s*(\d{1,3})\s(?=\p{Lu}|(?:van|von|de|den|der|da|di|du|le|la)\s)/u
/** 줄들의 항목 번호 읽기: 참고문헌 줄 중 위첨자 번호 모양이 셋 넘고 '[1]'·'1.' 모양이 셋 안 되면 그 모양도 번호로 본다
 *  ('[1]' 목록에서 이어지는 줄 '12 Journal …'을 새 항목으로 보지 않게) */
const numReader = (lines: Line[]) => {
  const ref = lines.filter((l) => (l.kind || 'reference') === 'reference') // 본문 줄 '10 Hz is …'는 세지 않는다
  const sup = ref.filter((l) => !numOf(l.text) && SUP_START.test(l.text)).length >= 3 && ref.filter((l) => numOf(l.text)).length < 3
  return sup ? (t: string) => numOf(t) ?? SUP_START.exec(t)?.[1] ?? null : numOf
}
/** 항목 하나가 이보다 길면 경계를 못 찾은 것으로 본다 */
const MAX_ENTRY_CHARS = 1200

/** 참고문헌 한 항목: at에서 시작하는 줄부터 다음 항목이 시작하기 전까지(lines는 읽는 순서로 그 쪽과 다음 쪽).
 *  다음 항목의 시작은 번호('[13]', '13.', '(13)'), 첫 줄 들여쓰기 모양(내어쓰기 등), 다른 링크 대상 자리(starts), 넓은 줄 간격으로 찾는다.
 *  시작 줄을 못 찾거나, 번호가 링크 글자와 다르거나, 끝을 못 찾으면 null.
 *  loose: 그 자리가 'References' 제목 뒤라서 '본문'·'목록'으로 잡힌 줄도 참고문헌으로 본다(아니면 참고문헌 블록에서만 시작) */
export function refEntry(lines: Line[], at: Point, opts: { num?: string; starts?: Point[]; loose?: boolean } = {}): string | null {
  const isRef = (l: Line) => REF_KINDS.has(l.kind || 'reference')
  const numOf = numReader(lines)
  // 줄마다 그 단의 왼쪽 끝: 같은 쪽의 같은 종류 줄 중 30pt 안쪽 왼쪽까지(들여쓰기 폭) 시작하는 줄들의 가장 왼쪽.
  // 두 단에 걸친 줄, 'References' 제목, 그 위의 본문에 끌려가지 않는다
  const left = lines.map((l) => Math.min(...lines.filter((o) => o.page === l.page && o.kind === l.kind && o.x0 <= l.x0 && o.x0 >= l.x0 - 30).map((o) => o.x0)))
  const rel = (i: number) => lines[i].x0 - left[i]
  // 목록의 모양: 번호식(번호로 시작하는 항목 줄이 셋 이상)이면 그렇게 시작하는 줄이, 단 안에 들여 쓴 줄이 섞여 있으면(내어쓰기)
  // 단의 왼쪽 끝에서 시작하는 줄이 항목의 첫 줄이다. 대상 자리가 한 줄 위에 찍혀도 앞 항목의 끝 줄에서 시작하지 않게 한다
  // shortcut: 들여 쓴 줄이 섞인 번호 없는 목록은 내어쓰기로 본다(첫 줄 들여쓰기 목록은 틀린다), 그런 논문이 나오면 줄 모양을 세어 고른다
  const hanging = new Map<string, boolean>()
  // 번호로 시작하는 항목 줄: 단의 왼쪽 끝에 있거나(번호를 오른쪽 맞춤한 목록 포함) 번호 뒤에 저자 이름(대문자)이 온다('(1) Islam, R.'처럼 첫 줄을 들여 쓴 목록).
  // 들여 쓴 '(12), 2067.'·'(3) 857–936' 같은 권·호 줄은 아니다
  const numStart = (i: number) => numOf(lines[i].text) != null && (rel(i) <= 6 || /^\s*\S+\s+[A-Z“"‘']/.test(lines[i].text))
  const numbered = lines.filter((l, j) => isRef(l) && numStart(j)).length >= 3
  const numberedAt = (_i: number) => numbered
  const hangingAt = (i: number) => {
    const k = `${lines[i].page}:${Math.round(left[i])}`
    if (!hanging.has(k)) hanging.set(k, lines.some((l, j) => l.page === lines[i].page && isRef(l) && Math.abs(left[j] - left[i]) < 2 && rel(j) > 2 && rel(j) < 40))
    return hanging.get(k)!
  }
  const entryStart = (i: number) => (numberedAt(i) ? numStart(i) : hangingAt(i) && rel(i) <= 1.5)
  const canStart = (i: number) => (numberedAt(i) || hangingAt(i) ? entryStart(i) : true)
  // 한 지점에서 시작하는 줄: 그 자리를 지나거나 바로 아래에 있는 같은 단의 줄
  const lineAt = (p: Point, num?: string) => {
    let best = -1
    let bestD = Infinity
    lines.forEach((l, i) => {
      if (l.page !== p.page || l.bottom < p.y - 1 || (p.x != null && (p.x < left[i] - 20 || p.x > l.x1)) || !canStart(i)) return
      // 대상 자리는 줄 위쪽에 있다. 그 자리를 이미 지나 시작한 줄(바로 앞 줄)은 뒤로 미룬다. 링크 글자의 번호로 시작하는 줄을 먼저
      const d = (l.top >= p.y - 3 ? Math.max(0, l.top - p.y) : 6 + p.y - l.top) - (num && numOf(l.text) === num ? 20 : 0)
      if (d < bestD) {
        bestD = d
        best = i
      }
    })
    return bestD <= 24 ? best : -1
  }
  const start = lineAt(at, opts.num)
  const k0 = start < 0 ? '' : lines[start].kind || 'reference'
  if (k0 !== 'reference' && !(opts.loose && REF_KINDS.has(k0))) return null
  if (opts.num && numOf(lines[start].text) !== opts.num) return null // 번호로 링크했으면 그 번호로 시작하는 항목만
  const marks = new Set((opts.starts || []).map((p) => lineAt(p)))
  // 줄 간격은 기준선(bottom)으로 잰다(큰 글자가 섞인 줄은 위쪽이 들쭉날쭉하다)
  const sameCol = (i: number) => lines[i].page === lines[i - 1].page && Math.abs(left[i] - left[i - 1]) < 2 && lines[i].bottom > lines[i - 1].bottom
  const pitches: number[] = []
  for (let i = 1; i < lines.length; i++) if (sameCol(i)) pitches.push(lines[i].bottom - lines[i - 1].bottom)
  pitches.sort((a, b) => a - b)
  const pitch = pitches[pitches.length >> 1] || 12
  const out = [lines[start].text]
  let chars = out[0].length
  for (let i = start + 1; i < lines.length; i++) {
    const l = lines[i]
    if (l.page > at.page + 1 || !isRef(l) || entryStart(i) || marks.has(i)) break
    if (sameCol(i) && l.bottom - lines[i - 1].bottom > pitch * 1.4) break
    out.push(l.text)
    chars += l.text.length
    if (chars > MAX_ENTRY_CHARS) return null
  }
  // 줄 끝이 '-'·'/'(낱말·주소가 줄에서 끊긴 것)이면 띄우지 않고 잇는다
  return out.reduce((s, t) => (/[-/]$/.test(s) ? s + t : s + ' ' + t))
}

// ---------------------------------------------------------------------------
// pdf.js에서 대상 찾기·그리기
// ---------------------------------------------------------------------------

/** PDF 쪽 하나의 대상 배열([쪽, {name: 'XYZ'}, left, top, …])을 문서 구조 좌표로 */
function toPoint(page: any, st: Structure, d: any[]): Point | null {
  const dims = st.pages[page.pageNumber - 1]
  if (!dims) return null
  const vp = page.getViewport({ scale: dims.w / page.getViewport({ scale: 1 }).width })
  const mode = d[1]?.name
  const x = mode === 'XYZ' || mode === 'FitR' || mode === 'FitV' || mode === 'FitBV' ? d[2] : null
  const y = mode === 'XYZ' ? d[3] : mode === 'FitH' || mode === 'FitBH' ? d[2] : mode === 'FitR' ? d[5] : null
  const [vx, vy] = vp.convertToViewportPoint(typeof x === 'number' ? x : 0, typeof y === 'number' ? y : page.view[3])
  return { page: page.pageNumber, x: typeof x === 'number' && x > 0 ? vx : null, y: Math.max(0, vy) }
}

async function pageOfDest(pdf: any, d: any[]): Promise<number> {
  if (Number.isInteger(d[0])) return d[0] + 1
  return (await pdf.getPageIndex(d[0]).catch(() => -1)) + 1
}

/** PDF 링크의 대상 dest(이름이나 대상 배열)가 가리키는 자리 */
export async function destPoint(pdf: any, st: Structure, dest: any): Promise<Point | null> {
  const d = typeof dest === 'string' ? await pdf.getDestination(dest).catch(() => null) : dest
  if (!Array.isArray(d)) return null
  const n = await pageOfDest(pdf, d)
  return n < 1 || n > pdf.numPages ? null : toPoint(await pdf.getPage(n), st, d)
}

/** 누른 PDF 링크: 도착점 자리, 대상 이름(없으면 ''), 링크 위 글자 */
export type PdfLink = { at: Point; name: string; text: string }

/** PDF 링크를 누르면 옮겨 갈 곳. 번호를 알면 앱이 만든 참조와 같은 자리(색인), 모르면 도착점 자리.
 *  글자가 'Table 3'처럼 스스로 말한 번호가 아니면(이름·자리로 짐작) 색인의 쪽이 도착점과 같을 때만 믿는다 */
export function linkJump(st: Structure, xrefs: XrefIndex | null | undefined, { at, name, text }: PdfLink): XrefTarget & { fig: boolean } {
  const byText = textKind(text)
  const type = destKind(name) || byText?.type || areaKind(st, at)
  const fig = type === 'fig' || type === 'table'
  const said = byText?.type === type ? byText?.key : undefined
  const num = said ?? /(?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?|\b[IVX]+\b/.exec(text)?.[0] // '1]', 'ig. 11', '(2) and (3)'의 첫 번호
  const key = type && num ? keyOf(type, num) : undefined
  // 'Fig.'만 덮은 링크는 도착점에서 가장 가까운 캡션으로
  const cap = type === 'fig' || type === 'table' ? captionNear(st, at.page, at.y, type, key) || captionNear(st, at.page, at.y, type) : null
  for (const k of [key, cap ? capLabel(st, cap)!.key : undefined]) {
    const t = type && k ? xrefs?.get(type, k) : null
    if (t && (t.page === at.page || k === said)) return { ...t, fig }
  }
  const p = { ...at, y: at.y + 4 } // 바로 위 문단의 아래 끝에 걸친 도착점은 아래 문단으로
  const b = st.blocks.find((b) => b.seg && b.seg === cap) || blockNear(st, p, Infinity, true) || blockNear(st, { ...p, x: null }, Infinity, true)
  return { seg: b?.seg || '', page: at.page, y: Math.min(at.y, b?.seg === cap ? b!.bbox[1] : Infinity), x: at.x ?? b?.bbox[0], fig }
}

/** PDF 링크(대상 dest, 링크 위 글자 text)가 미리 볼 수 있는 대상이면 그 대상. 판별은 이름 접두어 → 링크 글자 → 대상 자리 순서 */
export async function linkTarget(pdf: any, st: Structure, xrefs: XrefIndex | null | undefined, dest: any, text: string): Promise<PreviewTarget | null> {
  const at = await destPoint(pdf, st, dest)
  if (!at) return null
  const byText = textKind(text)
  // 마지막으로, 번호만 있는 링크('12')는 번호식 인용일 수 있다: 대상 줄이 그 번호로 시작할 때만 보여 준다(refEntry가 확인)
  const type = (typeof dest === 'string' ? destKind(dest) : null) || byText?.type || areaKind(st, at) || (/^\d{1,3}$/.test(text.trim()) ? 'ref' : null)
  const bare = text.trim()
  if (type === 'fig' || type === 'table') {
    // 'Fig. 12'의 '12'만 덮은 링크도 많다: 번호만 있으면 그 번호로 캡션을 고른다
    const key = byText?.key ?? (/^(?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?$/.test(bare) ? keyOf(type, bare) : undefined)
    const seg = captionNear(st, at.page, at.y, type, key) || (key ? xrefs?.get(type, key)?.seg : null)
    return seg ? { type, seg } : null
  }
  // 참고문헌 링크가 '[10]'의 '10'만 덮는 PDF가 많다: 그 번호로 항목 번호를 확인한다
  const num = byText?.type === 'ref' ? byText.key : /^\d{1,4}$/.test(text.trim()) ? text.trim() : undefined
  if (type === 'eq') {
    const key = byText?.key ?? (/^(?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?$/.test(bare) ? keyOf('eq', bare) : undefined)
    // 대상 자리가 엉뚱한 PDF가 있어, 번호를 알면 분석해 둔 식 색인의 자리도 함께 넘긴다
    const alt = key ? xrefs?.get('eq', key) : null
    return { type, page: at.page, x: at.x, y: at.y, key, alt: alt ? { page: alt.page, x: alt.x ?? null, y: alt.y, seg: alt.seg } : undefined }
  }
  if (type !== 'ref') return null
  // 대상 자리가 엉뚱한 곳(쪽 맨 위 등)을 가리키는 PDF가 있어, 번호를 알면 분석해 둔 목록의 같은 번호도 함께 넘긴다
  const alt = num ? xrefs?.get('ref', num) : null
  return { type, page: at.page, x: at.x, y: at.y, num, alt: alt ? { page: alt.page, x: alt.x ?? null, y: alt.y } : undefined }
}

/** 미리보기 내용을 만든다. 같은 대상은 메모리에 두었다가 다시 쓴다(분석이 바뀌면 비운다).
 *  getZoom: 원문 칸에서 PDF 1pt가 화면 몇 px인지(그림·식을 원문 크기에 맞춰 그린다) */
export function makePreviewer(getPdf: () => any, getStructure: () => Structure | null, getZoom: () => number) {
  let owner: { pdf: any; st: Structure } | null = null
  const cache = new Map<string, PreviewContent | null>()
  const lines = new Map<number, Promise<Line[]>>()
  let dests: Promise<Record<string, any>> | null = null

  const pageLines = (pdf: any, st: Structure, p: number): Promise<Line[]> => {
    if (p < 1 || p > pdf.numPages || !st.pages[p - 1]) return Promise.resolve([])
    if (!lines.has(p))
      lines.set(
        p,
        (async () => {
          const page = await pdf.getPage(p)
          const vp = page.getViewport({ scale: st.pages[p - 1].w / page.getViewport({ scale: 1 }).width })
          const tc = await page.getTextContent()
          return orderLines(linesOf(tc.items, vp.transform, p), st.blocks)
        })().catch(() => []),
      )
    return lines.get(p)!
  }
  // 그 쪽의 다른 이름 있는 대상 자리(참고문헌 항목마다 하나씩 있는 PDF가 많다): 항목 경계를 찾는 데 쓴다
  const destPoints = async (pdf: any, st: Structure, p: number): Promise<Point[]> => {
    if (p < 1 || p > pdf.numPages) return []
    dests ??= pdf.getDestinations().catch(() => ({}))
    const page = await pdf.getPage(p)
    const ref = page.ref
    const out: Point[] = []
    for (const d of Object.values(await dests!)) {
      if (!Array.isArray(d) || !(d[0] === p - 1 || (ref && d[0]?.num === ref.num && d[0]?.gen === ref.gen))) continue
      const pt = toPoint(page, st, d)
      if (pt) out.push(pt)
    }
    return out
  }

  /** 쪽의 한 영역(문서 구조 좌표)만 화면 배율로 그린다 */
  const drawBox = async (pdf: any, st: Structure, fb: { page: number; box: number[] }, label: string, zoom: number, signal: AbortSignal): Promise<PreviewContent> => {
    const page = await pdf.getPage(fb.page)
    const k = page.getViewport({ scale: 1 }).width / st.pages[fb.page - 1].w // 문서 구조 좌표 → pdf.js 좌표
    const [x0, y0, x1, y1] = fb.box.map((v) => v * k)
    const css = zoom
    const s = Math.min(css * (window.devicePixelRatio || 1), Math.sqrt(MAX_CANVAS_PX / ((x1 - x0) * (y1 - y0))))
    const canvas = document.createElement('canvas')
    canvas.width = Math.ceil((x1 - x0) * s)
    canvas.height = Math.ceil((y1 - y0) * s)
    canvas.style.width = `${Math.round((x1 - x0) * css)}px`
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', tt('lp.figAria')(label, fb.page))
    const task = page.render({ canvasContext: canvas.getContext('2d'), viewport: page.getViewport({ scale: s, offsetX: -x0 * s, offsetY: -y0 * s }) })
    const stop = () => task.cancel()
    signal.addEventListener('abort', stop)
    try {
      await task.promise
    } finally {
      signal.removeEventListener('abort', stop)
    }
    return { title: `${label} · p.${fb.page}`, body: canvas }
  }
  const drawFigure = async (pdf: any, st: Structure, t: { type: 'fig' | 'table'; seg: string }, signal: AbortSignal) => {
    const fb = figureBox(st, t.seg, t.type)
    const lab = capLabel(st, t.seg)
    return fb && lab ? drawBox(pdf, st, fb, lab.label, getZoom() * FIGURE_ZOOM, signal) : null
  }
  const drawEquation = async (pdf: any, st: Structure, t: Extract<PreviewTarget, { type: 'eq' }>, signal: AbortSignal) => {
    const alt = t.alt
    const eb = equationBox(st, t, t.key, await pageLines(pdf, st, t.page), t.seg) || (alt ? equationBox(st, alt, t.key, await pageLines(pdf, st, alt.page), alt.seg) : null)
    const num = t.key || eb?.num
    return eb ? drawBox(pdf, st, eb, num ? `Eq. (${num})` : tt('lp.eq'), getZoom() * EQ_ZOOM, signal) : null
  }
  // 식 범위: 번호마다 그려 차례로 쌓는다(못 찾은 식은 건너뛴다)
  const drawEquations = async (pdf: any, st: Structure, group: EqTarget[], signal: AbortSignal): Promise<PreviewContent | null> => {
    const parts = (await Promise.all(group.map((g) => drawEquation(pdf, st, g, signal)))).filter((c): c is PreviewContent => !!c)
    if (!parts.length) return null
    const body = document.createElement('div')
    body.append(...parts.map((c) => c.body))
    return { title: `Eqs. (${group[0].key})–(${group[group.length - 1].key}) · p.${group[0].page}`, body }
  }

  const entryAt = async (pdf: any, st: Structure, at: Point, num?: string) => {
    const [a, b, s1, s2] = await Promise.all([pageLines(pdf, st, at.page), pageLines(pdf, st, at.page + 1), destPoints(pdf, st, at.page), destPoints(pdf, st, at.page + 1)])
    // 번호로 확인하면(링크 글자의 번호로 시작하는 줄) 참고문헌이 '목록'·'각주'로 잡혀 있어도 된다
    return refEntry([...a, ...b], at, { num, starts: [...s1, ...s2].filter((p) => p.page !== at.page || Math.abs(p.y - at.y) > 1), loose: !!num || areaKind(st, at) === 'ref' })
  }
  // 대괄호 묶음: 그 쪽과 앞뒤 쪽에서 번호마다 항목을 찾아 차례로 쌓는다(못 찾은 번호는 건너뛴다)
  const readGroup = async (pdf: any, st: Structure, t: Extract<PreviewTarget, { type: 'ref' }>, nums: string[]): Promise<PreviewContent | null> => {
    const around = (p: number) => [p - 1, p, p + 1]
    const pages = [...new Set([...around(t.page), ...(t.alt ? around(t.alt.page) : [])])].filter((p) => p >= 1).sort((a, b) => a - b)
    const lines = (await Promise.all(pages.map((p) => pageLines(pdf, st, p)))).flat()
    const starts = (await Promise.all(pages.map((p) => destPoints(pdf, st, p)))).flat()
    const body = document.createElement('div')
    const numOf = numReader(lines)
    let first = 0
    for (const n of nums) {
      const l = lines.find((l) => numOf(l.text) === n && l.kind === 'reference') ?? lines.find((l) => numOf(l.text) === n)
      const text = l ? refEntry(lines, { page: l.page, x: l.x0, y: l.top }, { num: n, starts, loose: true }) : null
      if (!l || !text) continue
      first ||= l.page
      const p = document.createElement('p')
      p.className = 'pl-link-pop-ref'
      p.textContent = text
      body.append(p)
    }
    if (!first) return null
    // 이어지는 번호 셋 이상은 범위로: '[1–6, 19, 20]'
    const runs: string[] = []
    for (let i = 0, j = 0; i < nums.length; i = ++j) {
      while (j + 1 < nums.length && Number(nums[j + 1]) === Number(nums[j]) + 1) j++
      runs.push(j - i >= 2 ? `${nums[i]}–${nums[j]}` : nums.slice(i, j + 1).join(', '))
    }
    return { title: `[${runs.join(', ')}] · p.${first}`, body }
  }
  const readRef = async (pdf: any, st: Structure, t: Extract<PreviewTarget, { type: 'ref' }>): Promise<PreviewContent | null> => {
    const text = (await entryAt(pdf, st, t, t.num)) || (t.alt ? await entryAt(pdf, st, t.alt, t.num) : null)
    // 자리가 어림값이면(항목 여럿이 한 문단으로 묶인 목록) 앞뒤 쪽에서 그 번호로 시작하는 줄을 찾는다
    if (!text) return t.num ? readGroup(pdf, st, t, [t.num]) : null
    const body = document.createElement('p')
    body.className = 'pl-link-pop-ref'
    body.textContent = text
    return { title: `${t.num ? `[${t.num}]` : tt('lp.ref')} · p.${t.page}`, body }
  }

  return async (t: PreviewTarget, signal: AbortSignal): Promise<PreviewContent | null> => {
    const pdf = getPdf()
    const st = getStructure()
    if (!pdf || !st) return null
    if (!owner || owner.pdf !== pdf || owner.st !== st) {
      owner = { pdf, st }
      cache.clear()
      lines.clear()
      dests = null
    }
    // 그림·식은 원문 배율이 바뀌면 다시 그린다
    const zoom = getZoom().toFixed(3)
    const key = t.type === 'ref' ? `ref:${t.page}:${t.x}:${t.y}:${t.num}:${t.nums}` : t.type === 'eq' ? `eq:${t.page}:${t.x}:${t.y}:${t.key}:${t.group?.map((g) => g.key)}@${zoom}` : `${t.type}:${t.seg}@${zoom}`
    if (cache.has(key)) return cache.get(key)!
    try {
      const c = t.type === 'ref' ? await (t.nums ? readGroup(pdf, st, t, t.nums) : readRef(pdf, st, t)) : t.type === 'eq' ? await (t.group ? drawEquations(pdf, st, t.group, signal) : drawEquation(pdf, st, t, signal)) : await drawFigure(pdf, st, t, signal)
      if (!signal.aborted) cache.set(key, c)
      if (cache.size > 12) cache.delete(cache.keys().next().value!) // 그림 캔버스가 쌓이지 않게 오래된 것부터 버린다
      return c
    } catch {
      return null // 그리다 멈췄거나(다른 링크로 옮김) 읽지 못함: 조용히 띄우지 않는다
    }
  }
}

// ---------------------------------------------------------------------------
// 창 띄우기
// ---------------------------------------------------------------------------

/** 마우스 아래의 링크. id가 같으면 같은 링크로 본다. rect: 창을 붙일 자리, go: '이동'(누른 것과 같은 동작) */
export type HoverLink<T = PreviewTarget> = { id: string; rect: () => DOMRect; target: () => T | null | Promise<T | null>; go: () => void }

/** root 안의 링크에 마우스를 HOVER_DELAY_MS 동안 올려 두면 링크 아래에 미리보기 창을 띄운다.
 *  링크와 창을 모두 벗어나거나, Esc·스크롤·누르기·close()(확대·축소 등)로 닫는다 */
export function attachLinkPreview<T = PreviewTarget>(
  root: HTMLElement,
  find: (ev: MouseEvent) => HoverLink<T> | null,
  build: (t: T, signal: AbortSignal) => Promise<PreviewContent | null>,
) {
  let cur: HoverLink<T> | null = null
  let timer = 0
  let closer = 0
  let ac: AbortController | null = null
  let pop: HTMLDivElement | null = null
  const cancelClose = () => {
    clearTimeout(closer)
    closer = 0
  }
  const close = () => {
    clearTimeout(timer)
    cancelClose()
    ac?.abort()
    ac = null
    pop?.remove()
    pop = null
    cur = null
  }
  const closeSoon = () => {
    if (!closer) closer = window.setTimeout(close, GRACE_MS)
  }
  const show = (c: PreviewContent, h: HoverLink<T>) => {
    const el = document.createElement('div')
    el.className = 'pl-link-pop'
    el.setAttribute('role', 'dialog')
    el.setAttribute('aria-label', c.title)
    const head = document.createElement('div')
    head.className = 'pl-link-pop-head'
    const title = document.createElement('span')
    title.textContent = c.title
    const go = document.createElement('button')
    go.type = 'button'
    go.textContent = tt('lp.go')
    go.title = tt('lp.goTitle')
    go.onclick = () => {
      close()
      h.go()
    }
    head.append(title, go)
    const body = document.createElement('div')
    body.className = 'pl-link-pop-body'
    body.append(c.body)
    el.append(head, body)
    el.addEventListener('mouseenter', cancelClose)
    el.addEventListener('mouseleave', closeSoon)
    el.style.visibility = 'hidden'
    document.body.append(el)
    // 링크 바로 아래(모자라면 위), 화면 밖으로 나가지 않게.
    // 링크와 창 사이 틈(data-gap, CSS)도 창으로 쳐서, 창으로 옮겨 가다 틈에서 닫히거나 틈 아래 다른 링크가 잡히지 않게 한다
    const r = h.rect()
    const pw = el.offsetWidth
    const ph = el.offsetHeight
    let top = r.bottom + 6
    el.dataset.gap = 'top'
    if (top + ph > innerHeight - 8) {
      top = r.top - 6 - ph >= 8 ? r.top - 6 - ph : Math.max(8, innerHeight - 8 - ph)
      if (top + ph <= r.top) el.dataset.gap = 'bottom'
      else delete el.dataset.gap // 창이 링크에 겹친다: 틈이 없다
    }
    el.style.left = `${Math.max(8, Math.min(r.left, innerWidth - pw - 8))}px`
    el.style.top = `${top}px`
    el.style.visibility = ''
    pop = el
  }
  const open = async (h: HoverLink<T>) => {
    const a = (ac = new AbortController())
    const t = await Promise.resolve(h.target()).catch(() => null)
    // 닫혀서(스크롤·누르기 등) 그리다 멈춘 것은 오류가 아니다(잡지 않으면 콘솔에 'signal is aborted'가 남는다)
    const c =
      t && !a.signal.aborted
        ? await build(t, a.signal).catch((e) => {
            if (a.signal.aborted) return null
            throw e
          })
        : null
    if (c && !a.signal.aborted && cur === h) show(c, h)
  }
  const onMove = (ev: MouseEvent) => {
    const h = !ev.buttons && pref(LINK_PREVIEW_PREF, '1') === '1' ? find(ev) : null
    if (h && h.id === cur?.id) return cancelClose()
    if (!h) {
      if (pop) closeSoon()
      else if (cur) close()
      return
    }
    close()
    cur = h
    timer = window.setTimeout(() => open(h), HOVER_DELAY_MS)
  }
  const onLeave = () => (pop ? closeSoon() : close())
  const onKey = (ev: KeyboardEvent) => {
    if (ev.key !== 'Escape' || !cur) return
    if (pop) ev.preventDefault() // 창을 닫은 Esc는 다른 것('읽던 곳으로' 등)을 닫지 않게
    close()
  }
  root.addEventListener('mousemove', onMove)
  root.addEventListener('mouseleave', onLeave)
  root.addEventListener('mousedown', close)
  root.addEventListener('scroll', close, { passive: true })
  window.addEventListener('keydown', onKey)
  return {
    close,
    destroy() {
      close()
      root.removeEventListener('mousemove', onMove)
      root.removeEventListener('mouseleave', onLeave)
      root.removeEventListener('mousedown', close)
      root.removeEventListener('scroll', close)
      window.removeEventListener('keydown', onKey)
    },
  }
}
