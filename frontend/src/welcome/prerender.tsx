// 웹 빌드가 끝난 뒤 공개 페이지를 HTML로 찍는다(vite.config.ts의 publicPages가 node에서 부른다. 브라우저 묶음에는 들어가지 않는다).
// 브라우저에서는 main.tsx가 같은 화면을 createRoot로 다시 그린다(이어받기 아님).
import { renderToStaticMarkup } from 'react-dom/server'
import { FeedbackPage } from '../feedback/FeedbackPage'
import { forceLang, t } from '../i18n'
import { Features } from './Features'
import { INFO_META, InfoPage } from './InfoPage'
import { Landing } from './Landing'
import { PUBLIC_PAGES, SITE, withoutAds, type PublicPage } from './publicPages'

export { PUBLIC_PAGES }

const none = () => {}

// 검색 결과에 보일 사이트 이름
const WEBSITE = {
  '@context': 'https://schema.org',
  '@type': 'WebSite',
  name: 'PaperLens',
  alternateName: ['페이퍼렌즈', 'PaperLens AI', 'paperlens-ai.com'],
  url: `${SITE}/`,
}

function view(p: PublicPage) {
  if (p.name === 'home') return { title: t('lp.docTitle'), desc: t('lp.metaDesc'), body: <Landing onTryUpload={none} onTrySample={none} /> }
  if (p.name === 'features') return { title: t('ft.docTitle'), desc: t('ft.metaDesc'), body: <Features /> }
  if (p.name === 'feedback') return { title: t('fb.docTitle'), desc: t('fb.metaDesc'), body: <FeedbackPage /> }
  return { ...INFO_META[p.name], body: <InfoPage page={p.name} /> }
}

/** template: 빌드된 index.html, bootSrc: boot.js 주소, ogImages: 있는 공유 그림의 언어 */
export function renderPage(p: PublicPage, template: string, bootSrc: string, ogImages: string[]): string {
  forceLang(p.lang)
  const { title, desc, body } = view(p)
  const url = SITE + p.path
  const other = PUBLIC_PAGES.find((q) => q.path === p.pair)
  const head = renderToStaticMarkup(
    <>
      <title>{title}</title>
      <script src={bootSrc} data-lang={p.lang} data-pair={p.pair} />
      <meta name="description" content={desc} />
      <link rel="canonical" href={url} />
      {other ? [p, other].map((q) => <link key={q.lang} rel="alternate" hrefLang={q.lang} href={SITE + q.path} />) : null}
      {other ? <link rel="alternate" hrefLang="x-default" href={SITE + (p.lang === 'en' ? p : other).path} /> : null}
      <meta property="og:type" content="website" />
      <meta property="og:site_name" content="PaperLens" />
      <meta property="og:title" content={title} />
      <meta property="og:description" content={desc} />
      <meta property="og:url" content={url} />
      <meta property="og:locale" content={p.lang === 'ko' ? 'ko_KR' : 'en_US'} />
      {ogImages.includes(p.lang) ? <meta property="og:image" content={`${SITE}/landing/og-${p.lang}.png`} /> : null}
      {p.path === '/' ? <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(WEBSITE) }} /> : null}
    </>,
  )
  const swap = (html: string, from: string, to: string) => {
    if (html.split(from).length !== 2) throw new Error(`공개 페이지를 찍을 자리를 index.html에서 못 찾음: ${from}`)
    return html.replace(from, () => to)
  }
  let html = swap(withoutAds(p, template), '<html lang="ko">', `<html lang="${p.lang}">`)
  html = swap(html, '<title>PaperLens</title>', head)
  return swap(html, '<div id="root"></div>', `<div id="root">${renderToStaticMarkup(body)}</div>`)
}
