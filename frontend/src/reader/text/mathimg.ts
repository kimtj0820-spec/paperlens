// 글 속 수식을 원문 그림으로 보여 주기.
//
// PDF의 수식 기호 중에는 글자 정보(유니코드)가 없는 것이 있어 글자로 뽑으면 □가 되고, 분수·첨자가 섞인 식은
// 글자로는 모양이 흐트러진다. 분석기가 문단마다 <m>…</m> 조각의 원문 위치(mb)를 기록해 두므로, 번역문의
// <m> 조각을 원문 조각과 내용으로 짝지은 뒤 그 자리를 원문 PDF에서 잘라 낸 그림으로 바꿔 보여 준다.
// 크기는 글자 크기(em)에 맞춰 정하므로 겹쳐 보기와 번역 칸 어디서나 같은 방법으로 쓸 수 있다.
import { composeAccents } from './accents.ts'
import type { Segment, Structure } from '../../shared/types'
import { wordKey } from './words.ts'

export type MathRef = {
  idx: number // 문단 안의 수식 조각 번호
  group: number // 원문에서 거의 같은 자리를 차지해 하나로 묶은 조각들의 대표 번호
  page: number
  rect: [number, number, number, number] // pt
  base: number // 기준선 y(pt)
  fs: number // 원문 글자 크기(pt)
  absorbed?: boolean // (수식 밖 □) 원문에서 이웃 수식 그림에 이미 들어 있어 따로 그리지 않음
}

/** 번역문의 <m> 조각 하나에 대응하는 원문 조각들(보통 하나, 원문에서 두 줄에 걸친 식이면 둘). hide: 그리지 않을 것 */
export type MathOcc = { refs: MathRef[]; hide: boolean[] } | null

export type MathIndex = {
  refs: (MathRef | null)[]
  /** 수식 밖 □들의 원문 위치(순서대로). 번역문의 수식 밖 □ 개수가 같을 때만 순서대로 짝짓는다. */
  bare: (MathRef | null)[] | null
  /** 번역문에 나오는 <m> 내용들(순서대로)에 원문 조각을 짝지어 준다. adj[i]: i번째와 다음 조각 사이가 공백뿐인가 */
  assign: (contents: string[], adj?: boolean[]) => MathOcc[]
  /** 번역문(악센트를 붙인 것)의 <m> 조각 중 원문 조각과 짝이 없는 것을 손본다(fitPieces) */
  fit: (rich: string) => string
  /** 수식이 든 낱말(wordKey) → 원문 위치. 그런 낱말은 통째로 원문 그림 하나로 보여 준다(words.groupWords) */
  words: Map<string, MathRef> | null
}

export const M_RE = /<m>([\s\S]*?)<\/m>/g
// (NFKC: 원문은 'ṙ'를 r + 결합 점으로, 수학 기울임 글자 '𝑖'로 들고 있는데 번역은 한 글자 ṙ, 보통 글자 i로 돌려주기도 해서
//  같은 조각이 짝지어지지 않고 글자로 보였다)
const norm = (s: string) => s.replace(/\s+/g, '').normalize('NFKC').replace(/\s+/g, '')

export function mathContents(rich: string): string[] {
  const out: string[] = []
  let m: RegExpExecArray | null
  const re = new RegExp(M_RE.source, 'g')
  while ((m = re.exec(rich))) out.push(m[1])
  return out
}

/** <m> 조각마다 바로 다음 조각과 공백만 사이에 두고 붙어 있는가(번역할 때 원문의 한 조각을 둘로 나눈 경우를 알아보려고) */
export function mathAdjacency(rich: string): boolean[] {
  const out: boolean[] = []
  let m: RegExpExecArray | null
  let prevEnd = -1
  const re = new RegExp(M_RE.source, 'g')
  while ((m = re.exec(rich))) {
    if (prevEnd >= 0) out.push(!rich.slice(prevEnd, m.index).trim())
    prevEnd = m.index + m[0].length
  }
  if (prevEnd >= 0) out.push(false)
  return out
}

/** 수식 표시 밖의 □ 개수 */
export function bareCount(rich: string): number {
  return (rich.replace(new RegExp(M_RE.source, 'g'), '').match(/□/g) || []).length
}


