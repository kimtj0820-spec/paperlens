// 화면 사진(shots.mjs)과 기능 확인(features.mjs)이 함께 쓰는 것: 엣지 켜기, 자료·시각·움직임을 고정한 새 창, 화면이 멈출 때까지 기다리기.
// playwright-core는 저장소에 넣지 않고 npx 캐시에 있는 것을 쓴다(없으면 `npx -y playwright-core --version`을 한 번 돌린다).
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { homedir } from 'node:os'
import { join } from 'node:path'

export const URL_ = process.env.PL_URL || 'http://127.0.0.1:8799'
export const BASE = process.env.PL_BASE
export const config = JSON.parse(readFileSync(join(BASE, 'config.json'), 'utf8'))

const NPX = [process.env.npm_config_cache, process.env.LOCALAPPDATA && join(process.env.LOCALAPPDATA, 'npm-cache'), join(homedir(), '.npm')].filter(Boolean).map((d) => join(d, '_npx'))

function playwright() {
  // 여러 개면 정식 판 가운데 가장 새것으로: 같은 PC에서는 늘 같은 것을 고른다
  const found = NPX.filter(existsSync)
    .flatMap((d) => readdirSync(d).map((x) => join(d, x, 'node_modules', 'playwright-core')))
    .filter((d) => existsSync(join(d, 'package.json')))
    .map((d) => ({ d, v: JSON.parse(readFileSync(join(d, 'package.json'), 'utf8')).version }))
    .sort((a, b) => a.v.includes('-') - b.v.includes('-') || b.v.localeCompare(a.v, 'en', { numeric: true }) || a.d.localeCompare(b.d))
  if (!found.length) throw new Error('playwright-core가 npx 캐시에 없습니다. npx -y playwright-core --version 을 한 번 돌리세요')
  return createRequire(import.meta.url)(found[0].d)
}

// 부분만 덧그리기(partial raster)를 끈다: 켜 두면 그린 차례에 따라 둥근 모서리의 점 몇 개가 달라진다
export const launch = () =>
  playwright().chromium.launch({ channel: 'msedge', headless: true, timeout: 600000, args: ['--disable-gpu', '--force-color-profile=srgb', '--disable-lcd-text', '--disable-partial-raster', '--disable-composited-antialiasing'] })

export const SIZES = { pc: { width: 1440, height: 900 }, ph: { width: 390, height: 844 } }

/** 시험 서버에 묻는 요청마다 새 연결을 쓴다: 서버는 5초 쉰 연결을 끊는데, 디스크가 밀려 이 프로그램이 그만큼 멈췄다 깨면 끊긴 연결을 다시 쓰다 실패한다 */
export const FRESH = { Connection: 'close' }

const answers = new Map() // freeze일 때 서버의 답(주소마다 한 번)

/** 새 창 하나(저장된 것이 없는 새 브라우저처럼). 시각은 now에서 시작해 그대로 흐른다. en: 화면 언어만 영어로(서버 설정은 그대로)
 *  freeze: 서버에 쓰는 요청을 보내지 않고 '지금은 안 됨'(503)으로 답한다(장면끼리 서로의 자료를 바꾸지 않아 차례·동시 실행과 상관없이 같은 사진) */
