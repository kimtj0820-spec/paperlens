// 원문의 그림·표·식을 누르면 뜨는 막대(메모 / 노트에 넣기 / 쉽게 설명 / 질문)와 노트에 넣을 그림·표에 쓰는 계산. 화면 요소는 다루지 않는다(node --test로 시험).
// - 누른 자리가 어느 그림·표인지는 링크 미리보기와 같은 영역(figureBox: 캡션 + 그 위나 아래의 그림·표 블록)으로 정한다.
// - 그 영역을 영역 질문처럼 이미지로 보내고(region), 캡션 글은 고른 원문처럼(selection) 함께 보낸다.
// - 따로 선 식(수식 블록)도 같은 막대: 그 수식 문단 영역을 이미지로, 고른 원문 자리에는 이름('식 (3)')만 보낸다.
import { bodyBlock, capLabel, EQ_PAD, figureBox, isFigure, padBox, topFigure } from '../linkpreview.ts'
import { plainOf, type XrefTarget } from '../xref.ts'
import type { NoteFig, Region, Selection, Structure } from '../../shared/types'
import { t } from '../../i18n'

/** 누른 그림·표·식: 쪽, 영역(PDF 좌표, pt), 캡션 문단(식이면 그 수식 문단, 못 찾으면 null) */
export type FigureHit = { type: 'fig' | 'table' | 'eq'; page: number; box: [number, number, number, number]; seg: string | null }

/** 화면에 쓰는 이름: 그림 / 표 / 식 */
export const figureWord = (type: FigureHit['type']) => t(type === 'table' ? 'fig.word.table' : type === 'eq' ? 'fig.word.eq' : 'fig.word.fig')

/** 이름('Fig. 3') 붙은 캡션마다 그 그림·표(캡션과 합친 영역). page를 주면 그 쪽만 */
export function captionFigures(st: Structure, page?: number): FigureHit[] {
  const out: FigureHit[] = []
  const seen = new Set<string>()
  for (const b of st.blocks) {
    if ((page !== undefined && b.page !== page) || b.kind !== 'caption' || !b.seg || seen.has(b.seg)) continue
    seen.add(b.seg)
    const lab = capLabel(st, b.seg)
    if (!lab) continue
    const fb = figureBox(st, b.seg, lab.type)
    if (fb?.page === b.page) out.push({ type: lab.type, page: b.page, box: fb.box, seg: b.seg })
  }
  return out
}

/** 노트에 넣는 것: 이름, 쪽, 영역(쪽 비율) */
export function noteFigure(st: Structure, hit: FigureHit): NoteFig {
  const label = (hit.seg && capLabel(st, hit.seg)?.label) || figureWord(hit.type)
  return { label: label.replace(/\s+/g, ' '), page: hit.page, bbox: figureRequest(st, hit).region.bbox }
}

/** 노트에서 고를 이 논문의 그림·표: 그림 먼저, 쪽·번호 차례. caption은 알아보기 위한 캡션 글 */
export function paperFigures(st: Structure): { fig: NoteFig; caption: string }[] {
  return captionFigures(st)
    .map((hit) => ({ type: hit.type, fig: noteFigure(st, hit), caption: figureRequest(st, hit).label }))
    .sort((a, b) => Number(a.type === 'table') - Number(b.type === 'table') || a.fig.page - b.fig.page || a.fig.label.localeCompare(b.fig.label, 'en', { numeric: true }))
}

/** 그 쪽에서 가운데가 영역(쪽 비율) 안에 든 문단 블록 */
function blocksIn(st: Structure, page: number, [x0, y0, x1, y1]: NoteFig['bbox']) {
  const dims = st.pages[page - 1]
  const [w, h] = [dims?.w || 1, dims?.h || 1]
  return st.blocks.filter((b) => {
    const [cx, cy] = [(b.bbox[0] + b.bbox[2]) / 2 / w, (b.bbox[1] + b.bbox[3]) / 2 / h]
    return b.page === page && !!b.seg && cx >= x0 && cx <= x1 && cy >= y0 && cy <= y1
  })
}

