// 기능 페이지(frontend/src/welcome/Features.tsx)의 사진 → frontend/public/landing/{ko,en}-ft-*.webp (모두 8:5, 폭 1120).
// 화면에 보이는 논문은 KAN 샘플뿐이어야 한다: 실제 data 복사본으로 켠 서버에는 돌리지 않는다.
//
// 1) 체험판 사진(1~4묶음과 7.1): 빈 폴더로 체험판 시험 서버를 켜고
//      .venv\Scripts\python.exe tools\dev\test_server.py <빈 폴더> --demo --fake-ai --build --port 8799
//      node tools/dev/feature_shots.mjs demo [ko|en …] [사진 이름 …]
// 2) 설치판 사진(5.3 info, 5.4 folders, 7.2 export): 빈 폴더를 --demo로 한 번 켜 DB를 만든 뒤 끄고, 같은 폴더를 --demo 없이 켜서
//      .venv\Scripts\python.exe tools\dev\test_server.py <같은 폴더> --fake-ai --build --port 8799
//      node tools/dev/feature_shots.mjs app [ko|en …] [사진 이름 …]
// 3) 공유용 그림 og-ko.png·og-en.png(1200×630): 서버 없이 `node tools/dev/feature_shots.mjs og` (위에서 찍은 ft-overlay를 쓴다)
// 5.5 폴더 추천은 사진이 없다: 가짜 AI의 이유 글이 그대로 보인다.
// 포트는 환경 변수 PL_URL(기본 http://127.0.0.1:8799). playwright-core는 npx 캐시의 것을 쓴다(check/browser.mjs와 같음), 브라우저는 엣지.
// 설치판의 저자·연도·핵심 방법은 가짜 AI의 값 대신 샘플 논문의 실제 값(samplePaper.ts)을 답으로 준다.
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '../..')
const OUT = join(ROOT, 'frontend/public/landing/')
const URL_ = process.env.PL_URL || 'http://127.0.0.1:8799'
const KAN = join(ROOT, 'frontend/public/sample/kan.pdf')

function playwright() {
  const dirs = [process.env.LOCALAPPDATA && join(process.env.LOCALAPPDATA, 'npm-cache'), join(homedir(), '.npm')]
    .filter(Boolean)
    .map((d) => join(d, '_npx'))
    .filter(existsSync)
    .flatMap((d) => readdirSync(d).map((x) => join(d, x, 'node_modules', 'playwright-core')))
    .filter((d) => existsSync(join(d, 'package.json')))
  if (!dirs.length) throw new Error('playwright-core가 npx 캐시에 없습니다. npx -y playwright-core --version 을 한 번 돌리세요')
  const version = (d) => JSON.parse(readFileSync(join(d, 'package.json'), 'utf8')).version
  dirs.sort((a, b) => version(a).includes('-') - version(b).includes('-') || version(b).localeCompare(version(a), 'en', { numeric: true }))
  return createRequire(import.meta.url)(dirs[0])
}

const [mode, ...args] = process.argv.slice(2)
if (!['demo', 'app', 'og'].includes(mode)) throw new Error('첫 인자는 demo, app, og 가운데 하나 (파일 머리글 참고)')
const langs = args.filter((a) => /^(ko|en)$/.test(a))
const only = args.filter((a) => !/^(ko|en)$/.test(a))

const wait = (p, ms) => p.waitForTimeout(ms)
const dock = (p) => p.addStyleTag({ content: '.r3-dock{display:none!important}' })
const scroll = (p, dy) => p.evaluate((dy) => (document.querySelector('.pane-main .pdf-container').scrollTop += dy), dy)
const drag = async (p, r, x0, y0, x1, y1) => {
  await p.mouse.move(r.x + x0, r.y + y0)
  await p.mouse.down()
  await p.mouse.move(r.x + x1, r.y + y1, { steps: 12 })
  await p.mouse.up()
  await wait(p, 500)
}
const para = (p, re) => p.locator('.pl-tr').filter({ hasText: re }).first()
const mid = (y) => ({ x: 85, y, width: 830, height: 518.75 })
const ARNOLD = /Arnold 표현 정리에서/
/** Fig. 1 그림을 누른다: 그림 설명 문단(s12)의 바로 위 */
const clickFig = async (p) => {
  const cap = p.locator('.pl-tr[data-seg="s12"]')
  for (let i = 0; i < 6; i++) {
    const y = (await cap.boundingBox()).y
    if (Math.abs(y - 480) < 40) break
    await scroll(p, y - 480)
    await wait(p, 700)
  }
  const r = await cap.boundingBox()
  await p.mouse.move(r.x + r.width / 2, r.y - 150)
  await wait(p, 200)
  await p.mouse.click(r.x + r.width / 2, r.y - 130)
  await wait(p, 900)
}

