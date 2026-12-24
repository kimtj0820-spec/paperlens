// 웹 체험판의 공개 페이지 목록(주소·언어·짝·파일 이름)은 여기 한 곳에 둔다.
// 빌드가 이 목록대로 HTML을 찍고(prerender.tsx, vite.config.ts의 publicPages), 화면과 언어 규칙(i18n)도 이것을 본다.
// 주소를 더하거나 바꾸면 서버의 PAGES(paperlens/server/main.py)와 public/sitemap.xml도 고친다(tests/test_demo.py가 견준다).
import type { Lang } from '../i18n'
import { IS_WEB } from '../release'

export const SITE = 'https://paperlens-ai.com'

export type PageName = 'home' | 'features' | 'about' | 'privacy' | 'terms'
export type PublicPage = { path: string; lang: Lang; name: PageName; file: string; /** 다른 언어의 같은 페이지 */ pair?: string }

export const PUBLIC_PAGES: PublicPage[] = [
  { path: '/', lang: 'ko', name: 'home', file: 'index.html', pair: '/en' },
  { path: '/features', lang: 'ko', name: 'features', file: 'features.html', pair: '/en/features' },
  { path: '/en', lang: 'en', name: 'home', file: 'en.html', pair: '/' },
  { path: '/en/features', lang: 'en', name: 'features', file: 'en-features.html', pair: '/features' },
  { path: '/about', lang: 'ko', name: 'about', file: 'about.html' },
  { path: '/privacy', lang: 'ko', name: 'privacy', file: 'privacy.html' },
  { path: '/terms', lang: 'ko', name: 'terms', file: 'terms.html' },
]

/** 주소(pathname)의 페이지. 목록에 없으면(/index.html 등) 첫 화면 */
export const pageOf = (pathname: string): PublicPage =>
  PUBLIC_PAGES.find((p) => p.path === pathname.replace(/(.)\/+$/, '$1')) ?? PUBLIC_PAGES[0]

/** 그 언어의 페이지(그 언어로 없으면 있는 것) */
export const pageIn = (name: PageName, lang: Lang): PublicPage =>
  PUBLIC_PAGES.find((p) => p.name === name && p.lang === lang) ?? PUBLIC_PAGES.find((p) => p.name === name)!

/** 페이지로 가는 링크 주소. 설치판(#/welcome)에는 이 페이지들이 없어 웹사이트로 보낸다 */
export const pageHref = (name: PageName, lang: Lang, anchor = ''): string => (IS_WEB ? '' : SITE) + pageIn(name, lang).path + anchor

/** 첫 화면이 아니라 앱(서재·읽기·설정·피드백)을 여는 해시. public/boot.js에도 같은 식이 있다(tests/publicpages.test.ts가 견준다) */
export const isAppHash = (hash: string): boolean => /^#\/(app|paper|settings|feedback)\b/.test(hash)
