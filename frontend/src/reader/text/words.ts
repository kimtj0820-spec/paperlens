// 작은 마크업(<m>수식</m>, <sup>, <sub>)을 나무로 읽고, 수식이 든 낱말을 묶는다.
// 화면 그리기(React·DOM)와 상관없는 부분이라 따로 두고 시험한다(frontend/tests/words.test.ts, npm test).
import type { MathOcc, MathRef } from './mathimg'

export const TAG_RE = /<(\/?)(m|sup|sub)>/g

export function decode(s: string) {
  return s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
}

/** g: 수식이 든 낱말(줄이 그 안에서 갈라지지 않게 묶음), w: 원문 그림 하나로 보여 줄 낱말(ref, 그 안의 <m> 수 nm·수식 밖 □ 수 nb) */
export type Node = { tag: 'root' | 'm' | 'sup' | 'sub' | 'g' | 'w' | 'ss'; children: (Node | string)[]; ref?: MathRef; nm?: number; nb?: number }

export function parseRich(s: string): Node {
  const root: Node = { tag: 'root', children: [] }
  const stack: Node[] = [root]
  let last = 0
  TAG_RE.lastIndex = 0
  let m: RegExpExecArray | null
  while ((m = TAG_RE.exec(s))) {
    if (m.index > last) stack[stack.length - 1].children.push(decode(s.slice(last, m.index)))
    const closing = m[1] === '/'
    const tag = m[2] as Node['tag']
    if (!closing) {
      const n: Node = { tag, children: [] }
      stack[stack.length - 1].children.push(n)
      stack.push(n)
    } else {
      // 짝이 맞는 태그까지 닫는다(짝이 없으면 무시)
      const idx = stack.map((x) => x.tag).lastIndexOf(tag)
      if (idx > 0) stack.length = idx
    }
    last = TAG_RE.lastIndex
  }
  if (last < s.length) stack[stack.length - 1].children.push(decode(s.slice(last)))
  stackScripts(root)
  return root
}

/** 바로 붙은 아래첨자·위첨자(Φ<sub>det</sub><sup>(i)</sup>)를 위아래로 쌓아 보이게 'ss'로 묶는다(글자 차례는 그대로).
 *  수식 조각·□가 든 첨자는 묶지 않는다(그림 짝짓기 차례가 바뀌지 않게) */
function stackScripts(n: Node) {
  const plain = (x: Node | string): x is Node => typeof x !== 'string' && (x.tag === 'sub' || x.tag === 'sup') && x.children.every((c) => typeof c === 'string' && !c.includes('□'))
  const out: (Node | string)[] = []
  for (let i = 0; i < n.children.length; i++) {
    const a = n.children[i]
    const b = n.children[i + 1]
    if (typeof a !== 'string') stackScripts(a)
    if (plain(a) && b !== undefined && plain(b) && a.tag !== b.tag) {
      out.push({ tag: 'ss', children: [a, b] })
      i++
    } else out.push(a)
  }
  n.children = out
}

export function nodeToPlain(n: Node | string): string {
  return typeof n === 'string' ? n : n.children.map(nodeToPlain).join('')
}

/** 낱말 열쇠: 빈칸을 빼고 악센트는 한 가지 꼴로(분석기는 악센트를 글자 앞에 따로, 화면은 글자에 붙여 쓰므로) */
/** 연산자 하나뿐인 수식 조각(본문 글자 사이의 '−', '=')인가. 이런 조각은 원문에서 잘라 그리면 점처럼 작게 보여 글자로 쓴다 */
export const loneOperator = (s: string) => /^[−–\-+=<>≤≥×·∙/]$/.test(s.trim())