/** 번역이 원문 수식 조각을 조금 바꿔 써서 짝이 없는 <m> 조각을 손본다(그대로면 원문 그림 대신 글자로 보였다):
 *  - 원문 조각이 괄호·문장부호를 하나 더 품고 있으면('(σ)', 'θ_y)') 번역문의 바로 옆 그 글자를 조각 안으로
 *  - 원문 조각 앞의 짧은 낱말까지 감쌌으면('ka = 0, π' ← '= 0, π') 그 낱말을 밖으로
 *  - 기호만 든 조각을 순서만 바꿔 썼으면 원문 조각으로
 *  - 원문에서 수식이 아닌 것(한글, 인용 '[14]'·'16, 20–26]', 숫자만·'&gt; 300', 'Figure 11.24', 원문 그림이 있는 낱말)은 꼬리표를 벗긴다(인용 링크·낱말 그림이 살도록) */
export function fitPieces(rich: string, has: (key: string) => boolean, keys: string[], words: Map<string, MathRef> | null): string {
  const re = new RegExp(M_RE.source, 'g')
  let out = ''
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(rich))) {
    const c = m[1]
    let start = m.index
    let end = m.index + m[0].length
    let rep = m[0]
    if (!has(norm(c))) {
      // 옆의 괄호·문장부호 두 글자까지(사이 빈칸 하나는 건너뜀: 'Ψ_j (', '): Φ')
      const edge = (t: string) => /^[\s()[\]{},.;:⎦⎤]*$/.test(t) && !/^\s*$/.test(t)
      const ls = [''].concat([1, 2, 3].map((k) => rich.slice(Math.max(last, start - k), start)).filter(edge))
      const rs = [''].concat([1, 2, 3].map((k) => rich.slice(end, end + k)).filter(edge))
      let hit: [string, string] | undefined
      for (const a of ls) for (const b of rs) if (!hit && (a || b) && has(norm(a + c + b))) hit = [a, b]
      const pre = hit ? null : keys.find((k) => norm(c).endsWith(k) && /^[A-Za-z]{1,3}$/.test(norm(c).slice(0, -k.length)))
      // 기호만 든 조각을 순서만 바꿔 썼으면('∥[A]∥'의 ']∥' → '∥]') 원문 조각으로
      const sorted = (s: string) => [...s].sort().join('')
      const swap = hit || pre || /[\p{L}\p{N}]/u.test(c) ? undefined : keys.find((k) => sorted(k) === sorted(norm(c)))
      if (swap) {
        rep = `<m>${swap}</m>`
      } else if (hit) {
        start -= hit[0].length
        end += hit[1].length
        rep = `<m>${hit[0]}${c}${hit[1]}</m>`
      } else if (pre) {
        let n = norm(c).length - pre.length
        let i = 0
        while (n > 0 && i < c.length) if (!/\s/.test(c[i++])) n--
        rep = `${c.slice(0, i)}<m>${c.slice(i)}</m>`
      } else if (/[가-힣]/.test(c) || /^\s*\[?[\d,\s–-]*\d[\d,\s–-]*\]\s*$/.test(c) || /^\s*(&[lg]t;|[<>=≤≥≈±])?\s*\d+(\.\d+)?\s*%?\s*$/.test(c) || /^\s*(Fig(ure)?s?\.?|Tables?|Eqs?\.|Equations?)\s*\d/.test(c) || words?.has(wordKey(c))) {
        rep = c
      }
    }
    out += rich.slice(last, start) + rep
    last = end
  }
  return out + rich.slice(last)
}

const toRef = (b: number[] | null, i: number): MathRef | null =>
  b ? { idx: i, group: typeof b[7] === 'number' ? b[7] : i, page: b[0], rect: [b[1], b[2], b[3], b[4]], base: b[5], fs: b[6] || 10 } : null

