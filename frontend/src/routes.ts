// 앱 해시 라우팅 및 웹 체험판 업로드 제한 순수 로직(단위 테스트와 화면이 함께 쓴다).

export type Route =
  | { name: 'landing' }
  | { name: 'library'; action?: 'upload' }
  | { name: 'paper'; id: string; seg?: string; chat?: number }

/** #/settings, #/settings/<탭>이면 탭 이름(탭 없으면 ''), 아니면 null. */
export function parseSettingsTab(hash: string): string | null {
  const m = hash.replace(/^#\/?/, '').match(/^settings(?:\/(\w*))?/)
  return m ? m[1] || '' : null
}

/** 해시 문자열을 현재 배포 모드(isWeb)에 맞춰 화면 경로로 해석한다. */
export function parseRoute(hash: string, isWeb: boolean): Route {
  const h = hash.replace(/^#\/?/, '')
  const m = h.match(/^paper\/([0-9a-zA-Z_-]+)(?:\/(s\d+))?(?:\?chat=(\d+))?/)
  if (m) return { name: 'paper', id: m[1], seg: m[2], chat: m[3] ? Number(m[3]) : undefined }
  if (h === 'welcome' || h.startsWith('welcome?')) return { name: 'landing' }
  if (h === 'app' || h.startsWith('app?')) {
    const upload = /[?&]action=upload(?:&|$)/.test(h)
    return upload ? { name: 'library', action: 'upload' } : { name: 'library' }
  }
  if (isWeb) return { name: 'landing' }
  return { name: 'library' }
}

/** 서재 기본 해시: 웹 체험판은 #/app, 로컬 설치판은 #/ */
export function libraryHash(isWeb: boolean): string {
  return isWeb ? '#/app' : '#/'
}

/** 웹 체험판 논문 수 제한 검사(로컬 모드는 무제한). */
export function demoUploadDecision(existingCount: number, addingCount: number, isWeb: boolean, limit: number): 'allow' | 'limit' | 'trim' {
  if (!isWeb) return 'allow'
  if (existingCount >= limit) return 'limit'
  if (existingCount + addingCount > limit) return 'trim'
  return 'allow'
}
