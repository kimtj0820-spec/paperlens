// 화면 밝기: 밝게 / 어둡게 / 윈도우 설정 따르기. 이 브라우저에만 저장한다(논문 쪽은 언제나 흰 종이).
export type ThemePref = 'light' | 'dark' | 'system'

const KEY = 'pl.theme'

/** 이 브라우저에 기억해 둔 값. 저장소를 못 쓰면(사생활 보호 모드 등) 기본값을 쓰고 저장은 건너뛴다 */
export function pref(key: string, def: string) {
  try {
    return localStorage.getItem(key) ?? def
  } catch {
    return def
  }
}

export function setPref(key: string, v: string) {
  try {
    localStorage.setItem(key, v)
  } catch {
    /* empty */
  }
}

export function dropPref(key: string) {
  try {
    localStorage.removeItem(key)
  } catch {
    /* empty */
  }
}

export function getThemePref(): ThemePref {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : 'system'
  } catch {
    return 'system'
  }
}

/** 'system'이면 표시를 지워 CSS의 prefers-color-scheme을 따르게 한다 */
export function applyTheme(p: ThemePref) {
  const root = document.documentElement
  if (p === 'system') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', p)
}

export function setThemePref(p: ThemePref) {
  try {
    if (p === 'system') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, p)
  } catch {
    /* 저장하지 못해도 지금 화면에는 적용한다 */
  }
  applyTheme(p)
}

/** 화면에 쓰는 글꼴을 미리 읽는다. 겹쳐 보기는 글자 폭을 재서 번역을 배치하므로 글꼴이 다 온 뒤에 그려야 한다. */
export function loadFonts(timeoutMs = 2500): Promise<void> {
  const fonts = (document as any).fonts
  if (!fonts?.load) return Promise.resolve()
  const faces = ['400 16px "PL Sans"', '600 16px "PL Sans"', '700 16px "PL Sans"', '400 16px "PL Serif"', '700 16px "PL Serif"']
  const all = Promise.all(faces.map((f) => fonts.load(f, '가A1').catch(() => null))).then(() => undefined)
  return Promise.race([all, new Promise<void>((r) => setTimeout(r, timeoutMs))])
}