// ---- 체험판: 샘플 논문의 읽기 화면. [폭, 높이, AI 칸, 할 일 → 자를 네모(없으면 화면 전체)] ----
const DEMO = {
  views: [1000, 625, 0, async (p) => { await p.keyboard.press('3'); await wait(p, 1500) }],
  dual: [1000, 625, 0, async (p) => { await p.keyboard.press('d'); await wait(p, 1800); await dock(p) }],
  toc: [1000, 625, 0, async (p) => { await dock(p); await p.keyboard.press('c'); await wait(p, 1200) }],
  jump: [1000, 625, 0, async (p) => {
    await dock(p)
    const l = p.locator('.pl-tr .xref[data-xt="fig"]').first()
    await l.scrollIntoViewIfNeeded()
    await l.click()
    await wait(p, 900)
  }],
  hover: [1280, 800, 0, async (p) => {
    await dock(p)
    const sel = '.pl-tr .xref[data-xt="fig"]'
    // 앱이 연 직후에 '읽던 자리'로 되돌릴 수 있어 링크가 자리에 올 때까지 다시 굴린다
    for (let i = 0; i < 4; i++) {
      const top = await p.evaluate((s) => document.querySelector(s).getBoundingClientRect().top, sel)
      if (Math.abs(top - 130) < 20) break
      await scroll(p, top - 130)
      await wait(p, 900)
    }
    await p.hover(sel)
    await p.waitForSelector('.pl-link-pop', { state: 'visible' })
    await wait(p, 900)
    const r = await p.locator(sel).first().boundingBox()
    const q = await p.locator('.pl-link-pop').boundingBox()
    const h = Math.max(450, q.y + q.height - r.y + 90)
    return { x: Math.max(0, r.x - 210), y: r.y - 60, width: h * 1.6, height: h }
  }],
  overlay: [1280, 800, 0, async (p) => { await dock(p); await scroll(p, 90); await wait(p, 900); return { x: 120, y: 60, width: 1040, height: 650 } }],
  orig: [1280, 800, 0, async (p) => {
    await dock(p)
    await scroll(p, 90)
    await wait(p, 600)
    await p.keyboard.press('1')
    await wait(p, 1300)
    return { x: 120, y: 60, width: 1040, height: 650 }
  }],
  para: [1000, 700, 0, async (p) => {
    await dock(p)
    const r = await para(p, ARNOLD).boundingBox()
    await p.mouse.move(r.x + 60, r.y + 40)
    await wait(p, 400)
    await p.locator('.pl-tr-chip:visible').first().click()
    await wait(p, 600)
    return mid(r.y - 90)
  }],
  sync: [1100, 688, 0, async (p) => {
    await dock(p)
    await p.keyboard.press('3')
    await wait(p, 1500)
    for (let i = 0; i < 4; i++) { await p.keyboard.press('='); await wait(p, 250) }
    await wait(p, 700)
    const r = await p.locator('.tp-seg[data-seg="s4"] .tp-ko').boundingBox()
    await p.mouse.move(r.x + 180, r.y + 60)
    await wait(p, 300)
    await p.mouse.move(r.x + 190, r.y + 62)
    await wait(p, 1500)
    return { x: 60, y: 45, width: 1000, height: 625 }
  }],
  summary: [1120, 700, 1, async (p, lang) => {
    await dock(p)
    await p.addStyleTag({ content: '.pl-quote-flash{animation:none!important;background:rgba(255,194,61,.55)!important}' })
    await p.evaluate((slow) => {
      const li = [...document.querySelectorAll('.col-ai li')].find((e) => e.textContent.includes(slow))
      const chip = [...li.querySelectorAll('button,a,span')].find((e) => !e.children.length && e.textContent.trim() === 'p.2')
      chip.scrollIntoView({ block: 'center' })
      chip.click()
    }, lang === 'ko' ? '10배' : '10x')
    await wait(p, 1500)
    return { x: 320, y: 50, width: 800, height: 500 }
  }],
  select: [1000, 700, 0, async (p) => {
    await dock(p)
    await p.keyboard.press('1')
    await wait(p, 1200)
    const a = await p.locator('.textLayer span').filter({ hasText: 'promising alternatives' }).first().boundingBox()
    await drag(p, a, 2, a.height / 2, a.width * 0.5, a.height / 2 + 22)
    return mid(a.y - 110)
  }],
  figask: [1120, 700, 0, async (p) => {
    await dock(p)
    await clickFig(p)
    const m = await p.locator('.region-mark').boundingBox()
    return { x: 320, y: Math.max(52, m.y - 60), width: 800, height: 500 }
  }],
  card: [1280, 800, 0, async (p, lang) => {
    await dock(p)
    const r = await para(p, ARNOLD).boundingBox()
    await drag(p, r, 4, 12, 420, 36)
    await p.click('[data-sc="sel-ask"]')
    await wait(p, 400)
    await p.keyboard.type(lang === 'ko' ? 'KAN은 MLP와 무엇이 다른가요?' : 'How is a KAN different from an MLP?')
    await p.keyboard.press('Enter')
    await wait(p, 3500)
    return { x: 560, y: r.y - 50, width: 720, height: 450 }
  }],
  quote: [1120, 700, 1, async (p) => {
    await dock(p)
    await p.keyboard.press('q')
    await wait(p, 900)
    const r = await p.locator('.col-ai .md, .col-ai .answer, .col-ai p').first().boundingBox()
    await drag(p, r, 4, 10, r.width - 60, 34)
    return { x: 480, y: 50, width: 640, height: 400 }
  }],
  hl: [1000, 700, 0, async (p) => {
    await dock(p)
    const r = await para(p, ARNOLD).boundingBox()
    const lh = 20.5
    await drag(p, r, 4, 10, 640, 10)
    await wait(p, 400)
    await p.keyboard.press('h')
    await wait(p, 1000)
    await drag(p, r, 90, 10 + lh * 2, 560, 10 + lh * 2)
    await p.keyboard.press('u')
    await wait(p, 700)
    await drag(p, r, 4, 10 + lh * 4, 210, 10 + lh * 4)
    await wait(p, 300)
    return mid(r.y - 90)
  }],
  memo: [1000, 700, 0, async (p, lang) => {
    await dock(p)
    await p.keyboard.press('m')
    await p.mouse.click(620, 330)
    await wait(p, 600)
    await p.keyboard.type(lang === 'ko' ? 'MLP와 다른 점: 활성화 함수가 엣지에 있다' : 'Key difference from MLPs: activations sit on edges')
    await wait(p, 300)
    return mid(150)
  }],
  note: [1120, 700, 0, async (p) => {
    await dock(p)
    await clickFig(p)
    await p.click('[data-sc="tool-note"]')
    await wait(p, 1800)
    return { x: 320, y: 50, width: 800, height: 500 }
  }],
  // 설치판에만 있는 기능이지만 메뉴 모양은 체험판과 같고, 번역이 있는 화면은 샘플뿐이라 여기서 찍는다
  pdfsave: [1000, 625, 0, async (p, lang) => {
    await p.getByText(lang === 'ko' ? '겹쳐 보기' : 'Overlay', { exact: true }).last().hover()
    await wait(p, 800)
    return { x: 100, y: 125, width: 800, height: 500 }
  }],
}