/** 두 줄로 쌓인 글 속 식(q = [q_s; q_f] 같은 세로 벡터): 윗행·아랫행이 따로 뽑혀 문단 글에서 앞뒤로 흩어진다.
 *  그 줄에 놓인 조각(q =) 바로 옆에, 그 줄보다 위로 솟은 조각과 아래로 처진 조각이 위아래로 맞붙어 가로로 겹쳐 있으면(가운데 행 조각도)
 *  모두 한 식으로 묶는다: 묶음 전체를 원문 그림 하나로 번역문의 첫 조각 자리에 그리고 나머지는 숨긴다(assign).
 *  세 조각은 글자 크기가 같아야 한다(윗줄의 위첨자와 아랫줄 조각이 엮이지 않게) */
export function groupStacks(refs: (MathRef | null)[]): (MathRef | null)[] {
  const root = refs.map((r, i) => r?.group ?? i)
  const find = (i: number): number => (root[i] === i ? i : (root[i] = find(root[i])))
  const anchors: MathRef[] = [] // 묶음을 이룬 그 줄의 조각(그림을 그 줄 기준선에 맞춰 세운다)
  const live = refs.filter((r): r is MathRef => !!r)
  const width = (r: MathRef) => r.rect[2] - r.rect[0]
  const xov = (r: MathRef, x0: number, x1: number) => Math.min(r.rect[2], x1) - Math.max(r.rect[0], x0)
  for (const b of live) {
    const f = b.fs
    const near = (r: MathRef) => r.page === b.page && Math.abs(r.fs - f) <= 0.15 * f
    const ups = live.filter((r) => near(r) && r.base < b.base - 0.25 * f && r.rect[3] > b.rect[1] - f)
    const downs = live.filter((r) => near(r) && r.base > b.base + 0.25 * f && r.rect[1] < b.rect[3] + f)
    for (const a of ups)
      for (const c of downs) {
        const x0 = Math.min(a.rect[0], c.rect[0])
        const x1 = Math.max(a.rect[2], c.rect[2])
        const gap = Math.max(x0 - b.rect[2], b.rect[0] - x1)
        // 윗줄·아랫줄 글 속의 조각끼리는 사이에 그 줄이 끼어 있어 위아래로 맞붙지 않는다
        if (c.rect[1] - a.rect[3] > f || xov(a, c.rect[0], c.rect[2]) <= 0.3 * Math.min(width(a), width(c)) || gap < -0.3 * f || gap > 0.8 * f) continue
        const mids = live.filter((r) => r.page === b.page && Math.abs(r.base - b.base) <= 0.25 * f && xov(r, x0, x1) > 0.3 * width(r))
        for (const r of [a, c, ...mids]) root[find(r.idx)] = find(b.idx)
        anchors.push(b)
      }
    // 윗행이 그 줄의 조각에 함께 들어가 따로 남은 행이 하나뿐인 경우('q = [q_s]' 바로 아래의 'q_f'): 그 줄 조각의 가로 범위 안에서
    // 줄 간격보다 가깝게 맞붙어 있고 그 조각보다 훨씬 좁으면 한 그림으로 묶는다(다음 줄 글 속의 조각은 한 줄 간격만큼 떨어져 있어 들지 않는다)
    if (anchors.includes(b)) continue
    const hang = live.filter(
      (r) => r !== b && near(r) && Math.abs(r.base - b.base) > 0.25 * f && Math.abs(r.base - b.base) < 0.95 * f && width(r) <= 0.6 * width(b) && xov(r, b.rect[0], b.rect[2]) >= 0.8 * width(r) && (r.base > b.base ? r.rect[1] < b.rect[3] + 0.3 * f : r.rect[3] > b.rect[1] - 0.3 * f),
    )
    if (hang.length) {
      for (const r of hang) root[find(r.idx)] = find(b.idx)
      anchors.push(b)
    }
  }
  if (!anchors.length) return refs
  const anchor = new Map<number, MathRef>()
  for (const b of anchors) if (!anchor.has(find(b.idx))) anchor.set(find(b.idx), b)
  const members = new Map<number, MathRef[]>()
  for (const r of live) members.set(find(r.idx), [...(members.get(find(r.idx)) || []), r])
  // 대표는 묶음의 가장 앞 조각(assign은 idx === group인 조각을 대표로 본다), 영역은 모두 합친 것.
  // 다만 큰 괄호의 글자 상자처럼 부풀어 윗줄·아랫줄 글자까지 덮으면, 같은 문단에서 그 줄에 있는 다른 조각의 기준선으로 줄인다(그 줄 글자는 그리지 않게)
  return refs.map((r) => {
    const k = r && find(r.idx)
    const b = k == null ? null : anchor.get(k)
    if (!r || k == null || !b) return r
    const ms = members.get(k)!
    const f = b.fs
    let [y0, y1] = [Math.min(...ms.map((m) => m.rect[1])), Math.max(...ms.map((m) => m.rect[3]))]
    for (const o of live) {
      // 윗줄·아랫줄의 조각: 그 줄과 한 줄 넘게 떨어져 그 줄 조각 위(아래)에 따로 있고, 쌓인 식(옆의 다른 행렬 등)에 들지 않은 것
      if (anchor.has(find(o.idx)) || o.page !== b.page || Math.abs(o.fs - f) > 0.15 * f) continue
      // 그 줄 글자 속까지 깊이 들어갈 때만 줄인다(괄호 끝이 윗줄 내림 획 높이에 걸치는 정도는 그대로 둔다)
      if (o.base < b.base - 1.1 * f && o.rect[3] <= b.rect[1] + 1 && o.base > y0 + 0.25 * f) y0 = o.base + 0.25 * f // 윗줄 글자의 아래 끝(내림 획)까지
      if (o.base > b.base + 1.1 * f && o.rect[1] >= b.rect[3] - 1 && o.base - 0.5 * f < y1) y1 = o.base - 0.8 * f // 아랫줄 글자의 위 끝까지
    }
    const rect: MathRef['rect'] = [Math.min(...ms.map((m) => m.rect[0])), y0, Math.max(...ms.map((m) => m.rect[2])), y1]
    return { ...r, group: Math.min(...ms.map((m) => m.idx)), rect, base: b.base }
  })
}

