// AI 패널의 탭 이름과, 패널이 받아 탭마다 그대로 넘기는 값
import type { AnswerQuote } from '../answerquote'
import type { SegLookup } from '../../shared/markdown'
import type { Job, Message, Paper, Region, Report, Selection, SettingsView, Structure, Summary, Usage } from '../../shared/types'

/** note: AI를 쓰지 않는 노트(글과 이 논문의 그림·표). multi: 여러 논문 대화(서재 대화의 근거를 눌러 열었을 때만 보인다) */
export type AiTab = 'summary' | 'chat' | 'note' | 'info' | 'multi'

/** 논문마다 질문 탭에서 쓰던 질문을 기억하는 이름(library/kept.ts) */
export const askDraft = (pid: string) => `ask-draft-${pid}`

export type Props = {
  pid: string
  tab: AiTab
  setTab: (t: AiTab) => void
  structure: Structure | null
  keyConfigured: boolean
  models: Record<string, string>
  // 요약
  summary: Summary | null
  summaryJob: Job | null
  onMakeSummary: (force: boolean) => void
  onCancelJob: (id: string) => void
  // 대화
  messages: Message[]
  streaming: boolean
  /** quote: 답에서 골라 인용한 글(답 일부를 골라 '질문하기'를 누르면) */
  pending: { sel: Selection | null; region: Region | null; quote?: AnswerQuote | null }
  clearPending: () => void
  clearQuote: () => void
  /** 보냈으면 true(지금 물을 수 없으면 false, 쓰던 질문은 남긴다) */
  onSend: (question: string) => boolean
  onStop: () => void
  onClearChat: () => void
  /** 원문 위의 질문 표시를 눌렀을 때 보여 줄 질문(대화 번호) */
  focusMsg: { id: number; nonce: number } | null
  // 정보
  /** Vision LLM 모드 상태(도는 동안에는 없음). 단추를 누르면 onVision */
  vision?: Paper['vision']
  onVision: () => void
  usage: { items: (Usage & { task: string; model: string; calls: number })[]; totalCostUsd: number } | null
  /** latest: 처음 쓴 모델 대신 지금 기본 모델로(예전 논문을 새 모델로 옮기기) */
  onReanalyze: (latest?: boolean) => void
  /** 새 논문을 분석할 모델(설정의 layout) */
  latestLayout?: SettingsView['layout']
  /** 체험판의 샘플 논문은 지울 수 없어 넘기지 않는다(관리 줄이 숨는다) */
  onClearTranslations?: () => void
  /** 레이아웃 신고(영역 막대의 '이상해요') */
  reports: Report[]
  onGoPage: (page: number) => void
  onDeleteReport: (id: number) => void
  /** '확인해 보세요' 쪽을 한 번 눌러 신고(쪽 전체) */
  onReportPage: (page: number, note: string) => void
  onCite: (seg: string, quote?: string) => void
  onOpenSettings: (tab?: string) => void
  inputRef: React.RefObject<HTMLTextAreaElement | null>
  segLookup: SegLookup
  engine: string
  onClose: () => void
  /** 여러 논문 대화(ChatRoom). 있으면 '여러 논문' 탭이 생긴다 */
  multi?: React.ReactNode
  /** 노트 탭(NoteTab) */
  notes: React.ReactNode
}
