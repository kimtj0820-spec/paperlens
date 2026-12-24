// 읽기 화면 단축키: 작업마다 기본 키와, 사용자가 설정에서 바꾼 키(이 브라우저에 저장, 화면 밝기처럼).
// 키는 자리(KeyboardEvent.code)로 읽어 한/영 상태와 상관없이 같은 키로 동작한다.
// Ctrl+글자는 브라우저가 이미 쓰고(Ctrl+U 소스 보기, Ctrl+W 창 닫기는 막지도 못한다) 두 글자 동시는 앞 글자가 먼저 동작해서,
// 글자 하나를 기본으로 하고 같은 일의 밑줄 판만 Shift를 더한다
import { t } from '../i18n'
import { markColorName } from '../reader/marks/marks'
import { REPORTS } from '../release'
import { pref, setPref } from './theme'

/** 어느 때 쓰는 키인가. 막대가 떠 있으면 그 막대의 키를 먼저 보고, 없으면 '어디서나' 키를 본다 */
export type ScGroup = 'reader' | 'sel' | 'mark' | 'tool'
export const SC_GROUPS: ScGroup[] = ['reader', 'sel', 'mark', 'tool']
/** 묶음의 긴 이름(화면 언어로, 쓸 때마다 읽는다) */
export const scGroupLabel = (g: ScGroup) => t(`sc.g.${g}`)
/** label은 쓸 때마다 화면 언어로 읽는다(id·key만 저장·비교에 쓴다) */
export type ScAction = { id: string; group: ScGroup; readonly label: string; key: string }

const COLORS = [
  ['yellow', 'Y'],
  ['green', 'G'],
  ['blue', 'B'],
  ['pink', 'P'],
] as const

const act = (id: string, group: ScGroup, key: string, label: () => string): ScAction => ({
  id,
  group,
  key,
  get label() {
    return label()
  },
})

export const SC_ACTIONS: ScAction[] = [
  act('view-pdf', 'reader', '1', () => t('sc.viewPdf')),
  act('view-overlay', 'reader', '2', () => t('sc.viewOverlay')),
  act('view-split', 'reader', '3', () => t('sc.viewSplit')),
  act('view-text', 'reader', '4', () => t('sc.viewText')),
  act('peek', 'reader', 'O', () => t('sc.peek')),
  act('dual', 'reader', 'D', () => t('sc.dual')),
  act('ai', 'reader', 'A', () => t('sc.ai')),
  act('tab-summary', 'reader', 'S', () => t('sc.tabSummary')),
  act('tab-chat', 'reader', 'Q', () => t('sc.tabChat')),
  act('tab-note', 'reader', 'N', () => t('sc.tabNote')),
  act('tab-info', 'reader', 'I', () => t('sc.tabInfo')),
  act('toc', 'reader', 'C', () => t('sc.toc')),
  act('region', 'reader', 'R', () => t('sc.region')),
  act('memo', 'reader', 'M', () => t('sc.memo')),
  act('zoom-in', 'reader', '=', () => t('sc.zoomIn')),
  act('zoom-out', 'reader', '-', () => t('sc.zoomOut')),
  act('zoom-fit', 'reader', '0', () => t('sc.zoomFit')),
  act('back', 'reader', 'Backspace', () => t('sc.back')),
  act('sel-hl', 'sel', 'H', () => t('sc.selHl')),
  act('sel-ul', 'sel', 'U', () => t('sc.selUl')),
  ...COLORS.map(([c, k]) => act(`sel-hl-${c}`, 'sel', k, () => t('sc.selHlColor')(markColorName(c)))),
  ...COLORS.map(([c, k]) => act(`sel-ul-${c}`, 'sel', `Shift+${k}`, () => t('sc.selUlColor')(markColorName(c)))),
  act('sel-memo', 'sel', 'M', () => t('sc.selMemo')),
  act('sel-translate', 'sel', 'T', () => t('sc.selTranslate')),
  act('sel-explain', 'sel', 'E', () => t('sc.selExplain')),
  act('sel-ask', 'sel', 'Q', () => t('sc.ask')),
  ...COLORS.map(([c, k]) => act(`mark-${c}`, 'mark', k, () => t('sc.markColor')(markColorName(c)))),
  act('mark-memo', 'mark', 'M', () => t('sc.markMemo')),
  act('mark-copy', 'mark', 'Ctrl+C', () => t('sc.markCopy')),
  act('mark-delete', 'mark', 'Delete', () => t('sc.markDelete')),
  act('tool-memo', 'tool', 'M', () => t('sc.toolMemo')),
  act('tool-note', 'tool', 'N', () => t('sc.toolNote')),
  act('tool-explain', 'tool', 'E', () => t('sc.toolExplain')),
  act('tool-ask', 'tool', 'Q', () => t('sc.ask')),
  ...(REPORTS ? [act('tool-report', 'tool', 'X', () => t('sc.toolReport'))] : []),
]