export function buildMathIndex(seg: Segment): MathIndex | null {
  const mb = seg.mb && seg.mb.length ? seg.mb : null
  const ub = seg.ub && seg.ub.length ? seg.ub : null
  const contents = mathContents(seg.text)
  const raw = mb && contents.length === mb.length ? mb.map(toRef) : null
  const refs: (MathRef | null)[] = raw ? groupStacks(raw) : contents.map(() => null)
  // 두 줄로 쌓인 식에 묶인 낱말은 (열쇠가 같은 다른 자리의 낱말까지) 조각 쪽에 맡긴다: 묶음 그림 하나로 그리고 나머지는 숨긴다
  const stacked = (raw || []).filter((r, i) => r && r !== refs[i]) as MathRef[]
  const inStack = (w: NonNullable<Segment['mw']>[number]) => stacked.some((r) => r.page === w[0] && w[1] >= r.rect[0] - 1 && w[3] <= r.rect[2] + 1 && w[2] >= r.rect[1] - 1 && w[4] <= r.rect[3] + 1)
  const skip = new Set((seg.mw || []).filter(inStack).map((w) => wordKey(w[7])))
  let words: Map<string, MathRef> | null = null
  const seen = new Map<string, number>()
  for (const w of seg.mw || []) seen.set(wordKey(w[7]), (seen.get(wordKey(w[7])) || 0) + 1)
  for (const w of seg.mw || []) {
    const k = wordKey(w[7])
    // □(글자 정보가 없는 기호)가 든 낱말은 열쇠가 같아도 다른 기호일 수 있다: 조각마다 순서대로 짝짓는 쪽에 맡긴다.
    // 문단에 한 번만 나오는 낱말이면 그 낱말이다(별표 첨자 'y∗'의 별표만 작은 그림으로 남아 점처럼 보이던 것)
    if (!k || (k.includes('□') && (seen.get(k) || 0) > 1) || skip.has(k)) continue
    words ||= new Map()
    if (!words.has(k)) words.set(k, { idx: -1, group: -1, page: w[0], rect: [w[1], w[2], w[3], w[4]], base: w[5], fs: w[6] || 10 })
  }
  if (!mb && !ub && !words) return null
  const bare = ub && bareCount(seg.text) === ub.length ? ub.map((b) => (b ? { ...toRef(b, -1)!, group: -1, absorbed: b[7] === -1 } : null)) : null
  // 내용 → 원문 조각 후보들(원문 순서). 같은 내용(예: □가 여러 개)이면 번역문에 나오는 순서대로 하나씩 짝짓는다.
  // 번역문은 악센트를 글자에 붙인 뒤(<sup>˜</sup>Ξ → Ξ̃) 짝지으므로 원문 조각도 같은 방식으로 바꿔서 비교한다.
  const keys = contents.map((c) => norm(composeAccents(c)))
  const single = new Map<string, MathRef[][]>()
  const pair = new Map<string, MathRef[][]>()
  contents.forEach((_c, i) => {
    const r = refs[i]
    if (r) {
      const k = keys[i]
      if (!single.has(k)) single.set(k, [])
      single.get(k)!.push([r])
    }
    const r2 = refs[i + 1]
    if (r && r2) {
      const k2 = keys[i] + keys[i + 1]
      if (!pair.has(k2)) pair.set(k2, [])
      pair.get(k2)!.push([r, r2])
    }
  })
  return {
    refs,
    bare,
    words,
    fit: (rich: string) => fitPieces(rich, (k) => single.has(k) || pair.has(k), [...single.keys()], words),
    assign(list: string[], adj?: boolean[]) {
      const used = new Map<string, number>()
      const take = (k: string) => {
        const cands = single.get(k) || pair.get(k)
        if (!cands) return null
        const n = used.get(k) || 0
        used.set(k, n + 1)
        return cands[Math.min(n, cands.length - 1)]
      }
      const out: MathOcc[] = list.map((c) => {
        const k = norm(c)
        if (!k) return null
        const rs = take(k)
        return rs ? { refs: rs, hide: rs.map(() => false) } : null
      })
      // 번역하면서 원문의 한 조각을 둘로 나눠 붙여 쓴 경우(<m>j = √−1.</m> <m>(•)ᵀ</m>): 원문 그림 하나를 앞 조각 자리에
      for (let i = 0; i + 1 < list.length; i++) {
        if (out[i] || out[i + 1] || !adj?.[i]) continue
        const rs = take(norm(composeAccents(list[i] + list[i + 1])))
        if (!rs) continue
        out[i] = { refs: rs, hide: rs.map(() => false) }
        out[i + 1] = { refs: [], hide: [] }
        i++
      }
      // 원문에서 한 자리로 묶인 조각들: 대표 조각이 번역문에 있으면 나머지는 그리지 않고, 없으면 첫 조각만 그린다
      const primaries = new Set<number>()
      out.forEach((o) => o?.refs.forEach((r) => r.idx === r.group && primaries.add(r.group)))
      const shown = new Set<number>()
      out.forEach((o) =>
        o?.refs.forEach((r, i) => {
          if (r.idx === r.group) return
          if (primaries.has(r.group) || shown.has(r.group)) o.hide[i] = true
          else shown.add(r.group)
        }),
      )
      return out
    },
  }
}