export async function open(browser, { size = 'pc', dark = false, en = false, now = '2026-12-23T03:00:00Z', ls = {}, freeze = false, position = null } = {}) {
  const phone = size === 'ph'
  const ctx = await browser.newContext({
    viewport: SIZES[size],
    isMobile: phone,
    hasTouch: phone,
    locale: en ? 'en-US' : 'ko-KR',
    timezoneId: 'Asia/Seoul',
    colorScheme: dark ? 'dark' : 'light',
    reducedMotion: 'reduce',
    acceptDownloads: true,
    permissions: ['clipboard-read', 'clipboard-write'],
  })
  await ctx.addInitScript(
    ([now, ls]) => {
      const off = Date.parse(now) - Date.now()
      const Real = Date
      // eslint-disable-next-line no-global-assign
      Date = class extends Real {
        constructor(...a) {
          super(...(a.length ? a : [Real.now() + off]))
        }
        static now = () => Real.now() + off
      }
      // 답을 기다리는 요청 수(late가 본다)
      const ask = window.fetch
      window.asking = 0
      window.fetch = (...a) => { window.asking++; return ask(...a).finally(() => window.asking--) }
      if (!sessionStorage.getItem('check')) {
        sessionStorage.setItem('check', '1') // 다시 읽기(reload)에서는 그동안 앱이 저장한 것을 둔다
        for (const [k, v] of Object.entries(ls)) v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v)
      }
    },
    [now, { 'pl.onboarded.v1': '1', 'pl.aha.dismissed.v1': '1', 'pl.barHint': '1', 'pl.lang': en ? 'en' : 'ko', 'pl.theme': dark ? 'dark' : 'light', ...ls }],
  )
  const p = await ctx.newPage()
  p.errors = []
  p.on('pageerror', (e) => e.name === 'AbortError' || p.errors.push(String(e).slice(0, 300))) // 요청을 일부러 끊은 것(AbortError)은 오류가 아니다
  // 바깥 인터넷은 막는다(글꼴·광고·통계가 사진을 흔들지 않게)
  await ctx.route((u) => u.hostname !== '127.0.0.1', (r) => r.abort())
  const json = (r, body) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(body) })
  /** 서버의 답. freeze면 자료가 바뀌지 않으므로 창마다 다시 묻지 않고 처음 받은 것을 나눠 쓴다(서재 목록을 만드는 데 오래 걸린다) */
  const ask = async (r) => {
    const url = r.request().url()
    const get = () => fetch(url, { headers: FRESH }).then(async (x) => ({ status: x.status, headers: { 'content-type': x.headers.get('content-type') }, body: Buffer.from(await x.arrayBuffer()) }))
    if (!freeze) return get()
    if (!answers.has(url)) answers.set(url, get())
    return answers.get(url)
  }
  if (freeze)
    await ctx.route('**/api/**', async (r) => {
      if (r.request().method() !== 'GET') return r.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"시험: 쓰기 막음"}' })
      if (r.request().url().endsWith('/pdf')) return r.fallback()
      await r.fulfill(await ask(r)).catch(() => {}) // 창을 닫는 중
    })
  /** 서버의 GET 답을 고쳐서 준다. 창을 닫는 중이면 그만둔다(열려 있는데 실패하면 화면이 답을 못 받아 그 장면이 실패한다) */
  const patch = (url, fix) =>
    ctx.route(url, async (r) => {
      if (r.request().method() !== 'GET') return r.fallback()
      try {
        const v = JSON.parse((await ask(r)).body)
        fix(v)
        await json(r, v)
      } catch {}
    })
  // 이 PC의 사정(자료 크기, 기본 PDF 앱)이 찍히지 않게
  await patch('**/api/settings*', (v) => {
    v.dataBytes = 123456789
    v.dataDir = v.dataDir.replace(/tmp-\d+(?=[\\/][^\\/]*$)/, 'tmp') // 8798로 돌 때의 복사본 자리(common.py TMP)
    if (en) v.settings.uiLanguage = 'en'
  })
  await ctx.route('**/api/system/pdf-open', (r) => (r.request().method() === 'GET' ? json(r, { supported: true, registered: false, isDefault: false }) : r.abort()))
  if (position) await patch(/\/api\/papers\/[0-9a-f]{20}$/, (v) => (v.paper.position = { offset: 0, scale: 'page-width', seg: null, orig: [], ...position }))
  return p
}

/** 서버를 데운다: 켠 뒤 첫 서재 목록은 논문 68편의 파일을 디스크에서 읽느라 오래 걸린다 */
export const warm = () => fetch(URL_ + '/api/papers').then((r) => r.json())

/** 해시 주소로 연다 */
export const go = (p, hash = '#/') => p.goto(URL_ + (hash.startsWith('/') ? '' : '/') + hash)

/** 앞의 동작이 부른 굴러감이 다 끝날 때까지: 기다리던 타이머가 돈 뒤, 네 번 그리는 동안 scroll 알림이 없을 때.
 *  앱이 자리를 옮기면 scrollTop은 바로 바뀌지만 알림은 다음 그리기 때 온다. 그 사이에 마우스를 올리거나 메뉴를 열면 늦게 온 알림이 그것을 닫는다 */
export const calm = (p) =>
  p.evaluate(() => new Promise((ok) => {
    let quiet = 0
    const moved = () => { quiet = 0 }
    const tick = () => {
      if (++quiet < 5) return requestAnimationFrame(tick)
      removeEventListener('scroll', moved, true)
      ok()
    }
    addEventListener('scroll', moved, true)
    setTimeout(() => requestAnimationFrame(tick))
  }))

/** 화면 안으로 굴려 놓고 멈춘 것을 돌려준다. 굴러가면 닫히는 것(미리보기·메뉴)을 띄울 때: (await into(p.locator(…))).hover() */
export async function into(loc) {
  await loc.scrollIntoViewIfNeeded()
  await calm(loc.page())
  return loc
}

