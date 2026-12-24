// 화면 사진: 정해 둔 장면을 컴퓨터·휴대폰 너비, 밝게·어둡게(고른 장면은 영어도) 찍는다. 견주기는 compare_shots.py.
// 사용(serve.py가 시험 서버를 켜고 부른다): shots.mjs <사진 폴더> [이름에 든 글…]   체험판은 PL_DEMO=1
// 장면은 서버의 자료를 바꾸지 않는다(browser.mjs open의 freeze): 어떤 차례로, 몇 개를 동시에 찍어도 같은 사진이다.
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { URL_, config, go, into, launch, open, openFind, pool, readerReady, still, warm } from './browser.mjs'

const [OUT, ...ONLY] = process.argv.slice(2)
const { paper, paper2, chat, folder, search, find } = config.ui
const ALL = ['pc-light', 'pc-dark', 'ph-light', 'ph-dark']
const EN = [...ALL, 'pc-light-en']
const PC = ['pc-light', 'pc-dark']

/** 표시가 많은 쪽(8쪽)의 메모가 붙은 문단: 번역만 보는 화면을 거기로 */
const memoSeg = process.env.PL_DEMO ? '' : (await (await fetch(`${URL_}/api/papers/${paper}/marks`)).json()).marks.find((m) => m.kind === 'memo' && m.page === 8).seg

// ---- 자주 쓰는 동작 ----
const lib = (p) => p.waitForSelector('.a-list .a-row')
const phone = (p) => p.viewportSize().width < 700
/** 서재 사이드바(휴대폰은 서랍을 먼저 연다)의 한 줄 */
const side = async (p, sel) => {
  if (phone(p)) await p.click('.side-open')
  await p.click('.lib-side ' + sel)
}
const press = async (p, ...keys) => { for (const k of keys) await p.keyboard.press(k) }
const aiTab = (k) => async (p) => {
  if (!(await p.locator('.col-ai').count())) await p.locator('[data-sc="ai"]').evaluate((e) => e.click())
  await p.locator('.ai-panel [role="tab"]').nth(k).click()
  await p.waitForTimeout(300)
}
/** 원문의 첫 문단에서 글을 고른다(글자 층의 줄 하나를 마우스로 긋는다) */
const selectText = async (p) => {
  const r = await p.evaluate(() => {
    const pane = document.querySelector('.pane-main .pdf-container').getBoundingClientRect()
    const s = [...document.querySelectorAll('.pane-main .textLayer span')].map((e) => e.getBoundingClientRect())
    const q = s.find((q) => q.width > 180 && q.height < 30 && q.top > pane.top + 260 && q.bottom < pane.bottom - 260)
    return { x: q.x, y: q.y + q.height / 2, w: q.width }
  })
  await p.mouse.move(r.x + 3, r.y)
  await p.mouse.down()
  await p.mouse.move(r.x + r.w / 2, r.y, { steps: 4 })
  await p.mouse.move(r.x + r.w - 6, r.y, { steps: 4 })
  await p.mouse.up()
  await p.waitForSelector('.floatbar')
}

// ---- 장면 [이름, 찍을 모양들, 창 설정, 주소, 동작] ----
const R = (page, view, more = {}) => ({ position: { page, view }, ls: { 'pl.barPin': '1', 'pl.aiOpen': '0', ...more } })
/** 읽기 화면. 동작은 저장된 자리로 다 옮겨 간 뒤에 한다: 그 전에 패널을 열거나 찾으면 몇 점 어긋난 자리에 멈추기도 한다 */
const reader = (name, kinds, id, opts, act) => [name, kinds, opts, `#/paper/${id}`, async (p) => { await readerReady(p); if (act) { await still(p); await act(p); await readerReady(p) } }]
const settings = (id) => [`settings-${id}`, id === 'ai' || id === 'keys' ? EN : ALL, {}, `#/settings/${id}`, (p) => p.waitForSelector('.dlg .st-sec, .dlg .sc-list')]