export function buildMathIndexes(structure: Structure | null): Map<string, MathIndex> {
  const out = new Map<string, MathIndex>()
  for (const s of structure?.segments || []) {
    const ix = buildMathIndex(s)
    if (ix) out.set(s.id, ix)
  }
  return out
}

// 해상도 단계(같은 그림을 여러 번 받지 않도록 몇 단계로만 요청한다)
const DPI_TIERS = [96, 144, 192, 288, 384, 576, 768]
export function dpiTier(devicePxPerPt: number): number {
  const need = devicePxPerPt * 72
  return DPI_TIERS.find((t) => t >= need) || DPI_TIERS[DPI_TIERS.length - 1]
}

const PAD_X = 0.3
const PAD_Y = 0.2 // 분석기(_clamp_math_boxes)와 맞춘 값

export function mathSrc(pid: string, structure: Structure, ref: MathRef, dpi: number): string | null {
  const p = structure.pages[ref.page - 1]
  if (!p) return null
  // 글자 가장자리가 잘리지 않도록 아주 조금 넓힌다
  const [x0, y0, x1, y1] = ref.rect
  const nb = [(x0 - PAD_X) / p.w, (y0 - PAD_Y) / p.h, (x1 + PAD_X) / p.w, (y1 + PAD_Y) / p.h].map((v) => Math.max(0, Math.min(1, v)).toFixed(4))
  return `/api/papers/${pid}/mclip?page=${ref.page}&x0=${nb[0]}&y0=${nb[1]}&x1=${nb[2]}&y1=${nb[3]}&dpi=${dpi}`
}

