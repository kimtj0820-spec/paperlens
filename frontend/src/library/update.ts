// 새 버전 알림을 보일지 정하는 규칙(화면 없는 함수)
import type { UpdateInfo } from '../shared/types'

export const UPDATE_SKIP_KEY = 'pl.updateSkip' // '나중에'를 누른 버전

/** 서버가 준 주소라도 GitHub 것만 링크로 쓴다 */
export const safeLink = (url: string | null) => (url?.startsWith('https://github.com/') ? url : null)

/** 앱이 도는 PC에서 연 화면인가. 다른 기기(Tailscale)에서는 주소가 다르고, 설치 파일을 받아도 소용없다 */
export const isThisPc = (hostname: string) => ['127.0.0.1', 'localhost', '[::1]'].includes(hostname)

export function showUpdate(info: UpdateInfo | null, skipped: string, hostname: string): boolean {
  return !!info?.enabled && info.newer && !!info.latest && info.latest !== skipped && !!safeLink(info.url) && isThisPc(hostname)
}
