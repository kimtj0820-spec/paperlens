// 설정 창의 탭들이 함께 받는 것(Ctx)과 설정 조각 합치기
import type { Engine, Settings as SettingsData, SettingsView } from '../shared/types'

/** 설정 조각 합치기(서버 config._merge처럼 models·effort 같은 묶음은 그 안의 값만 바꾼다) */
export type Patch = { engine?: Engine; claudeCode?: { path: string }; models?: Record<string, string>; effort?: Record<string, string>; translation?: Partial<SettingsData["translation"]>; outputLanguage?: string; updateCheck?: boolean }
export function merge<T extends object>(a: T, b: Patch): T {
  const out: Record<string, any> = { ...a }
  for (const [k, v] of Object.entries(b)) out[k] = v && typeof v === 'object' && out[k] && typeof out[k] === 'object' ? { ...out[k], ...v } : v
  return out as T
}

/** 머리의 '저장 중… → ✓ 저장됨'(되돌리기는 한꺼번에 바꾼 것에만) */
export type Note = { text: string; busy?: boolean; err?: boolean; undo?: () => void; hide?: boolean }
/** 탭들이 같이 쓰는 것 */
export type Ctx = {
  view: SettingsView
  draft: SettingsData
  /** 서버 설정 저장(바로). 이어서 바꾼 것은 모아 차례로 보낸다 */
  save: (patch: Patch, opt?: { undo?: () => void; done?: string }) => void
  notify: (n: Note | null) => void
  reload: (refresh?: boolean) => Promise<SettingsView>
  onTab: (tab: string) => void
  /** 모든 데이터를 지운 뒤(뒤의 서재를 새로 읽게) */
  onWiped: () => void
}
