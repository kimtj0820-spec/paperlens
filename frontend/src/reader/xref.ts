// 본문 속 상호 참조(Fig. 3, Table 1, Eq. (5), Section 3.2, Appendix A, Algorithm 1, 참고문헌 [3]·위첨자 (3))
//
// - 번역문에서는 원문 표기 그대로 둔다(예전에 '그림 3', '식 (5)'처럼 번역해 둔 것은 화면에 보일 때 원문 표기로 되돌린다).
// - 누르면 그 그림·표·식·절·참고문헌으로 이동할 수 있도록, 문서 구조에서 번호 → 위치 색인을 만든다.
import type { Block, Structure, Translation } from '../shared/types'

export type XrefType = 'fig' | 'table' | 'eq' | 'sec' | 'alg' | 'ref'
/** 이동할 곳: 문단(깜박여 표시)과, PDF에서 화면 맨 위에 둘 지점(쪽, y pt) */
/** seg: 이동할 문단(캡션·식·제목), page·y: 원문에서 보여 줄 지점(pt), view: 번역 칸에서 보여 줄 문단(그림이면 캡션 위의 그림),
 *  y1: 문단의 한 부분이면 그 아래 끝(여럿이 한 문단인 참고문헌 항목, 본문 속 식), box: 영역을 이미 알면(노트의 그림) */
export type XrefTarget = { seg: string; page: number; y: number; x?: number; view?: string; y1?: number; box?: number[] }
/** supCites: 참고문헌 목록이 위첨자 번호('¹ Marburg, S. …')로 시작하는 논문에서, 위첨자 숫자만 쓴 인용이 있을 수 있는 문단
 *  (저자·제목·메타·참고문헌 문단은 빼다: 저자 이름 뒤 '¹'은 소속 번호) */
export type XrefIndex = { get: (type: XrefType, key: string) => XrefTarget | null; size: number; supCites?: Set<string> }

const decode = (s: string) => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
export const plainOf = (rich: string) => decode(rich.replace(/<[^>]+>/g, ''))

// ---------------------------------------------------------------------------
// 번호 표기
// ---------------------------------------------------------------------------

// 그림·표·알고리즘 번호: 3, 3a, 3(a), A.24, II
const NUM = '(?:[A-Z]\\.)?\\d+(?:\\.\\d+)*[a-z]?(?:\\s?\\([a-z]\\))?|[IVX]+\\b'
// 식 번호: (5), (5a), (A.1), 5, 괄호 하나 안의 범위 (7–9). EQP는 괄호 붙은 것만
const EQ1 = '(?:[A-Z]\\.)?\\d+(?:\\.\\d+)*[a-z]?'
const EQP = '\\(\\s*' + EQ1 + '(?:\\s*[–—-]\\s*' + EQ1 + ')?\\s*\\)'
// 괄호 없는 번호는 점 붙은 번호까지('Equation 3.8': 교재. '3'으로 읽어 링크가 끊겼다)
const EQN = EQP + '|(?:[A-Z]\\.)?\\d+(?:\\.\\d+)*[a-z]?\\b'
// 이어지는 식 번호: 괄호 번호, 또는 점 붙은 번호('Equations 5.1 and 5.2'. 'Eq. (5) and 10 samples'의 10은 아님)
const EQ_CONT = EQP + '|\\d+\\.\\d+[a-z]?\\b'
// 절 번호: 3, 3.2.1, A, A.1, III
const SECN = '\\d+(?:\\.\\d+)*\\b|[A-Z](?:\\.\\d+)*\\b|[IVX]+\\b'
// 번호 사이 잇는 말(독일어 und·bis 포함)
const JOIN_EN = '\\s*(?:,\\s*and|,\\s*or|,|and|or|und|bis|&|to|–|—|-|~|와|과|및|또는|혹은)\\s*'

/** 표기에서 이동용 번호(키)를 뽑는다 */
export function keyOf(type: XrefType, num: string): string {
  let k = num.replace(/\s+/g, '')
  if (type === 'eq') k = k.replace(/^\(|\)$/g, '')
  else k = k.replace(/\([a-z]\)$/i, '').replace(/(\d)[a-z]$/, '$1') // 3(a), 3a → 3
  return k.toUpperCase() === k ? k : k.toLowerCase()
}

function typeOfLabel(label: string): XrefType | null {
  const l = label.toLowerCase().replace(/\s+/g, '')
  if (l.startsWith('fig')) return 'fig'
  if (l.startsWith('tab')) return 'table'
  if (l.startsWith('eq') || l.startsWith('gl') || l.endsWith('식')) return 'eq'
  if (l.startsWith('sec') || l === '§' || l.startsWith('appendi')) return 'sec'
  if (l.startsWith('algorithm')) return 'alg'
  if (l.startsWith('ref') || l.endsWith('문헌')) return 'ref'
  return null
}

// ---------------------------------------------------------------------------
// 영어 표기 찾기(링크 만들기 · 원문 표기 고르기)
// ---------------------------------------------------------------------------

// 영어 표기와 함께 독일어 식 표기(Gl. (5), Gleichung (5)), 번역에 남은 한국어 식 표기(식 (5). 앞에 한글이 붙은 '방정식'의 '식'은 아님)
// 참고문헌 번호를 낱말로 쓴 것('Ref. 94', 'Refs. 93 and 94', 번역에서 위첨자가 글로 풀린 '문헌 94도 참조하라')
const LABEL_EN = '(?<![A-Za-z])(Figs?\\.|Figures?|Tables?|Tab\\.|Eqs?\\.|Equations?|Sections?|Secs?\\.|§|Appendix|Appendices|Algorithms?|Gln?\\.|Gleichung(?:en)?|(?<![가-힣])수?식|Refs?\\.|References?|(?<![가-힣])(?:참고)?문헌)'
// 참고문헌 번호는 숫자만('문헌 5편'·'문헌 2개'처럼 수를 세는 말은 아님)
const REFN = '[1-9]\\d*(?!\\d|\\s*(?:편|개|건|권|종|가지))'
const numFor = (t: XrefType) => (t === 'eq' ? EQN : t === 'sec' ? SECN : t === 'ref' ? REFN : NUM)

export type RefPart = { text: string; type: XrefType; key: string }

