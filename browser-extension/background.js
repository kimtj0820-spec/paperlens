// 'PaperLens로 열기': 보고 있는 PDF를 브라우저 쿠키(학교 로그인 등)와 함께 받아 내 PC의 PaperLens에 올리고, 그 논문을 앱 창(없으면 새 탭)에서 연다.
// 같은 PDF가 이미 서재에 있으면 서버가 새로 만들지 않고 그 논문을 돌려준다. 번역은 시작하지 않는다(서재에 올릴 때와 같음).
const SERVER = 'http://127.0.0.1:8765' // PAPERLENS_PORT로 포트를 바꿨으면 여기도 바꾼다

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: 'open', title: 'PaperLens로 열기', contexts: ['page', 'frame', 'link'] })
})

chrome.action.onClicked.addListener((tab) => openInPaperLens(tab, [tab.url]))
chrome.contextMenus.onClicked.addListener((info, tab) => openInPaperLens(tab, [info.linkUrl, info.frameUrl, info.pageUrl, tab?.url]))

async function openInPaperLens(tab, candidates) {
  chrome.action.setBadgeText({ text: '…' })
  try {
    const pdf = await fetchPdf(tab, candidates)
    const form = new FormData()
    form.append('file', pdf.blob, pdf.name)
    form.append('source_url', pdf.url.startsWith('file:') ? '' : pdf.url)
    form.append('open_in_app', '1') // PaperLens 앱(크롬·엣지 '앱 설치')이 있으면 서버가 그 앱 창에서 연다
    let r
    try {
      r = await fetch(`${SERVER}/api/papers`, { method: 'POST', headers: { 'X-PaperLens': '1' }, body: form })
    } catch {
      throw new Error('PaperLens가 꺼져 있습니다. PaperLens를 켠 뒤 다시 눌러 주세요.')
    }
    const body = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(body.detail || body.error || `PaperLens가 거절했습니다(${r.status}).`)
    if (!body.opened) chrome.tabs.create({ url: `${SERVER}/#/paper/${body.paper.id}` })
    chrome.action.setBadgeText({ text: '' })
  } catch (e) {
    chrome.action.setBadgeText({ text: '!' })
    chrome.notifications.create({ type: 'basic', iconUrl: 'icon-128.png', title: 'PaperLens로 열지 못했습니다', message: String(e.message || e) })
  }
}

// 후보 주소를 차례로 받아 처음 나온 PDF를 쓴다(오른쪽 클릭한 링크 → 그 틀 → 페이지).
// 탭이 PDF를 안에 끼워 넣은 웹페이지면(embed·iframe·object, pdf.js 보기 화면의 ?file=) 그 PDF를 받는다
async function fetchPdf(tab, candidates) {
  const tried = new Set()
  const first = async (urls) => {
    for (const url of urls.flatMap(withViewerFile)) {
      if (!url || tried.has(url) || !/^(https?|file):/.test(url)) continue
      tried.add(url)
      const pdf = await tryFetch(url)
      if (pdf) return pdf
    }
  }
  const pdf = (await first(candidates)) || (await first(await embeddedUrls(tab))) || (await openedPdf(tab))
  if (pdf) return pdf
  throw new Error('이 탭에서 PDF를 찾지 못했습니다. PDF 화면에서 누르거나, PDF 링크를 오른쪽 클릭해 "PaperLens로 열기"를 골라 주세요.')
}

async function tryFetch(url) {
  try {
    const r = await fetch(url, { credentials: 'include' })
    if (!r.ok) return null
    const blob = await r.blob()
    const head = await blob.slice(0, 1024).text()
    return head.includes('%PDF') ? { blob, url: r.url || url, name: fileName(r, url) } : null
  } catch {
    return null
  }
}

