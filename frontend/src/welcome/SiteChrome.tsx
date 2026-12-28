// 공개 페이지(첫 화면·기능·피드백·안내 페이지)가 함께 쓰는 머리글과 아래 줄. 문구는 i18n/{ko,en}/site.ts.
// 페이지 사이는 진짜 <a href>다(검색 로봇과 새 탭). 설치판의 #/welcome에서는 웹사이트로 보낸다(publicPages.ts의 pageHref)
import { useEffect, useState, type ReactNode } from 'react'
import { getLang, pickLang, t } from '../i18n'
import { GITHUB_URL, IS_WEB, SAMPLE_PAPER_ID, SPONSOR_URL } from '../release'
import { libraryHash } from '../routes'
import { get } from '../shared/api'
import { IconBookOpen, IconGitHub, IconGlobe, IconSpark } from '../shared/icons'
import { LanguageSelector } from '../shared/LanguageSelector'
import { getThemePref, loadFonts, setThemePref, type ThemePref } from '../shared/theme'
import type { Paper } from '../shared/types'
import { pageHref, pageIn, type PageName } from './publicPages'

const NEW_TAB = { target: '_blank', rel: 'noopener noreferrer' }

/** 다른 공개 페이지로 가는 링크. anchor는 그 페이지의 자리(#install 등) */
export function PageLink({ to, anchor, className, current, children }: { to: PageName; anchor?: string; className?: string; current?: boolean; children: ReactNode }) {
  return (
    <a className={className} href={pageHref(to, getLang(), anchor)} aria-current={current ? 'page' : undefined} {...(IS_WEB ? {} : NEW_TAB)}>
      {children}
    </a>
  )
}

/** 다른 언어의 같은 페이지로(짝이 없으면 그 언어의 첫 화면으로). 누르면 고른 언어로 저장한다: boot.js가 다음에도 그 주소로 보낸다 */
function LangLink({ page }: { page: PageName }) {
  const other = getLang() === 'ko' ? 'en' : 'ko'
  return (
    <a
      className="lang-sel"
      href={pageIn(page, getLang()).pair ?? pageIn('home', other).path}
      hrefLang={other}
      lang={other}
      onClick={() => pickLang(other)}
      onAuxClick={(e) => e.button === 1 && pickLang(other)}
    >
      <IconGlobe />
      <span className="lang-sel-name">{other === 'ko' ? '한국어' : 'English'}</span>
    </a>
  )
}

