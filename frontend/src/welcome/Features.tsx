// 웹 체험판의 기능 페이지(/features, /en/features): 왼쪽 34줄 목록과 따라오는 사진 칸. 글은 i18n/{ko,en}/features.ts, 모양은 styles/features.css.
// 빌드 때 HTML로도 찍으므로(prerender.tsx) 처음 그릴 때 window·document를 쓰지 않는다(useEffect 안에서는 된다)
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type MouseEvent } from 'react'
import { getLang, t } from '../i18n'
import type { koFeatures } from '../i18n/ko/features'
import { GITHUB_RELEASES_URL, SAMPLE_PAPER_ID } from '../release'
import { IconCheck, IconDownload, IconSpark } from '../shared/icons'
import { pageHref } from './publicPages'
import { SiteChrome } from './SiteChrome'

type Feature = { no: keyof (typeof koFeatures)['ft.items']; app?: true; star?: true; shot?: string }

// 차례와 표시(app=설치판에서만), 큰 항목(star: 줄 아래에도 사진), 사진 이름(public/landing/{ko,en}-ft-<shot>.webp, tools/dev/feature_shots.mjs).
// 번호의 앞자리가 묶음이다
const FEATURES: Feature[] = [
  { no: '1.1', star: true, shot: 'views' },
  { no: '1.2', shot: 'dual' },
  { no: '1.3', shot: 'jump' },
  { no: '1.4', star: true, shot: 'hover' },
  { no: '1.5', shot: 'toc' },
  { no: '2.1', star: true, shot: 'overlay' },
  { no: '2.2' },
  { no: '2.3', shot: 'para' },
  { no: '2.4', star: true, shot: 'sync' },
  { no: '2.5' },
  { no: '3.1', star: true, shot: 'summary' },
  { no: '3.2', star: true, shot: 'select' },
  { no: '3.3', star: true, shot: 'figask' },
  { no: '3.4', shot: 'card' },
  { no: '3.5', shot: 'quote' },
  { no: '3.6' },
  { no: '4.1', shot: 'hl' },
  { no: '4.2', shot: 'memo' },
  { no: '4.3', star: true, shot: 'note' },
  { no: '5.1' },
  { no: '5.2' },
  { no: '5.3', app: true, shot: 'info' },
  { no: '5.4', app: true, star: true, shot: 'folders' },
  { no: '5.5', app: true },
  { no: '5.6' },
  { no: '5.7', app: true },
  { no: '6.1', app: true, star: true },
  { no: '6.2', app: true },
  { no: '6.3', app: true },
  { no: '7.1', app: true, star: true, shot: 'pdfsave' },
  { no: '7.2', app: true, shot: 'export' },
  { no: '8.1', app: true, star: true },
  { no: '8.2', app: true },
  { no: '8.3', app: true },
]

// 작게 보일 때 키워 보일 자리: [배율, 가로 %, 세로 %]. 얼마나 키울지는 features.css의 --k
const FOCUS: Record<string, [number, number, number]> = {
  views: [1.8, 62, 100], dual: [1.35, 50, 25], jump: [1.45, 75, 0], hover: [1.35, 25, 20], toc: [1.7, 0, 0], para: [1.7, 92, 15],
  sync: [1.45, 62, 70], summary: [1.35, 72, 0], select: [1.7, 45, 25], figask: [1.6, 72, 62], card: [1.2, 40, 30], quote: [1.6, 100, 30],
  hl: [1.6, 15, 18], memo: [1.7, 88, 45], note: [1.45, 100, 55], pdfsave: [1.9, 55, 100],
}

/** 사진 없는 줄을 짚었을 때 보일 묶음의 대표 사진(이 번호들, 없으면 묶음의 첫 사진). 사진이 없는 묶음은 undefined */
const LEADS = ['2.1', '3.1', '5.4']
function leadOf(f: Feature): Feature | undefined {
  const shots = FEATURES.filter((x) => x.no[0] === f.no[0] && x.shot)
  return shots.find((x) => LEADS.includes(x.no)) ?? shots[0]
}

/** 이 너비부터 오른쪽 사진 칸(features.css와 같게) */
const WIDE = '(min-width: 1000px)'

const shotSrc = (name: string) => `/landing/${getLang()}-ft-${name}.webp`
const plainClick = (e: MouseEvent) => !(e.ctrlKey || e.metaKey || e.shiftKey)