/** 직접 그려 넣는 그림·표(분석이 잘못 자르거나 못 찾은 것): 영역은 그린 그대로, 이름은 그 안에 든 캡션의 번호 */
export function drawnFigure(st: Structure | null, r: Region): NoteFig {
  const bbox = r.bbox.map((v) => Math.round(Math.min(1, Math.max(0, v)) * 10000) / 10000) as NoteFig['bbox']
  const names = new Set<string>()
  if (st)
    for (const b of blocksIn(st, r.page, bbox)) {
      const label = b.kind === 'caption' && capLabel(st, b.seg!)?.label
      if (label) names.add(label.replace(/\s+/g, ' '))
    }
  return { label: [...names].join(', ') || t('fig.drawn'), page: r.page, bbox, exact: true }
}

/** 노트의 그림·표에서 논문의 그 자리로: 영역 맨 위, 깜박일 문단은 지금 분석에서 그 영역에 든 캡션(없으면 그림), view는 번역 칸에서 보일 그림 */
export function figureTarget(st: Structure, f: NoteFig): XrefTarget {
  const dims = st.pages[f.page - 1]
  const [w, h] = [dims?.w || 1, dims?.h || 1]
  const [x0, y0] = [f.bbox[0] * w, f.bbox[1] * h]
  const inBox = blocksIn(st, f.page, f.bbox)
  const caps = inBox.filter((b) => b.kind === 'caption')
  const cap = caps.find((b) => capLabel(st, b.seg!)?.label.replace(/\s+/g, ' ') === f.label) || caps[0]
  const pic = inBox.find(isFigure)
  const top = pic && cap && cap.bbox[1] < pic.bbox[1] ? cap : pic // 번역 칸에서는 위에 있는 것부터 보이게
  return { seg: (cap || pic)?.seg || '', page: f.page, y: y0, x: x0, view: top?.seg || undefined, box: [x0, y0, f.bbox[2] * w, f.bbox[3] * h] }
}

/** 쪽의 한 점(PDF 좌표)이 든 그림·표·식. 캡션이 있는 그림·표는 캡션과 그림을 합친 영역 안이면(캡션을 눌러도),
 *  따로 선 식(수식 블록)은 같은 수식 문단의 블록을 합친 영역 안이면. 영역이 겹치면 작은 쪽.
 *  캡션을 못 찾은 그림·표 블록은 그 블록 안이면. 본문 블록 위면(그림 블록이 본문까지 덮은 PDF) null */
export function figureAt(st: Structure, page: number, x: number, y: number): FigureHit | null {
  const inside = (b: number[]) => x >= b[0] && x <= b[2] && y >= b[1] && y <= b[3]
  // bodyBlock은 수식 블록도 본문으로 세므로 빼야 식 막대가 뜬다
  const text = st.blocks.filter((b) => b.page === page && b.kind !== 'formula' && inside(b.bbox) && bodyBlock(st, b))
  // 글로 잡혔어도 쪽 위에 뜬 그림 속 이름표면 그 그림을 누른 것
  if (text.length) {
    const inFigure = st.blocks.flatMap((c) => (c.page === page && c.kind === 'caption' && c.seg ? topFigure(st, c.seg) : []))
    if (text.some((b) => !inFigure.includes(b))) return null
  }
  const dims = st.pages[page - 1]
  const pad = (b: number[]): [number, number, number, number] => [
    Math.max(0, b[0] - 4),
    Math.max(0, b[1] - 4),
    Math.min(dims?.w ?? b[2] + 4, b[2] + 4),
    Math.min(dims?.h ?? b[3] + 4, b[3] + 4),
  ]
  let best: FigureHit | null = null
  let bestArea = Infinity
  const take = (h: FigureHit) => {
    const area = (h.box[2] - h.box[0]) * (h.box[3] - h.box[1])
    if (area < bestArea) {
      bestArea = area
      best = h
    }
  }
  // 수식: 줄마다 블록이 나뉜 식은 같은 문단(seg)끼리 합친다
  const eqs = new Map<string, number[]>()
  st.blocks.forEach((b, i) => {
    if (b.page !== page || b.kind !== 'formula') return
    const k = b.seg || `#${i}`
    const u = eqs.get(k)
    eqs.set(k, u ? [Math.min(u[0], b.bbox[0]), Math.min(u[1], b.bbox[1]), Math.max(u[2], b.bbox[2]), Math.max(u[3], b.bbox[3])] : [...b.bbox])
  })
  for (const [k, u] of eqs) {
    const box = padBox(st, page, u, EQ_PAD)
    if (inside(box)) take({ type: 'eq', page, box, seg: k.startsWith('#') ? null : k })
  }
  for (const h of captionFigures(st, page)) if (inside(h.box)) take(h)
  if (best) return best
  // 본문 문단을 품은 그림 블록은 잘못 잡힌 것이라 쓰지 않는다
  const holdsBody = (f: number[]) => st.blocks.some((o) => o.page === page && bodyBlock(st, o) && (o.bbox[0] + o.bbox[2]) / 2 > f[0] && (o.bbox[0] + o.bbox[2]) / 2 < f[2] && (o.bbox[1] + o.bbox[3]) / 2 > f[1] && (o.bbox[1] + o.bbox[3]) / 2 < f[3])
  const blk = st.blocks.find((b) => b.page === page && isFigure(b) && inside(b.bbox) && !holdsBody(b.bbox))
  if (!blk) return null
  return { type: blk.kind === 'table' ? 'table' : 'fig', page, box: pad(blk.bbox), seg: null }
}