const KEY_ACCENT: Record<string, string> = { '˜': '̃', '¯': '̄', 'ˆ': '̂', '˙': '̇', '¨': '̈', 'ˇ': '̌', '˘': '̆' }
// 악센트는 지우지 않고 '글자 + 결합 악센트' 한 가지 꼴로 맞춘다: 지우면 M̃_f와 M_f가 같은 열쇠가 되어 둘 다 먼저 나온 쪽(M_f)의 그림으로 보인다
export const wordKey = (s: string) =>
  s
    .replace(/\s/g, '')
    .replace(/([˜¯ˆ˙¨ˇ˘])(.)/gu, (_m, a: string, c: string) => c + KEY_ACCENT[a])
    .normalize('NFC')

// ---------------------------------------------------------------------------
// 수식이 든 낱말: 분석기가 수식을 일부만 <m>로 잡으면(n<sub>s</sub>(2n<m>…</m>)) 글자와 수식 그림이 섞이고,
// 줄이 글자와 그림 사이에서 갈라진다. 빈칸 사이의 한 덩어리를 묶어 줄이 갈라지지 않게 하고, 원문에서 그 낱말의
// 자리(분석기 mw)를 알면 통째로 원문 그림 하나로 보여 준다.
// ---------------------------------------------------------------------------

const countM = (xs: (Node | string)[]): number => xs.reduce<number>((n, x) => n + (typeof x === 'string' ? 0 : (x.tag === 'm' ? 1 : 0) + countM(x.children)), 0)
const countBare = (xs: (Node | string)[], inM = false): number =>
  xs.reduce<number>((n, x) => n + (typeof x === 'string' ? (inM ? 0 : (x.match(/□/g) || []).length) : countBare(x.children, inM || x.tag === 'm')), 0)

/** 낱말(빈칸 없는 덩어리) 안에서 원문 낱말 열쇠와 같은 부분을 찾는다: [시작 칸, 칸 안 위치], [끝 칸, 칸 안 위치](끝은 포함 안 함) */
function findWord(run: (Node | string)[], words: Map<string, MathRef>): { a: [number, number]; b: [number, number]; ref: MathRef } | null {
  // 칸마다 열쇠 글자들과 그 글자의 칸 안 위치(글 칸은 중간에서 자를 수 있고, 태그 칸은 통째로만)
  const keyOf: string[] = []
  const pos: number[][] = []
  for (const x of run) {
    if (typeof x !== 'string') {
      keyOf.push(wordKey(nodeToPlain(x)))
      pos.push([])
      continue
    }
    let k = ''
    const p: number[] = []
    for (let i = 0; i < x.length; i++) {
      const c = wordKey(x[i])
      if (c) {
        k += c
        p.push(i)
      }
    }
    keyOf.push(k)
    pos.push(p)
  }
  const full = keyOf.join('')
  const starts: number[] = []
  keyOf.reduce((s, k) => (starts.push(s), s + k.length), 0)
  // 열쇠 안 위치 o → [칸, 칸 안 위치]. 태그 칸은 앞뒤 경계에서만
  const at = (o: number, end: boolean): [number, number] | null => {
    for (let i = 0; i < run.length; i++) {
      const s = starts[i]
      const e = s + keyOf[i].length
      if (o === s && !end) return [i, 0]
      if (o === e && end) return [i, typeof run[i] === 'string' ? (run[i] as string).length : 1]
      if (o > s && o < e) {
        if (typeof run[i] !== 'string') return null
        return [i, pos[i][o - s]]
      }
    }
    return null
  }
  let best: { a: [number, number]; b: [number, number]; ref: MathRef; len: number } | null = null
  words.forEach((ref, key) => {
    if (best && key.length <= best.len) return
    if (/^[A-Za-z]$/.test(key)) return // 굵은 한 글자 변수는 글자만 든 낱말에서 따로 찾는다(boldLetter)
    for (let o = full.indexOf(key); o >= 0; o = full.indexOf(key, o + 1)) {
      const a = at(o, false)
      const b = at(o + key.length, true)
      if (a && b) {
        best = { a, b, ref, len: key.length }
        break
      }
    }
  })
  return best
}