const AUTO = { analysis_version: 46, app_version: '0', platform: 'Windows' }
const POST = (n, x) => ({ id: `00000000-0000-4000-8000-00000000000${n}`, category: 'translation_ai', status: 'new', visibility: 'public', title: `시험 글 ${n}`, description: '정해 둔 시험 글입니다.', author_alias: '시험', source_lang: 'en', target_lang: 'ko', rating: 4, issue_tags: ['terminology'], has_private_data: false, consent_training: false, upvote_count: n, comment_count: n - 1, is_mine: n === 1, voted: n === 2, created_at: `2026-12-2${n}T01:00:00Z`, updated_at: `2026-12-2${n}T01:00:00Z`, ...x })
/** 피드백 서버 대신 정해 둔 글 두 개 */
const feedbackServer = async (p) => {
  const json = (r, body) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(body) })
  const posts = [POST(1), POST(2, { category: 'bug', status: 'resolved', rating: null, issue_tags: [] })]
  await p.route('**/api/feedback/config', (r) => json(r, { configured: true, url: 'http://127.0.0.1:1', urlFromEnv: false, hasBetaCode: true, betaCodeFromEnv: false, alias: '시험', testerId: '00000000-0000-4000-8000-000000000000', context: AUTO }))
  await p.route('**/api/feedback/posts?*', (r) => json(r, { posts, total: 2 }))
  await p.route('**/api/feedback/posts/0*', (r) => json(r, { post: posts[1], comments: [{ id: 'c1', post_id: posts[1].id, author_alias: '시험', body: '정해 둔 댓글', is_admin: false, created_at: '2026-12-22T02:00:00Z' }], private_payload: null }))
}

