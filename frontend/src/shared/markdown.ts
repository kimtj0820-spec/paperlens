import MarkdownIt from 'markdown-it'
import katex from 'katex'
import type { Citation } from './types'
import { t } from '../i18n'

// AI 답변 렌더링: 마크다운(HTML 비허용) + KaTeX 수식 + 근거 인용 칩 + '논문 밖 정보' 구분

const md = new MarkdownIt({ html: false, linkify: false, typographer: false, breaks: false })

// 표준 규칙은 문장부호 옆의 **가 낱말에 붙으면 굵게로 안 본다('**…(FRF)**를'의 별표가 글자로 남는다).
// 한국어는 조사를 붙여 쓰므로 ** 바깥에 바로 붙은 한글은 빈칸처럼 본다
const HANGUL = /[가-힣\u3040-\u30ff\u4e00-\u9fff]/ // 한글·가나·한자(조사처럼 띄어 쓰지 않는 글자)
md.inline.State = class extends md.inline.State {
  scanDelims(start: number, canSplitWord: boolean) {
    const r = super.scanDelims(start, canSplitWord)
    if (this.src[start] !== '*' || r.length < 2) return r
    const before = this.src[start - 1] || ' '
    const after = this.src[start + r.length] || ' '
    return {
      ...r,
      can_open: r.can_open || (HANGUL.test(before) && /\S/.test(after)),
      can_close: r.can_close || (HANGUL.test(after) && /\S/.test(before)),
    }
  }
}

function renderMath(src: string, display: boolean) {
  try {
    return katex.renderToString(src, { throwOnError: false, displayMode: display, strict: 'ignore', output: 'htmlAndMathml' })
  } catch {
    return md.utils.escapeHtml(src)
  }
}

// $$...$$ 블록
md.block.ruler.before('fence', 'math_block', (state, startLine, endLine, silent) => {
  const start = state.bMarks[startLine] + state.tShift[startLine]
  const max = state.eMarks[startLine]
  if (start + 2 > max || state.src.slice(start, start + 2) !== '$$') return false
  if (silent) return true
  let firstLine = state.src.slice(start + 2, max)
  let next = startLine
  let content = ''
  let found = false
  if (firstLine.trim().endsWith('$$') && firstLine.trim().length > 2) {
    content = firstLine.trim().slice(0, -2)
    found = true
  } else {
    content = firstLine
    for (next = startLine + 1; next < endLine; next++) {
      const s = state.bMarks[next] + state.tShift[next]
      const e = state.eMarks[next]
      const line = state.src.slice(s, e)
      if (line.trim().endsWith('$$')) {
        content += '\n' + line.trim().slice(0, -2)
        found = true
        break
      }
      content += '\n' + line
    }
  }
  if (!found) return false
  state.line = next + 1
  const token = state.push('math_block', 'div', 0)
  token.content = content
  token.map = [startLine, state.line]
  return true
})

// $...$ 인라인
md.inline.ruler.after('escape', 'math_inline', (state, silent) => {
  const src = state.src
  const pos = state.pos
  if (src[pos] !== '$' || src[pos + 1] === '$') return false
  const nextCh = src[pos + 1]
  if (!nextCh || /\s/.test(nextCh)) return false
  let end = pos + 1
  while ((end = src.indexOf('$', end)) !== -1) {
    if (src[end - 1] === '\\') {
      end++
      continue
    }
    break
  }
  if (end === -1 || end === pos + 1) return false
  if (/\s/.test(src[end - 1])) return false
  if (/\d/.test(src[end + 1] || '')) return false // $5와 $10 같은 금액
  if (!silent) {
    const token = state.push('math_inline', 'span', 0)
    token.content = src.slice(pos + 1, end)
  }
  state.pos = end + 1
  return true
})

md.renderer.rules.math_inline = (tokens, idx) => renderMath(tokens[idx].content, false)
md.renderer.rules.math_block = (tokens, idx) => `<div class="math-block">${renderMath(tokens[idx].content, true)}</div>`