// ---- 설치판: 서재 ----
const api = async (method, path, body) => {
  const form = body instanceof FormData
  const r = await fetch(URL_ + path, {
    method,
    headers: { 'X-PaperLens': '1', ...(body && !form ? { 'Content-Type': 'application/json' } : {}) },
    body: body && !form ? JSON.stringify(body) : body,
  })
  if (!r.ok) throw new Error(`${method} ${path} → ${r.status} ${await r.text()}`)
  return r.json()
}

/** KAN 한 편만 있는 서재를 그 언어의 폴더와 함께 차린다 */
async function library(lang) {
  let lib = await api('GET', '/api/papers')
  if (!lib.papers.length) {
    const form = new FormData()
    form.append('file', new Blob([readFileSync(KAN)], { type: 'application/pdf' }), 'kan.pdf')
    await api('POST', '/api/papers', form)
    do {
      await new Promise((r) => setTimeout(r, 1000))
      lib = await api('GET', '/api/papers')
    } while (lib.papers[0].status !== 'ready')
  }
  if (lib.papers.length !== 1 || !/^KAN/.test(lib.papers[0].title)) throw new Error('KAN 한 편만 있는 시험 폴더가 아닙니다')
  await api('PUT', '/api/settings', { uiLanguage: lang })
  for (const f of lib.folders) if (!f.parentId) await api('DELETE', `/api/folders/${f.id}`)
  const [top, sub, later] = lang === 'ko' ? ['신경망', 'KAN', '읽을 논문'] : ['Neural networks', 'KAN', 'To read']
  const add = async (name, parent) => {
    await api('POST', '/api/folders', { name, parent })
    return (await api('GET', '/api/papers')).folders.find((f) => f.name === name && f.parentId === parent).id
  }
  const topId = await add(top, null)
  const subId = await add(sub, topId)
  await add(later, null)
  const pid = lib.papers[0].id
  await api('PUT', `/api/papers/${pid}/folders`, { folders: [subId] })
  return { pid, later }
}