/** 눈에는 짧게(그림+글자), 화면 낭독기에는 온전한 말로 */
function Mark({ app }: { app?: boolean }) {
  return (
    <span className={'ft-mark ' + (app ? 'app' : 'web')} title={t(app ? 'ft.app' : 'ft.web')}>
      {app ? <IconDownload /> : <IconCheck />}
      <span aria-hidden="true">{t(app ? 'ft.appShort' : 'ft.webShort')}</span>
      <span className="ft-vh">{t(app ? 'ft.app' : 'ft.web')}</span>
    </span>
  )
}

/** 8:5 사진. 겹쳐 보기는 왼쪽 반이 원문 */
function Shot({ f, lazy }: { f: Feature; lazy?: boolean }) {
  const name = t('ft.items')[f.no][0]
  const size = { width: 1120, height: 700, loading: lazy ? ('lazy' as const) : undefined }
  if (f.shot === 'overlay')
    return (
      <span className="ft-shot ft-split">
        <img src={shotSrc('orig')} alt={name} {...size} />
        <img src={shotSrc('overlay')} alt="" {...size} />
        <b aria-hidden="true">{t('ft.orig')}</b>
        <b aria-hidden="true">{t('ft.translated')}</b>
      </span>
    )
  const z = FOCUS[f.shot!]
  return (
    <span className="ft-shot" style={z && ({ '--z': z[0], '--fx': z[1] + '%', '--fy': z[2] + '%' } as CSSProperties)}>
      <img src={shotSrc(f.shot!)} alt={name} {...size} />
    </span>
  )
}

/** 오른쪽 칸. 사진이 없는 줄은 묶음의 대표 사진(설명은 그 사진의 기능), 사진이 없는 묶음은 짚은 기능의 글 칸 */
function View({ f }: { f: Feature }) {
  const seen = f.shot ? f : leadOf(f)
  const [name, desc] = t('ft.items')[(seen ?? f).no]
  if (!seen)
    return (
      <div className="ft-d-words">
        <strong>{name}</strong>
        <span>{desc}</span>
      </div>
    )
  return (
    <>
      <Shot key={seen.no} f={seen} />
      <p className="ft-d-cap">
        <strong>{name}</strong>
        {desc} <Mark app={seen.app} />
      </p>
    </>
  )
}

