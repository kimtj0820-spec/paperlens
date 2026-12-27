// 공개 웹 체험판 첫 화면 랜딩 페이지:
// PaperLens의 '고요한 열람실' 디자인 톤을 유지하면서 직관적 소개, 인터랙티브 원문↔겹쳐 보기 슬라이더,
// 1클릭 샘플 체험 / 내 PDF 1편 체험 / 설치 안내 / 개발자 후원 동선을 자연스럽게 연결한다. 구역 차례는 docs/private/web-landing.md.
import { useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react'
import { AdSlot } from './DemoCta'
import { getLang, t } from '../i18n'
import {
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
} from '../shared/icons'
import { DEMO_PAPER_LIMIT, GITHUB_RELEASES_URL, GITHUB_URL, MAC_ZIP_URL, SPONSOR_LABEL, SPONSOR_URL, WINDOWS_SETUP_URL } from '../release'
import { PageLink, SiteChrome } from './SiteChrome'

type Props = {
  onTryUpload: () => void
  onTrySample: () => void
}

type PreviewTab = 'overlay' | 'summary' | 'hover'

// 사전의 글 조각을 감싸는 것(i18n/ko/landing.ts의 b·c·l)
const B = (s: string) => <strong key={s}>{s}</strong>
const C = (s: string) => <code key={s}>{s}</code>
const L = (s: string, to: 'features' | 'install') =>
  to === 'features' ? (
    <PageLink key={s} to="features">{s}</PageLink>
  ) : (
    <a key={s} href={GITHUB_URL + t('lp.i.guideHash')} target="_blank" rel="noopener noreferrer">{s}</a>
  )

// 설치 안내와 비교표가 함께 쓰는 내려받기 단추. exe·zip은 바로 받고(새 탭 없이), '모든 파일'은 릴리스 페이지
const Downloads = () => (
  <>
    <a className="btn primary" href={WINDOWS_SETUP_URL}>
      <IconDownload /> {t('lp.get.win')}
    </a>
    <a className="btn" href={MAC_ZIP_URL}>
      <IconDownload /> {t('lp.get.mac')}
    </a>
    <a className="btn ghost" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
      {t('lp.get.all')} <IconExternal />
    </a>
  </>
)

// 미리보기는 샘플 논문을 연 실제 앱 화면 캡처(tools/dev/landing_shots.js가 만든 public/landing/{ko,en}-*.webp, 1280×700을 1.5배로).
// 체험판 빌드에만 싣는다(vite.config.ts의 dropLandingShots)
const shot = (name: string) => `/landing/${getLang() === 'ko' ? 'ko' : 'en'}-${name}.webp`
const SHOT_W = 1920
const SHOT_H = 1050
// ② 그림 속 요약의 p.2 근거 칩, ③ 'Fig. 1' 링크와 미리보기 창 자리(그림에 대한 %, landing_shots.js가 돌려준 값)
const sumChip = () => (getLang() === 'ko' ? { x: 90.75, y: 67.76, w: 2.37, h: 2.51 } : { x: 77.06, y: 61.48, w: 2.37, h: 2.51 }) // 요약 칸 글이 말마다 달라 칩 자리도 다르다
const HOVER_LINK = { x: 20.54, y: 15.69, w: 3.57, h: 4.14 }
const HOVER_POP = { x: 20.77, y: 21.11, w: 33.28, h: 72.43 }
const at = (r: { x: number; y: number; w: number; h: number }): CSSProperties => ({ left: `${r.x}%`, top: `${r.y}%`, width: `${r.w}%`, height: `${r.h}%` })

// 웹 빌드 때 HTML로도 찍으므로(prerender.tsx) 처음 그릴 때 window·document를 쓰지 않는다(누를 때와 useEffect 안에서는 된다)
export function Landing({ onTryUpload, onTrySample }: Props) {
  const [slider, setSlider] = useState(42)
  const [dragging, setDragging] = useState(false)
  const frameRef = useRef<HTMLDivElement>(null)
  const [sumLit, setSumLit] = useState(false)
  const [previewTab, setPreviewTab] = useState<PreviewTab>('overlay')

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
    <SiteChrome page="home">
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
              <PageLink to="home" anchor="#install">
                <IconDownload /> {t('lp.getInstall')}
              </PageLink>
              <span className="lp-dot" aria-hidden="true">·</span>
              <PageLink to="features">
                <IconHelp /> {t('lp.guide')}
              </PageLink>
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
        <section className="lp-section">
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
          <div className="lp-hero-sub lp-more">
            <PageLink to="features">
              <IconHelp /> {t('lp.guide')}
            </PageLink>
          </div>
        </section>

        {/* Section 3: 설치 안내. 머리글의 '설치 안내'와 맨 위 '설치하기'(#install)가 가리키는 자리 */}
        <section id="install" className="lp-section">
          <div className="lp-sec-head">
            <span className="lp-sec-kicker">{t('lp.i.kicker')}</span>
            <h2>{t('lp.i.h2')}</h2>
          </div>
          <div className="lp-trust-grid">
            <div className="lp-trust-item">
              <div className="lp-trust-num">1</div>
              <h3>{t('lp.i.s1.title')}</h3>
              <p>{t('lp.i.s1.body')}</p>
            </div>
            <div className="lp-trust-item">
              <div className="lp-trust-num">2</div>
              <h3>{t('lp.i.s2.title')}</h3>
              <p>{t('lp.i.s2.body')(C)}</p>
            </div>
            <div className="lp-trust-item">
              <div className="lp-trust-num">3</div>
              <h3>{t('lp.i.s3.title')}</h3>
              <p>{t('lp.i.s3.body')}</p>
            </div>
          </div>
          <p className="lp-inst-note">{t('lp.i.note')(B)}</p>
          <div className="lp-plan-acts lp-inst-acts">
            <Downloads />
            <a className="btn ghost" href={GITHUB_URL + t('lp.i.guideHash')} target="_blank" rel="noopener noreferrer">
              <IconGitHub /> {t('lp.i.guide')}
            </a>
          </div>
          <p className="lp-inst-note">{t('lp.i.win')(B)}</p>
        </section>

        {/* Slot A: Landing Mid Sponsor Banner (CLS=0, Web Mode Only) */}
        <AdSlot placement="landing-mid" className="lp-ad" />

        {/* Section 4: Web Demo vs Local Free Install Comparison */}
        <section id="compare" className="lp-section">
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
                <Downloads />
                <a className="btn ghost" href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
                  <IconGitHub /> {t('lp.c.pro.source')}
                </a>
              </div>
            </div>
          </div>
        </section>

        {/* Section 5: Developer Story & Sponsor */}
        <section className="lp-section">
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
        <section id="faq" className="lp-section lp-faq">
          <div className="lp-sec-head">
            <span className="lp-sec-kicker">{t('lp.faq.kicker')}</span>
            <h2>{t('lp.faq.h2')}</h2>
          </div>
          <div className="lp-faq-list">
            {/* 접혀 있어도 답이 HTML에 있게 details로(검색 로봇). name이 같아 하나만 열린다 */}
            {t('lp.faq.items')(DEMO_PAPER_LIMIT, C, L).map((item, i) => (
              <details key={item.q} className="lp-faq-item" name="lp-faq" open={i === 0}>
                <summary className="lp-faq-q">
                  <span>{item.q}</span>
                  <span className="lp-faq-ic" aria-hidden="true" />
                </summary>
                <p className="lp-faq-a">{item.a}</p>
              </details>
            ))}
          </div>
        </section>
      </main>
    </SiteChrome>
  )
}
