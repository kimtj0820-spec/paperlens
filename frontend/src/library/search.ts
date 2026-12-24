import { t } from '../i18n'
import type { Paper } from '../shared/types'

/** 맞은 칸(속 이름). 화면에는 sr.<칸>을 화면 언어로 보인다 */
type Field = 'title' | 'authors' | 'journal' | 'year' | 'method' | 'keyword'

/** 서재 검색 맞추기용: ﬁ 같은 합자를 풀고, 대소문자·줄표(vibro-acoustic = vibroacoustic)·마침표(J. Acoust. = J Acoust)를 무시 */
export const norm = (s: string) => s.normalize('NFKC').toLowerCase().replace(/[-‐–—.]/g, '')

/** 검색칸의 글을 낱말로 */
export const searchWords = (q: string) => norm(q).split(/\s+/).filter(Boolean)

const SMALL = new Set(['of', 'and', 'for', 'in', 'on', 'the', 'with', 'a', 'an', '&', 'de', 'la', 'der', 'und'])
/** 학술지 머리글자: 작은 낱말을 뺀 낱말들의 첫 글자(Mechanical Systems and Signal Processing → MSSP, J. Acoust. Soc. Am. → JASA). 두 글자 이상만 */
export function acronym(name: string): string {
  const a = name
    .split(/\s+/)
    .filter((w) => w && !SMALL.has(w.toLowerCase()))
    .map((w) => w[0].toUpperCase())
    .join('')
  return a.length >= 2 ? a : ''
}

/** 낱말마다 제목·저자·학술지(풀네임·약어·머리글자)·연도·방법 이름·키워드 중 어디든 들어 있으면 맞음.
 *  맞으면 제목에 없는 낱말이 맞은 칸들([칸 이름(화면 언어), 보일 값], 왜 걸렸는지 보이려고), 아니면 null */
export function matchPaper(p: Paper, words: string[]): [string, string][] | null {
  const kws = [...new Set([...(p.topKeywords || []), ...(p.keywords || [])])]
  const j = p.journal || ''
  // 학술지의 다른 꼴로 맞으면 '풀네임 (MSSP)'처럼 그 꼴도 보인다
  const abbr = p.journalAbbr && p.journalAbbr !== j ? p.journalAbbr : ''
  const acrs = j ? [...new Set([acronym(j), acronym(abbr)])].filter(Boolean) : []
  // [칸, 보일 값, 찾는 글, 앞에서부터만 맞추기(머리글자: 'j'가 IJNME 가운데에 걸리지 않게)]
  const fields: [Field, string, string, boolean?][] = [
    ['title', p.title, p.title],
    ['authors', p.authors || '', p.authors || ''],
    ['journal', j, j],
    ...(abbr ? [['journal', `${j} (${abbr})`, abbr] as [Field, string, string]] : []),
    ...acrs.map((a): [Field, string, string, boolean] => ['journal', `${j} (${a})`, a, true]),
    ['year', p.year || '', p.year || ''],
    ['method', p.method || '', p.method || ''],
    ...kws.map((k): [Field, string, string] => ['keyword', k, k]),
  ]
  const hits: [Field, string][] = []
  for (const w of words) {
    const f = fields.filter(([, , v, start]) => (start ? norm(v).startsWith(w) : norm(v).includes(w)))
    if (!f.length) return null
    if (f[0][0] === 'title') continue
    for (const [k, shown] of f) if (!hits.some(([hk, hv]) => hk === k && hv === shown)) hits.push([k, shown])
  }
  // 'Mechanical Systems…'와 'Mechanical Systems… (MSSP)'가 함께 맞았으면 긴 쪽만
  return hits
    .filter(([k, v]) => !(k === 'journal' && hits.some(([k2, v2]) => k2 === k && v2 !== v && v2.startsWith(v))))
    .map(([k, v]): [string, string] => [t(`sr.${k}`), v])
}