const LOCAL = [
  // 서재
  ['lib-all', EN, {}, '#/', lib],
  ['lib-star', ALL, {}, '#/', async (p) => { await lib(p); await side(p, '.nav-item.must') }],
  ['lib-folder', ALL, {}, '#/', async (p) => { await lib(p); await side(p, `.nav-item[data-drop="${folder}"]`) }],
  ['lib-search', EN, {}, '#/', async (p) => { await lib(p); await p.fill('.lib-search input', search) }],
  ['lib-search-none', ALL, {}, '#/', async (p) => { await lib(p); await p.fill('.lib-search input', 'zzzz') }],
  ['lib-read-filter', ALL, {}, '#/', async (p) => { await lib(p); await p.click('.read-filter .read') }],
  ['lib-pick', EN, {}, '#/', async (p) => {
    await lib(p)
    await p.click('.more-btn')
    await p.locator('.ctx-menu [role^="menuitem"]').first().click()
    for (const i of [0, 1, 3]) await p.locator('.a-row .paper-open').nth(i).click()
    await p.waitForSelector('.bulk-bar')
  }],
  ['lib-menu-more', ALL, {}, '#/', async (p) => { await lib(p); await p.click('.more-btn') }],
  ['lib-menu-sort', ALL, {}, '#/', async (p) => { await lib(p); await p.click('.sort-btn') }],
  ['lib-menu-paper', PC, {}, '#/', async (p) => { await lib(p); await (await into(p.locator('.a-row').nth(2))).click({ button: 'right' }) }],
  ['lib-menu-folder', PC, {}, '#/', async (p) => { await lib(p); await (await into(p.locator(`.nav-item[data-drop="${folder}"]`))).click({ button: 'right' }) }],
  ['lib-menu-pick-folder', ALL, {}, '#/', async (p) => { await lib(p); await (await into(p.locator('.r-folder').nth(1))).click() }],
  ['lib-menu-read', ALL, {}, '#/', async (p) => { await lib(p); await (await into(p.locator('.r-read').nth(1))).click() }],
  ['lib-side-off', PC, { ls: { 'pl-lib-side': 'off' } }, '#/', lib],
  ['lib-drawer', ['ph-light', 'ph-dark'], {}, '#/', async (p) => { await lib(p); await p.click('.side-open') }],
  ['lib-new-folder', PC, {}, '#/', async (p) => { await lib(p); await p.click('.nav-item.add') }],
  ['lib-rename', PC, {}, '#/', async (p) => { await lib(p); await (await into(p.locator('.a-row').nth(1))).click({ button: 'right' }); await p.locator('.ctx-menu [role^="menuitem"]').first().click() }],
  ['lib-empty', EN, { empty: true }, '#/', (p) => p.waitForSelector('.welcome-a')],
  // 읽기 화면
  reader('read-pdf', ALL, paper2, R(1, 'pdf')),
  reader('read-overlay', EN, paper2, R(1, 'overlay')),
  reader('read-overlay-2', ALL, paper2, R(4, 'overlay')),
  reader('read-dual', PC, paper2, R(1, 'overlay', { 'pl.dual': '1' })),
  reader('read-split', ALL, paper2, R(1, 'split')),
  reader('read-text', ALL, paper2, R(1, 'text')),
  reader('read-serif', PC, paper2, R(1, 'overlay', { 'pl.font': 'serif' })),
  reader('read-peek', PC, paper2, R(1, 'overlay'), (p) => press(p, 'o')),
  reader('read-toc', EN, paper2, R(1, 'overlay', { 'pl.toc': '1' })),
  reader('read-bar-hidden', PC, paper2, R(1, 'overlay', { 'pl.barPin': '0' }), async (p) => {
    await p.mouse.move(300, 60)
    await p.mouse.move(60, 400) // 논문 옆 빈 곳에서 가만히
    await p.waitForSelector('.reader[data-bar="hidden"]')
  }),
  reader('read-bar-hidden-tap', ['ph-light', 'ph-dark'], paper2, R(1, 'overlay', { 'pl.barPin': '0' }), async (p) => {
    await p.touchscreen.tap(195, 330)
    await p.waitForSelector('.reader[data-bar="hidden"]')
  }),
  reader('read-overlay-options', PC, paper2, R(1, 'overlay'), async (p) => { await p.hover('[data-sc="view-overlay"]'); await p.waitForSelector('#r3-ob:not([hidden])') }),
  reader('read-menu-more', ['ph-light', 'ph-dark'], paper2, R(1, 'overlay'), (p) => p.click('.s-more')),
  reader('read-find', ALL, paper2, R(1, 'pdf'), async (p) => {
    await openFind(p)
    await p.fill('.r3-find .find input', find.text)
    await press(p, 'Enter')
    // 앱은 쪽마다 세며 수를 늘려 간다: 다 세어 정해 둔 수가 될 때까지
    await p.locator('.find-count', { hasText: new RegExp(`/${find.count}$`) }).waitFor()
    await p.waitForSelector('.textLayer .highlight.selected')
  }),
  reader('read-select', PC, paper2, R(4, 'pdf'), selectText),
  reader('read-ask-box', PC, paper2, R(4, 'pdf'), async (p) => { await selectText(p); await p.click('[data-sc="sel-ask"]') }),
  reader('read-region-mode', ALL, paper2, R(1, 'pdf'), (p) => press(p, 'r')),
  reader('read-memo-mode', ALL, paper2, R(1, 'pdf'), (p) => press(p, 'm')),
  // 형광펜·밑줄·메모·질문 카드가 있는 쪽
  ...[2, 7, 8].flatMap((n) => [
    reader(`marks-p${n}-pdf`, ALL, paper, R(n, 'pdf')),
    reader(`marks-p${n}-overlay`, ALL, paper, R(n, 'overlay')),
  ]),
  reader('marks-split', PC, paper, R(8, 'split')),
  ['marks-text', ALL, R(8, 'text'), `#/paper/${paper}/${memoSeg}`, readerReady],
  reader('marks-bar', PC, paper2, R(4, 'pdf'), async (p) => {
    const b = await p.evaluate(() => { const r = [...document.querySelectorAll('.pane-main .pl-mk')].map((e) => e.getBoundingClientRect()).find((r) => r.top > 120 && r.bottom < 700 && r.width > 40); return { x: r.x + 20, y: r.y + r.height / 2 } })
    await p.mouse.click(b.x, b.y)
    await p.waitForSelector('.floatbar')
  }),
  // AI 패널
  reader('ai-summary', EN, paper, R(1, 'overlay', { 'pl.aiOpen': '1' }), aiTab(0)),
  reader('ai-chat', ALL, paper, R(1, 'overlay', { 'pl.aiOpen': '1' }), aiTab(1)),
  reader('ai-note', ALL, paper, R(1, 'overlay', { 'pl.aiOpen': '1' }), aiTab(2)),
  reader('ai-info', EN, paper, R(1, 'overlay', { 'pl.aiOpen': '1' }), aiTab(3)),
  ['ai-multi', ALL, R(1, 'overlay', { 'pl.aiOpen': '1' }), `#/paper/${paper}?chat=${chat}`, async (p) => { await readerReady(p); await still(p); await aiTab(4)(p) }],
  reader('ai-split-toc', PC, paper, R(1, 'split', { 'pl.aiOpen': '1', 'pl.toc': '1' })),
  // 설정
  ...['ai', 'model', 'screen', 'keys', 'usage', 'data'].map(settings),
  ['settings-list', ['ph-light', 'ph-dark'], {}, '#/settings', (p) => p.waitForSelector('.dlg.at-list')],
  // 여러 논문 대화
  ['multi-new', EN, { ls: { 'pl-lib-tab': 'chats' } }, '#/', (p) => p.waitForSelector('.nav-item.mc-lib-back')],
  ['multi-pick', PC, { ls: { 'pl-lib-tab': 'chats' } }, '#/', async (p) => { await p.locator('.mc-seg [role="tab"]').nth(1).click(); await p.locator('.mc-pk-row').nth(1).click() }],
  ['multi-chat', ALL, { ls: { 'pl-lib-tab': 'chats', 'pl-chat': String(chat) } }, '#/', (p) => p.waitForSelector('.mc-conv .answer')],
  // 피드백
  ['feedback-off', ALL, {}, '#/feedback', (p) => p.waitForSelector('.fb-modal')],
  ['feedback-list', EN, { before: feedbackServer }, '#/feedback', (p) => p.waitForSelector('.fb-modal >> text=시험 글 1')],
  ['feedback-detail', ALL, { before: feedbackServer }, '#/feedback', async (p) => { await p.click('.fb-modal >> text=시험 글 2'); await p.waitForSelector('.fb-comments') }],
  ['feedback-compose', ALL, { before: feedbackServer }, '#/feedback', async (p) => { await p.waitForSelector('.fb-modal >> text=시험 글 1'); await p.locator('.fb-modal header .btn.primary, .fb-modal .fb-head .btn.primary').first().click() }],
  // 안내
  ...[0, 1, 2, 3].map((n) =>
    reader(`tour-${n + 1}`, n ? ALL : EN, paper2, { position: { page: 1, view: 'overlay' }, ls: { 'pl.onboarded.v1': null, 'pl.aiOpen': '0' } }, async (p) => {
      await p.waitForSelector('.tour-card')
      for (let i = 0; i < n; i++) { await p.locator('.tour-card .btn.primary').click(); await still(p) } // 단계마다 화면이 바뀐다
    }),
  ),
  ...[0, 1, 2].map((n) => [`guide-${n + 1}`, n ? ALL : EN, {}, '#/', async (p) => {
    await lib(p)
    if (phone(p)) await p.click('.side-open')
    await p.locator('.side-bottom .nav-item').nth(2).click()
    await p.locator('.guide-modal [role="tab"]').nth(n).click()
  }]),
]