/** 수식 그림 상자의 크기·위치(글자 크기 em 단위). 줄 간격이 들쭉날쭉하지 않도록 조금 넘치는 높이는 여백으로 흡수한다.
 * lh(줄 높이, 글자 크기의 배수)를 알면 두 줄 높이의 식(이항계수·분수 등)은 줄 사이 여백(반쪽 행간)까지 넘쳐 들어가게 해
 * 그 줄만 조금 넓어지게 한다(식 전체는 잘리지 않고 그대로 보인다). */
export function mathBoxStyle(ref: MathRef, lh?: number) {
  const [x0, y0, x1, y1] = ref.rect
  const fs = ref.fs || 10
  const w = (x1 - x0 + 2 * PAD_X) / fs
  const h = (y1 - y0 + 2 * PAD_Y) / fs
  const below = Math.max(0, (y1 + PAD_Y - ref.base) / fs)
  const above = h - below
  const overTop = Math.max(0, above - 0.95)
  const overBottom = Math.max(0, below - 0.25)
  const half = lh && lh > 1 ? ((lh - 1) / 2) * 0.9 : 0
  // 조금 넘치는 것은 늘 흡수하고, 많이 넘치는 것(두 줄 높이의 식)은 반쪽 행간까지만 흡수해 나머지만큼 그 줄을 넓힌다
  const absorb = (over: number, small: number) => (over <= 0 ? 0 : over <= small ? over : Math.min(over, half))
  const mt = absorb(overTop, 0.35)
  const mb = absorb(overBottom, 0.25)
  // 그림만 든 inline-block의 기준선은 아래쪽 '바깥 여백' 끝이다. 아래 여백을 음수로 주면 그만큼 기준선이 올라가므로
  // 세로 위치에서 되돌려 준다.
  return {
    width: `${w.toFixed(3)}em`,
    height: `${h.toFixed(3)}em`,
    verticalAlign: `${(-(below - mb)).toFixed(3)}em`,
    marginTop: mt ? `${(-mt).toFixed(3)}em` : '',
    marginBottom: mb ? `${(-mb).toFixed(3)}em` : '',
    // 상자 아래 끝에서 글 기준선까지(밑줄 칠한 수식 그림에 글자 밑줄과 같은 높이로 줄을 긋는다, styles/reader-marks.css .mxw[data-ul])
    '--bl': `${below.toFixed(3)}em`,
  }
}

/** DOM용(겹쳐 보기): 수식 그림 요소. measure=true면 크기만 있는 빈 상자(재기용). hidden=true면 크기 없는 자리. */
export function mathElement(ref: MathRef, text: string, src: string | null, measure: boolean, hidden = false, lh?: number, lazy = false): HTMLElement {
  const w = document.createElement('span')
  w.className = 'mxw'
  if (hidden) w.style.width = '0'
  else {
    const { '--bl': bl, ...st } = mathBoxStyle(ref, lh)
    Object.assign(w.style, st)
    w.style.setProperty('--bl', bl)
  }
  if (!measure) {
    // lazy: 그림은 받지 않고 주소만 적어 둔다(PDF로 내보낼 때 자리만 잰다)
    if (src && !hidden && lazy) w.dataset.src = src
    else if (src && !hidden) {
      const img = document.createElement('img')
      img.src = src
      img.alt = ''
      img.decoding = 'async'
      img.draggable = false
      w.appendChild(img)
    }
    // 복사·질문할 때 쓰도록 원래 글자도 보이지 않게 넣어 둔다
    if (text) {
      const t = document.createElement('span')
      t.className = 'mxt'
      t.textContent = text
      w.appendChild(t)
    }
  }
  return w
}