// 괄호 하나 안의 범위 '(7–9)', 'Eqs. (7–9)'는 앞 번호('(7')와 뒤 번호('9)')를 따로 잇는다
const EQ_RANGE = new RegExp('^(.*\\(\\s*)(' + EQ1 + ')(\\s*[–—-]\\s*)(' + EQ1 + '\\s*\\))$')
const eqParts = (text: string, num: string): (string | RefPart)[] => {
  const r = EQ_RANGE.exec(text)
  if (!r) return [{ text, type: 'eq', key: keyOf('eq', num) }]
  return [{ text: r[1] + r[2], type: 'eq', key: keyOf('eq', r[2]) }, r[3], { text: r[4], type: 'eq', key: keyOf('eq', r[4].replace(/\)$/, '')) }]
}

// 앞말 없이 괄호 번호만 쓴 식 참조: '(3)을', '(1)–(2)에서', '((22) 참조)', 'in (3)', 'condition (2)'.
// 한국어는 바로 뒤에 조사(한글)나 '참조'가 붙을 때, 영어는 바로 앞에 낱말이 있을 때만 참조로 본다.
// 목록 번호('(1) 첫째', ': (1) the …')와, 수식 바로 뒤에 붙은 그 식의 번호(앞말이 없음)는 그대로 둔다
const BARE_RE = new RegExp('(?<![\\w)\\]])' + EQP + '(?:' + JOIN_EN + EQP + ')*', 'g')

function splitBare(text: string, whole = text): (string | RefPart)[] {
  if (!/\(\s*(?:[A-Z]\.)?\d/.test(text)) return [text]
  const out: (string | RefPart)[] = []
  let last = 0
  for (const m of text.matchAll(BARE_RE)) {
    const start = m.index!
    const end = start + m[0].length
    const after = text.slice(end)
    const word = /([A-Za-z]{2,})\s*$/.exec(text.slice(0, start))?.[1]
    // 띄어 쓴 한국어 낱말 사이의 번호('진동하여 (1) 유체의')도 참조. 문단에 앞뒤 번호가 함께 있으면 목록('방법은 (1) 기존 방식, (2) 새 방식')
    const n1 = /^\(\s*(\d+)\s*\)$/.exec(m[0])?.[1]
    const near = (k: number) => new RegExp('\\(\\s*' + k + '\\s*\\)').test(whole)
    const spaced = !!n1 && /[가-힣]\s+$/.test(text.slice(0, start)) && /^\s+[가-힣]/.test(after) && !near(+n1 + 1) && !near(+n1 - 1)
    const ko = /^[가-힣]/.test(after) || /^\s*참조/.test(after) || spaced
    // 'consider (1) the model and (2) …' 같은 영어 목록은 번호 뒤에 관사가 온다('defined by (1)-(2) we multiply'는 참조)
    const en = !!word && !/^(and|or|but|nor)$/i.test(word) && !/^\s+(a|an|the|this|that|these)\b/.test(after)
    if (!ko && !en) continue
    out.push(text.slice(last, start))
    let p = 0
    for (const n of m[0].matchAll(new RegExp(EQP, 'g'))) {
      if (n.index! > p) out.push(m[0].slice(p, n.index))
      out.push(...eqParts(n[0], n[0]))
      p = n.index! + n[0].length
    }
    last = end
  }
  out.push(text.slice(last))
  return out.filter((p) => p !== '')
}

// 참고문헌 번호: 대괄호 '[3]', '[1, 4]', '[2–5]'와 위첨자 '(4)', '(1~3)'(한국 학회지 등). 번호마다 링크 하나
const citeParts = (s: string): (string | RefPart)[] => s.split(/(\d+)/).filter(Boolean).map((t) => (/^\d+$/.test(t) ? { text: t, type: 'ref', key: t } : t))
// 번역이 대괄호 안에 '참조'를 넣은 것('[20 참조]', '[48,49 참조]')도
const BRACKET_CITE = /\[\d+(?:\s*[,–-]\s*\d+)*(?:\s*참조)?\]/g

function splitCites(text: string): (string | RefPart)[] {
  if (!text.includes('[')) return [text]
  const out: (string | RefPart)[] = []
  let last = 0
  for (const m of text.matchAll(BRACKET_CITE)) {
    if (/(^|\D)0/.test(m[0])) continue // '[0, 1]' 같은 구간
    out.push(text.slice(last, m.index), ...citeParts(m[0]))
    last = m.index + m[0].length
  }
  out.push(text.slice(last))
  return out.filter((p) => p !== '')
}

/** 인용 묶음 '[20, 21]'·'[2–5]'(위첨자는 '(1~3)')에서 첫 번호부터 끝 번호까지(사이 쉼표·물결 포함): 화면에서 한 링크로 그린다 */
export type RefGroup = { group: (string | RefPart)[] }

/** linkParts 결과에서 번호가 둘 이상인 인용 묶음, 식 번호 범위('Eqs. (7–9)', '(13)–(16)')를 RefGroup으로 묶는다(괄호는 묶음 밖에 그대로) */
export function groupCites(parts: (string | RefPart)[]): (string | RefPart | RefGroup)[] {
  const out: (string | RefPart | RefGroup)[] = []
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i]
    const next = parts[i + 1]
    const end = parts[i + 2]
    if (typeof p !== 'string' && p.type === 'eq' && typeof next === 'string' && /^\s*(?:[–—~-]|to)\s*$/.test(next) && typeof end !== 'string' && end?.type === 'eq') {
      out.push({ group: [p, next, end] })
      i += 2
      continue
    }
    if ((p === '[' || p === '(') && typeof next !== 'string' && next?.type === 'ref') {
      let j = i + 1
      while (j < parts.length && !(typeof parts[j] === 'string' && /^[\])]/.test(parts[j] as string))) j++
      const inner = parts.slice(i + 1, j)
      if (j < parts.length && inner.filter((q) => typeof q !== 'string').length > 1) {
        out.push(p, { group: inner })
        i = j - 1
        continue
      }
    }
    out.push(p)
  }
  return out
}

