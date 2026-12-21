// 공개 웹 체험판 첫 화면 랜딩 페이지:
// PaperLens의 '고요한 열람실' 디자인 톤을 유지하면서 직관적 소개, 인터랙티브 원문↔겹쳐 보기 슬라이더,
// 1클릭 샘플 체험 / 내 PDF 1편 체험 / GitHub 무료 설치 / 개발자 후원 동선을 자연스럽게 연결한다.
import { useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react'
import { AdSlot } from './DemoCta'
import { getLang, t } from './i18n'
import { LanguageSelector } from './LanguageSelector'
import {
  IconBookOpen,
  IconChat,
  IconCheck,
  IconDownload,
  IconExternal,
  IconFile,
  IconGitHub,
  IconHeart,
  IconHelp,
  IconNote,
  IconRegion,
  IconSide,
  IconSpark,
} from './icons'
import { DEMO_PAPER_LIMIT, GITHUB_RELEASES_URL, GITHUB_URL, SPONSOR_LABEL, SPONSOR_URL } from './release'
import { getThemePref, setThemePref, type ThemePref } from './theme'

type Props = {
  hasDemoPaper: boolean
  onTryUpload: () => void
  onTrySample: () => void
  onOpenApp: () => void
  onOpenGuide: () => void
}

type PreviewTab = 'overlay' | 'summary' | 'hover'

// 사전의 글 조각을 감싸는 것(i18n/ko/landing.ts의 b·c)
const B = (s: string) => <strong key={s}>{s}</strong>
const C = (s: string) => <code key={s}>{s}</code>

// 미리보기는 샘플 논문을 연 실제 앱 화면 캡처(tools/dev/landing_shots.js가 만든 public/landing/{ko,en}-*.webp, 1280×700을 1.5배로).
// 체험판 빌드에만 싣는다(vite.config.ts의 dropLandingShots)
const shot = (name: string) => `/landing/${getLang() === 'ko' ? 'ko' : 'en'}-${name}.webp`
const SHOT_W = 1920
const SHOT_H = 1050
// ② 그림 속 요약의 p.2 근거 칩, ③ 'Fig. 1' 링크와 미리보기 창 자리(그림에 대한 %, landing_shots.js가 돌려준 값)
const sumChip = () => (getLang() === 'ko' ? { x: 90.75, y: 67.76, w: 2.37, h: 2.51 } : { x: 90.75, y: 65.05, w: 2.37, h: 2.51 }) // 요약 칸 글이 말마다 달라 칩 자리도 다르다
const HOVER_LINK = { x: 20.54, y: 15.69, w: 3.57, h: 4.14 }
const HOVER_POP = { x: 20.77, y: 21.11, w: 33.28, h: 72.43 }
const at = (r: { x: number; y: number; w: number; h: number }): CSSProperties => ({ left: `${r.x}%`, top: `${r.y}%`, width: `${r.w}%`, height: `${r.h}%` })

export function Landing({ hasDemoPaper, onTryUpload, onTrySample, onOpenApp, onOpenGuide }: Props) {
  const [slider, setSlider] = useState(42)
  const [dragging, setDragging] = useState(false)
  const frameRef = useRef<HTMLDivElement>(null)
  const [sumLit, setSumLit] = useState(false)
  const [previewTab, setPreviewTab] = useState<PreviewTab>('overlay')
  const [theme, setTheme] = useState<ThemePref>(getThemePref)
  const [openFaq, setOpenFaq] = useState<number | null>(0)

  const toggleTheme = () => {
    const darkNow = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
    const next: ThemePref = darkNow ? 'light' : 'dark'
    setThemePref(next)
    setTheme(next)
  }

  const scrollTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  // ① 비교 막대: 가운데 손잡이(와 세로선)를 잡고 끌어도 옮겨진다(마우스·터치). 0~100% 끝까지
  const slideTo = (clientX: number) => {
    const r = frameRef.current?.getBoundingClientRect()
    if (r?.width) setSlider(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)))
  }
  const handle = {
    onPointerDown: (e: ReactPointerEvent<HTMLElement>) => {
      e.preventDefault()
      e.currentTarget.setPointerCapture(e.pointerId)
      setDragging(true)
      slideTo(e.clientX)
    },
    onPointerMove: (e: ReactPointerEvent<HTMLElement>) => {
      if (e.currentTarget.hasPointerCapture(e.pointerId)) slideTo(e.clientX)
    },
    onPointerUp: () => setDragging(false),
    onPointerCancel: () => setDragging(false),
  }

  return (
    <div className="landing">
      <header className="lp-nav">
        <div className="lp-nav-in">
          <button type="button" className="lp-brand" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}>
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
          </button>

          <nav className="lp-links" aria-label={t('lp.nav.aria')}>
            <button type="button" onClick={() => scrollTo('lp-features')}>
              {t('lp.nav.features')}
            </button>
            <button type="button" onClick={() => scrollTo('lp-trust')}>
              {t('lp.nav.trust')}
            </button>
            <button type="button" onClick={() => scrollTo('lp-compare')}>
              {t('lp.nav.compare')}
            </button>
            {SPONSOR_URL && (
              <button type="button" onClick={() => scrollTo('lp-sponsor')}>
                {t('lp.nav.sponsor')}
              </button>
            )}
          </nav>

          <div className="lp-nav-acts">
            <LanguageSelector />
            <button type="button" className="btn small ghost lp-hide-sm" onClick={toggleTheme} title={t('lp.themeTitle')}>
              {t('lp.theme')}
            </button>
            <a className="btn small ghost lp-hide-sm" href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
              <IconGitHub />
              <span>GitHub</span>
            </a>
            {hasDemoPaper ? (
              <button type="button" className="btn small primary" onClick={onOpenApp}>
                {t('lp.openApp')}
              </button>
            ) : (
              <button type="button" className="btn small primary" onClick={onTrySample}>
                <IconSpark />
                <span>{t('lp.tryFree')}</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="lp-main">
        {/* Section 1: Hero + Interactive Before/After Showcase */}
        <section className="lp-hero">
          <div className="lp-hero-copy">
            <div className="lp-eyebrow">
              <IconSpark />
              <span>{t('lp.eyebrow')}</span>
            </div>
            <h1>
              {t('lp.h1a')}
              <br />
              {t('lp.h1b')}
            </h1>
            <p className="lp-lead">{t('lp.lead')(B)}</p>
            <div className="lp-hero-ctas">
              <button type="button" className="btn primary lp-cta-lg" onClick={onTrySample}>
                <IconSpark />
                <span>{t('lp.cta.sample')}</span>
              </button>
              <button type="button" className="btn lp-cta-lg" onClick={onTryUpload}>
                <IconFile />
                <span>{t('lp.cta.upload')(DEMO_PAPER_LIMIT)}</span>
              </button>
            </div>
            <div className="lp-hero-sub">
              <a href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
                <IconDownload /> {t('lp.getInstall')} <IconExternal />
              </a>
              <span className="lp-dot" aria-hidden="true">·</span>
              <button type="button" className="link-btn" onClick={onOpenGuide}>
                <IconHelp /> {t('lp.guide')}
              </button>
            </div>
          </div>

          {/* Interactive Preview Window */}
          <div className="lp-showcase" aria-label={t('lp.sc.aria')}>
            <div className="lp-sc-bar">
              <div className="lp-sc-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <div className="lp-sc-tabs" role="tablist" aria-label={t('lp.sc.tabsAria')}>
                <button type="button" role="tab" aria-selected={previewTab === 'overlay'} className={previewTab === 'overlay' ? 'on' : ''} onClick={() => setPreviewTab('overlay')}>
                  {t('lp.sc.tab1')}
                </button>
                <button type="button" role="tab" aria-selected={previewTab === 'summary'} className={previewTab === 'summary' ? 'on' : ''} onClick={() => setPreviewTab('summary')}>
                  {t('lp.sc.tab2')}
                </button>
                <button type="button" role="tab" aria-selected={previewTab === 'hover'} className={previewTab === 'hover' ? 'on' : ''} onClick={() => setPreviewTab('hover')}>
                  {t('lp.sc.tab3')}
                </button>
              </div>
              <button type="button" className="btn small primary lp-sc-try" onClick={onTrySample}>
                {t('lp.sc.try')}
              </button>
            </div>

            {previewTab === 'overlay' ? (
              <div className={'lp-compare-stage' + (dragging ? ' dragging' : '')}>
                {/* 같은 자리에서 찍은 원문(아래)과 겹쳐 보기(위, 막대 오른쪽만 보임) */}
                <div className="lp-shot-frame" ref={frameRef}>
                  <img className="lp-shot" src={shot('orig')} width={SHOT_W} height={SHOT_H} alt={t('lp.shot.orig')} draggable={false} />
                  <img
                    className="lp-shot lp-shot-top"
                    src={shot('overlay')}
                    width={SHOT_W}
                    height={SHOT_H}
                    alt=""
                    aria-hidden="true"
                    draggable={false}
                    style={{ clipPath: `inset(0 0 0 ${slider}%)` }}
                  />
                  <div className="lp-slider-line" style={{ left: `${slider}%` }} aria-hidden="true" {...handle} />
                  {/* 손잡이는 끝(0·100%)에서도 다 보이게 안쪽에 머문다(세로선은 끝까지 간다) */}
                  <span
                    className="lp-slider-knob"
                    style={{ left: `clamp(17px, ${slider}%, calc(100% - 17px))` }}
                    title={t('lp.sl.handle')}
                    aria-hidden="true"
                    {...handle}
                  >
                    ⇄
                  </span>
                </div>
                <div className="lp-slider-ctrl">
                  <span>{t('lp.sl.orig')}</span>
                  <input type="range" min={0} max={100} step="any" value={slider} aria-label={t('lp.sl.aria')} onChange={(e) => setSlider(Number(e.target.value))} />
                  <span>{t('lp.sl.overlay')}</span>
                </div>
              </div>
            ) : previewTab === 'summary' ? (
              <div className="lp-shot-stage">
                {/* 커서가 요약의 p.2 칩을 눌러 근거 문장이 노랗게 칠해지는 짧은 반복(누르기 전·뒤 캡처를 겹쳐 바꾼다).
                    마우스를 올리면 멈추고, 칩을 직접 누르면 칠해진다 */}
                <div
                  className={'lp-shot-frame lp-sm' + (sumLit ? ' lit' : '')}
                  style={{ '--ex': `${sumChip().x + sumChip().w * 0.5}%`, '--ey': `${sumChip().y + sumChip().h * 0.55}%` } as CSSProperties}
                  onMouseLeave={() => setSumLit(false)}
                >
                  <img className="lp-shot" src={shot('summary-before')} width={SHOT_W} height={SHOT_H} alt={t('lp.shot.summary')} draggable={false} />
                  <img className="lp-shot lp-shot-top lp-sm-after" src={shot('summary')} alt="" aria-hidden="true" draggable={false} />
                  <span className="lp-sm-hit" style={at(sumChip())} onClick={() => setSumLit(true)} />
                  <span className="lp-sm-chip" style={at(sumChip())} />
                  <svg className="lp-sm-cursor" width="18" height="24" viewBox="0 0 18 24" aria-hidden="true">
                    <path d="M1.5 1.5v18.2l4.6-4.4 3.1 7 3.3-1.5-3.1-6.8h6.3z" fill="#fff" stroke="#111" strokeWidth="1.6" strokeLinejoin="round" />
                  </svg>
                </div>
                <p className="lp-shot-cap">{t('lp.sum.head')}</p>
              </div>
            ) : (
              <div className="lp-shot-stage">
                {/* 커서가 Fig. 1로 가서 미리보기 창이 뜨는 짧은 반복. 마우스를 올리면 멈추고, Fig. 1에 올렸을 때만 창이 뜬다 */}
                <div
                  className="lp-shot-frame lp-hv"
                  style={
                    {
                      '--ex': `${HOVER_LINK.x + HOVER_LINK.w * 0.55}%`,
                      '--ey': `${HOVER_LINK.y + HOVER_LINK.h * 0.55}%`,
                    } as CSSProperties
                  }
                >
                  <img className="lp-shot" src={shot('hover')} width={SHOT_W} height={SHOT_H} alt={t('lp.shot.hover')} draggable={false} />
                  {/* 링크에서 창까지 이어진 마우스 자리(틈에서 창이 꺼지지 않게) */}
                  <span className="lp-hv-hit" style={at({ ...HOVER_LINK, y: HOVER_LINK.y - 0.8, h: HOVER_POP.y - HOVER_LINK.y + 1.2 })} />
                  <span className="lp-hv-link" style={at(HOVER_LINK)} />
                  <img className="lp-hv-pop" src={shot('pop')} alt={t('lp.shot.pop')} draggable={false} style={at(HOVER_POP)} />
                  <svg className="lp-hv-cursor" width="18" height="24" viewBox="0 0 18 24" aria-hidden="true">
                    <path d="M1.5 1.5v18.2l4.6-4.4 3.1 7 3.3-1.5-3.1-6.8h6.3z" fill="#fff" stroke="#111" strokeWidth="1.6" strokeLinejoin="round" />
                  </svg>
                </div>
                <p className="lp-shot-cap">{t('lp.hv.hint')}</p>
              </div>
            )}
          </div>
        </section>

        {/* Section 2: 4 Core Features Bento Grid */}
        <section id="lp-features" className="lp-section">
          <div className="lp-sec-head">
            <span className="lp-sec-kicker">{t('lp.f.kicker')}</span>
            <h2>{t('lp.f.h2')}</h2>
            <p>{t('lp.f.sub')}</p>
          </div>
          <div className="lp-bento">
            <article className="lp-card lp-card-wide">
              <span className="lp-card-ic"><IconSide /></span>
              <h3>{t('lp.f1.title')}</h3>
              <p>{t('lp.f1.body')(B)}</p>
            </article>
            <article className="lp-card">
              <span className="lp-card-ic"><IconNote /></span>
              <h3>{t('lp.f2.title')}</h3>
              <p>{t('lp.f2.body')(C)}</p>
            </article>
            <article className="lp-card">
              <span className="lp-card-ic"><IconRegion /></span>
              <h3>{t('lp.f3.title')}</h3>
              <p>{t('lp.f3.body')(B, C)}</p>
            </article>
            <article className="lp-card lp-card-wide">
              <span className="lp-card-ic"><IconChat /></span>
              <h3>{t('lp.f4.title')}</h3>
              <p>{t('lp.f4.body')(B, C)}</p>
            </article>
          </div>
        </section>

        {/* Section 3: Trust & Architecture Strip */}
        <section id="lp-trust" className="lp-section lp-trust">
          <div className="lp-sec-head">
            <span className="lp-sec-kicker">{t('lp.t.kicker')}</span>
            <h2>{t('lp.t.h2')}</h2>
          </div>
          <div className="lp-trust-grid">
            <div className="lp-trust-item">
              <div className="lp-trust-num">{t('lp.t1.num')}</div>
              <h3>{t('lp.t1.title')}</h3>
              <p>{t('lp.t1.body')}</p>
            </div>
            <div className="lp-trust-item">
              <div className="lp-trust-num">127.0.0.1</div>
              <h3>{t('lp.t2.title')}</h3>
              <p>{t('lp.t2.body')(C)}</p>
            </div>
            <div className="lp-trust-item">
              <div className="lp-trust-num">{t('lp.t3.num')}</div>
              <h3>{t('lp.t3.title')}</h3>
              <p>{t('lp.t3.body')(C)}</p>
            </div>
          </div>
        </section>

        {/* Slot A: Landing Mid Sponsor Banner (CLS=0, Web Mode Only) */}
        <AdSlot placement="landing-mid" className="lp-ad" />

        {/* Section 4: Web Demo vs Local Free Install Comparison */}
        <section id="lp-compare" className="lp-section">
          <div className="lp-sec-head">
            <span className="lp-sec-kicker">{t('lp.c.kicker')}</span>
            <h2>{t('lp.c.h2')}</h2>
          </div>
          <div className="lp-cmp-grid">
            <div className="lp-plan">
              <div className="lp-plan-head">
                <span className="lp-plan-badge">{t('lp.c.web.badge')}</span>
                <h3>{t('lp.c.web.title')}</h3>
                <p className="lp-plan-sub">{t('lp.c.web.sub')}</p>
              </div>
              <ul className="lp-plan-list">
                <li><IconCheck /> {t('lp.c.web.l1')}</li>
                <li><IconCheck /> <span>{t('lp.c.web.l2')(B, DEMO_PAPER_LIMIT)}</span></li>
                <li><IconCheck /> {t('lp.c.web.l3')}</li>
                <li><IconCheck /> {t('lp.c.web.l4')}</li>
              </ul>
              <div className="lp-plan-acts">
                <button type="button" className="btn" onClick={onTryUpload}>
                  <IconFile /> {t('lp.c.web.upload')(DEMO_PAPER_LIMIT)}
                </button>
                <button type="button" className="btn ghost" onClick={onTrySample}>
                  <IconSpark /> {t('lp.c.web.sample')}
                </button>
              </div>
            </div>

            <div className="lp-plan lp-plan-pro">
              <div className="lp-plan-head">
                <span className="lp-plan-badge pro">{t('lp.c.pro.badge')}</span>
                <h3>{t('lp.c.pro.title')}</h3>
                <p className="lp-plan-sub">{t('lp.c.pro.sub')}</p>
              </div>
              <ul className="lp-plan-list">
                <li><IconCheck /> <span>{t('lp.c.pro.l1')(B)}</span></li>
                <li><IconCheck /> <span>{t('lp.c.pro.l2')(B)}</span></li>
                <li><IconCheck /> {t('lp.c.pro.l3')}</li>
                <li><IconCheck /> <span>{t('lp.c.pro.l4')(B)}</span></li>
              </ul>
              <div className="lp-plan-acts">
                <a className="btn primary" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
                  <IconDownload /> {t('lp.c.pro.install')} <IconExternal />
                </a>
                <a className="btn ghost" href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
                  <IconGitHub /> {t('lp.c.pro.source')}
                </a>
              </div>
            </div>
          </div>
        </section>

        {/* Section 5: Developer Story & Sponsor */}
        <section id="lp-sponsor" className="lp-section">
          <div className="lp-sponsor-box">
            <div className="lp-sp-copy">
              <span className="lp-sec-kicker">{SPONSOR_URL ? 'Open Source & Sponsor' : 'Open Source'}</span>
              <h2>{t('lp.s.h2')}</h2>
              <p>{t(SPONSOR_URL ? 'lp.s.body' : 'lp.s.bodyNoSponsor')}</p>
            </div>
            <div className="lp-sp-acts">
              {SPONSOR_URL && (
                <a className="btn primary" href={SPONSOR_URL} target="_blank" rel="noopener noreferrer">
                  <IconHeart />
                  <span>{SPONSOR_LABEL || t('c.sponsor')}</span>
                  <IconExternal />
                </a>
              )}
              <a className={SPONSOR_URL ? 'btn' : 'btn primary'} href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
                <IconGitHub />
                <span>{t('lp.s.star')}</span>
              </a>
            </div>
          </div>
        </section>

        {/* Section 6: FAQ */}
        <section className="lp-section lp-faq">
          <div className="lp-sec-head">
            <span className="lp-sec-kicker">{t('lp.faq.kicker')}</span>
            <h2>{t('lp.faq.h2')}</h2>
          </div>
          <div className="lp-faq-list">
            {t('lp.faq.items')(DEMO_PAPER_LIMIT).map((item, i) => {
              const open = openFaq === i
              return (
                <div key={item.q} className={'lp-faq-item' + (open ? ' open' : '')}>
                  <button type="button" className="lp-faq-q" aria-expanded={open} onClick={() => setOpenFaq(open ? null : i)}>
                    <span>{item.q}</span>
                    <span className="lp-faq-ic">{open ? '−' : '+'}</span>
                  </button>
                  {open ? <p className="lp-faq-a">{item.a}</p> : null}
                </div>
              )
            })}
          </div>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-footer-in">
          <div className="lp-foot-brand">
            <IconBookOpen />
            <strong>PaperLens</strong>
            <span>{t('lp.foot.tag')}</span>
          </div>
          <div className="lp-foot-links">
            <button type="button" className="link-btn" onClick={onTrySample}>
              {t('lp.foot.sample')}
            </button>
            <button type="button" className="link-btn" onClick={onOpenApp}>
              {t('lp.foot.app')}
            </button>
            <button type="button" className="link-btn" onClick={onOpenGuide}>
              {t('lp.foot.guide')}
            </button>
            <a href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
              GitHub
            </a>
            {SPONSOR_URL && (
              <a href={SPONSOR_URL} target="_blank" rel="noopener noreferrer">
                {t('lp.foot.sponsor')}
              </a>
            )}
          </div>
          {/* 안내 페이지(InfoPage.tsx): 주소마다 따로 있는 실제 페이지 */}
          <div className="lp-foot-links lp-foot-legal">
            <a href="/about">{t('lp.foot.about')}</a>
            <a href="/privacy">{t('lp.foot.privacy')}</a>
            <a href="/terms">{t('lp.foot.terms')}</a>
          </div>
        </div>
      </footer>
    </div>
  )
}
