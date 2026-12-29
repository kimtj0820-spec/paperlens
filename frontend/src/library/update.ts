// 새 버전 알림을 보일지 정하는 규칙(화면 없는 함수)
import type { InstallStatus, UpdateInfo } from '../shared/types'

export const UPDATE_SKIP_KEY = 'pl.updateSkip' // '나중에'를 누른 버전

/** 서버가 준 주소라도 GitHub 것만 링크로 쓴다 */
export const safeLink = (url: string | null) => (url?.startsWith('https://github.com/') ? url : null)

/** 앱이 도는 PC에서 연 화면인가. 다른 기기(Tailscale)에서는 주소가 다르고, 설치 파일을 받아도 소용없다 */
export const isThisPc = (hostname: string) => ['127.0.0.1', 'localhost', '[::1]'].includes(hostname)

/** '업데이트' 버튼을 보일지. 아니면 지금처럼 받기 링크를 보인다 */
export const canInstallHere = (info: UpdateInfo | null, hostname: string) => !!info?.newer && !!info.canInstall && isThisPc(hostname)

export const isBusy = (s: InstallStatus) => s.state === 'downloading' || s.state === 'installing'

export const installPercent = (s: InstallStatus) => (s.total > 0 ? Math.min(100, Math.floor((100 * s.done) / s.total)) : 0)

/** 받거나 설치하던 중에 'idle'이 왔으면 앱이 새로 켜진 것이다. 연결이 끊긴 동안(답 없음)에는 계속 묻는다 */
export const needsReload = (prev: InstallStatus, next: InstallStatus) => isBusy(prev) && next.state === 'idle'

export function showUpdate(info: UpdateInfo | null, skipped: string, hostname: string): boolean {
  return !!info?.enabled && info.newer && !!info.latest && info.latest !== skipped && !!safeLink(info.url) && isThisPc(hostname)
}