/** 수식 문단의 식 번호들: 앞뒤가 띄어진 '(3)', '(A.1)', '(2b)'(뒤에 , . ; 는 됨). 괄호를 ð·Þ로 그린 PDF도. 식 속 'f(1)'은 아님 */
function eqNumbers(text: string): string[] {
  const plain = plainOf(text.replace(/ð/g, '(').replace(/Þ/g, ')'))
  const out: string[] = []
  for (const m of plain.matchAll(/(?<!\S)\(\s*((?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?)\s*\)(?![^\s,.;])/g)) if (!out.includes(m[1])) out.push(m[1])
  return out.sort((a, b) => a.localeCompare(b, 'en', { numeric: true }))
}

/** 그림·표로 물을 것: 영역(쪽 비율 0~1, 영역 질문과 같은 꼴), 캡션 글을 고른 원문처럼, 화면에 보일 이름(캡션, 없으면 '그림 (p.3)'),
 *  메모의 기준 자리. 질문 표시·메모의 기준점은 그림 맨 위의 가운데: marks.askPoint가 이 점에서 가장 가까운 블록(그 그림·캡션)의
 *  바깥 여백으로 옮긴다(오른쪽 위 모서리로 하면 두 단 논문에서 옆 단 블록이 더 가까워 옆 단을 가렸다) */
export function figureRequest(
  st: Structure,
  hit: FigureHit,
): { region: Region; sel: Selection; label: string; memo: { page: number; x: number; y: number; seg: string | null } } {
  const dims = st.pages[hit.page - 1]
  const w = dims?.w || 1
  const h = dims?.h || 1
  const r = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 10000) / 10000
  const bbox: Region['bbox'] = [r(hit.box[0] / w), r(hit.box[1] / h), r(hit.box[2] / w), r(hit.box[3] / h)]
  const s = hit.seg ? st.segments.find((x) => x.id === hit.seg) : null
  let text = s ? plainOf(s.text || '').replace(/\s+/g, ' ').trim() : ''
  let name = text
  if (hit.type === 'eq') {
    // 식의 글은 PDF에 따라 'ð1Þ ¼'처럼 깨져 있어 보내지 않고(식은 이미지로 읽는다) 이름만: '식 (3)', '식 (3)–(4)'
    // AI에 보내는 글(text)은 한국어 그대로 두고, 화면에 보일 이름(name)만 화면 언어로
    const n = s ? eqNumbers(s.text || '') : []
    text = n.length ? `식 (${n[0]})` + (n.length > 1 ? `–(${n[n.length - 1]})` : '') : ''
    name = n.length ? t('fig.eqNums')(n[0], n.length > 1 ? n[n.length - 1] : '') : ''
  }
  const label = name || `${hit.type === 'eq' ? t('fig.equation') : figureWord(hit.type)} (p.${hit.page})`
  // 둘레 여백(4pt) 안쪽이라야 그 그림·캡션 블록에 닿는다
  const top = r((hit.box[1] + 6) / h)
  const mid = r((hit.box[0] + hit.box[2]) / 2 / w)
  return {
    region: { page: hit.page, bbox },
    sel: { text, page: hit.page, segIds: hit.seg ? [hit.seg] : [], source: 'pdf', at: { page: hit.page, x: mid, y: top } },
    label,
    memo: { page: hit.page, x: mid, y: top, seg: hit.seg },
  }
}