/** 바꿀 수 없는 키: Esc는 닫기·바꾸기 취소, Ctrl+F는 원문 검색 */
export const SC_RESERVED = ['Escape', 'Ctrl+F']

const NAMES: Record<string, string> = {
  Minus: '-',
  Equal: '=',
  NumpadSubtract: '-',
  NumpadAdd: '=',
  BracketLeft: '[',
  BracketRight: ']',
  Semicolon: ';',
  Quote: "'",
  Comma: ',',
  Period: '.',
  Slash: '/',
  Backslash: '\\',
  Backquote: '`',
}

/** 누른 키를 'Ctrl+Alt+Shift+P' 꼴로(수식 키만 누른 것은 '') */
export function keyOf(e: Pick<KeyboardEvent, 'code' | 'ctrlKey' | 'metaKey' | 'altKey' | 'shiftKey'>): string {
  const c = e.code
  if (!c || /^(Shift|Control|Alt|Meta|OS)/.test(c)) return ''
  const k = /^Key[A-Z]$/.test(c) ? c.slice(3) : /^(Digit|Numpad)\d$/.test(c) ? c.slice(-1) : (NAMES[c] ?? c)
  return (e.ctrlKey || e.metaKey ? 'Ctrl+' : '') + (e.altKey ? 'Alt+' : '') + (e.shiftKey ? 'Shift+' : '') + k
}

/** 글을 쓰는 칸(질문·메모·노트·검색)에서는 단축키를 쓰지 않는다 */
export const isTyping = (t: EventTarget | null) => !!(t as HTMLElement | null)?.closest?.('input, textarea, select, [contenteditable]:not([contenteditable="false"])')

const PREF = 'pl.shortcuts'
let custom: Record<string, string> = (() => {
  try {
    const v = JSON.parse(pref(PREF, '{}'))
    return v && typeof v === 'object' ? v : {}
  } catch {
    return {}
  }
})()

const byId = (id: string) => SC_ACTIONS.find((a) => a.id === id)
/** 지금 쓰는 키('' = 꺼 둠) */
export const scKey = (id: string) => custom[id] ?? byId(id)?.key ?? ''
/** 단추 도움말 끝에 붙일 ' (A)' */
export const scHint = (id: string) => (scKey(id) ? ` (${scKey(id)})` : '')
export const scAction = (group: ScGroup, key: string) => (key ? SC_ACTIONS.find((a) => a.group === group && scKey(a.id) === key) : undefined)

/** 키를 바꾼다(''는 끄기, null은 기본값으로). 같은 때 쓰는 다른 작업이 그 키를 쓰고 있었으면 그쪽은 끄고 돌려준다 */
export function setScKey(id: string, key: string | null): ScAction[] {
  const a = byId(id)
  if (!a) return []
  const k = key ?? a.key
  const taken = k ? SC_ACTIONS.filter((b) => b.id !== id && b.group === a.group && scKey(b.id) === k) : []
  const next = { ...custom, [id]: k }
  for (const b of taken) next[b.id] = ''
  for (const b of SC_ACTIONS) if (next[b.id] === b.key) delete next[b.id]
  custom = next
  setPref(PREF, JSON.stringify(custom))
  return taken
}

export function resetScKeys() {
  custom = {}
  setPref(PREF, '{}')
}

/** 바꾼 키 전체(기본과 다른 것만). 설정의 '모두 기본값으로' 되돌리기에 쓴다 */
export const scCustom = () => ({ ...custom })
export function setScCustom(v: Record<string, string>) {
  custom = { ...v }
  setPref(PREF, JSON.stringify(custom))
}
