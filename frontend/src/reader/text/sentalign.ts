// 번역 문장 ↔ 원문 문장 짝짓기(대조 화면에서 번역 문장에 마우스를 올리면 PDF에서 그 원문 문장을 칠한다).
// 번역은 문단 단위로 다시 짜므로 문장 수가 원문과 다를 수 있다: 길이 비율과 두 글에 함께 남는 표지(숫자·인용 번호·
// 수식 기호·영어 용어)로 순서를 지키며 1:1, 1:2, 2:1(… 3까지) 묶음을 고른다(Gale–Church 방식의 동적 계획법).

const STOP = new Set(['the', 'and', 'for', 'with', 'that', 'this', 'are', 'was', 'were', 'from', 'which', 'can', 'its', 'has', 'have', 'been', 'not', 'into', 'than', 'then', 'also', 'such', 'these', 'those', 'their', 'there', 'where', 'when', 'all', 'one', 'two', 'our', 'only', 'more', 'most', 'each', 'both', 'between', 'under', 'over', 'used', 'using', 'use'])

/** 두 글에 함께 남을 만한 표지: 숫자, 영어 낱말(세 글자 넘게, 기능어 빼고), 그리스 문자·수학 기호 */
export function anchors(s: string): Set<string> {
  const out = new Set<string>()
  for (const m of s.matchAll(/\d+(?:\.\d+)?/g)) out.add(m[0])
  for (const m of s.matchAll(/[A-Za-z][A-Za-z\-]{2,}/g)) {
    const w = m[0].toLowerCase()
    if (!STOP.has(w)) out.add(w)
  }
  for (const m of s.matchAll(/[Ͱ-Ͽ∀-⋿]/g)) out.add(m[0])
  return out
}

const visibleLen = (s: string) => s.replace(/\s+/g, '').length

/** 번역 문장마다 짝이 되는 원문 문장 번호들. en·ko는 문장 글 목록 */
export function alignSentences(en: string[], ko: string[]): number[][] {
  const M = en.length
  const N = ko.length
  if (!M || !N) return ko.map(() => [])
  if (M === 1) return ko.map(() => [0])
  if (N === 1) return [en.map((_, i) => i)]
  const el = en.map(visibleLen)
  const kl = ko.map(visibleLen)
  const ratio = kl.reduce((a, b) => a + b, 0) / Math.max(1, el.reduce((a, b) => a + b, 0))
  const ea = en.map(anchors)
  const ka = ko.map(anchors)
  const MOVES: [number, number, number][] = [
    [1, 1, 0],
    [2, 1, 0.6],
    [1, 2, 0.6],
    [3, 1, 1.4],
    [1, 3, 1.4],
    [2, 2, 1.2],
  ]
  const INF = 1e9
  const cost = Array.from({ length: M + 1 }, () => new Array<number>(N + 1).fill(INF))
  const back = Array.from({ length: M + 1 }, () => new Array<[number, number] | null>(N + 1).fill(null))
  cost[0][0] = 0
  for (let i = 0; i <= M; i++) {
    for (let j = 0; j <= N; j++) {
      if (cost[i][j] >= INF) continue
      for (const [di, dj, pen] of MOVES) {
        const ni = i + di
        const nj = j + dj
        if (ni > M || nj > N) continue
        let lenE = 0
        let lenK = 0
        const aE = new Set<string>()
        const aK = new Set<string>()
        for (let k = i; k < ni; k++) {
          lenE += el[k]
          ea[k].forEach((x) => aE.add(x))
        }
        for (let k = j; k < nj; k++) {
          lenK += kl[k]
          ka[k].forEach((x) => aK.add(x))
        }
        const r = (lenK / ratio + 1) / (lenE + 1)
        let shared = 0
        aK.forEach((x) => {
          if (aE.has(x)) shared++
        })
        // 번역에 남은 표지가 이 원문 묶음에 있을수록 싸다(번역 쪽 표지 수로 나눈다: 원문 표지는 번역에서 대개 한글이 된다)
        const c = cost[i][j] + 2 * Math.abs(Math.log(r)) + pen - (aK.size ? (1.5 * shared) / aK.size : 0)
        if (c < cost[ni][nj]) {
          cost[ni][nj] = c
          back[ni][nj] = [i, j]
        }
      }
    }
  }
  const out: number[][] = ko.map(() => [])
  let i = M
  let j = N
  while (i > 0 || j > 0) {
    const b = back[i][j]
    if (!b) break
    const [pi, pj] = b
    const ens: number[] = []
    for (let k = pi; k < i; k++) ens.push(k)
    for (let k = pj; k < j; k++) out[k] = ens
    i = pi
    j = pj
  }
  return out
}
