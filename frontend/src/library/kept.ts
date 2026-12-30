// 화면을 떠나도(논문 읽기, 여러 논문 대화) 남는 상태. 이 창에서만 기억하고 새로 고치면 지워진다.
// 떠난 화면이 시작한 일(올리기, 폴더 제안)이 끝나며 쓴 값도 다시 연 화면에 보인다
import { useSyncExternalStore } from 'react'

const vals = new Map<string, unknown>()
const subs = new Set<() => void>()
const tell = () => subs.forEach((f) => f())
const subscribe = (f: () => void) => {
  subs.add(f)
  return () => void subs.delete(f)
}

export function getKept<T>(key: string, init: T): T {
  if (!vals.has(key)) vals.set(key, init) // {} 같은 처음 값도 늘 같은 객체로(다시 그리기가 끝없이 돌지 않게)
  return vals.get(key) as T
}
export function setKept<T>(key: string, next: T | ((old: T) => T)) {
  vals.set(key, typeof next === 'function' ? (next as (old: T) => T)(vals.get(key) as T) : next)
  tell()
}
/** 모든 데이터를 지웠을 때: 지운 논문·대화의 것이 새 것에 붙지 않게 */
export function clearKept() {
  vals.clear()
  tell()
}
/** useState처럼 쓰되 key로 기억한다 */
export function useKept<T>(key: string, init: T): [T, (next: T | ((old: T) => T)) => void] {
  return [useSyncExternalStore(subscribe, () => getKept(key, init)), (next) => setKept(key, next)]
}