export function Features() {
  const [on, setOn] = useState(false) // 그린 뒤: 오른쪽 칸을 채운다
  const [now, setNow] = useState(FEATURES[0])
  const [big, setBig] = useState<Feature>()
  const main = useRef<HTMLElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const held = useRef(0) // 마우스·초점으로 짚은 때. 바로 뒤의 스크롤은 치지 않는다

  // ft-on(오른쪽 칸을 켜고 줄 아래 사진을 접는다)은 layout 때 DOM에 바로 붙인다: SiteChrome이 useEffect에서 #g3 같은 자리를 맞추는데
  // 접기가 그 뒤면 자리가 밀린다(state로 붙이면 React가 다시 그리기 전에 그 useEffect를 먼저 돌린다)
  useLayoutEffect(() => {
    main.current!.classList.add('ft-on')
    setOn(true)
  }, [])

  // 스크롤하면 화면 위쪽에 온 줄의 사진으로
  useEffect(() => {
    const wide = matchMedia(WIDE)
    const byScroll = () => {
      if (!wide.matches || Date.now() - held.current <= 250) return
      // 고르는 선은 맨 위에서 150px, 끝으로 갈수록 내려간다(마지막 줄까지 차례가 온다)
      const line = 150 + (scrollY / Math.max(1, document.documentElement.scrollHeight - innerHeight)) * (innerHeight - 300)
      const past = [...list.current!.querySelectorAll('li')].filter((li) => li.getBoundingClientRect().top < line).length
      setNow(FEATURES[Math.max(0, past - 1)])
    }
    byScroll()
    addEventListener('scroll', byScroll, { passive: true })
    return () => removeEventListener('scroll', byScroll)
  }, [])

  const point = (f: Feature) => {
    held.current = Date.now()
    setNow(f)
  }
  const web = FEATURES.filter((f) => !f.app).length
  const app = FEATURES.length - web

  return (
    <SiteChrome page="features">
      <main className="ft-main ft-d" ref={main}>
        <header className="ft-hero">
          <h1>{t('ft.h1')}</h1>
          <p className="ft-lead">{t('ft.lead')}</p>
          <p className="ft-legend">
            <span className="ft-mark web">
              <IconCheck />
              <span>
                {t('ft.web')} <em>{t('ft.count')(web)}</em>
              </span>
            </span>
            <span className="ft-mark app">
              <IconDownload />
              <span>
                {t('ft.app')} <em>{t('ft.count')(app)}</em>
              </span>
            </span>
          </p>
        </header>

        <nav className="ft-toc" aria-label={t('ft.toc')}>
          {t('ft.groups').map((group, g) => (
            <a key={g} href={`#g${g + 1}`}>
              <span>{group}</span>
              <i>{FEATURES.filter((f) => f.no.startsWith(`${g + 1}.`)).length}</i>
            </a>
          ))}
        </nav>

        <div className="ft-d-cols">
          <div className="ft-d-list" ref={list}>
            {t('ft.groups').map((group, g) => (
              <section key={g} id={`g${g + 1}`}>
                <h2>{group}</h2>
                <ul>
                  {FEATURES.filter((f) => f.no.startsWith(`${g + 1}.`)).map((f) => {
                    const [name, desc] = t('ft.items')[f.no]
                    const text = (
                      <>
                        <strong className="ft-name">{name}</strong>
                        <span className="ft-desc">{desc}</span>
                      </>
                    )
                    return (
                      // 마우스는 mouseenter가 아니라 mousemove: 스크롤로 마우스 밑에 온 줄은 치지 않는다
                      <li
                        key={f.no}
                        className={'ft-item' + (f.star ? ' ft-star' : '') + (on && f === now ? ' ft-now' : '')}
                        onMouseMove={() => point(f)}
                        onFocus={() => point(f)}
                      >
                        {f.shot ? (
                          // 넓은 화면에서는 누르면 오른쪽 칸에, 좁은 화면과 자바스크립트가 없을 때는 사진 파일이 열린다
                          <a
                            className="ft-d-row"
                            href={shotSrc(f.shot)}
                            onClick={(e) => {
                              if (!plainClick(e) || !matchMedia(WIDE).matches) return
                              e.preventDefault()
                              point(f)
                            }}
                          >
                            {text}
                          </a>
                        ) : (
                          <span className="ft-d-row">{text}</span>
                        )}
                        <Mark app={f.app} />
                        {f.star && f.shot && (
                          <div className="ft-d-inline">
                            <a
                              className="ft-photo"
                              href={shotSrc(f.shot)}
                              title={t('ft.zoom')}
                              onClick={(e) => {
                                if (!plainClick(e)) return
                                e.preventDefault()
                                setBig(f)
                                dialog.current!.showModal()
                              }}
                            >
                              <Shot f={f} lazy />
                            </a>
                          </div>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </section>
            ))}
          </div>
          <div className="ft-d-view" aria-hidden="true">
            {on && <View f={now} />}
          </div>
        </div>

        <section className="ft-end">
          <div>
            <h2>{t('ft.endTitle')}</h2>
            <p>{t('ft.end')}</p>
          </div>
          <div className="ft-end-acts">
            <a className="btn primary lp-cta-lg" href={`${pageHref('home', getLang())}#/paper/${SAMPLE_PAPER_ID}`}>
              <IconSpark />
              <span>{t('ft.try')}</span>
            </a>
            <a className="btn lp-cta-lg" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
              <IconDownload />
              <span>{t('ft.get')}</span>
            </a>
          </div>
          <p className="ft-fine">{t('ft.fine')}</p>
        </section>
      </main>

      {/* 줄 아래 사진 크게 보기: Esc로 닫히고 초점이 돌아온다. 바깥(어두운 곳)을 눌러도 닫힌다 */}
      <dialog className="ft-zoom" ref={dialog} aria-label={t('ft.zoom')} onClick={(e) => e.target === e.currentTarget && e.currentTarget.close()}>
        <form method="dialog">
          <p>{big && t('ft.items')[big.no][0]}</p>
          <button className="btn small">{t('ft.close')}</button>
        </form>
        {big && <Shot f={big} />}
      </dialog>
    </SiteChrome>
  )
}
