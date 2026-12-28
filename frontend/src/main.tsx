import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import 'katex/dist/katex.min.css'
import './styles/index.css'
import App from './App'
import { FeedbackPage } from './feedback/FeedbackPage'
import { applyLang } from './i18n'
import { Features } from './welcome/Features'
import { InfoPage } from './welcome/InfoPage'
import { pageOf } from './welcome/publicPages'
import { IS_WEB } from './release'
import { applyTheme, getThemePref, loadFonts } from './shared/theme'

applyTheme(getThemePref())
applyLang()
// 웹 체험판의 기능·피드백·안내 페이지는 앱과 따로 그린다(앱은 #/ 주소로 화면을 고른다)
const page = IS_WEB ? pageOf(window.location.pathname).name : 'home'
const root = document.getElementById('root')!
// 앱 주소로 열어 boot.js가 숨겨 둔 첫 화면(찍어 둔 HTML)을 지우고 다시 보인다
if (document.documentElement.classList.contains('booting')) {
  root.replaceChildren()
  document.documentElement.classList.remove('booting')
}

// 웹에서는 글꼴을 기다리지 않는다(공개 페이지는 바로, 앱 화면은 App이 글꼴을 기다린 뒤 그린다)
;(IS_WEB ? Promise.resolve() : loadFonts()).then(() => {
  createRoot(root).render(
    <StrictMode>{page === 'home' ? <App /> : page === 'features' ? <Features /> : page === 'feedback' ? <FeedbackPage /> : <InfoPage page={page} />}</StrictMode>,
  )
})
