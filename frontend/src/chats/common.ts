// 여러 논문 대화의 화면 없는 도우미: 마지막에 보던 대화·탭 기억, 논문 화면 주소, 대화 모델, 논문의 짧은 이름
import { t } from '../i18n'
import { pref, setPref } from '../shared/theme'
import type { ChatPaper, Job, Paper, SettingsView } from '../shared/types'

const CHAT_KEY = 'pl-chat'
/** 서재 화면에서 보던 탭(Library가 읽고 쓴다) */
export const LIB_TAB_KEY = 'pl-lib-tab'
export type Filter = 'all' | 'none' | number
/** 대화마다 쓰던 질문을 기억하는 이름(library/kept.ts). 서재와 읽기 화면의 같은 대화가 함께 쓴다 */
export const draftKey = (id: number) => `chat-draft-${id}`
// 요약 없는 논문: 요약 대신 본문을 보낸다(chats.build_context: 다 들어가면 전부, 길이 한도를 넘으면 초록·결론 같은 중요한 절부터). 알림 글은 사전의 'mc.noSumTip'

export function savedChat(): number | null {
  const v = pref(CHAT_KEY, '')
  return /^\d+$/.test(v) ? Number(v) : null
}
export function remember(id: number | null) {
  try {
    if (id == null) localStorage.removeItem(CHAT_KEY)
    else localStorage.setItem(CHAT_KEY, String(id))
  } catch {
    /* empty */
  }
}

/** 논문 화면 주소. chat이 있으면 읽기 화면 오른쪽 AI 패널에 그 대화를 붙여 연다(#/paper/<논문>/<문단>?chat=<대화>) */
export function paperHash(pid: string, seg?: string, chat?: number | null) {
  return `#/paper/${pid}${seg ? `/${seg}` : ''}${chat ? `?chat=${chat}` : ''}`
}

/** 읽기 화면의 '크게 보기': 서재의 '여러 논문 대화' 탭에서 이 대화를 연다(Library·MultiChat이 켜질 때 읽는 값) */
/** '요약 한꺼번에 만들기'가 도는 동안 보이는 한 줄(서재와 여러 논문 대화가 같이 쓴다) */
export function batchText(b: Job) {
  // 여러 편이 함께 돌아 '몇 번째'가 아니라 끝난 수
  return t('mc.batch')(b.kind === 'summary-translate-batch', b.done, b.total) + (b.message ? `: ${b.message}` : '')
}

export function openChatInLibrary(id: number) {
  setPref(LIB_TAB_KEY, 'chats')
  setPref(CHAT_KEY, String(id))
  location.hash = '#/'
}

/** 여러 논문 대화의 모델: 질문(qa) 모델. API 키 방식으로 설정해 두었으면 Claude Code 기본값(서버 ai.multi_model과 같음) */
export function chatModel(settings: SettingsView | null) {
  if (!settings) return 'sonnet'
  return settings.settings.engine === 'api' ? settings.engineDefaults?.claude_code?.models.qa || 'sonnet' : settings.settings.models.qa || 'sonnet'
}

/** 논문 이름을 짧게(대화 위 논문 목록용): 'BERT: Pre-training …' → 'BERT' */
function shortName(title: string) {
  const t = (title || '').replace(/\s+/g, ' ').trim()
  const head = t.split(/: | - | — /)[0]
  if (head !== t && head.length >= 2 && head.length <= 30) return head
  return t.length > 34 ? t.slice(0, 32).trimEnd() + '…' : t
}

/** 근거 칩과 논문 목록의 짧은 이름: 첫 저자 성 + 연도('Cram 2023'). 같은 이름이 둘 넘으면 논문 번호 차례로 a, b('Cram 2023b').
 *  저자를 모르면(서재 줄이 아직 없음) 짧은 제목. 뺀 논문도 넣어 지어 이름이 바뀌지 않게 한다 */
export function citeNames(list: ChatPaper[], byId: Map<string, Paper>): Record<number, string> {
  const base = list.map((x): [number, string] => {
    const p = byId.get(x.id)
    const first = (p?.authors || '').split(/,|;| and | & /)[0].replace(/\s+et al\.?$/i, '').replace(/[\d*†‡]+$/, '').trim()
    const sur = first.split(/\s+/).pop() || ''
    return [x.n, sur ? `${sur} ${p?.year || ''}`.trim() : shortName(x.title)]
  })
  const out: Record<number, string> = {}
  for (const [n, b] of base) {
    const same = base.filter(([, v]) => v === b).map(([k]) => k)
    out[n] = same.length > 1 ? b + 'abcdefghijklmnopqrstuvwxyz'[same.indexOf(n) % 26] : b
  }
  return out
}