/** 원문에서 찾기 칸을 연다. 앱은 칸을 펼친 다음 차례(타이머)에 칸의 글을 모두 고른다: 그 뒤에 써야 한다 */
export async function openFind(p) {
  await p.keyboard.press('Control+f')
  await p.waitForFunction(() => document.activeElement?.matches('.r3-find .find input'))
  await calm(p)
}

// 앱은 논문을 열고 1.5초 동안 0.05초마다 '읽던 자리'로 되돌린다(PdfPane.tsx restorePosition). 그 안에 보기를 바꾸거나 굴리면 다른 자리에 멈춘다.
// 그 시간을 바꾸면 여기도 바꾼다
const RESTORE_MS = 1600

/** 읽기 화면: 보이는 쪽이 모두 그려지고 글자 층까지 올라오고, 앱이 읽던 자리로 되돌리기를 끝낼 때까지 */
export async function readerReady(p) {
  await p.waitForSelector('.r3-dock')
  await p.waitForFunction((ms) => {
    const boxes = [...document.querySelectorAll('.pdf-container')].filter((e) => e.offsetParent && e.clientWidth > 0)
    const now = performance.now()
    // 되돌리기는 쪽이 만들어지는 순간 시작한다: 칸마다 첫 쪽을 처음 본 때부터 잰다(논문을 바꾸면 쪽도 새것이다)
    const restored = boxes.map((box) => box.querySelector('.page')).map((e) => e && now - (e.firstSeen ??= now) > ms)
    return restored.every(Boolean) && boxes.every((box) => {
      const r = box.getBoundingClientRect()
      const seen = [...box.querySelectorAll('.page')].filter((e) => {
        const q = e.getBoundingClientRect()
        return q.bottom > r.top && q.top < r.bottom && q.height > 0
      })
      return seen.length && seen.every((e) => e.dataset.loaded === 'true' && e.querySelector('canvas') && e.querySelector('.textLayer')?.childElementCount)
    })
  }, RESTORE_MS)
  await calm(p)
}

/** 아직 답을 못 받은 요청이나 안 온 그림(lazy면 보이는 것만: 나머지는 받지 않는다)이 있는가. networkidle은 창마다 한 번 이루어지면 그 뒤에 시작한 것(loading=lazy 그림 등)은 기다려 주지 않고,
 *  playwright의 requestfinished는 도중에 끊긴 요청에 오지 않기도 해서 화면 안에서 본다 */
const late = (p) =>
  p.evaluate(() => {
    const imgs = [...document.images].filter((e) => !e.complete)
    if (window.asking || imgs.some((e) => e.loading !== 'lazy')) return true // 화면 밖의 그림도 오면 자리를 민다
    if (!imgs.length) return false
    return new Promise((ok) => {
      const io = new IntersectionObserver((es) => { io.disconnect(); ok(es.some((e) => e.isIntersecting)) })
      imgs.forEach((e) => io.observe(e))
    })
  })

/** 글꼴·그림·보내던 요청이 끝나고, 0.4초 사이를 둔 세 장이 점까지 같아질 때까지 기다려 그 사진을 돌려준다 */
export async function still(p, fullPage = false) {
  await p.waitForLoadState('networkidle')
  await p.evaluate(async () => {
    await document.fonts.ready
    // 그림을 한 번 숨겼다 다시 그린다: 그림이 첫 그리기보다 먼저 왔는지에 따라 둥근 모서리가 한 번 또는 두 번 칠해져 점 몇 개가 달라진다
    const seen = [...document.images].filter((e) => getComputedStyle(e).visibility === 'visible')
    const frame = () => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)))
    const was = seen.map((e) => e.style.visibility)
    seen.forEach((e) => (e.style.visibility = 'hidden'))
    await frame()
    seen.forEach((e, i) => (e.style.visibility = was[i]))
    await frame()
  })
  let same = 0
  let last = await shot(p, fullPage)
  const end = Date.now() + 180000 // 다른 기다림과 같은 한도: 디스크가 밀리면 쪽 하나 그리는 데 수십 초가 걸린다
  while (Date.now() < end) {
    await p.waitForTimeout(400)
    const next = await shot(p, fullPage)
    same = next.equals(last) && !(await late(p)) ? same + 1 : 0
    last = next
    if (same === 2) return last
  }
  throw new Error('화면이 멈추지 않음')
}
const shot = (p, fullPage) => p.screenshot({ fullPage, animations: 'disabled', caret: 'hide' })

/** 일감을 n개씩 동시에 */
export async function pool(items, n, run) {
  const q = [...items]
  await Promise.all(Array.from({ length: Math.min(n, q.length) }, async () => { while (q.length) await run(q.shift()) }))
}

