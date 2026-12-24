// 서재의 이름과 그림: 읽음 상태, 내보내기 형식, 굵은 조각이 든 글
import { t } from '../i18n'
import { IconBook, IconBookDone, IconBookOpen } from '../shared/icons'
import type { ReadState } from '../shared/types'

/** 읽음 상태 이름(이 차례로 메뉴와 거르기에 보인다) */
const READ_KEY = { unread: 'lib.read.unread', reading: 'lib.read.reading', read: 'lib.read.read' } as const
export const readName = (k: ReadState) => t(READ_KEY[k])
export const READ_ICON = { unread: IconBook, reading: IconBookOpen, read: IconBookDone }
/** 논문의 요약을 내보내는 형식: 메뉴 이름, 글 속 이름(사전 열쇠) */
export const EXPORTS = {
  xlsx: { menu: 'lib.exp.xlsxMenu', name: 'lib.exp.xlsx' },
  md: { menu: 'lib.exp.mdMenu', name: 'lib.exp.md' },
} as const
/** 사전의 배열 글: 홀수 번째 조각을 굵게 */
export const rich = (parts: string[]) => parts.map((s, i) => (i % 2 ? <b key={i}>{s}</b> : s))
export type ExportType = keyof typeof EXPORTS
