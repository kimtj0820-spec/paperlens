// 공개 웹 체험판 첫 화면 랜딩 페이지:
// PaperLens의 '고요한 열람실' 디자인 톤을 유지하면서 직관적 소개, 인터랙티브 원문↔겹쳐 보기 슬라이더,
// 1클릭 샘플 체험 / 내 PDF 1편 체험 / GitHub 무료 설치 / 개발자 후원 동선을 자연스럽게 연결한다.
import { useState } from 'react'
import { AdSlot } from './DemoCta'
import { t } from './i18n'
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

// 사전의 글 조각을 감싸는 것(i18n/ko/landing.ts의 b·c·m·x)
const B = (s: string) => <strong key={s}>{s}</strong>
const C = (s: string) => <code key={s}>{s}</code>
const M = (s: string) => <mark key={s} className="lp-pv-hl">{s}</mark>
const X = (s: string) => <span key={s} className="lp-xref active">{s}</span>

export function Landing({ hasDemoPaper, onTryUpload, onTrySample, onOpenApp, onOpenGuide }: Props) {
  const [slider, setSlider] = useState(34)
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
              <div className="lp-compare-stage">
                <div className="lp-paper-sheet">
                  {/* Base layer: Original English */}
                  <div className="lp-sheet-layer lp-sheet-en">
                    {/* 샘플 논문(KAN, arXiv:2404.19756, CC BY 4.0)의 발췌: 출처는 NOTICE */}
                    <div className="lp-sh-meta">arXiv 2024 · KAN: Kolmogorov-Arnold Networks</div>
                    <div className="lp-sh-title">KAN: Kolmogorov-Arnold Networks</div>
                    <div className="lp-sh-grid">
                      <div>
                        <h4>1. Introduction</h4>
                        <p>
                          Multi-layer perceptrons (MLPs) <span className="lp-xref">[1]</span>, also known as fully-connected feedforward neural networks, are foundational building blocks of today's deep learning models.
                        </p>
                        <p>
                          However, while MLPs place fixed activation functions on nodes ("neurons"), KANs place learnable activation functions on edges ("weights").
                        </p>
                      </div>
                      <div>
                        <div className="lp-sh-fig">
                          <div className="lp-fig-box">MLP</div>
                          <span className="lp-fig-arr">vs</span>
                          <div className="lp-fig-box">KAN</div>
                        </div>
                        <p className="lp-sh-cap">Fig. 1. MLPs vs. KANs — fixed activations on nodes vs. learnable activations on edges.</p>
                        <div className="lp-sh-eq">
                          f(x) = Σ<sub>q</sub> Φ<sub>q</sub>(Σ<sub>p</sub> φ<sub>q,p</sub>(x<sub>p</sub>)) &nbsp;&nbsp;(1)
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Clipped top layer: PaperLens Korean Overlay */}
                  {/* 아래 본문은 번역 결과의 예시라 화면 언어와 상관없이 한국어로 둔다(영어 원문 위에 영어를 얹으면 차이가 안 보인다) */}
                  <div className="lp-sheet-layer lp-sheet-ko" style={{ clipPath: `inset(0 0 0 ${slider}%)` }} aria-hidden="true">
                    <div className="lp-sh-meta">{t('lp.ov.meta')}</div>
                    <div className="lp-sh-title">KAN: Kolmogorov-Arnold Networks</div>
                    <div className="lp-sh-grid">
                      <div>
                        <h4>1. 서론</h4>
                        <p>
                          다층 퍼셉트론(MLP) <span className="lp-xref">[1]</span>은 완전 연결 순방향 신경망이라고도 불리며, 오늘날 딥러닝 모델의 기본 구성 요소다.
                        </p>
                        <p>
                          그러나 MLP는 노드("뉴런")에 고정된 활성화 함수를 두는 반면, KAN은 엣지("가중치")에 학습 가능한 활성화 함수를 둔다.
                        </p>
                      </div>
                      <div>
                        <div className="lp-sh-fig">
                          <div className="lp-fig-box">MLP</div>
                          <span className="lp-fig-arr">vs</span>
                          <div className="lp-fig-box">KAN</div>
                        </div>
                        <p className="lp-sh-cap">Fig. 1. MLP와 KAN — 노드의 고정 활성화 대 엣지의 학습 가능한 활성화.</p>
                        <div className="lp-sh-eq">
                          f(x) = Σ<sub>q</sub> Φ<sub>q</sub>(Σ<sub>p</sub> φ<sub>q,p</sub>(x<sub>p</sub>)) &nbsp;&nbsp;(1)
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Divider line */}
                  <div className="lp-slider-line" style={{ left: `${slider}%` }} aria-hidden="true">
                    <span className="lp-slider-knob">⇄</span>
                  </div>
                </div>
                <div className="lp-slider-ctrl">
                  <span>{t('lp.sl.orig')}</span>
                  <input
                    type="range"
                    min={8}
                    max={92}
                    value={slider}
                    aria-label={t('lp.sl.aria')}
                    onChange={(e) => setSlider(Number(e.target.value))}
                  />
                  <span>{t('lp.sl.overlay')}</span>
                </div>
              </div>
            ) : previewTab === 'summary' ? (
              <div className="lp-preview-split">
                <div className="lp-pv-paper">
                  <div className="lp-sh-meta">p.2 · 5. Should I Use KANs or MLPs?</div>
                  <p>{t('lp.sum.para')(M)}</p>
                </div>
                <div className="lp-pv-ai">
                  <div className="lp-pv-ai-head">{t('lp.sum.head')}</div>
                  <ul>
                    {t('lp.sum.items').map((it) => (
                      <li key={it.title}>
                        <strong>{it.title}</strong>: {it.text} <span className="lp-cite-chip">p.2</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : (
              <div className="lp-preview-hover">
                <div className="lp-pv-paper">
                  <div className="lp-sh-meta">{t('lp.hv.meta')}</div>
                  <p>{t('lp.hv.para')(X)}</p>
                  <div className="lp-pv-pop">
                    <div className="lp-pv-pop-head">
                      <span>{t('lp.hv.popHead')}</span>
                      <span className="lp-pv-pop-go">{t('lp.hv.go')}</span>
                    </div>
                    <div className="lp-sh-fig">
                      <div className="lp-fig-box">MLP</div>
                      <span className="lp-fig-arr">vs</span>
                      <div className="lp-fig-box">KAN</div>
                    </div>
                  </div>
                </div>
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
        </div>
      </footer>
    </div>
  )
}