// 저자·연도 인용: '(Ohayon and Soize, 1998; Pierce, 1989)', 'Soize (2005a)', 'Durand et al. (2004, 2005b)', 번역의 'Durand 등(2004)'.
// 열쇠는 첫 저자의 성과 연도('soize2005a'). 참고문헌 목록의 같은 열쇠로 잇는다(목록에 없으면 글자 그대로 보인다)
const AY_L = "A-Za-zÀ-ÖØ-öø-ÿĀ-ž'’\\-‐‑" // 성에 쓰는 로마자(악센트 포함). 한글 조사('Ohayon과')가 붙지 않게
// 성 앞의 소문자 낱말('Le Bot', 'van den Nieuwenhof')도 성에 넣는다
const AY_NAME = `(?:(?:[Vv]an|[Vv]on|[Dd]e|[Dd]en|[Dd]er|[Ll]e|[Ll]a|[Dd]i|[Dd]a|[Dd]u|[Dd]os)\\s+)*[A-Z][${AY_L}]*[a-zß-öø-ÿā-ž][${AY_L}]*`
const AY_YEAR = '(?:19|20)\\d{2}[a-z]?(?![\\d])'
const AY_RE = new RegExp(`(${AY_NAME}(?:\\s+(?:and|&)\\s+${AY_NAME}|\\s*[과와]\\s+${AY_NAME}|\\s+et\\s+al\\.?|\\s*등)?)(\\s*[,;]\\s*|\\s*\\(\\s*)(${AY_YEAR}(?:\\s*,\\s*${AY_YEAR})*)`, 'gu')
/** 저자·연도 인용의 열쇠: 첫 저자의 성(앞의 소문자 낱말 'von'·'van den'과 빈칸·악센트·기호를 뺀 소문자: 'Le Bot'과 'LeBot'이 같다)과 연도 */
export const authorYearKey = (name: string, year: string) =>
  name.split(/\s+(?:and|&)\s+|\s+et\s+al|\s*등|\s*[과와]\s+|,/)[0].replace(/^(?:\p{Ll}+\s+)+/u, '')
    .normalize('NFD').replace(/[^\p{L}]/gu, '').toLowerCase() + year.toLowerCase()
// 목록의 여러 낱말 성('Dadras Eslamlou', 'Van den Nieuwenhof', 'Caviedes-Nozal')은 끝 낱말로도 찾게 한다:
// 본문은 '(Eslamlou and …'(앞 낱말이 이름처럼 떨어짐), 'van den Nieuwenhof', 줄바꿈 뒤 'Caviedes- Nozal'처럼 적기도 한다
const lastNameKey = (name: string, year: string) => authorYearKey(name.split(/[\s\-‐‑]+/).filter(Boolean).pop() || '', year)
// 참고문헌 목록 항목의 시작: '성, 이름 머리글자. … (연도)' 또는 '…, 연도.'(문단 맨 앞이나, 앞 항목이 끝난 뒤)
const AY_ENTRY = /(?:^|(?<=[.”)]\s+))([A-Z][^,().\d]{0,40}?|(?:[Vv]an|[Dd]e|[Ll]e|[Vv]on)\s[^,().\d]{1,40}?),\s+(?:[A-Z][a-z]?\.[\s\-‐]?)+[^()]*?(?:\(((?:19|20)\d{2}[a-z]?)\)|,\s*((?:19|20)\d{2}[a-z]?)\.)/gu

function splitAuthorYear(text: string): (string | RefPart)[] {
  if (!/(?:19|20)\d{2}/.test(text)) return [text]
  const out: (string | RefPart)[] = []
  let last = 0
  for (const m of text.matchAll(AY_RE)) {
    const years = [...m[3].matchAll(new RegExp(AY_YEAR, 'g'))]
    if (!years.length) continue
    out.push(text.slice(last, m.index))
    const first = authorYearKey(m[1], years[0][0])
    out.push({ text: m[1], type: 'ref', key: first }, m[2])
    let p = 0
    for (const y of years) {
      if (y.index! > p) out.push(m[3].slice(p, y.index))
      out.push({ text: y[0], type: 'ref', key: authorYearKey(m[1], y[0]) })
      p = y.index! + y[0].length
    }
    if (p < m[3].length) out.push(m[3].slice(p))
    last = m.index! + m[0].length
  }
  out.push(text.slice(last))
  return out.filter((q) => q !== '')
}

/** 괄호 없는 위첨자 숫자를 인용으로 볼지: 참고문헌이 위첨자 번호 목록인 논문에서, 위첨자 바로 앞(prev)이 문장부호나
 *  세 글자 넘는 낱말(두 글자는 of·in·by 같은 기능어만)·한글이거나 문단 맨 앞일 때만('…가정한다.⁴⁴', 'Trefftz⁵⁹', 'formulation of¹'). '10⁴'·'m²'·'x²'·'SS²'·'kHz²'는 첨자 */
export const supCite = (index: XrefIndex | null | undefined, prev: string, seg?: string | null): boolean =>
  !!index?.supCites &&
  (!seg || index.supCites.has(seg)) &&
  // 앞 글이 없으면 문단 맨 앞(번역에서 'In¹⁹⁹ …'의 In이 빠진 '¹⁹⁹에서 제안된 …'): 거듭제곱일 수 없다
  /(?:^|[.,;:)\]’”"'?!]|(?:^|[^A-Za-z])(?:of|by|to|on|as|at|or|in)|[A-Za-z]{3,}|[가-힣])\s*$/.test(prev) &&
  !/(?:^|[^A-Za-z])(?:kHz|MPa|GPa|kPa|rad)\s*$/.test(prev)

/** 화면에 링크로 보일 참조. sup: 위첨자 안의 글(괄호 안이 번호뿐이면 참고문헌 번호. 괄호 없는 위첨자 숫자는 거듭제곱일 수 있어 보지 않는다) */
export function linkParts(text: string, sup: boolean | 'cite' = false): (string | RefPart)[] {
  if (sup && /^\s*\(\s*\d+(?:\s*[,~–-]\s*\d+)*\s*\)\s*$/.test(text)) return citeParts(text)
  // 'cite'(supCite가 고른 위첨자): 괄호 없는 번호만('⁴⁴', '⁴⁷,⁴⁸', '⁶⁷⁻⁷¹')도 참고문헌 번호
  if (sup === 'cite' && /^\s*[1-9]\d*(?:\s*[,–-]\s*[1-9]\d*)*\s*$/.test(text)) return citeParts(text)
  // 저자·연도 인용을 먼저 뗀다(그러지 않으면 'Soize (2000)'의 '(2000)'을 식 번호로 본다)
  return splitAuthorYear(text).flatMap((p) => (typeof p === 'string' ? splitRefs(p, true) : [p]))
}