/** 글자만 든 낱말의 맨 앞 한 글자가 원문의 굵은 한 글자 변수이면('R은', '(R,') 그 글자와 앞뒤(분석기 _bold_letters) */
function boldLetter(run: (Node | string)[], words: Map<string, MathRef>) {
  if (run.length !== 1 || typeof run[0] !== 'string') return null
  const m = /^([^A-Za-zΑ-ωα-ω가-힣]*)([A-Za-z])(?![A-Za-z0-9])/.exec(run[0])
  const ref = m ? words.get(m[2]) : undefined
  if (!m || !ref) return null
  return { before: m[1], letter: m[2], after: run[0].slice(m[0].length), ref }
}

function splitRun(run: (Node | string)[], a: [number, number], b: [number, number]) {
  const before: (Node | string)[] = []
  const mid: (Node | string)[] = []
  const after: (Node | string)[] = []
  run.forEach((x, i) => {
    if (typeof x !== 'string') {
      ;(i < a[0] ? before : i > b[0] || (i === b[0] && b[1] === 0) ? after : mid).push(x)
      return
    }
    const s = i === a[0] ? a[1] : i < a[0] ? x.length : 0
    let e = i === b[0] ? b[1] : i > b[0] ? 0 : x.length
    while (e < x.length && /[̀-ͯ]/.test(x[e])) e++ // 끝 글자에 붙은 악센트도 함께
    if (s > 0) before.push(x.slice(0, s))
    if (e > s) mid.push(x.slice(s, e))
    if (e < x.length) after.push(x.slice(Math.max(e, s)))
  })
  return { before, mid, after }
}

/** 맨 윗단계 글을 빈칸 사이 낱말로 나눠, 수식이 든 낱말을 g(줄이 안 갈라짐)로 묶고 원문 낱말과 맞는 부분은 w(원문 그림)로.
 *  그 밖의 글은 다시 이어 붙인다(나눈 채로 두면 'Fig. 3' 같은 참조를 알아보지 못한다) */
export function groupWords(root: Node, words?: Map<string, MathRef> | null): Node {
  const items: (Node | string)[] = []
  for (const c of root.children) {
    if (typeof c === 'string') c.split(/(\s+)/).forEach((p) => p && items.push(p))
    else items.push(c)
  }
  const out: (Node | string)[] = []
  const push = (...xs: (Node | string)[]) => {
    for (const x of xs) {
      if (typeof x === 'string' && typeof out[out.length - 1] === 'string') out[out.length - 1] += x
      else out.push(x)
    }
  }
  let run: (Node | string)[] = []
  const flush = () => {
    const hit = words?.size && run.some((x) => typeof x !== 'string') ? findWord(run, words) : null
    const bl = !hit && words?.size ? boldLetter(run, words) : null
    if (bl) {
      push({ tag: 'g', children: [...(bl.before ? [bl.before] : []), { tag: 'w', children: [bl.letter], ref: bl.ref, nm: 0, nb: 0 }, ...(bl.after ? [bl.after] : [])] })
      run = []
      return
    }
    if (hit) {
      const { before, mid, after } = splitRun(run, hit.a, hit.b)
      push({ tag: 'g', children: [...before, { tag: 'w', children: mid, ref: hit.ref, nm: countM(mid), nb: countBare(mid) }, ...after] })
    } else if (countM(run)) push({ tag: 'g', children: run })
    else push(...run)
    run = []
  }
  for (const x of items) {
    if (typeof x === 'string' && !x.trim()) {
      flush()
      push(x)
    } else run.push(x)
  }
  flush()
  return { tag: 'root', children: out }
}

/** 원문 그림으로 바꾼 낱말 안의 수식 조각들은 건너뛴다(뒤에서 짝지은 조각 하나를 함께 그리기로 한 자리면 글자로 남긴다) */
export function skipWord(math: { occ: MathOcc[] | null; cursor: number; bcursor: number }, n: Node) {
  const end = math.cursor + (n.nm || 0)
  if (math.occ && math.occ[end] && !math.occ[end]!.refs.length) math.occ[end] = null
  math.cursor = end
  math.bcursor += n.nb || 0
}
