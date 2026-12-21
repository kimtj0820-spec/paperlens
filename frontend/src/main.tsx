import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import 'katex/dist/katex.min.css'
import './styles.css'
import App from './App'
import { applyLang } from './i18n'
import { InfoPage, infoPageOf } from './InfoPage'
import { IS_WEB } from './release'
import { applyTheme, getThemePref, loadFonts } from './theme'

applyTheme(getThemePref())
applyLang()
// 웹 체험판의 안내 페이지(/privacy·/terms·/about)는 앱과 따로 그린다(앱은 #/ 주소로 화면을 고른다)
const info = IS_WEB ? infoPageOf(window.location.pathname) : null

loadFonts().then(() => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>{info ? <InfoPage page={info} /> : <App />}</StrictMode>,
  )
})
