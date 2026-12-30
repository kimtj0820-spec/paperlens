import { useCallback, useEffect, useRef, useState } from 'react'
import { get } from './shared/api'
import { DemoLimitModal } from './welcome/DemoCta'
import { ErrorBoundary } from './shared/ErrorBoundary'
import { FeedbackDock } from './feedback/FeedbackDock'
import { getLang, syncLang, syncOutput, t, useLang, useOutLang } from './i18n'
import { Landing } from './welcome/Landing'
import { clearKept } from './library/kept'
import { Library } from './library/Library'
import { GuideModal, resetTourFlag, type GuideTab } from './welcome/Onboarding'
import { Reader } from './reader/Reader'
import { IS_WEB, SAMPLE_PAPER_ID } from './release'
import { libraryHash, parseRoute, parseSettingsTab, type Route } from './routes'
import { Settings } from './settings/Settings'
import { loadFonts } from './shared/theme'
import { setTitle } from './shared/title'
import type { FeedbackPrefill, SettingsView } from './shared/types'
import { pageHref, pageOf } from './welcome/publicPages'

/** #/feedback 이면 피드백 창을 지금 화면 위에 띄운다. 웹에는 창 대신 /feedback 페이지가 있다 */
function feedbackOpen(): boolean {
  return !IS_WEB && /^feedback(?:\/|$)/.test(window.location.hash.replace(/^#\/?/, ''))
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash, IS_WEB))
  const [stab, setStab] = useState<string | null>(() => parseSettingsTab(window.location.hash))
  const [fbOpen, setFbOpen] = useState<boolean>(feedbackOpen)
  const [fbPrefill, setFbPrefill] = useState<FeedbackPrefill | null>(null)
  const [settings, setSettings] = useState<SettingsView | null>(null)
  const [fontsReady, setFontsReady] = useState(!IS_WEB) // 설치판은 main.tsx가 글꼴을 받고 나서 앱을 그린다
  const [guideOpen, setGuideOpen] = useState(false)
  const [guideTab, setGuideTab] = useState<GuideTab>('features')
  const [tourNonce, setTourNonce] = useState(0)
  const [epoch, setEpoch] = useState(0) // 모든 데이터를 지운 뒤 서재를 새로 그리게
  const pushed = useRef(false) // 앱 안에서 연 설정 창(닫을 때 뒤로 가기로 열기 전 주소로)
  const fbPushed = useRef(false) // 앱 안에서 연 피드백 창
  const wiped = useRef(false) // 설정 창에서 모든 데이터를 지웠음

  const lang = useLang() // 화면 언어가 바뀌면 전체를 다시 그린다
  const out = useOutLang() // AI 출력 언어가 바뀌면 서재·읽기 화면을 새로 읽는다(번역·요약은 언어별로 따로 있다)
  const onSettings = useCallback((v: SettingsView) => {
    setSettings(v)
    syncOutput(v.settings.outputLanguage)
  }, [])

  useEffect(() => {
    if (IS_WEB) void loadFonts().then(() => setFontsReady(true))
  }, [])

  // 설정을 읽을 때까지 3초마다 다시 읽는다(못 읽은 채로 두면 AI가 연결되지 않은 것처럼 보인다). 설정 창이 먼저 읽으면 그것을 쓴다
  const unread = !settings
  useEffect(() => {
    if (settings) {
      // 웹 체험판: 서버 설정은 방문자 모두의 것이라 따르지 않는다(화면 언어는 이 브라우저에만)
      if (IS_WEB) return
      syncLang(settings.settings.uiLanguage)
      syncOutput(settings.settings.outputLanguage)
      return
    }
    let off = false
    let timer = 0
    const read = () =>
      get<SettingsView>('/api/settings').then(
        (v) => off || setSettings(v),
        () => off || (timer = window.setTimeout(read, 3000)),
      )
    read()
    return () => {
      off = true
      window.clearTimeout(timer)
    }
  }, [unread])

  useEffect(() => {
    const on = () => {
      setGuideOpen(false)
      const t = parseSettingsTab(window.location.hash)
      const fb = feedbackOpen()
      setStab(t)
      setFbOpen(fb)
      if (!fb) {
        fbPushed.current = false
        setFbPrefill(null)
      }
      if (t !== null || fb) return // 설정·피드백 창이 열려 있는 동안 뒤 화면(읽던 논문)은 그대로 둔다
      pushed.current = false
      // 모든 데이터를 지우고 닫으면 돌아간 주소가 지운 논문일 수 있다: 그 칸을 서재로 바꾼다(뒤로 가기로 다시 열리지 않게)
      if (wiped.current) {
        wiped.current = false
        if (parseRoute(window.location.hash, IS_WEB).name !== 'library') return window.location.replace(libraryHash(IS_WEB))
      }
      const r = parseRoute(window.location.hash, IS_WEB)
      setRoute((old) => (JSON.stringify(old) === JSON.stringify(r) ? old : r))
    }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])

  useEffect(() => {
    if (stab !== null || fbOpen) return // 설정·피드백 창이 열려 있으면 그 제목을 둔다
    // 웹 체험판: 앱에서 언어를 바꾸고 첫 화면으로 돌아오면 그 언어의 주소로(/ ↔ /en)
    if (IS_WEB && route.name === 'landing' && lang !== pageOf(window.location.pathname).lang) return window.location.replace(pageHref('home', lang))
    if (route.name === 'landing' || route.name === 'library') setTitle('PaperLens') // 첫 화면의 긴 제목(lp.docTitle)은 HTML에만: 검색 결과와 공유에 쓴다
  }, [route, stab, fbOpen, lang])

  const go = (hash: string) => {
    window.location.hash = hash
  }
  const openSettings = (tab?: string) => {
    pushed.current = true
    go('#/settings' + (tab ? '/' + tab : ''))
  }
  /** 설정·피드백 창을 앱 안에서 열지 않았을 때(주소로 바로 들어옴) 닫으면 갈 곳 */
  const behind = () => (route.name === 'paper' ? `#/paper/${route.id}` : route.name === 'landing' ? '#/' : libraryHash(IS_WEB))
  const closeSettings = () => {
    if (pushed.current) window.history.back()
    else window.location.replace(behind())
  }
  const openFeedback = (prefill?: FeedbackPrefill) => {
    if (IS_WEB) return window.location.assign(pageHref('feedback', getLang()))
    if (!fbOpen) fbPushed.current = true // 열린 채로 다른 문단을 고르면 주소는 그대로다
    setFbPrefill(prefill || null)
    go('#/feedback')
  }
  const closeFeedback = () => {
    setFbPrefill(null)
    if (fbPushed.current) window.history.back()
    else window.location.replace(behind())
  }
  const openGuide = (tab: GuideTab = 'features') => {
    setGuideTab(tab)
    setGuideOpen(true)
  }
  const openSample = () => go(`#/paper/${SAMPLE_PAPER_ID}`)

  const screen =
    route.name === 'landing' ? (
      <Landing
        onTryUpload={() => go('#/app?action=upload')}
        onTrySample={openSample}
      />
    ) : !fontsReady ? null /* 겹쳐 보기는 글자 폭을 재서 번역을 놓으므로 글꼴이 온 뒤에 그린다 */ : route.name === 'paper' ? (
      <ErrorBoundary key={route.id + ':' + out + (IS_WEB ? lang : '') /* 샘플 논문의 제목·노트는 화면 언어를 따른다 */} onBack={() => go(libraryHash(IS_WEB))}>
        <Reader
          pid={route.id}
          jump={route.seg}
          chat={route.chat}
          settings={settings}
          onBack={() => go(libraryHash(IS_WEB))}
          onOpenSettings={openSettings}
          onSettings={onSettings}
          onOpenFeedback={openFeedback}
          onOpenGuide={openGuide}
          tourNonce={tourNonce}
        />
      </ErrorBoundary>
    ) : (
      <Library
        key={epoch + ':' + out}
        settings={settings}
        autoUpload={route.action === 'upload'}
        onOpen={(id) => go(`#/paper/${id}`)}
        onOpenSample={openSample}
        onOpenGuide={() => openGuide('features')}
        onOpenLanding={IS_WEB ? () => go('#/') : undefined}
        onOpenSettings={openSettings}
        onOpenFeedback={openFeedback}
      />
    )
  return (
    <>
      {screen}
      {IS_WEB ? <DemoLimitModal onOpenSample={openSample} /> : null}
      {stab !== null ? (
        <ErrorBoundary onBack={closeSettings}>
          <Settings
            tab={stab}
            view={settings}
            onChange={onSettings}
            onTab={(t) => window.location.replace('#/settings' + (t ? '/' + t : ''))}
            onClose={closeSettings}
            onWiped={() => {
              // 지운 논문을 읽던 중이었으면 서재로. 닫을 때 돌아간 주소가 지운 논문이면 위(hashchange)에서 서재로 바꾼다
              // shortcut: 바로 앞 칸만 바꾼다. 그보다 앞의 논문 칸은 뒤로 가기로 열 수 있다(읽기 화면이 불러오지 못함)
              wiped.current = true
              clearKept()
              setRoute({ name: 'library' })
              setEpoch((n) => n + 1)
            }}
          />
        </ErrorBoundary>
      ) : null}
      {fbOpen ? (
        <ErrorBoundary onBack={closeFeedback}>
          <FeedbackDock prefill={fbPrefill} onClose={closeFeedback} />
        </ErrorBoundary>
      ) : null}
      <GuideModal
        open={guideOpen}
        initialTab={guideTab}
        canReplayTour={route.name === 'paper'}
        onReplayTour={() => {
          resetTourFlag()
          setTourNonce((n) => n + 1)
        }}
        onOpenSample={openSample}
        onOpenSettings={openSettings}
        onClose={() => setGuideOpen(false)}
      />
    </>
  )
}
