// 웹 체험판의 기능 페이지(/features, /en/features): 묶음 8개를 탭으로, 큰 기능은 큰 그림·영상(FeatureMedia)으로.
// 글은 i18n/{ko,en}/features.ts, 모양은 styles/features.css.
// 빌드 때 HTML로도 찍는다(prerender.tsx): 그때는(CLIENT=false) window·document 없이, 8묶음을 다 펼치고 큰 그림은 <noscript>에 둔다.
// 브라우저는 처음 그릴 때부터 주소의 #g3에 맞춰 접는다(SiteChrome이 useEffect에서 그 자리를 맞추기 전에 끝나 있어야 한다)
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { flushSync } from 'react-dom'
import { getLang, t } from '../i18n'
import type { koFeatures } from '../i18n/ko/features'
import { SAMPLE_PAPER_ID } from '../release'
import { IconCheck, IconDownload, IconSpark } from '../shared/icons'
import { FeatureMedia, NARROW, mediaSrc } from './FeatureMedia'
import { pageHref } from './publicPages'
import { SiteChrome } from './SiteChrome'

type No = keyof (typeof koFeatures)['ft.items']

/** 설치판에서만 */
const APP: No[] = ['2.6', '5.3', '5.4', '5.5', '5.7', '6.1', '6.2', '6.3', '7.1', '7.2', '8.1', '8.2', '8.3']
/** 큰 그림이 있는 기능의 파일 이름. photo는 영상 없이 사진만 */
const BIG: Partial<Record<No, { file: string; photo?: true }>> = {
  '1.4': { file: 'preview' },
  '1.3': { file: 'jump' },
  '2.1': { file: 'overlay' },
  '1.2': { file: 'dual' },
  '2.4': { file: 'sync' },
  '3.1': { file: 'summary' },
  '3.2': { file: 'ask' },
  '3.3': { file: 'figure', photo: true },
  '4.3': { file: 'note' },
}
/** 탭(묶음)마다 큰 기능의 차례 */
const PICKS: No[][] = [['1.4', '1.3'], ['2.1', '1.2', '2.4'], ['3.1', '3.2', '3.3'], ['4.3'], [], [], [], []]
/** 번호의 앞자리가 묶음이다. 1.2 '원문 나란히'는 겹쳐 보기에서 켜는 보기라 번역에 둔다 */
const tabOf = (no: string) => (no === '1.2' ? 1 : Number(no[0]) - 1)

const CLIENT = typeof window !== 'undefined'
const hashTab = () => /^#g([1-8])$/.exec(window.location.hash)?.[1]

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

/** 자바스크립트가 없을 때의 큰 그림(찍을 때만 들어간다) */
function Plain({ no }: { no: No }) {
  const { file, photo } = BIG[no]!
  const src = mediaSrc(file)
  const name = t('ft.items')[no][0]
  return (
    <noscript>
      <div className="ft-media">{photo ? <img src={`${src}.webp`} alt={name} loading="lazy" /> : <video controls preload="none" poster={`${src}.webp`} src={`${src}.mp4`} aria-label={name} />}</div>
    </noscript>
  )
}