export function SiteChrome({ page, className, children }: { page: PageName; className?: string; children: ReactNode }) {
  const [theme, setTheme] = useState<ThemePref>(getThemePref)
  const [hasDemoPaper, setHasDemoPaper] = useState(false)
  useEffect(() => {
    if (!IS_WEB) return
    // 찍어 둔 HTML을 다시 그리거나 글꼴이 늦게 오면 브라우저가 맞춰 둔 자리(/#install 등)가 밀린다: 다시 맞춘다(그사이 스크롤했으면 그대로).
    // 앱 해시(#/…)에는 그런 id가 없다
    const el = document.getElementById(window.location.hash.slice(1))
    if (el) {
      el.scrollIntoView()
      const y = window.scrollY
      void loadFonts().then(() => window.scrollY === y && el.scrollIntoView())
    }
    get<{ papers: Paper[] }>('/api/papers')
      .then((r) => setHasDemoPaper((r.papers?.length || 0) > 0))
      .catch(() => {})
  }, [])

  const toggleTheme = () => {
    const darkNow = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
    const next: ThemePref = darkNow ? 'light' : 'dark'
    setThemePref(next)
    setTheme(next)
  }

  const home = IS_WEB ? pageHref('home', getLang()) : ''
  return (
    <div className={'landing' + (className ? ' ' + className : '')}>
      <header className="lp-nav">
        <div className="lp-nav-in">
          <a
            className="lp-brand"
            href={home || '#/welcome'}
            onClick={(e) => {
              if (page !== 'home' || e.ctrlKey || e.metaKey || e.shiftKey) return
              e.preventDefault()
              window.scrollTo({ top: 0, behavior: 'smooth' })
            }}
          >
            <span className="lp-brand-mark" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 256 256">
                <path d="M56 26H134L180 72V186a26 26 0 0 1-26 26H56a26 26 0 0 1-26-26V52a26 26 0 0 1 26-26z" fill="#FFFFFF" stroke="#9EA8D2" strokeWidth="12" strokeLinejoin="round" />
                <path d="M134 26L180 72H144a10 10 0 0 1-10-10z" fill="#DCE3F6" stroke="#9EA8D2" strokeWidth="12" strokeLinejoin="round" />
                <rect x="60" y="62" width="82" height="20" rx="10" fill="#2F6FE0" />
                <rect x="60" y="100" width="92" height="16" rx="8" fill="#BFC5D6" />
                <rect x="60" y="128" width="58" height="16" rx="8" fill="#FFC23D" />
                <line x1="192" y1="194" x2="224" y2="226" stroke="var(--logo-handle)" strokeWidth="30" strokeLinecap="round" />
                <circle cx="156" cy="158" r="50" fill="#D2E6FF" stroke="var(--logo-ring)" strokeWidth="26" />
                <path d="M226 76Q232.72 93.28 250 100Q232.72 106.72 226 124Q219.28 106.72 202 100Q219.28 93.28 226 76z" fill="#FFC23D" />
              </svg>
            </span>
            <span className="lp-brand-name">PaperLens</span>
            <span className="lp-brand-pill">Open Source</span>
          </a>

          <nav className="lp-links" aria-label={t('st.navAria')}>
            <PageLink to="features" current={page === 'features'}>
              {t('st.features')}
            </PageLink>
            <PageLink to="home" anchor="#install">
              {t('st.install')}
            </PageLink>
            <PageLink to="home" anchor="#compare">
              {t('st.compare')}
            </PageLink>
            <PageLink to="home" anchor="#faq">
              {t('st.faq')}
            </PageLink>
            <PageLink to="feedback" current={page === 'feedback'}>
              {t('st.feedback')}
            </PageLink>
          </nav>

          <div className="lp-nav-acts">
            {IS_WEB ? <LangLink page={page} /> : <LanguageSelector />}
            <button type="button" className="btn small ghost lp-hide-sm" onClick={toggleTheme} title={t('st.themeTitle')}>
              {t('st.theme')}
            </button>
            <a className="btn small ghost lp-hide-sm" href={GITHUB_URL} {...NEW_TAB}>
              <IconGitHub />
              <span>GitHub</span>
            </a>
            <a className="btn small primary" href={home + (hasDemoPaper ? libraryHash(IS_WEB) : `#/paper/${SAMPLE_PAPER_ID}`)}>
              {hasDemoPaper ? null : <IconSpark />}
              <span>{t(hasDemoPaper ? 'st.openApp' : 'st.try')}</span>
            </a>
          </div>
        </div>
      </header>

      {children}

      <footer className="lp-footer">
        <div className="lp-footer-in">
          <div className="lp-foot-brand">
            <IconBookOpen />
            <strong>PaperLens</strong>
            <span>{t('st.tag')}</span>
          </div>
          <div className="lp-foot-links">
            <PageLink to="features">{t('st.features')}</PageLink>
            <PageLink to="home" anchor="#install">
              {t('st.install')}
            </PageLink>
            <PageLink to="feedback">{t('st.feedback')}</PageLink>
            <PageLink to="about">{t('st.about')}</PageLink>
            <PageLink to="privacy">{t('st.privacy')}</PageLink>
            <PageLink to="terms">{t('st.terms')}</PageLink>
            <a href={GITHUB_URL} {...NEW_TAB}>
              GitHub
            </a>
            {SPONSOR_URL && (
              <a href={SPONSOR_URL} {...NEW_TAB}>
                {t('st.sponsor')}
              </a>
            )}
          </div>
        </div>
      </footer>
    </div>
  )
}