const DEMO = [
  ['demo-landing', EN, {}, '#/', (p) => p.waitForSelector('.lp-hero')],
  ['demo-landing-full', EN, { full: true }, '#/', (p) => p.waitForSelector('.lp-hero')],
  ['demo-app', EN, {}, '#/app', (p) => p.waitForSelector('.welcome-a')],
  reader('demo-sample', EN, 'sample', { ls: { 'pl.barPin': '1' } }),
  reader('demo-sample-split', PC, 'sample', { ls: { 'pl.barPin': '1' } }, (p) => press(p, '3')),
  ['demo-settings', ALL, {}, '#/settings/screen', (p) => p.waitForSelector('.dlg .st-sec')],
  ...['about', 'privacy', 'terms'].map((x) => [`demo-${x}`, ALL, { full: true }, '/' + x, (p) => p.waitForSelector('h1')]),
]

const jobs = (process.env.PL_DEMO ? DEMO : LOCAL)
  .flatMap(([name, kinds, opts, hash, act]) => kinds.map((k) => ({ name: `${name}.${k}`, k, opts, hash, act })))
  .filter((j) => !ONLY.length || ONLY.some((o) => j.name.includes(o)))
mkdirSync(OUT, { recursive: true })
const browser = await launch()
if (!process.env.PL_DEMO) await warm()
const bad = []
const t0 = Date.now()
const slow = []
await pool(jobs, Number(process.env.PL_JOBS || 6), async (j) => {
  const [size, theme, lang] = j.k.split('-')
  const t = Date.now()
  let p
  try {
    p = await open(browser, { size, dark: theme === 'dark', en: lang === 'en', freeze: true, ...j.opts })
    p.setDefaultTimeout(300000) // 디스크가 밀리면 화면이 열리는 데만 1분을 넘긴다. 기다릴 뿐, 사진은 점까지 같아야 한다
    if (j.opts.before) await j.opts.before(p)
    if (j.opts.empty) await p.route('**/api/papers', (r) => r.fulfill({ contentType: 'application/json', body: '{"papers":[],"folders":[],"batch":null}' }))
    await go(p, j.hash)
    await j.act(p)
    if (await p.locator('.page-error').count()) throw new Error('오류 화면이 떴다')
    writeFileSync(join(OUT, j.name + '.png'), await still(p, j.opts.full))
    if (p.errors.length) bad.push(`${j.name}: 화면 오류 ${p.errors[0]}`)
  } catch (e) {
    bad.push(`${j.name}: ${String(e).split('\n').slice(0, 3).join(' ')}`)
    if (p) await p.screenshot({ path: join(OUT, j.name + '.failed.jpg'), type: 'jpeg' }).catch(() => {})
  }
  slow.push([Date.now() - t, j.name])
  await p?.context().close()
})
await browser.close()
slow.sort((a, b) => b[0] - a[0])
console.log(`사진 ${jobs.length - bad.length}/${jobs.length}장, ${Math.round((Date.now() - t0) / 1000)}초. 오래 걸린 것: ${slow.slice(0, 3).map(([t, n]) => `${n} ${(t / 1000).toFixed(1)}초`).join(', ')}`)
if (bad.length) {
  console.log('실패:\n' + bad.join('\n'))
  process.exit(1)
}
