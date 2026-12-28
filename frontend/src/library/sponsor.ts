// 후원 안내 띠를 보일지 정하는 규칙과 '답함'·'미룸' 기억(화면 없는 함수)
import { IS_WEB } from '../release'
import { setPref } from '../shared/theme'

export const SPONSOR_KEY = 'pl.sponsorAsked' // 답했으면(어느 자리든 후원 링크를 열었거나 띠를 닫음) '1'

// 앱을 새로 열 때까지 띠를 띄우지 않는다. 컴포넌트 밖에 두어 화면을 오가도, 브라우저가 저장을 거부해도 남는다
let quiet = false
const heard = new Set<() => void>()
export const sponsorQuiet = () => quiet
export function onSponsorQuiet(f: () => void) {
  heard.add(f)
  return () => void heard.delete(f)
}

export function quietSponsor() {
  quiet = true
  heard.forEach((f) => f())
}

export function answerSponsor() {
  if (IS_WEB) return // 체험판에는 띠가 없으니 방문자의 브라우저에 남기지 않는다
  setPref(SPONSOR_KEY, '1')
  quietSponsor()
}

const WEEK = 7 * 24 * 3600

/** 며칠 써 본 사람에게만: 논문 5편 이상, 첫 논문을 넣은 지 7일 넘음. addedAt과 now는 초 */
export function showSponsor({ papers, now, url, answered, web }: { papers: { addedAt: number }[]; now: number; url: string; answered: boolean; web: boolean }): boolean {
  return !web && !!url && !answered && papers.length >= 5 && now - Math.min(...papers.map((p) => p.addedAt)) > WEEK
}
