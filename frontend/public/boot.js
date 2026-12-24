// 웹 체험판의 공개 페이지에서 화면이 그려지기 전에 도는 파일(<head>에서 막는 방식으로 읽는다. CSP가 인라인 스크립트를 막아 따로 둔다).
// 웹 빌드에만 들어간다(vite.config.ts). 페이지의 언어와 짝 주소는 script 태그의 data-lang·data-pair로 받는다(prerender.tsx).
;(function () {
  var root = document.documentElement
  var page = document.currentScript.dataset
  function saved(key) {
    try {
      return localStorage.getItem(key)
    } catch (e) {
      return null
    }
  }
  var theme = saved('pl.theme')
  if (theme === 'light' || theme === 'dark') root.setAttribute('data-theme', theme)
  var lang = saved('pl.lang')
  if (/^#\/(app|paper|settings|feedback)\b/.test(location.hash)) {
    // 앱 주소: 찍어 둔 첫 화면이 번쩍이지 않게 숨긴다(landing.css). main.tsx가 지우고 다시 보인다
    root.classList.add('booting')
  } else if (page.pair && lang !== page.lang && (lang === 'ko' || lang === 'en')) {
    // 직접 고른 언어의 짝 주소로. 거기서는 언어가 같아 되풀이되지 않는다
    root.classList.add('booting')
    location.replace(page.pair + location.search + location.hash)
  }
})()