/** 글을 [보통 글, 참조(번호마다 하나), 보통 글, …]로 나눈다. 'Figs. 3 and 4' → 'Figs. 3'(3) + ' and ' + '4'(4).
 *  bare: 앞말 없이 괄호 번호만 쓴 식 참조('(3)을', 'in (3)')도 찾는다(화면의 링크용. 원문 표기 되돌리기에는 쓰지 않는다) */
export function splitRefs(text: string, bare = false): (string | RefPart)[] {
  const labelled = !!text && /(Fig|Tab|Eq|Sec|§|Appendi|Algorithm|Gl|식|Ref|문헌)/i.test(text)
  const loose = (s: string) => splitCites(s).flatMap((p) => (typeof p === 'string' ? splitBare(p, text) : [p]))
  if (!labelled) return bare && text ? loose(text) : [text]
  const out: (string | RefPart)[] = []
  const re = new RegExp(LABEL_EN + '\\s*', 'gi')
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    const type = typeOfLabel(m[1])
    // 낱말로 쓴 참고문헌 번호는 화면의 링크에서만(예전 번역의 표기 되돌리기에는 쓰지 않는다)
    if (!type || (type === 'ref' && !bare)) continue
    // 한국어 '식' 뒤에는 괄호 번호나 점 붙은 번호만('식 2개'의 2는 식 번호가 아니다. '식 3.55'는 교재)
    const numRe = new RegExp('^(?:' + (m[1].endsWith('식') ? EQ_CONT : numFor(type)) + ')')
    let pos = m.index + m[0].length
    const first = numRe.exec(text.slice(pos))
    if (!first) continue
    if (m.index > last) out.push(text.slice(last, m.index))
    const head = text.slice(m.index, pos + first[0].length)
    out.push(...(type === 'eq' ? eqParts(head, first[0]) : [{ text: head, type, key: keyOf(type, first[0]) }]))
    pos += first[0].length
    // 이어지는 번호들: 복수형 표기(Figs., Eqs., Tables …)이거나 범위(3–5, 3 to 5)일 때만.
    // 식은 괄호 붙은 번호만(‘Eq. (5) and 10 samples’의 10을 식으로 보지 않도록)
    // 한국어 '식'은 복수형이 따로 없어 '식 (2)와 (3)'도 이어 본다
    const isPlural = (l: string) => /^(Figs\.|Figures|Tables|Eqs\.|Equations|Sections|Secs\.|Appendices|Algorithms|Gln\.|Gleichungen|수?식|Refs\.|References|(?:참고)?문헌)$/i.test(l)
    let plural = isPlural(m[1])
    const contNum = type === 'eq' ? EQ_CONT : numFor(type)
    const contRe = new RegExp('^(' + JOIN_EN + ')(?:' + LABEL_EN.replace('(?<![A-Za-z])', '') + '\\s*)?(' + contNum + ')')
    for (;;) {
      const c = contRe.exec(text.slice(pos))
      if (!c) break
      if (c[2]) {
        // 'Fig. 3 and Fig. 4'처럼 다시 붙은 표기는 같은 종류일 때만 이어 본다('Appendix A, Algorithm 1'은 따로)
        if (typeOfLabel(c[2]) !== type) break
        plural = isPlural(c[2])
      } else if (!plural && !/^\s*(?:–|—|-|~|to|bis)\s*$/.test(c[1])) break
      const joinLen = c[1].length
      const numText = c[c.length - 1]
      const whole = c[0]
      out.push(text.slice(pos, pos + joinLen))
      out.push(...(type === 'eq' ? eqParts(whole.slice(joinLen), numText) : [{ text: whole.slice(joinLen), type, key: keyOf(type, numText) }]))
      pos += whole.length
    }
    last = pos
    re.lastIndex = pos
  }
  if (last < text.length) out.push(text.slice(last))
  const parts = out.filter((p) => p !== '')
  return bare ? parts.flatMap((p) => (typeof p === 'string' ? loose(p) : [p])) : parts
}

// ---------------------------------------------------------------------------
// 예전 번역의 한국어 표기('그림 3', '식 (5)', '3.2절') → 원문 표기
// ---------------------------------------------------------------------------

type SrcRef = { type: XrefType; keys: string[]; nums: string[]; text: string; label: string }

const numNorm = (n: string) => n.replace(/\s+/g, '').replace(/^\(|\)$/g, '').toLowerCase()

function sourceRefs(srcPlain: string): SrcRef[] {
  const out: SrcRef[] = []
  const parts = splitRefs(srcPlain)
  let cur: SrcRef | null = null
  let join = '' // cur 바로 뒤의 이음말(and, –, ,): 같은 묶음의 번호가 이어질 때만 붙인다('Fig. 18 and Table 5'의 and는 아님)
  for (const p of parts) {
    if (typeof p === 'string') {
      if (cur && !join && new RegExp('^' + JOIN_EN + '$').test(p)) join = p
      else cur = null
      continue
    }
    const lm = new RegExp('^' + LABEL_EN + '\\s*', 'i').exec(p.text)
    const num = numNorm(lm ? p.text.slice(lm[0].length) : p.text)
    if (lm || !cur || cur.type !== p.type) {
      cur = { type: p.type, keys: [p.key], nums: [num], text: p.text, label: lm ? lm[1] : '' }
      out.push(cur)
    } else {
      cur.keys.push(p.key)
      cur.nums.push(num)
      cur.text += join + p.text
    }
    join = ''
  }
  return out
}

