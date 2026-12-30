// Vision LLM 모드 띠의 상태를 정하는 셈(화면은 VisionNotice.tsx)
import type { Job, Paper } from '../shared/types'

/** ask: 물음, running: 진행, partial: 일부만 읽음, error: 실패(한도·로그인 등) */
export type VisionBand = 'ask' | 'running' | 'partial' | 'error' | null

/** job: 가장 새 vision 작업(실패를 '나중에'로 닫았으면 없음), open: 분석 정보 탭에서 물음 띠를 열었다 */
export function visionBand(state: Paper['vision'], job: Job | undefined, open = false): VisionBand {
  if (job?.status === 'running') return 'running'
  if (!state || state === 'done') return null
  // declined인데 실패 작업이 있으면 그 오류를 '나중에'로 닫은 것(다시 시작하면 서버가 declined를 푼다)
  if (job?.status === 'error' && state !== 'declined') return 'error'
  if (state === 'partial') return 'partial'
  return state === 'ask' || open ? 'ask' : null
}

/** 불량 쪽이 모두 'ocr'(스캔 그림의 숨은 OCR 글자: 글은 있지만 부정확)인가. why: 쪽 번호 → 까닭. 물음과 경고의 말을 고른다 */
export const onlyOcr = (why: Record<string, string> | undefined) => {
  const all = Object.values(why ?? {})
  return all.length > 0 && all.every((x) => x === 'ocr')
}

/** 물음 띠가 떠 있으면 같은 뜻의 분석 경고 띠는 번역 칸에서 숨긴다 */
export const bandHides = (band: VisionBand | undefined, code: string) => band === 'ask' && ['scanned', 'no_text', 'bad_text'].includes(code)
