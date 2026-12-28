// 빌드 종류. 화면 코드는 환경 변수를 직접 읽지 않고 이 파일의 상수만 쓴다. node 시험에서는 import.meta.env가 없다
const env: Record<string, string | undefined> = (import.meta as any).env || {}

/** 웹 체험판 스위치는 이것 하나다: 빌드할 때 VITE_PL_MODE=web(서버는 PAPERLENS_MODE=demo로 켜서 짝을 맞춘다).
 *  'local'은 내 컴퓨터 설치판(기본) */
export type AppMode = 'local' | 'web'
export const APP_MODE: AppMode = env.VITE_PL_MODE === 'web' ? 'web' : 'local'
export const IS_WEB = APP_MODE === 'web'

// 연구실 배포판(tools/make_release.py가 VITE_PL_REPORTS=0으로 빌드)과 웹 체험판에서는 레이아웃 신고('이상해요'·'신고')를 뺀다.
// 신고는 내 레이아웃 모델의 정답을 고치는 데만 쓴다(tools/dev/export_reports.py)
export const REPORTS = env.VITE_PL_REPORTS !== '0' && !IS_WEB

/** 웹 체험판에서 올릴 수 있는 내 논문 수. 기준은 서버 한도(GET /api/demo의 limits.upload)이고, 이 값은 그것을 받기 전까지만 쓴다 */
export const DEMO_PAPER_LIMIT = Math.max(1, Number(env.VITE_PL_DEMO_LIMIT || '1') || 1)

/** 1클릭 즉시 체험용 오픈액세스 샘플 논문 ID(클라이언트 내장 번들, AI 비용 0원). */
export const SAMPLE_PAPER_ID = 'sample'

/** 외부 링크: 빌드 시 VITE_PL_* 환경변수로 바꿀 수 있다. GITHUB_URL은 공개 저장소(AGPL: 체험판 방문자에게 소스를 알리는 링크) */
export const GITHUB_URL = env.VITE_PL_GITHUB_URL || 'https://github.com/kimtj0820-spec/paperlens'
export const GITHUB_RELEASES_URL = env.VITE_PL_GITHUB_RELEASES_URL || `${GITHUB_URL}/releases/latest`
/** 웹사이트의 내려받기 단추가 바로 받는 파일(.github의 release.yml이 늘 같은 이름으로 올린다) */
export const WINDOWS_SETUP_URL = env.VITE_PL_WINDOWS_SETUP_URL || `${GITHUB_URL}/releases/latest/download/PaperLens-Setup.exe`
export const MAC_ZIP_URL = env.VITE_PL_MAC_ZIP_URL || `${GITHUB_URL}/releases/latest/download/PaperLens-Mac.zip`
/** 후원 주소: 한국어 화면은 리틀리, 영어 화면은 Ko-fi와 GitHub Sponsors. 모두 비면 후원 단추·안내를 모두 숨긴다(shared/SponsorLink.tsx).
 * GITHUB는 GitHub Sponsors가 승인되면 'https://github.com/sponsors/kimtj0820-spec'을 넣는다(승인 전에는 프로필로 넘어가 후원할 수 없다) */
export const SPONSOR_URL_KO = env.VITE_PL_SPONSOR_URL_KO || 'https://litt.ly/paperlens'
export const SPONSOR_URL_KOFI = env.VITE_PL_SPONSOR_URL_KOFI || 'https://ko-fi.com/paperlens'
export const SPONSOR_URL_GITHUB = env.VITE_PL_SPONSOR_URL_GITHUB || ''
export type SponsorPlace = { id: 'litt.ly' | 'kofi' | 'github'; url: string }
/** 그 언어에서 후원할 곳(주소가 있는 것만). 그 언어의 것이 없으면 다른 쪽, 모두 비면 빈 목록 */
export function sponsorsFor(lang: string, ko = SPONSOR_URL_KO, kofi = SPONSOR_URL_KOFI, github = SPONSOR_URL_GITHUB): SponsorPlace[] {
  const has = (p: SponsorPlace) => !!p.url
  const home = [{ id: 'litt.ly' as const, url: ko }].filter(has)
  const abroad = [{ id: 'kofi' as const, url: kofi }, { id: 'github' as const, url: github }].filter(has)
  const [first, second] = lang === 'ko' ? [home, abroad] : [abroad, home]
  return first.length ? first : second
}
/** 웹 체험판 안내 페이지(InfoPage.tsx)의 문의 이메일. 빌드 시 VITE_PL_CONTACT_EMAIL로 바꿀 수 있고, 빈 값이면 GitHub Issues만 보여 준다 */
export const CONTACT_EMAIL = env.VITE_PL_CONTACT_EMAIL ?? 'kimtj0820@gmail.com'

/** 광고 칸(DemoCta의 AdSlot). 웹 체험판의 소개 화면(Landing)에만 둔다. 앱 안(서재·읽기 화면·안내 창)에는 광고를 넣지 않고 설치·후원 단추만 둔다 */
export const ADS_ENABLED = IS_WEB && env.VITE_PL_ADS !== '0'