const SINGULAR: Record<string, string> = { 'Figs.': 'Fig.', Figures: 'Figure', Tables: 'Table', 'Eqs.': 'Eq.', Equations: 'Equation', Sections: 'Section', 'Secs.': 'Sec.', Algorithms: 'Algorithm', Appendices: 'Appendix' }
const PLURAL: Record<string, string> = { 'Fig.': 'Figs.', Figure: 'Figures', Table: 'Tables', 'Eq.': 'Eqs.', Equation: 'Equations', Section: 'Sections', 'Sec.': 'Secs.', Algorithm: 'Algorithms', Appendix: 'Appendices' }
const DEFAULT_LABEL: Record<string, string> = { fig: 'Fig.', table: 'Table', eq: 'Eq.', sec: 'Section', alg: 'Algorithm' }

// 한국어 표기. 앞에 한글·영문이 붙어 있으면(대표, 방식, 공식 등) 참조가 아니다.
type RefPattern = { type: XrefType; re: RegExp; numFirst?: boolean; appendix?: boolean }
const KO_PATTERNS: RefPattern[] = [
  { type: 'fig', re: new RegExp('(?<![가-힣A-Za-z])그림\\s*((?:' + NUM + ')(?:' + JOIN_EN + '(?:그림\\s*)?(?:' + NUM + '))*)', 'g') },
  { type: 'table', re: new RegExp('(?<![가-힣A-Za-z])표\\s*((?:\\d+|[IVX]+\\b)(?:' + JOIN_EN + '(?:표\\s*)?(?:\\d+|[IVX]+\\b))*)', 'g') },
  { type: 'eq', re: new RegExp('(?<![가-힣A-Za-z])(?:수식|식)\\s*((?:' + EQ_CONT + ')(?:' + JOIN_EN + '(?:(?:수식|식)\\s*)?(?:' + EQ_CONT + '))*)', 'g') },
  { type: 'alg', re: new RegExp('(?<![가-힣A-Za-z])알고리즘\\s*(\\d+)', 'g') },
  { type: 'sec', re: /(?<![가-힣A-Za-z0-9.])(?:제\s*)?(\d+(?:\.\d+)*)\s*절(?![가-힣])|(?<![가-힣A-Za-z0-9.])(?:제\s*)?(\d+(?:\.\d+)*)\s*절(?=[은는이가을를에의과와로도만])/g, numFirst: true },
  { type: 'sec', re: /(?<![가-힣A-Za-z])부록\s*([A-Z](?:\.\d+)*)/g, appendix: true },
]

function koKeys(type: XrefType, s: string): { keys: string[]; nums: string[]; joins: string[] } {
  const nums: string[] = []
  const joins: string[] = []
  const numRe = new RegExp(numFor(type), 'g')
  let last = 0
  let m: RegExpExecArray | null
  const cleaned = s.replace(/(그림|표|수식|식)\s*/g, '')
  while ((m = numRe.exec(cleaned))) {
    if (nums.length) joins.push(cleaned.slice(last, m.index))
    nums.push(m[0])
    last = m.index + m[0].length
  }
  return { keys: nums.map((n) => keyOf(type, n)), nums, joins }
}

const JOIN_KO_TO_EN = (j: string) => {
  const t = j.trim()
  if (t === '와' || t === '과' || t === '및') return ' and '
  if (t === ',') return ', '
  if (t === '~' || t === '–' || t === '—' || t === '-') return '–'
  return j
}

// 번역 언어별 표기(되돌릴 표기 찾기)와 그 언어의 글자(원문이 이미 그 언어인지 보는 데). 영어는 원문 표기를 그대로 쓰므로 되돌릴 것이 없다.
// shortcut: 일본어·중국어(図/表/式)는 그 언어를 더할 때(5단계) 여기에 넣는다
const REF_PATTERNS: Record<string, { pats: RefPattern[]; hint: RegExp; script: RegExp }> = {
  ko: { pats: KO_PATTERNS, hint: /(그림|표|식|절|부록|알고리즘)/, script: /[가-힣]/ },
}

