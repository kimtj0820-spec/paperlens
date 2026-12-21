// 화면 언어. 라이브러리 없이 사전 몇 개와 t()로 한다(언어가 몇 개뿐이고 빠진 열쇠는 TS가 잡는다).
// 정한 언어는 서버 settings.json의 uiLanguage에 두고(서버 메시지·다른 기기도 같은 언어), 처음 그릴 때 깜빡이지 않게
// 이 브라우저(localStorage 'pl.lang')에도 사본을 둔다.
import { useSyncExternalStore } from 'react'
import { send } from '../api'
import { IS_WEB } from '../release'
import { pref, setPref } from '../theme'
import { en } from './en'
import { ko } from './ko'

/** 고를 수 있는 언어. 서버 쪽 목록은 paperlens/config.py의 LANGS(둘을 같이 고친다). name은 그 언어로 쓴 이름 */
export const LANGS = [
  { code: 'ko', name: '한국어' },
  { code: 'en', name: 'English' },
] as const
export type Lang = (typeof LANGS)[number]['code']
export type Dict = typeof ko

const DICTS: Record<Lang, Dict> = { ko, en }
const KEY = 'pl.lang'
const EVENT = 'pl-lang'

export const isLang = (v: unknown): v is Lang => LANGS.some((l) => l.code === v)

/** 브라우저 언어로 고른 첫 값(한국어가 아니면 영어). 화면이 아닌 곳(node 단위 시험)은 한국어: 시험의 기대값이 한국어 */
function guess(): Lang {
  if (typeof document === 'undefined') return 'ko'
  const nav = typeof navigator === 'undefined' ? '' : navigator.language || ''
  return nav.toLowerCase().startsWith('ko') ? 'ko' : 'en'
}

let current: Lang = (() => {
  const v = typeof localStorage === 'undefined' ? null : pref(KEY, '')
  return isLang(v) ? v : guess()
})()

export const getLang = (): Lang => current

/** 화면 언어를 바꾼다(저장은 save가 참일 때 서버에도). <html lang>도 맞춰 글꼴 고르기·줄바꿈이 그 언어를 따르게 한다.
 *  저장할 때는 서버가 받은 뒤에 바꾼다: AI 출력 언어가 '화면 언어와 같게'면 다시 그린 화면이 서버에서 새 언어의 번역·요약을 읽는다 */
export function setLang(l: Lang, save = true) {
  const apply = () => {
    if (l === current) return
    current = l
    setPref(KEY, l)
    applyLang()
    window.dispatchEvent(new Event(EVENT))
  }
  // 못 보내도 이 브라우저에는 적용. 웹 체험판은 서버 설정이 방문자 모두의 것이라(그 API도 막혀 있다) 이 브라우저에만
  if (save && !IS_WEB) void send('PUT', '/api/settings', { uiLanguage: l }).catch(() => {}).finally(apply)
  else apply()
}

export function applyLang() {
  document.documentElement.lang = current
}

/** 서버에 저장된 화면 언어를 따른다. 아직 안 정했으면(새 설치) 지금 값(브라우저 언어)을 저장한다 */
export function syncLang(saved: string | undefined) {
  if (isLang(saved)) setLang(saved, false)
  else if (saved === '') setLang(current)
}

// AI 출력 언어 설정값('auto'는 화면 언어를 따름). 서버 settings.json의 outputLanguage, 처음 그릴 때 쓰게 이 브라우저에도 사본
const OUT_KEY = 'pl.out'
let outSetting: string = typeof localStorage === 'undefined' ? 'auto' : pref(OUT_KEY, 'auto')

/** 서버에 저장된 출력 언어 설정을 따른다(설정을 읽거나 저장한 뒤) */
export function syncOutput(saved: string | undefined) {
  const v = isLang(saved) ? saved : 'auto'
  if (v === outSetting) return
  outSetting = v
  setPref(OUT_KEY, v)
  window.dispatchEvent(new Event(EVENT))
}

/** 지금 AI 출력 언어('auto'를 푼 것) */
export const outLang = (): Lang => (isLang(outSetting) ? outSetting : current)

/** Intl에 넘길 지역 이름 */
export const locale = () => (current === 'ko' ? 'ko-KR' : 'en-US')

/** 모든 언어의 그 열쇠 값(저장된 글이 어느 언어로 쓰였든 알아보기) */
export function everyLang<K extends keyof Dict>(key: K): Dict[K][] {
  return LANGS.map((l) => DICTS[l.code][key])
}

/** 화면 글자. 함수 값이면 그 함수를 돌려준다: t('papers.found')(n) */
export function t<K extends keyof Dict>(key: K): Dict[K] {
  return DICTS[current][key]
}

function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb)
  return () => window.removeEventListener(EVENT, cb)
}

/** 컴포넌트가 언어 바뀜에 다시 그려지게 한다 */
export function useLang(): Lang {
  return useSyncExternalStore(subscribe, getLang, getLang)
}

/** AI 출력 언어가 바뀌면 다시 그려지게 한다 */
export function useOutLang(): Lang {
  return useSyncExternalStore(subscribe, outLang, outLang)
}