// 잠깐만 유효한 주소(ScienceDirect 등)는 다시 받으면 거절된다. 주소를 바로 연 PDF 탭이면 그 안에서 브라우저가 보관한 사본을 읽을 수 있다.
// 다른 사이트(논문 페이지)에서 넘어온 탭의 사본은 캐시 열쇠가 달라 못 읽는다(그때는 안내만)
// shortcut: 사이트가 보관을 금지(no-store)했거나 파일이 아주 크거나(시험에서 70MB) 사본이 지워졌으면 못 읽는다. 자주 생기면 내려받은 파일을 받는 길을 더한다
async function openedPdf(tab) {
  if (!tab?.id) return null
  const inTab = async (func, args = []) => (await chrome.scripting.executeScript({ target: { tabId: tab.id }, func, args }))[0].result
  try {
    if (!(await inTab(() => document.contentType === 'application/pdf'))) return null
  } catch {
    return null // 스크립트를 넣을 수 없는 탭
  }
  const info = await inTab(async () => {
    try {
      const r = await fetch(location.href, { cache: 'force-cache', credentials: 'include' })
      if (!r.ok) return null
      const b = await r.blob()
      if (!(await b.slice(0, 1024).text()).includes('%PDF')) return null
      globalThis.paperLensPdf = b
      return { size: b.size, url: location.href }
    } catch {
      return null
    }
  }).catch(() => null)
  if (!info) throw new Error('사이트가 이 PDF를 다시 내주지 않습니다(주소의 사용 시간이 끝났을 수 있음). 논문 페이지에서 PDF를 다시 연 뒤 누르거나, 내려받아 PaperLens에 올려 주세요.')
  // 탭에서 확장으로 넘길 수 있는 크기에 한도가 있어 나눠 넘긴다
  const STEP = 8 * 1024 * 1024
  const parts = []
  for (let at = 0; at < info.size; at += STEP) {
    const part = await inTab(async (from, to) => {
      const reader = new FileReader()
      const done = new Promise((resolve) => (reader.onloadend = resolve))
      reader.readAsDataURL(globalThis.paperLensPdf.slice(from, to))
      await done
      if (to >= globalThis.paperLensPdf.size) delete globalThis.paperLensPdf
      return reader.result
    }, [at, at + STEP])
    if (!part) throw new Error('PDF를 읽는 중에 탭이 바뀌었습니다. 그 PDF 탭에서 다시 눌러 주세요.')
    parts.push(await (await fetch(part)).blob())
  }
  return { blob: new Blob(parts, { type: 'application/pdf' }), url: info.url, name: fileName({ headers: new Headers(), url: info.url }) }
}

// pdf.js 보기 화면(viewer.html?file=<PDF 주소>)이면 그 PDF 주소도 후보로
function withViewerFile(url) {
  try {
    const f = new URL(url).searchParams.get('file')
    return f ? [url, new URL(f, url).href] : [url]
  } catch {
    return [url]
  }
}

// 탭의 모든 틀에서 끼워 넣은 문서 주소를 모은다(크롬 PDF 화면 등 스크립트를 못 넣는 탭은 빈 목록)
async function embeddedUrls(tab) {
  if (!tab?.id) return []
  try {
    const res = await chrome.scripting.executeScript({
      target: { tabId: tab.id, allFrames: true },
      func: () => [...document.querySelectorAll('embed[src], iframe[src], object[data]')].map((e) => e.src || e.data),
    })
    return res.flatMap((r) => r.result || [])
  } catch {
    return []
  }
}

function fileName(r, url) {
  const cd = r.headers.get('content-disposition') || ''
  const m = cd.match(/filename\*=(?:UTF-8'')?([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i)
  let name = ''
  try {
    name = m ? decodeURIComponent(m[1].trim().replace(/^"|"$/g, '')) : decodeURIComponent(new URL(r.url || url).pathname.split('/').pop() || '')
  } catch {}
  name = name.replace(/[\/:*?"<>|]/g, '_') || 'paper'
  return /\.pdf$/i.test(name) ? name : name + '.pdf'
}
