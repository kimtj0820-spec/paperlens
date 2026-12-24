// 빠른 안내 2단계(드래그로 형광펜·질문)가 가리킬 문장 고르기.
// 차례: 1) 초록(Abstract)의 두 번째 문장(없으면 첫 문장) 2) 서론(Introduction) 첫 문단의 첫 문장.
// 화면 자리는 PdfPane.tourTarget이 잰다. 후보가 화면에 다 보이지 않으면 화면에 보이는 첫 본문 문단의 첫 문장을 쓴다.
import type { Segment } from '../shared/types'

/** 본문으로 보는 문단 종류(분석기의 FLOW_KINDS) */
export const BODY_KINDS = new Set(['text', 'list', 'abstract'])

/** 제목에서 절 번호('1.'·'IV.'·'A.')와 끝 문장 부호를 뺀 소문자 */
const bare = (t: string) =>
  t
    .replace(/^\s*(?:[IVX]+\.|[A-Z]\.|\d{1,2}(?:\.\d{1,2})*\.?)\s+/, '')
    .replace(/[\s:.—–-]+$/, '')
    .trim()
    .toLowerCase()
const ABSTRACT = /^(?:abstract|summary|초록|요약)$/
const INTRO = /^(?:introduction|서론|머리말)$/

export type TourCandidate = { seg: string; sentence: number }

/** 가리킬 후보 문단과 그 문단에서 몇 번째 문장(0부터)인지, 고를 차례대로 */
export function tourCandidates(segs: Segment[]): TourCandidate[] {
  // 제목(i) 다음의 첫 본문 문단(다음 제목 전까지)
  const after = (i: number) => {
    if (i < 0) return null
    for (let j = i + 1; j < segs.length; j++) {
      if (segs[j].kind === 'heading') return null
      if (segs[j].translatable && BODY_KINDS.has(segs[j].kind)) return segs[j]
    }
    return null
  }
  const heading = (re: RegExp) => segs.findIndex((s) => s.kind === 'heading' && re.test(bare(s.plain || s.text)))
  const out: TourCandidate[] = []
  const abs = segs.find((s) => s.kind === 'abstract' && s.translatable) || after(heading(ABSTRACT))
  if (abs) out.push({ seg: abs.id, sentence: 1 })
  const intro = after(heading(INTRO))
  if (intro) out.push({ seg: intro.id, sentence: 0 })
  return out
}