const OFFPAPER_RE = /^(#{2,4})\s+.*(논문\s*(외|밖)|배경\s*지식|AI\s*관찰|beyond the paper|AI observations)/i

const esc = md.utils.escapeHtml

export type SegLookup = (seg: string) => { page: number; text: string } | null
/** 여러 논문 대화의 근거: 대화 안의 논문 번호와 문단 → 쪽, 글, 논문 제목, 열 주소(지운 논문이면 null), 칩에 쓸 짧은 이름('Cram 2023b') */
export type MultiLookup = (n: number, seg: string) => { page: number; text: string; title: string; href: string | null; who: string } | null

/** 여러 논문 대화의 답: 굵은 글만 있는 줄(**P1. 방법**)은 작은 제목으로, 그 줄이 문단 안에 있으면 앞뒤 줄을 따로 문단으로 뗀다.
 *  맨 위 문단만 본다(목록·인용 안의 줄과 코드 칸은 그대로) */
type Tok = ReturnType<typeof md.parse>[number]
function boldLinesToHeads(tokens: Tok[]) {
  const copy = (t: Tok, over: Partial<Tok>): Tok => Object.assign(Object.create(Object.getPrototypeOf(t)), t, over)
  const boldOnly = (l: Tok[]) => l.length >= 3 && l[0].type === 'strong_open' && l[l.length - 1].type === 'strong_close' && !l.slice(1, -1).some((t) => t.type === 'strong_open')
  const out: Tok[] = []
  for (let i = 0; i < tokens.length; i++) {
    const [o, inl, c] = [tokens[i], tokens[i + 1], tokens[i + 2]]
    if (o.type !== 'paragraph_open' || o.level !== 0 || inl?.type !== 'inline' || c?.type !== 'paragraph_close') {
      out.push(o)
      continue
    }
    // 줄마다 본다: 굵은 글만 있는 줄은 제목, 그 사이에 이어진 줄들은 (줄 바꿈째) 한 문단
    const parts: { head: boolean; toks: Tok[] }[] = []
    let body: Tok[] | null = null
    let line: Tok[] = []
    let br: Tok | null = null
    const flush = () => {
      if (boldOnly(line)) {
        parts.push({ head: true, toks: line.slice(1, -1) })
        body = null
      } else if (body) body.push(...(br ? [br] : []), ...line)
      else parts.push({ head: false, toks: (body = [...line]) })
    }
    for (const t of (inl.children || []).filter((t) => t.type !== 'text' || t.content)) {
      if (t.type !== 'softbreak' && t.type !== 'hardbreak') line.push(t)
      else {
        flush()
        br = t
        line = []
      }
    }
    flush()
    i += 2
    if (!parts.some((x) => x.head)) {
      out.push(o, inl, c)
      continue
    }
    for (const x of parts) {
      const tag = x.head ? 'h3' : 'p'
      out.push(copy(o, { tag }), copy(inl, { children: x.toks }), copy(c, { tag }))
    }
  }
  return out
}

// [[P2:s12,s15]], 쓰는 중에는 [[P1:s3, P2:s4]]처럼 형식이 덜 고쳐진 것도 받는다
const MULTI_RE = /\[\[\s*(P\s*\d+\s*:\s*s\d+(?:\s*[,，、;]\s*(?:P\s*\d+\s*:\s*)?s\d+)*)\s*\]\]/g

/** 문단 근거 하나: 's12' 또는 's12:"그 문장에서 옮긴 짧은 글"'(요약은 근거 문장까지 적는다) */
// 옮긴 글 안에는 ']'(인용 [1,2])와 따옴표(“detail”)도 온다: 닫는 따옴표는 뒤에 다음 근거나 ']]'가 오는 첫 따옴표(QUOTE_END).
// 글이 ']]'나 다음 표시의 시작을 넘지 않게 해, 덜 닫힌 표시가 뒤 표시까지 삼키지 않는다. 서버의 paperlens/segmarks.py와 같은 규칙
const QUOTE_START = '\\s*[:：]\\s*["“”]'
const QUOTE_END = `["“”]\\s*(?:[,，、;]\\s*s\\d+(?:${QUOTE_START}|\\s*(?:[,，、;]|\\]\\]|$))|\\]\\]|$)`
const QUOTE = `(?:(?!${QUOTE_END}|\\]\\]|\\[\\[\\s*s\\d+${QUOTE_START})[^\\n])*`
const SEG_ITEM = `s\\d+(?:${QUOTE_START}${QUOTE}["“”])?`
export const SEG_MARK_RE = new RegExp(`\\[\\[\\s*(${SEG_ITEM}(?:\\s*[,，、;]\\s*${SEG_ITEM})*)\\s*\\]\\]`, 'g')
/** 근거 표시 안의 [문단 번호, 옮긴 글] 목록 */
const SEG_ITEM_RE = new RegExp(`(s\\d+)(?:${QUOTE_START}(${QUOTE})["“”])?`, 'g')
export const segItems = (body: string) => [...body.matchAll(SEG_ITEM_RE)].map((m) => ({ id: m[1], quote: (m[2] || '').trim() }))

/** 마크다운 → HTML. [[c:N]](API 인용)과 [[s12,s15]]·[[s12:"…"]](문단 번호 근거), [[P2:s12]](여러 논문 대화) 표시는 쪽 번호 칩으로 바꾼다.
 *  칩에는 문단(data-seg)과 근거 문장에서 옮긴 글(data-quote)을 달아 둔다(마우스를 올리면 그 문장, 누르면 그리로 옮겨 가 칠한다) */
export function renderAnswer(markdown: string, citations: Citation[] = [], lookup?: SegLookup, multi?: MultiLookup): string {
  const byN = new Map(citations.map((c) => [c.n, c]))
  const segMarks: { id: string; quote: string }[][] = []
  const src = (markdown || '')
    .replace(/\[\[c:(\d+)\]\]/g, (_, n) => `⟦c${n}⟧`)
    .replace(SEG_MARK_RE, (_, body: string) => `⟦m${segMarks.push(segItems(body)) - 1}⟧`)
    .replace(MULTI_RE, (_, body: string) => `⟦p${body.replace(/\s+/g, '').replace(/[，、;]/g, ',')}⟧`)

  // '논문 밖 정보' 절을 따로 묶는다
  const lines = src.split('\n')
  type Part = { off: boolean; level: number; lines: string[] }
  const parts: Part[] = [{ off: false, level: 0, lines: [] }]
  for (const line of lines) {
    const h = line.match(/^(#{1,4})\s+/)
    const cur = parts[parts.length - 1]
    if (h) {
      const level = h[1].length
      if (OFFPAPER_RE.test(line)) {
        parts.push({ off: true, level, lines: [line] })
        continue
      }
      if (cur.off && level <= cur.level) {
        parts.push({ off: false, level: 0, lines: [line] })
        continue
      }
    }
    cur.lines.push(line)
  }

  let html = ''
  for (const p of parts) {
    const body = p.lines.join('\n')
    if (!body.trim()) continue
    // 여러 논문 대화는 답의 한 줄 바꿈을 그대로 두고(줄마다 근거가 붙은 목록 같은 글), 굵은 글만 있는 줄은 작은 제목으로
    const rendered = multi
      ? md.renderer.render(boldLinesToHeads(md.parse(body, {})), { ...md.options, breaks: true }, {})
      : md.render(body)
    html += p.off ? `<aside class="offpaper"><div class="offpaper-label">${t('md.offpaper')}</div>${rendered}</aside>` : rendered
  }

  return html
    .replace(/⟦c(\d+)⟧/g, (_, n) => {
      const c = byN.get(Number(n))
      if (!c) return ''
      return `<button type="button" class="cite" data-seg="${esc(c.seg)}" data-page="${c.page}" data-quote="${esc((c.quote || '').slice(0, 300))}" aria-label="${esc(t('md.citeAria')(c.page))}">p.${c.page}</button>`
    })
    .replace(/⟦m(\d+)⟧/g, (_, k: string) => {
      if (!lookup) return ''
      const seenPages = new Set<number>()
      let out = ''
      for (const { id, quote } of segMarks[Number(k)] || []) {
        const info = lookup(id)
        if (!info || seenPages.has(info.page)) continue
        seenPages.add(info.page)
        out += `<button type="button" class="cite" data-seg="${esc(id)}" data-page="${info.page}" data-quote="${esc(quote)}" aria-label="${esc(t('md.citeAria')(info.page))}">p.${info.page}</button>`
      }
      return out
    })
    .replace(/⟦p[Ps\d:,]+⟧(?:\s*⟦p[Ps\d:,]+⟧)*/g, (run: string) => {
      if (!multi) return ''
      // 이어 붙은 근거는 논문마다 칩 하나에 쪽을 모은다(논문이 처음 나온 차례, 쪽은 작은 것부터): 'Cram 2023b p.20, 22, 26'
      type Info = NonNullable<ReturnType<MultiLookup>>
      const byPaper = new Map<number, Map<number, Info>>()
      for (const [, body] of run.matchAll(/⟦p([Ps\d:,]+)⟧/g)) {
        let n = 0
        for (const item of body.split(',')) {
          const m = item.match(/^(?:P(\d+):)?(s\d+)$/)
          if (!m) continue
          if (m[1]) n = Number(m[1])
          const info = n ? multi(n, m[2]) : null
          if (!info) continue
          const pages = byPaper.get(n) || byPaper.set(n, new Map()).get(n)!
          if (!pages.has(info.page)) pages.set(info.page, info)
        }
      }
      let out = ''
      for (const [n, pages] of byPaper) {
        const first = [...pages.values()][0]
        const links = [...pages.keys()]
          .sort((a, b) => a - b)
          .map((pg, i) => {
            const info = pages.get(pg)!
            const tip = esc(`${info.title}\np.${pg}: ${info.text.slice(0, 200)}`)
            const label = (i ? '' : 'p.') + pg
            const aria = esc(t('md.whoPage')(info.who, pg))
            const page = info.href
              ? `<a class="mc-ct-p" href="${esc(info.href)}" title="${tip}" aria-label="${aria}">${label}</a>`
              : `<span class="mc-ct-p gone" title="${tip}\n${t('md.gone')}">${label}</span>`
            return (i ? '<span class="mc-ct-sep">,</span>' : '') + page
          })
          .join('')
        out += ` <span class="mc-ct" title="${esc(`P${n} · ${first.title}`)}"><span class="mc-ct-who">${esc(first.who)}</span>${links}</span>`
      }
      return out
    })
}

const PARTIAL_RE = new RegExp(`\\[\\[(?:[^\\]\\n]{0,200}|\\s*s\\d+[^\\]\\n]{0,200}${QUOTE_START}(?:(?!\\]\\]|\\[\\[)[^\\n]){0,400})\\]?$`)
/** 쓰는 중인 답의 끝에 아직 덜 온 근거 표시('[[P1:s', '[[s12:"see [3] for')는 잠시 감춘다 */
export function hidePartialMarker(md: string): string {
  return md.replace(PARTIAL_RE, '')
}

/** 도중에 끊긴 답: 받은 글을 남기고 뒤에 까닭을 붙인다. 서버가 오류로 끝난 답을 저장하는 모양과 같다 */
export const cutAnswer = (got: string, why: string) => [hidePartialMarker(got).trimEnd(), `⚠️ ${why}`].filter(Boolean).join('\n\n')
/** cutAnswer의 반대: [받은 글, 까닭] */
export function splitCut(md: string): [string, string] {
  const i = Math.max(0, md.lastIndexOf('⚠️'))
  return [md.slice(0, i).trimEnd(), md.slice(i).replace(/^⚠️\s*/, '')]
}