const APP = {
  // 5.3: 서재 줄에 저자·연도·핵심 방법
  info: [1100, 688, async (p) => {
    const r = await p.locator('.a-row').first().boundingBox()
    return { x: r.x + 6, y: r.y - 64, width: 600, height: 375 }
  }],
  // 5.4: 논문을 폴더에 끌어다 놓는 중
  folders: [900, 563, async (p, { later }) => {
    const row = await p.locator('.a-row').first().boundingBox()
    const to = await p.locator('.lib-side').getByText(later, { exact: true }).boundingBox()
    await p.mouse.move(row.x + 200, row.y + row.height / 2)
    await p.mouse.down()
    await p.mouse.move(to.x + 40, to.y + to.height / 2, { steps: 20 })
    await wait(p, 500)
    return { x: 0, y: 0, width: 640, height: 400 }
  }],
  // 7.2: 서재 '⋯' 메뉴의 내보내기
  export: [900, 563, async (p) => {
    await p.click('.more-btn')
    await wait(p, 500)
    await p.locator('[role="menuitem"]').filter({ hasText: 'Markdown' }).hover()
    await wait(p, 300)
    return { x: 260, y: 76, width: 640, height: 400 }
  }],
}

const browser = await playwright().chromium.launch({ channel: 'msedge', headless: true })
const convert = await (await browser.newContext()).newPage()
/** PNG를 폭 1120의 WebP로 줄여 저장 */
async function save(name, png) {
  const b64 = await convert.evaluate(async (b64) => {
    const img = new Image()
    img.src = 'data:image/png;base64,' + b64
    await img.decode()
    const c = document.createElement('canvas')
    c.width = 1120
    c.height = 700
    const g = c.getContext('2d')
    g.imageSmoothingQuality = 'high'
    g.drawImage(img, 0, 0, 1120, 700)
    return c.toDataURL('image/webp', 0.84).split(',')[1]
  }, png.toString('base64'))
  writeFileSync(join(OUT, name + '.webp'), Buffer.from(b64, 'base64'))
  console.log(name)
}