export function Features() {
  const [tab, setTab] = useState(() => (CLIENT ? Number(hashTab() ?? 1) - 1 : 0))
  const [picked, setPicked] = useState<No>()
  const [narrow, setNarrow] = useState(() => CLIENT && matchMedia(NARROW).matches)
  const main = useRef<HTMLElement>(null)
  const tabs = useRef<HTMLElement>(null)

  const open = (i: number) => {
    setTab(i)
    setPicked(undefined) // 탭을 열면 첫 큰 기능
  }

  // #g3으로 올 때 탭 막대가 머리글에 가리지 않게, 그 높이를 패널의 scroll-margin에 더한다(features.css)
  useLayoutEffect(() => {
    const measure = () => main.current!.style.setProperty('--ft-tabs', tabs.current!.offsetHeight + 'px')
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(tabs.current!)
    return () => ro.disconnect()
  }, [])

  useEffect(() => {
    const mq = matchMedia(NARROW)
    const onWidth = () => setNarrow(mq.matches)
    const onHash = () => {
      const n = window.location.hash ? hashTab() : '1'
      if (!n) return
      flushSync(() => open(Number(n) - 1)) // 접힌 묶음은 브라우저가 못 찾아간다: 펼친 뒤 맞춘다
      document.getElementById(window.location.hash.slice(1))?.scrollIntoView()
    }
    mq.addEventListener('change', onWidth)
    addEventListener('hashchange', onHash)
    return () => {
      mq.removeEventListener('change', onWidth)
      removeEventListener('hashchange', onHash)
    }
  }, [])

  const clickTab = (e: MouseEvent, i: number) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return
    e.preventDefault()
    history.replaceState(null, '', `#g${i + 1}`)
    open(i)
  }
  const keyTab = (e: KeyboardEvent<HTMLAnchorElement>, i: number) => {
    if (e.key === ' ') {
      e.preventDefault()
      e.currentTarget.click()
      return
    }
    const to = ({ ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: 7 } as Record<string, number>)[e.key]
    if (to === undefined) return
    e.preventDefault()
    const el = tabs.current!.children[(to + 8) % 8] as HTMLAnchorElement
    el.focus()
    el.click()
  }
  // 좁은 화면에서는 고른 단추 바로 아래에 그림이 열린다: 위의 그림이 사라져도 누른 단추가 화면에서 밀리지 않게
  const choose = (no: No, el: HTMLElement) => {
    const y = el.getBoundingClientRect().top
    flushSync(() => setPicked(no))
    scrollBy({ top: el.getBoundingClientRect().top - y, behavior: 'instant' })
  }

  const items = Object.keys(t('ft.items')) as No[]
  const app = APP.length
  const web = items.length - app
  const Pick = CLIENT ? 'button' : 'div'

  return (
    <SiteChrome page="features">
      <main className={'ft-main' + (CLIENT ? ' ft-on' : '')} ref={main}>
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

        <nav className="ft-tabs" ref={tabs} aria-label={t('ft.toc')} role={CLIENT ? 'tablist' : undefined}>
          {t('ft.groups').map((group, g) => (
            <a
              key={g}
              href={`#g${g + 1}`}
              {...(CLIENT && {
                id: `t${g + 1}`,
                role: 'tab',
                'aria-selected': g === tab,
                'aria-controls': `g${g + 1}`,
                tabIndex: g === tab ? 0 : -1,
                onClick: (e: MouseEvent) => clickTab(e, g),
                onKeyDown: (e: KeyboardEvent<HTMLAnchorElement>) => keyTab(e, g),
              })}
            >
              <span>{group}</span>
              <i>{items.filter((no) => tabOf(no) === g).length}</i>
            </a>
          ))}
        </nav>

        {t('ft.groups').map((group, g) => {
          const picks = PICKS[g]
          const cur = picked && picks.includes(picked) ? picked : picks[0]
          const media = (no: No) => <FeatureMedia key={no + narrow} {...BIG[no]!} name={t('ft.items')[no][0]} narrow={narrow} />
          return (
            <section
              key={g}
              id={`g${g + 1}`}
              className={'ft-panel' + (picks.length ? '' : ' ft-plain')}
              hidden={CLIENT && g !== tab}
              {...(CLIENT && { role: 'tabpanel', 'aria-labelledby': `t${g + 1}` })}
            >
              <h2 className={CLIENT ? 'ft-vh' : undefined}>{group}</h2>
              <div className={picks.length ? 'ft-one' : undefined}>
                {picks.length > 0 && (
                  <ul className="ft-picks">
                    {picks.map((no) => {
                      const [name, desc] = t('ft.items')[no]
                      return (
                        <li key={no}>
                          <Pick className="ft-pick" {...(CLIENT && { type: 'button', 'aria-pressed': no === cur, onClick: (e: MouseEvent<HTMLElement>) => choose(no, e.currentTarget) })}>
                            <strong>{name}</strong>
                            <Mark app={APP.includes(no)} />
                            <span className="ft-desc">{desc}</span>
                          </Pick>
                          {!CLIENT && <Plain no={no} />}
                          {CLIENT && narrow && g === tab && no === cur && media(no)}
                        </li>
                      )
                    })}
                  </ul>
                )}
                {CLIENT && !narrow && g === tab && cur && <div className="ft-stage">{media(cur)}</div>}
                <ul className="ft-list">
                  {items
                    .filter((no) => tabOf(no) === g && !BIG[no])
                    .map((no) => (
                      <li key={no}>
                        <strong>{t('ft.items')[no][0]}</strong>
                        <span className="ft-desc">{t('ft.items')[no][1]}</span>
                        <Mark app={APP.includes(no)} />
                      </li>
                    ))}
                </ul>
              </div>
            </section>
          )
        })}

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
            {/* 첫 화면의 설치 안내로: 운영체제별 내려받기 단추와 처음 실행 안내가 거기 있다 */}
            <a className="btn lp-cta-lg" href={`${pageHref('home', getLang())}#install`}>
              <IconDownload />
              <span>{t('ft.get')}</span>
            </a>
          </div>
          <p className="ft-fine">{t('ft.fine')}</p>
        </section>
      </main>
    </SiteChrome>
  )
}
