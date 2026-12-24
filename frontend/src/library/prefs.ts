// 서재가 이 브라우저에 기억하는 것: 보던 범위, 정렬, 접은 사이드바·폴더, 보던 탭
import { SORTS, type Sort, type View } from './folders'
import { LIB_TAB_KEY } from '../chats/common'
import { IS_WEB } from '../release'
import { pref } from '../shared/theme'

/** 서재에서 보는 범위(이 브라우저에 기억) */
export const FILTER_KEY = 'pl-lib-folder'
/** 목록 정렬(이 브라우저에 기억) */
export const SORT_KEY = 'pl-lib-sort'
/** 넓은 화면에서 사이드바를 접어 둠(이 브라우저에 기억) */
export const SIDE_KEY = 'pl-lib-side'
/** 사이드바에서 접어 둔 폴더 번호들(JSON 배열, 이 브라우저에 기억) */
export const FOLD_KEY = 'pl-lib-folded'
/** 서재 화면의 오른쪽: 서재(논문 목록) 또는 여러 논문 대화(이 브라우저에 기억) */
export type Tab = 'shelf' | 'chats'

export function savedTab(): Tab {
  return pref(LIB_TAB_KEY, 'shelf') === 'chats' && !IS_WEB ? 'chats' : 'shelf'
}
export function savedFilter(): View {
  const v = pref(FILTER_KEY, '')
  if (v === 'none' || v === 'star') return v
  if (/^\d+$/.test(v)) return Number(v)
  return 'all'
}
export function savedSort(): Sort {
  const v = pref(SORT_KEY, 'opened')
  return Object.hasOwn(SORTS, v) ? (v as Sort) : 'opened'
}