/** 공유용 그림: 왼쪽에 로고와 한 줄, 오른쪽에 겹쳐 보기 사진. 밝은 화면 색 */
async function og(lang) {
  const data = (path, type) => `data:${type};base64,` + readFileSync(join(ROOT, path)).toString('base64')
  const logo = readFileSync(join(ROOT, 'frontend/src/welcome/SiteChrome.tsx'), 'utf8')
    .match(/<svg width="24"[\s\S]*?<\/svg>/)[0]
    .replace('width="24" height="24"', 'width="64" height="64"')
    .replace(/stroke(Width|Linejoin|Linecap)/g, (_, k) => 'stroke-' + k.toLowerCase())
    .replace('var(--logo-handle)', '#1d3a8f')
    .replace('var(--logo-ring)', '#2f6fe0')
  const line = lang === 'ko' ? '영어 논문 PDF 번역,<br>모양 그대로' : 'Translate papers right on the PDF.'
  const p = await (await browser.newContext({ viewport: { width: 1200, height: 630 } })).newPage()
  await p.setContent(`<html lang="${lang}"><style>
    @font-face { font-family: S; font-weight: 700; src: url(${data('frontend/src/fonts/pl-sans-kr-700.woff2', 'font/woff2')}) }
    @font-face { font-family: H; font-weight: 100 900; src: url(${data('frontend/src/fonts/hahmlet-var.woff2', 'font/woff2')}) }
    body { margin: 0; width: 1200px; height: 630px; overflow: hidden; background: #f3f3f3; color: #1a1a1a; word-break: keep-all }
    .brand { position: absolute; left: 64px; top: 150px; display: flex; align-items: center; gap: 14px; font: 700 40px S }
    h1 { position: absolute; left: 64px; top: 242px; width: 470px; margin: 0; font: 700 52px/1.32 H, serif; letter-spacing: -0.025em }
    img { position: absolute; left: 560px; top: 115px; width: 640px; height: 400px; border: 1px solid #d1d1d1; border-right: 0; border-radius: 14px 0 0 14px; box-shadow: 0 16px 40px -18px rgba(0, 0, 0, 0.3) }
  </style><div class="brand">${logo}<span>PaperLens</span></div><h1>${line}</h1><img src="${data(`frontend/public/landing/${lang}-ft-overlay.webp`, 'image/webp')}"></html>`)
  await p.evaluate(() => Promise.all([document.fonts.ready, document.querySelector('img').decode()]))
  const png = await p.screenshot()
  writeFileSync(join(OUT, `og-${lang}.png`), png)
  console.log(`og-${lang}.png ${Math.round(png.length / 1024)}KB`)
  if (png.length > 300 * 1024) throw new Error('300KB를 넘음')
  await p.context().close()
}
if (mode === 'og') {
  for (const lang of langs.length ? langs : ['ko', 'en']) await og(lang)
  await browser.close()
  process.exit()
}

const shots = mode === 'demo' ? DEMO : APP
const names = Object.keys(shots).filter((n) => !only.length || only.includes(n))
for (const lang of langs.length ? langs : ['ko', 'en']) {
  const lib = mode === 'app' ? await library(lang) : null
  const one = async (n) => {
    const [width, height, ...rest] = shots[n]
    const fn = rest.at(-1)
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, locale: lang === 'ko' ? 'ko-KR' : 'en-US', colorScheme: 'light' })
    await ctx.addInitScript(
      ([lang, ai]) => {
        for (const [k, v] of [['pl.onboarded.v1', '1'], ['pl.aha.dismissed.v1', '1'], ['pl.barHint', '1'], ['pl.lang', lang], ['pl.aiOpen', ai], ['pl.theme', 'light']]) localStorage.setItem(k, v)
      },
      [lang, String(mode === 'demo' ? rest[0] : 0)],
    )
    const p = await ctx.newPage()
    p.setDefaultTimeout(10000)
    try {
      if (mode === 'demo') {
        await p.goto(URL_ + '/#/paper/sample')
        await p.mouse.move(width / 2, 27) // 위 띠의 빈 곳(화면 가운데면 그 문단에 마우스 올림 표시가 찍힌다)
        await p.waitForSelector('.pl-tr-layer .pl-tr', { timeout: 30000 })
        await wait(p, 1300)
      } else {
        const info = { method: 'KAN (learnable activations on edges)', keywords: ['Kolmogorov-Arnold Networks', 'MLP'], authors: 'Ziming Liu, Yixuan Wang, Sachin Vaidya et al.', year: '2024' }
        await p.route('**/api/method-names', (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ methods: { [lib.pid]: info } }) }))
        await p.goto(URL_ + '/#/')
        await p.getByText('Ziming Liu', { exact: false }).first().waitFor()
        await p.addStyleTag({ content: 'footer:has(> code) { display: none !important }' }) // 저장 폴더 경로(윈도우 사용자 이름)가 찍히지 않게
        await wait(p, 1000)
      }
      const clip = await fn(p, mode === 'demo' ? lang : lib)
      await save(`${lang}-ft-${n}`, await p.screenshot(clip ? { clip } : {}))
    } catch (e) {
      console.log(lang, n, '실패:', e.message.split('\n')[0])
      process.exitCode = 1
    }
    await ctx.close()
  }
  // 설치판은 언어·폴더가 서버에 하나라 언어마다 차례로, 그 안에서는 넷씩 함께
  for (let i = 0; i < names.length; i += 4) await Promise.all(names.slice(i, i + 4).map(one))
}
await browser.close()
