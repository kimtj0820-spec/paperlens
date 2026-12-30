// 설정의 모델·사용량 탭에 나오는 AI 작업의 차례와 이름
import { t } from '../i18n'

/** 모델을 고르는 작업(이름은 set.task.<key>, 설명은 set.taskHint.<key>) */
export const TASKS = ['translate', 'summary', 'qa'] as const
/** 사용량 표의 작업 차례(이름은 set.task.<key>). 폴더 제안·핵심 방법 이름은 늘 haiku, 밑줄 짝 찾기는 늘 sonnet, 여러 논문 대화는 질문 모델.
 *  용어집은 2026-11-08에 뺀 기능이지만 그 전의 사용량 기록에 남아 있다 */
export const TASK_ORDER = ['translate', 'summary', 'qa', 'chat', 'folder', 'method', 'pair', 'vision', 'glossary'] as const
type TaskName = (typeof TASK_ORDER)[number]
export const taskName = (k: TaskName) => t(`set.task.${k}`)