/** 번역문의 그 언어 참조 표기('그림 3')를 원문(src)의 표기로 되돌린다. 원문에 같은 번호의 참조가 있을 때만 바꾼다. lang: 번역 언어 */
export function restoreRefs(ko: string, srcRich: string, lang = 'ko'): string {
  const rp = REF_PATTERNS[lang]
  // 원문이 그 언어로 쓰였으면 표기가 이미 원문 그대로다('식 (3)과 식 (4)'를 'and'로 바꾸지 않게)
  if (!ko || !rp || !rp.hint.test(ko) || rp.script.test(srcRich || '')) return ko
  const src = sourceRefs(plainOf(srcRich || ''))
  if (!src.length) return ko
  let out = ko
  for (const pat of rp.pats) {
    out = out.replace(pat.re, (whole: string, g1: string, g2: string) => {
      const numsText = g1 || g2 || ''
      if (!numsText) return whole
      const { keys, nums, joins } = koKeys(pat.type, numsText)
      if (!keys.length) return whole
      const same = src.filter((r) => r.type === pat.type)
      // 원문에 같은 번호들의 묶음이 있으면 그 표기를 그대로
      const want = nums.map(numNorm)
      const exact = same.find((r) => r.nums.length === want.length && r.nums.every((n, i) => n === want[i]))
      if (exact) return exact.text
      // 번호마다 원문에 있어야 바꾼다(없으면 다른 뜻일 수 있으니 그대로 둔다)
      if (!keys.every((k) => same.some((r) => r.keys.includes(k)))) return whole
      const style = same.find((r) => r.label)?.label || DEFAULT_LABEL[pat.type]
      const sing = SINGULAR[style] || style
      const label = keys.length > 1 ? PLURAL[sing] || sing : sing
      // 식 번호 괄호는 원문이 괄호를 쓸 때만('Equation 3.55'는 괄호 없이)
      const paren = pat.type === 'eq' && same.some((r) => r.text.includes('('))
      const fmt = (n: string) => (paren && !/^\(/.test(n) ? `(${n})` : n.replace(/\s+/g, ''))
      let txt = `${label} ${fmt(nums[0])}`
      for (let i = 1; i < nums.length; i++) txt += JOIN_KO_TO_EN(joins[i - 1] || ', ') + fmt(nums[i])
      return txt
    })
  }
  return out
}

/** 번역 묶음 전체에 restoreRefs를 적용한 새 묶음 */
export function restoreAll(items: Record<string, Translation>, structure: Structure | null, lang = 'ko'): Record<string, Translation> {
  if (!structure) return items
  const src = new Map(structure.segments.map((s) => [s.id, s.text]))
  const out: Record<string, Translation> = {}
  for (const [id, t] of Object.entries(items)) {
    const s = src.get(id)
    const ko = s ? restoreRefs(t.ko, s, lang) : t.ko
    out[id] = ko === t.ko ? t : { ...t, ko }
  }
  return out
}

// ---------------------------------------------------------------------------
// 번호 → 위치 색인
// ---------------------------------------------------------------------------

export const LABEL_START = /^(Fig(?:ure)?s?\.?|Table|Tab\.|Algorithm)\s*((?:[A-Z]\.)?\d+(?:\.\d{1,2}\b)*|[IVX]+\b)/i

const sideCache = new WeakMap<Structure, Partial<Record<'figure' | 'table', 'above' | 'below' | null>>>()
/** 이 논문에서 그림(표) 캡션이 그 블록의 위에 오나 아래에 오나: 캡션마다 같은 단에서 더 가까이(30pt 안) 붙은 같은 종류 블록이
 *  아래인지 위인지 세어 많은 쪽. 같거나 셀 것이 없으면 null(그림은 아래 캡션, 표는 위 캡션으로 본다) */
export function captionSide(st: Structure, kind: 'figure' | 'table'): 'above' | 'below' | null {
  let c = sideCache.get(st)
  if (!c) sideCache.set(st, (c = {}))
  if (c[kind] !== undefined) return c[kind]!
  const plain = new Map(st.segments.map((s) => [s.id, plainOf(s.text || '').trim()]))
  let above = 0
  let below = 0
  for (const cap of st.blocks) {
    const m = cap.kind === 'caption' && cap.seg ? LABEL_START.exec(plain.get(cap.seg) || '') : null
    if (!m || (typeOfLabel(m[1]) === 'table') !== (kind === 'table')) continue
    let up = Infinity
    let down = Infinity
    for (const b of st.blocks) {
      if (b.page !== cap.page || b.kind !== kind) continue
      if (Math.min(b.bbox[2], cap.bbox[2]) - Math.max(b.bbox[0], cap.bbox[0]) <= 0.3 * Math.min(b.bbox[2] - b.bbox[0], cap.bbox[2] - cap.bbox[0])) continue
      const d = b.bbox[1] - cap.bbox[3]
      const u = cap.bbox[1] - b.bbox[3]
      if (d >= -4) down = Math.min(down, d)
      if (u >= -4) up = Math.min(up, u)
    }
    if (Math.min(up, down) > 30) continue
    if (down < up) above++
    else if (up < down) below++
  }
  return (c[kind] = above > below ? 'above' : below > above ? 'below' : null)
}

export function buildXrefIndex(structure: Structure | null): XrefIndex {
  const maps: Record<XrefType, Map<string, XrefTarget>> = { fig: new Map(), table: new Map(), eq: new Map(), sec: new Map(), alg: new Map(), ref: new Map() }
  if (!structure) return { get: () => null, size: 0 }
  const blocks = new Map<string, Block>(structure.blocks.map((b) => [b.id, b]))
  const byPage = new Map<number, Block[]>()
  for (const b of structure.blocks) {
    if (!byPage.has(b.page)) byPage.set(b.page, [])
    byPage.get(b.page)!.push(b)
  }
  const segPlain = new Map(structure.segments.map((s) => [s.id, plainOf(s.text || '').trim()]))
  const put = (type: XrefType, key: string, t: XrefTarget) => {
    if (key && !maps[type].has(key)) maps[type].set(key, t)
  }
  const weak: [XrefType, string, XrefTarget][] = []
  const putEq = (n: string, t: XrefTarget) => {
    const k = keyOf('eq', n)
    put('eq', k, t)
    // (14a)만 있고 (14)가 없으면 (14)도 여기로
    const base = k.replace(/[a-z]$/, '')
    if (base !== k) put('eq', base, t)
  }
  // 그림: 캡션 위쪽에 붙은 그림 영역의 맨 위부터 보여 준다
  const figureTop = (cap: Block): { y: number; x: number; view?: string } => {
    // 캡션이 그림 위에 오는 논문: 캡션 자리가 그림의 맨 위(그 위는 앞 그림이다)
    if (captionSide(structure, 'figure') === 'above') return { y: cap.bbox[1], x: cap.bbox[0] }
    const ph = structure.pages[cap.page - 1]?.h || 800
    const col = (b: Block) => Math.min(b.bbox[2], cap.bbox[2]) - Math.max(b.bbox[0], cap.bbox[0]) > 0.3 * Math.min(b.bbox[2] - b.bbox[0], cap.bbox[2] - cap.bbox[0])
    const above = (byPage.get(cap.page) || []).filter((b) => b.bbox[3] <= cap.bbox[1] + 4 && b.bbox[1] >= cap.bbox[1] - 0.8 * ph && col(b))
    above.sort((a, b) => b.bbox[3] - a.bbox[3]) // 캡션에 가까운 것부터
    let top = cap.bbox[1]
    let left = cap.bbox[0]
    let view: string | undefined
    for (const b of above) {
      // 다른 그림·표의 캡션('Fig. 3.', 'Table 1')을 만나면 거기서 멈춘다(작은 그림 이름 '(a) …'은 지나간다)
      if (b.kind === 'caption' && b.seg && b.seg !== cap.seg && LABEL_START.test(segPlain.get(b.seg) || '')) break
      if (b.kind === 'figure' || b.kind === 'caption' || b.kind === 'table' || b.kind === 'code') {
        if (b.bbox[1] < top) {
          top = b.bbox[1]
          if (b.kind !== 'caption' && b.seg) view = b.seg
        }
        left = Math.min(left, b.bbox[0])
      } else if (b.bbox[3] > top - 2) continue // 그림 옆(다른 단)의 조각
      else break // 그림 위의 본문에서 멈춘다
    }
    return { y: top, x: left, view }
  }
  // 'References' 제목이 읽히지 않아 참고문헌 목록이 각주·목록으로 분류된 논문: '[3] Liu X, …'로 시작하는 각주·목록 문단이 셋 넘게 있으면
  // 그 마지막 묶음(쪽이 한 쪽 넘게 끊기지 않고 이어지는 것)의 첫 쪽부터, 그런 번호가 든 각주·목록 문단도 참고문헌으로 본다
  const listLike = (s: Structure['segments'][number]) => s.kind === 'list' || s.kind === 'footnote'
  const entryStarts = structure.segments.filter((s) => listLike(s) && /^\[\d{1,3}\]\s+[A-Z]/.test(segPlain.get(s.id) || ''))
  let refFrom = Infinity
  if (entryStarts.length >= 3) {
    refFrom = entryStarts[entryStarts.length - 1].page
    for (let i = entryStarts.length - 2; i >= 0 && entryStarts[i].page >= refFrom - 1; i--) refFrom = entryStarts[i].page
  }
  let supEntries = 0
  for (const s of structure.segments) {
    const first = blocks.get(s.blocks[0])
    if (!first) continue
    const plain = plainOf(s.text || '').trim()
    const tgt: XrefTarget = { seg: s.id, page: first.page, y: first.bbox[1], x: first.bbox[0] }
    if (s.kind === 'caption' || s.kind === 'text' || s.kind === 'heading') {
      // 캡션: 'Fig. 3.', 'Figure 1:', 'Fig. 1—', 'Table 1', 'Fig. 3 Matrix block …'(번호 뒤 대문자)는 확실한 캡션.
      // 'Fig. 1 actually stands …'처럼 소문자가 이어지면 본문일 수 있어 확실한 캡션이 없을 때만 쓴다.
      const m = /^(Fig(?:ure)?s?\.?|Table|Tab\.|Algorithm)\s*((?:[A-Z]\.)?\d+(?:\.\d+)*|[IVX]+)\b\s*([.:—–-]|$)?\s*(\S?)/i.exec(plain)
      if (m) {
        const type = typeOfLabel(m[1])!
        const punct = m[3] !== undefined
        const strong = punct || /[A-Z]/.test(m[4] || '')
        const ok = s.kind === 'caption' ? true : punct && (s.kind === 'text' ? /[.:—–-]/.test(m[3] || '') || plain.length <= 40 : true)
        if (ok) {
          const t = type === 'fig' ? { ...tgt, ...figureTop(first) } : tgt
          // 번호만 있는 캡션('Fig. A.24.'만 따로 잡힌 것)은 설명이 붙은 캡션이 없을 때만 쓴다(있으면 그 캡션의 번호가 자기 자신이 아닌 곳을 가리켜 링크로 보인다)
          const labelOnly = plain.length <= m[0].length && !m[4]
          if (strong && !labelOnly) put(type, keyOf(type, m[2]), t)
          else weak.push([type, keyOf(type, m[2]), t])
          continue
        }
      }
    }
    // 문단 첫머리에 이어 쓴 절 제목('2.3.1. Methodology …'): 목록 '1.'과 헷갈리지 않게 두 단계 이상 번호만, 같은 번호의 제목 문단이 먼저
    const runIn = s.kind === 'text' ? /^(\d+(?:\.\d+)+)\.?\s+[A-Z]/.exec(plain) : null
    if (runIn) weak.push(['sec', runIn[1], tgt])
    if (s.kind === 'heading') {
      const m = /^(?:(?:Appendix|APPENDIX)\s+([A-Z](?:\.\d+)*)|(?:§\s*)?((?:[A-Z]\.)?\d+(?:\.\d+)*)\.?\s+\S|([A-Z](?:\.\d+)+)\.?\s+\S|([A-Z])\.\s+[A-Z]|([IVX]+)\.\s+\S)/.exec(plain)
      if (m) put('sec', keyOf('sec', m[1] || m[2] || m[3] || m[4] || m[5]), tgt)
      const a = /^(Algorithm)\s*(\d+)/i.exec(plain)
      if (a) put('alg', a[2], tgt)
      continue
    }
    if (s.kind === 'formula') {
      // 식 번호: 수식 조각(<m>) 밖의 '(17)', '(5a)', '(A.1)'.
      // PDF에 따라 번호가 수식 조각 안에 붙어 들어오기도 해서('… = 𝚽𝐐(𝜔) (1)</m>') 조각 안에서는 앞뒤가 띄어진 번호만 본다
      const outside = (s.text || '').replace(/<m>[\s\S]*?<\/m>/g, ' ')
      for (const m of outside.matchAll(/\(\s*((?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?)\s*\)/g)) putEq(m[1], tgt)
      for (const m of plain.matchAll(/(?<!\S)\(\s*((?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?)\s*\)(?!\S)/g)) putEq(m[1], tgt)
    }
    // 참고문헌 목록: '[3] …', '(3) …', '3. …'. 본문 목록이 참고문헌으로 잡히기도 해서('(1) 기존 방식은 …') 같은 번호는 뒤의 것(문서 끝의 목록)을 쓴다
    if (s.kind === 'reference' || (listLike(s) && s.page >= refFrom && /(?:^|\s)\[\d{1,3}\]\s+[A-Z]/.test(plain))) {
      // 각주·목록으로 분류된 것은 대괄호 번호만('(1) …', '1. …'은 본문 목록일 수 있다)
      const m = (s.kind === 'reference' ? /^(?:\[(\d+)\]|\((\d+)\)|(\d+)\.\s)/ : /^\[(\d+)\]/).exec(plain)
      if (m) maps.ref.set(m[1] || m[2] || m[3], tgt)
      // 위첨자 번호로 시작하는 항목('<sup>1</sup> Marburg, S. …')
      const sm = s.kind === 'reference' && !m ? /^<sup>\s*([1-9]\d*)\s*<\/sup>/.exec((s.text || '').trim()) : null
      if (sm) {
        maps.ref.set(sm[1], tgt)
        supEntries++
      }
      // 단이 바뀌는 곳에서 앞 항목 끝과 한 문단으로 붙은 위첨자 번호 항목('… 2010. <sup>126</sup> Araujo, …'): 자리는 문단 안 글자 비율로 어림
      if (s.kind === 'reference') {
        const rich = s.text || ''
        const bs = s.blocks.map((id) => blocks.get(id)).filter((b): b is Block => !!b)
        const total = bs.reduce((n, b) => n + b.bbox[3] - b.bbox[1], 0)
        for (const e of rich.matchAll(/(?<=\S\s*)<sup>\s*([1-9]\d*)\s*<\/sup>\s*(?=[A-Z])/g)) {
          if (maps.ref.has(e[1])) continue
          let left = (plainOf(rich.slice(0, e.index)).length / Math.max(plain.length, 1)) * total
          let b = bs[0]
          for (b of bs) {
            if (left <= b.bbox[3] - b.bbox[1]) break
            left -= b.bbox[3] - b.bbox[1]
          }
          maps.ref.set(e[1], { seg: s.id, page: b.page, y: b.bbox[1] + Math.min(left, b.bbox[3] - b.bbox[1]), x: b.bbox[0] })
          supEntries++
        }
      }
      // 저자·연도 목록('Soize, C. (2005a). …', 'Adams, R., …, 2022. …'): 첫 저자의 성과 연도로
      // (항목 여럿이 한 문단으로 뽑힌 목록은 뒤 항목들도. 자리는 문단 안 글자 비율로 어림한다)
      if (s.kind === 'reference' && !m && !sm) {
        const bs = s.blocks.map((id) => blocks.get(id)).filter((b): b is Block => !!b)
        const total = bs.reduce((n, b) => n + b.bbox[3] - b.bbox[1], 0)
        for (const e of plain.matchAll(AY_ENTRY)) {
          let left = (e.index! / plain.length) * total
          let b = bs[0]
          for (b of bs) {
            if (left <= b.bbox[3] - b.bbox[1]) break
            left -= b.bbox[3] - b.bbox[1]
          }
          const at = e.index ? { seg: s.id, page: b.page, y: b.bbox[1] + Math.min(left, b.bbox[3] - b.bbox[1]), x: b.bbox[0] } : tgt
          put('ref', authorYearKey(e[1], e[2] || e[3]), at)
          put('ref', lastNameKey(e[1], e[2] || e[3]), at)
        }
      }
      // 항목 여럿이 한 문단으로 뽑힌 목록('[1] … 2022. [2] …', '… [CrossRef] 4. Wang, C.; …'): 뒤 항목들도 넣는다.
      // 바로 다음 번호이거나, 대괄호 번호 뒤에 저자 이름(대문자)이 올 때만(두 단이 섞여 순서가 엉킨 목록). 항목 안의 '[12]'·'21. Springer'는 아니다.
      // 앞 항목의 끝이 붙어 번호 없이 시작한 문단도 대괄호 번호로 본다. 자리는 문단 안에서 글자 비율로 어림한다(미리보기는 그 근처에서 번호로 시작하는 줄을 찾는다)
      const bracket = !m?.[3]
      const bs = s.blocks.map((id) => blocks.get(id)).filter((b): b is Block => !!b)
      const total = bs.reduce((n, b) => n + b.bbox[3] - b.bbox[1], 0)
      let prev = Number(m?.[1] || m?.[3] || -1)
      for (const e of plain.matchAll(bracket ? /(?<=\s)\[(\d+)\](?=\s+(\S))/g : /(?<=\s)(\d+)\.\s+(?=\S)/g)) {
        const n = Number(e[1])
        if (n !== prev + 1 && !(bracket && /[A-Z]/.test(e[2]) && !maps.ref.has(e[1]))) continue
        prev = n
        let left = (e.index / plain.length) * total
        let b = bs[0]
        for (b of bs) {
          if (left <= b.bbox[3] - b.bbox[1]) break
          left -= b.bbox[3] - b.bbox[1]
        }
        maps.ref.set(e[1], { seg: s.id, page: b.page, y: b.bbox[1] + Math.min(left, b.bbox[3] - b.bbox[1]), x: b.bbox[0] })
      }
    }
  }
  // 본문 문단 속에 섞여 들어간 식(수식 영역으로 나뉘지 않은 것): 수식 조각 바로 뒤의 '(1)', '(13)'.
  // 그 수식 조각의 원문 위치가 있으면 그 줄로 이동한다.
  for (const s of structure.segments) {
    if ((s.kind !== 'text' && s.kind !== 'list') || !/<m>/.test(s.text || '')) continue
    const first = blocks.get(s.blocks[0])
    if (!first) continue
    const text = s.text || ''
    const re = /<\/m>[\s.,;:]*\(\s*((?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?)\s*\)/g
    let m: RegExpExecArray | null
    while ((m = re.exec(text))) {
      const pieceIdx = (text.slice(0, m.index).match(/<m>/g) || []).length - 1
      const mb = s.mb && s.mb.length === (text.match(/<m>/g) || []).length ? s.mb[pieceIdx] : null
      putEq(m[1], mb ? { seg: s.id, page: mb[0], y: Math.max(0, mb[2] - 6), x: mb[1], y1: mb[4] } : { seg: s.id, page: first.page, y: first.bbox[1], x: first.bbox[0] })
    }
  }
  for (const [type, key, t] of weak) put(type, key, t)
  // 'Fig. 2.1'·'Fig. 2.2'로만 나뉜 그림(표): 'Fig. 2'가 따로 없으면 첫 조각으로
  for (const type of ['fig', 'table'] as const) for (const [k, t] of [...maps[type]]) put(type, /^(\d+)\.\d+$/.exec(k)?.[1] || '', t)
  // 참고문헌 여럿이 한 문단이면 항목은 다음 항목 앞까지
  const refs = [...new Set(maps.ref.values())].sort((a, b) => a.page - b.page || a.y - b.y)
  refs.forEach((r) => {
    const next = refs.find((n) => n.seg === r.seg && n.page === r.page && n.y > r.y + 1 && n.x === r.x)
    if (next) r.y1 = next.y
  })
  const size = maps.fig.size + maps.table.size + maps.eq.size + maps.sec.size + maps.alg.size + maps.ref.size
  return {
    get: (type, key) => maps[type]?.get(key) || maps[type]?.get(key.toUpperCase()) || maps[type]?.get(key.toLowerCase()) || null,
    size,
    supCites: supEntries >= 3 ? new Set(structure.segments.filter((s) => !['authors', 'title', 'meta', 'reference', 'symbols', 'index'].includes(s.kind)).map((s) => s.id)) : undefined,
  }
}
