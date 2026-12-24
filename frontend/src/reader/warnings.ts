// 분석기 경고 띠의 말. 분석기(analysis/analyze.py)는 경고를 한국어로 structure.json에 저장한다.
// 분석기를 고치면 저장된 분석이 바뀌므로, 한국어 화면은 저장된 글 그대로, 다른 언어는 code와 쪽 목록·글 속 숫자로 다시 쓴다.
// 모르는 code나 숫자를 못 찾으면 저장된 한국어 글을 그대로 보인다.
import { getLang, type Lang } from '../i18n'
import type { Warning } from '../shared/types'

type Pack = {
  pages: (ps: number[]) => string
  msgs: Record<string, (w: Warning, n: (re: RegExp) => number | null) => string | null>
  detail: Record<string, string>
}

const s = (n: number) => (n === 1 ? '' : 's')

const PACKS: Partial<Record<Lang, Pack>> = {
  en: {
    pages: (ps) => (ps.length > 12 ? `${ps.slice(0, 12).join(', ')} and ${ps.length - 12} more` : ps.join(', ')),
    msgs: {
      scanned: (w) =>
        w.pages?.length
          ? `${w.pages.length} scanned (image-only) page${s(w.pages.length)} (${PACKS.en!.pages(w.pages)}): there is no text, so translation, summary and text selection don't work. ` +
            "These pages can only be handled with 'Ask about region' (asking the AI with an image). OCR is not supported yet."
          : null,
      garbled: (w) =>
        w.pages?.length
          ? `${w.pages.length} page${s(w.pages.length)} with garbled text (${PACKS.en!.pages(w.pages)}): the PDF fonts lack character information, so some sentences may be translated wrongly. ` +
            "Use 'Ask about region' for those parts."
          : null,
      layout_fallback: (w) =>
        w.pages?.length ? `Pages read in a simple way because layout detection failed: ${PACKS.en!.pages(w.pages)}. The reading order may be off.` : null,
      tables: (_, n) => {
        const k = n(/표 (\d+)개/)
        return k === null ? null : `${k} table${s(k)}: tables are shown as images of the original and only their captions are translated. Cell-by-cell translation is not supported.`
      },
      formulas: (_, n) => {
        const blocks = n(/수식 블록 (\d+)개/)
        const inline = n(/수식·기호 (\d+)곳/)
        const parts = []
        if (blocks !== null) parts.push(`${blocks} equation block${s(blocks)} kept as images of the original`)
        if (inline !== null) parts.push(`${inline} equation${s(inline)} or symbol${s(inline)} in sentences kept as in the original (complex sub/superscripts, fractions and large operators may not be reproduced exactly)`)
        return parts.length ? `Equations: ${parts.join(', ')}.` : null
      },
      unknown_symbols: (_, n) => {
        const k = n(/약 (\d+)곳/)
        return k === null
          ? null
          : `About ${k} equation symbol${s(k)} are stored in the PDF as shapes only, without character information. The screen (Overlay and the Translation pane) shows them as images cut from the original, ` +
              "but the text sent to the AI has □ in their place. To ask what an equation with such a symbol means, use 'Ask about region' to show the AI the original image."
      },
      figures: (_, n) => {
        const k = n(/그림 (\d+)개/)
        return k === null ? null : `${k} figure${s(k)}: text inside figures is not translated. You can ask about a figure's content with 'Ask about region'.`
      },
      references: () => 'The reference list is not translated and is shown as in the original.',
      check_pages: (w) =>
        w.pages?.length ? `Please check: some pages may have been analyzed oddly (p. ${PACKS.en!.pages(w.pages)}). If something looks wrong, please report it.` : null,
      no_text: () => "No translatable text was found. The PDF may be a scan or have its text embedded as images.",
    },
    detail: {
      '어느 문단에도 안 든 글이 많음': 'much text belongs to no paragraph',
      '모델이 자신 없는 영역이 많음': 'many regions the model is unsure about',
      '식처럼 보이는 글을 번역함': 'translates text that looks like equations',
    },
  },
}

/** 경고 띠에 보일 글 */
export function warnText(w: Warning, lang: Lang = getLang()): string {
  const pack = PACKS[lang]
  const f = pack?.msgs[w.code]
  if (!f) return w.message
  const n = (re: RegExp) => {
    const m = re.exec(w.message || '')
    return m ? Number(m[1]) : null
  }
  return f(w, n) ?? w.message
}

/** check_pages의 쪽별 이유('A, B') */
export function warnDetail(d: string | undefined, lang: Lang = getLang()): string {
  const pack = PACKS[lang]
  if (!d || !pack) return d || ''
  return d
    .split(', ')
    .map((x) => pack.detail[x] ?? x)
    .join(', ')
}
