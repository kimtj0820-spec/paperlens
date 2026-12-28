// 기능 확인: FEATURES.md와 FEATURES-library.md의 항목을 진짜 화면에서 눌러 보고 통과/실패를 찍는다(번호가 서로 맞는다).
// 사용(serve.py가 가짜 AI 시험 서버를 켜고 부른다): features.mjs <결과 JSON> [묶음 이름…]   체험판은 PL_DEMO=1
// 묶음끼리는 다른 논문·다른 창을 써서 동시에 돌고, 한 묶음 안에서는 차례대로 돈다(앞 항목이 만든 것을 뒤 항목이 쓴다).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { fileURLToPath } from 'node:url'
import { FRESH, URL_, calm, config, go, into, launch, open, openFind, pool, readerReady, still, warm } from './browser.mjs'

const [OUT, ...ONLY] = process.argv.slice(2)
const { paper, paper2, search } = config.ui
const [small, small2] = config.ai.small
const SAMPLE = join(dirname(fileURLToPath(import.meta.url)), '../../../frontend/public/sample/kan.pdf')

// ---- 도구 ----
const api = async (method, path, body) => {
  const r = await fetch(URL_ + path, { method, headers: { ...FRESH, 'X-PaperLens': '1', 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) })
  if (!r.ok) throw new Error(`${method} ${path} → ${r.status}`)
  return r.json()
}
const get = (path) => api('GET', path)
const papers = async () => (await get('/api/papers')).papers
const one = async (id) => (await papers()).find((p) => p.id === id)
const marks = async (id) => (await get(`/api/papers/${id}/marks`)).marks
const folderNamed = async (n) => (await get('/api/papers')).folders.find((f) => f.name === n)
const must = (ok, why) => { if (!ok) throw new Error(why) }
const same = (a, b, what) => must(JSON.stringify(a) === JSON.stringify(b), `${what}: ${JSON.stringify(a)} (기대 ${JSON.stringify(b)})`)
/** fn이 참 값을 돌려줄 때까지(화면에서 누른 것이 서버에 닿을 때까지) */
const until = async (fn, what, ms = 180000) => {
  for (const end = Date.now() + ms; ; ) {
    const v = await fn()
    if (v) return v
    if (Date.now() > end) throw new Error('기다려도 안 됨: ' + what)
    await new Promise((r) => setTimeout(r, 150))
  }
}
const menu = (p, name) => p.locator('.ctx-menu').getByText(name, { exact: true }).click()
/** 앱이 내려받게 하는 파일의 이름과 내용. 파일 링크를 누르는 순간 가로챈다(엣지는 켠 뒤 첫 내려받기가 40초 넘게 걸린다) */
const download = async (p, act) => {
  await p.evaluate(() => {
    window.got = null
    let blob // 앱의 보안 설정(CSP)이 blob: 주소를 다시 읽지 못하게 해서, 주소를 만들 때 받아 둔다
    const make = URL.createObjectURL
    URL.createObjectURL = (b) => make.call(URL, (blob = b))
    const click = HTMLAnchorElement.prototype.click
    HTMLAnchorElement.prototype.click = function () {
      if (!this.download) return click.call(this)
      HTMLAnchorElement.prototype.click = click
      URL.createObjectURL = make
      const f = new FileReader()
      f.onload = () => { window.got = { name: this.download, data: f.result.split(',')[1] } }
      f.readAsDataURL(blob)
    }
  })
  await act()
  const d = await until(() => p.evaluate(() => window.got), '받은 파일')
  return { name: d.name, data: Buffer.from(d.data, 'base64') }
}
const row = (p, i) => p.locator('.a-list .a-row').nth(i)
const key = (p, k) => p.keyboard.press(k)
const view = (p, v) => p.waitForSelector(`.reader-body.view-${v}`)
const pageNo = (p) => p.locator('.page-input').first().inputValue()
// 답 글이 다 보여도 아직 '받는 중'이면 앱은 다음 질문을 받지 않는다: 보내기 단추가 돌아올 때까지(여러 논문 대화는 목록의 도는 표시가 없어질 때까지)
const answered = (p) => until(async () => (await p.locator('.chat-actions .btn.primary').count()) === 1, '답 끝')
const chatIdle = (p) => until(async () => !(await p.locator('.mc-ci-spin').count()), '답 끝')
const goPage = async (p, n) => { await calm(p); const i = p.locator('.page-input').first(); await i.fill(String(n)); await key(p, 'Enter'); await i.blur(); await readerReady(p); await still(p) }
const scrollTop = (p) => p.locator('.pane-main .pdf-container').evaluate((e) => e.scrollTop)
/** 원문에서 n번째로 쓸 만한 줄을 마우스로 고른다 */
const pickLine = async (p, n = 0) => {
  const r = await p.evaluate((n) => {
    const box = document.querySelector('.pane-main .pdf-container').getBoundingClientRect()
    const s = [...document.querySelectorAll('.pane-main .textLayer span')].map((e) => e.getBoundingClientRect())
    const q = s.filter((q) => q.width > 180 && q.height < 30 && q.top > box.top + 120 && q.bottom < box.bottom - 200)[n * 3]
    // 정수 자리로: 소수점 자리에서 누르면 엣지가 글 고르기를 시작하지 않는 곳이 있다
    return q && { x: Math.round(q.x), y: Math.round(q.y + q.height / 2), w: Math.round(q.width) }
  }, n)
  must(r, '고를 줄이 없음')
  await p.mouse.move(r.x + 3, r.y)
  await p.mouse.down()
  await p.mouse.move(r.x + r.w / 2, r.y, { steps: 4 })
  await p.mouse.move(r.x + r.w - 6, r.y, { steps: 4 })
  await p.mouse.up()
  await p.waitForSelector('.floatbar')
  return r
}
/** 카드를 손잡이로 끌어 옮긴다. 옮긴 뒤 카드의 자리(쪽 비율) */
const cardAt = (card) => card.evaluate((e) => { const c = e.getBoundingClientRect(), g = e.closest('.page').getBoundingClientRect(); return [(c.x - g.x) / g.width, (c.y - g.y) / g.height] })
const near = (a, b, d = 0.004) => a.every((v, i) => Math.abs(v - b[i]) < d)
const dragCard = async (p, card, grip, dx, dy) => {
  const from = await cardAt(card)
  const r = await grip.boundingBox()
  const [x, y] = [r.x + Math.min(12, r.width / 2), r.y + r.height / 2]
  await p.mouse.move(x, y)
  await p.mouse.down()
  await p.mouse.move(x + dx, y + dy, { steps: 6 })
  await p.mouse.up()
  const g = await card.evaluate((e) => { const g = e.closest('.page').getBoundingClientRect(); return [g.width, g.height] })
  const to = await cardAt(card)
  must(near(to, [from[0] + dx / g[0], from[1] + dy / g[1]]), `끈 만큼 옮겨지지 않음: ${from} → ${to}`)
  return to
}
const AT = (page, v) => ({ position: { page, view: v }, ls: { 'pl.barPin': '1', 'pl.aiOpen': '0' } })
/** 위치 덮어쓰기 없이 여는 창: 읽던 자리는 서버에 미리 넣는다 */
const openPaper = async (p, id, page, v) => {
  await api('PUT', `/api/papers/${id}/position`, { page, offset: 0, scale: 'page-width', view: v, seg: null, orig: [] })
  await go(p, `#/paper/${id}`)
  await readerReady(p)
  await still(p)
}

// ---- 묶음 {창 설정, 처음 할 일, 항목들} ----
const LOCAL = {
  서재: {
    start: async (p) => { await go(p); await p.waitForSelector('.a-list .a-row') },
    steps: {
      'L1 폴더 만들기·이름 바꾸기': async (p) => {
        await p.click('.nav-item.add')
        await p.fill('.nav-edit input', '시험 폴더')
        await key(p, 'Enter')
        const f = await until(() => folderNamed('시험 폴더'), '새 폴더')
        await (await into(p.locator(`.nav-item[data-drop="${f.id}"]`))).click({ button: 'right' })
        await menu(p, '이름 바꾸기')
        await p.fill('.nav-edit input', '시험 폴더 2')
        await key(p, 'Enter')
        await until(() => folderNamed('시험 폴더 2'), '바꾼 이름')
      },
      'L2 논문을 끌어 폴더에 넣기': async (p) => {
        const f = await folderNamed('시험 폴더 2')
        await row(p, 0).dragTo(p.locator(`.nav-item[data-drop="${f.id}"]`))
        await until(async () => (await papers()).some((x) => x.folderIds.includes(f.id)), '폴더에 든 논문')
        await p.click(`.nav-item[data-drop="${f.id}"]`)
        await until(async () => (await p.locator('.a-list .a-row').count()) === 1, '폴더 보기에 한 편')
      },
      'L3 폴더 메뉴로 빼기': async (p) => {
        const f = await folderNamed('시험 폴더 2')
        await (await into(row(p, 0).locator('.r-folder'))).click()
        await menu(p, '시험 폴더 2')
        await until(async () => !(await papers()).some((x) => x.folderIds.includes(f.id)), '폴더에서 빠짐')
        await key(p, 'Escape')
      },
      'L4 폴더 지우기': async (p) => {
        const f = await folderNamed('시험 폴더 2')
        await (await into(p.locator(`.nav-item[data-drop="${f.id}"]`))).click({ button: 'right' })
        await menu(p, '폴더 지우기')
        await until(async () => !(await folderNamed('시험 폴더 2')), '폴더 없어짐')
        await p.locator('.side-group .nav-item').first().click()
        await until(async () => (await p.locator('.a-list .a-row').count()) > 1, '모두 보기')
      },
      'L5 별 표시': async (p) => {
        const n = (await papers()).filter((x) => x.mustRead).length
        await p.locator('.r-star:not(.on)').first().click()
        await until(async () => (await papers()).filter((x) => x.mustRead).length === n + 1, '별 하나 더')
        await p.click('.nav-item.must')
        await until(async () => (await p.locator('.a-list .a-row').count()) === n + 1, '꼭 읽을 논문 보기')
        await p.locator('.side-group .nav-item').first().click()
      },
      'L6 읽음 상태와 거르기': async (p) => {
        const count = async () => (await papers()).filter((x) => x.readState === 'read').length
        const n = await count()
        await (await into(p.locator('.r-read:not(.read)').first())).click()
        await p.locator('.ctx-menu [role^="menuitem"]').nth(2).click()
        await until(async () => (await count()) === n + 1, '읽음 한 편 더')
        await p.click('.read-filter .read')
        await until(async () => (await p.locator('.a-list .a-row').count()) === n + 1, '읽은 논문만')
        await p.click('.read-filter .read')
      },
      'L7 검색': async (p) => {
        const all = await p.locator('.a-list .a-row').count()
        await p.fill('.lib-search input', search)
        await p.waitForSelector('mark.hl')
        const n = await p.locator('.a-list .a-row').count()
        must(n > 0 && n < all, `찾은 논문 ${n}/${all}`)
        await p.fill('.lib-search input', 'zzzz')
        await p.waitForSelector('.list-empty')
        await p.fill('.lib-search input', '')
        await until(async () => (await p.locator('.a-list .a-row').count()) === all, '검색을 지우면 모두')
      },
      'L8 정렬': async (p) => {
        const seen = new Set()
        for (let i = 0; ; i++) {
          await (await into(p.locator('.sort-btn'))).click()
          const items = p.locator('.ctx-menu [role^="menuitem"]')
          await items.first().waitFor()
          const n = await items.count()
          if (i === n) { await key(p, 'Escape'); break }
          await items.nth(i).click()
          await p.waitForSelector('.ctx-menu', { state: 'detached' })
          seen.add((await p.locator('.paper-title').allTextContents()).join('|'))
        }
        must(seen.size >= 3, `차례가 다른 정렬 ${seen.size}가지`)
      },
      'L9 제목 고치기': async (p) => {
        await (await into(row(p, 1))).click({ button: 'right' })
        await menu(p, '제목 수정')
        await p.fill('.paper-title-input', '시험 제목')
        await key(p, 'Enter')
        await until(async () => (await papers()).some((x) => x.title === '시험 제목'), '바꾼 제목')
      },
      'L10 여러 편 골라 엑셀·Markdown 받기': async (p) => {
        for (const [item, ext, head] of [['엑셀(.xlsx)로 내보내기', '.xlsx', 'PK'], ['Markdown(.md)으로 내보내기', '.md', '#']]) {
          await (await into(p.locator('.more-btn'))).click()
          await menu(p, '여러 편 고르기')
          for (const i of [0, 2, 3]) await row(p, i).locator('.paper-open').click()
          await p.waitForSelector('.bulk-bar')
          const d = await download(p, async () => { await (await into(p.locator('.bulk-acts button[aria-haspopup="menu"]').last())).click(); await menu(p, item) })
          await p.waitForSelector('.bulk-bar', { state: 'detached' })
          must(d.name.endsWith(ext) && d.data.length > 1000 && d.data.toString('latin1').replace(/^\xef\xbb\xbf/, '').startsWith(head), `${d.name} ${d.data.length}바이트`)
        }
      },
      'L11 폴더 제안(AI)': async (p) => {
        await (await into(row(p, 4).locator('.r-folder'))).click()
        await menu(p, '✦ PaperLens 제안')
        await p.waitForSelector('.folder-suggest .suggest-label')
        must((await p.locator('.suggest-reason').textContent()).includes('정해진 시험 이유'), '제안 이유')
        const put = p.locator('.folder-suggest .btn.primary')
        if (await put.count()) await put.click()
        else await p.locator('.folder-suggest .btn').last().click()
        await p.waitForSelector('.folder-suggest', { state: 'detached' })
      },
      'L12 논문 올리기 → 분석 → 방법 이름(AI)': async (p) => {
        const n = (await papers()).length
        await p.locator('input[type="file"]').first().setInputFiles(SAMPLE)
        await p.waitForURL(/#\/paper\//) // 한 편을 올리면 바로 연다
        await go(p)
        const x = await until(async () => (await papers()).length === n + 1 && (await papers()).find((x) => x.filename === 'kan.pdf' && x.status === 'ready'), '분석 끝')
        p.added = x.id
        await until(async () => /^시험 방법/.test((await one(x.id)).method || ''), '방법 이름')
      },
      'L13 요약 없는 논문 요약 만들기(AI)': async (p) => {
        if (await p.locator('.shelf-status .btn:not(.primary)').count()) await p.locator('.shelf-status .btn:not(.primary)').first().click()
        await (await into(p.locator('.more-btn'))).click()
        await p.locator('.ctx-menu [role^="menuitem"]', { hasText: '요약 없는' }).click()
        await until(async () => (await one(p.added)).hasSummary, '요약 생김')
      },
      'L14 논문 지우기': async (p) => {
        await (await into(p.locator('.a-row', { hasText: (await one(p.added)).title }).first())).click({ button: 'right' })
        await menu(p, '논문 삭제')
        await until(async () => !(await one(p.added)), '논문 없어짐')
      },
    },
  },
  읽기: {
    start: (p) => openPaper(p, paper2, 1, 'overlay'),
    steps: {
      'R1 보기 방식(단축키·단추)': async (p) => {
        for (const [k, v] of [['1', 'pdf'], ['3', 'split'], ['4', 'text'], ['2', 'overlay']]) { await key(p, k); await view(p, v) }
        for (const v of ['pdf', 'split', 'text', 'overlay']) { await p.click(`[data-sc="view-${v}"]`); await view(p, v) }
        await readerReady(p)
        await p.waitForSelector('.pane-main .pl-tr')
      },
      'R2 원문 나란히·다시 덮기': async (p) => {
        await key(p, 'd')
        await p.waitForSelector('.col-pdf.dual .pane-orig .page')
        await key(p, 'd')
        await p.waitForSelector('.col-pdf:not(.dual)')
        await key(p, 'o')
        await p.waitForSelector('.o-peek.on', { state: 'attached' })
        await until(() => p.locator('.pane-main .pl-tr').first().evaluate((e) => getComputedStyle(e).visibility === 'hidden' || getComputedStyle(e).opacity === '0' || !e.offsetParent), '번역 상자가 숨음')
        await key(p, 'o')
        await p.waitForSelector('.o-peek:not(.on)', { state: 'attached' })
      },
      'R3 문단 하나만 원문으로': async (p) => {
        const box = p.locator('.pane-main .pl-tr[data-seg]:not(.reveal)').nth(3)
        const seg = await box.getAttribute('data-seg')
        await (await into(box)).hover()
        await p.click('.pl-tr-chip.hover-chip')
        await p.waitForSelector(`.pl-tr.reveal[data-seg="${seg}"]`, { state: 'attached' })
        await until(async () => (await get(`/api/papers/${paper2}`)).paper.position.orig?.includes(seg), '원문으로 둔 문단 저장')
        await p.locator(`.pl-tr.reveal[data-seg="${seg}"] .pl-tr-chip`).first().click()
        await p.waitForSelector(`.pl-tr[data-seg="${seg}"]:not(.reveal)`)
      },
      'R4 목차': async (p) => {
        await key(p, 'c')
        const last = p.locator('.toc .toc-item').last()
        const page = Number(await last.locator('.toc-page').textContent())
        await last.click()
        await until(async () => Math.abs(Number(await pageNo(p)) - page) <= 1, `${page}쪽으로`)
        await key(p, 'c')
        await p.waitForSelector('.toc', { state: 'detached' })
      },
      'R5 확대·축소·너비 맞춤': async (p) => {
        const w = () => p.locator('.pane-main .page').first().evaluate((e) => Math.round(e.getBoundingClientRect().width))
        await key(p, '0')
        await still(p)
        const fit = await w()
        await key(p, '=')
        await until(async () => (await w()) > fit, '커짐')
        await key(p, '-'); await key(p, '-')
        await until(async () => (await w()) < fit, '작아짐')
        await key(p, '0')
        await until(async () => Math.abs((await w()) - fit) <= 1, `너비 맞춤 ${fit} ← ${await w()}`)
      },
      "R6 참조 눌러 이동, '읽던 곳으로'": async (p) => {
        await goPage(p, 3)
        const ref = p.locator('.pane-main .page[data-page-number="3"] .pl-tr .xref').first()
        await into(ref)
        const from = await scrollTop(p)
        await ref.click()
        await p.waitForSelector('.r3-top .xref-back, .xref-back')
        await until(async () => Math.abs((await scrollTop(p)) - from) > 100, '다른 자리로')
        await key(p, 'Backspace')
        await until(async () => Math.abs((await scrollTop(p)) - from) < 5, '읽던 곳으로')
        await p.waitForSelector('.xref-back', { state: 'detached' })
      },
      'R12 참조에 마우스를 올리면 미리보기': async (p) => {
        await (await into(p.locator('.pane-main .page[data-page-number="3"] .pl-tr .xref').first())).hover()
        await p.waitForSelector('.pl-link-pop')
        await p.mouse.move(5, 400)
        await p.waitForSelector('.pl-link-pop', { state: 'detached' })
      },
      'R7 위치·보기 방식 저장': async (p) => {
        await goPage(p, 4)
        await key(p, '1')
        await view(p, 'pdf')
        await until(async () => { const { page, view: v } = (await get(`/api/papers/${paper2}`)).paper.position; return page === 4 && v === 'pdf' }, '서버에 저장')
        await p.reload()
        await readerReady(p)
        await view(p, 'pdf')
        await until(async () => (await pageNo(p)) === '4', '다시 열어도 4쪽')
      },
      'R8 원문에서 찾기': async (p) => {
        await openFind(p)
        await p.fill('.r3-find .find input', 'the')
        await key(p, 'Enter')
        await until(async () => /^\d+\/\d+$/.test(await p.locator('.find-count').textContent().catch(() => '')), '찾은 수')
        const a = await p.locator('.find-count').textContent()
        await key(p, 'Enter')
        await until(async () => (await p.locator('.find-count').textContent()) !== a, '다음 것으로')
        await key(p, 'Escape')
        await p.waitForFunction(() => document.activeElement?.tagName !== 'INPUT') // 닫히며 칸에서 빠져나와야 단축키가 듣는다
        await p.waitForSelector('.find-count', { state: 'detached' })
      },
      'R9 번역 문단에서 원문 자리로': async (p) => {
        await key(p, '3')
        await view(p, 'split')
        await goPage(p, 2)
        const meta = (await get(`/api/papers/${paper2}/structure`)).segments.find((s) => s.kind === 'meta')
        await p.waitForSelector(`.translation-pane [data-seg="${meta.id}"] .tp-src.only`, { state: 'attached' }) // 출판 정보는 번역하지 않고 원문 그대로
        const seg = p.locator('.translation-pane .tp-ko:visible').nth(3)
        await (await into(seg)).hover()
        await p.waitForSelector('.pane-main .pl-hl', { state: 'attached' })
        const far = p.locator('.translation-pane .tp-ko').nth(40)
        await into(far)
        const from = await scrollTop(p)
        await far.click()
        await until(async () => Math.abs((await scrollTop(p)) - from) > 50, '원문이 그 자리로')
      },
      'R10 아래 막대 숨기·나오기·핀': async (p) => {
        await key(p, '2')
        await view(p, 'overlay')
        await p.click('.s-pin')
        const bar = (s) => p.waitForSelector(`.reader[data-bar="${s}"]`)
        const box = await p.locator('.pane-main .pdf-container').boundingBox()
        await p.mouse.move(box.x + box.width / 2, box.y + 200)
        await p.mouse.wheel(0, 600)
        await bar('hidden')
        await p.mouse.wheel(0, -400)
        await bar('shown')
        await p.mouse.wheel(0, 600)
        await bar('hidden')
        await key(p, '1') // 숨은 막대에서도 단축키가 듣는다
        await view(p, 'pdf')
        await key(p, '2')
        await p.mouse.move(box.x + box.width / 2, 890)
        await bar('shown')
        await p.click('.s-pin')
        await p.mouse.move(box.x + box.width / 2, box.y + 200)
        await p.mouse.wheel(0, 600)
        await p.waitForTimeout(600)
        await bar('shown')
      },
      'R11 번역본 PDF 받기': async (p) => {
        await p.hover('[data-sc="view-overlay"]')
        await p.waitForSelector('#r3-ob:not([hidden])')
        const d = await download(p, () => p.click('.o-pdf'))
        must(d.name.endsWith('.pdf') && d.data.subarray(0, 5).toString() === '%PDF-' && d.data.length > 100000, `${d.name} ${d.data.length}바이트`)
      },
      'R13 원문 나란히에서 함께 굴리기·확대': async (p) => {
        await key(p, '0')
        await goPage(p, 3)
        await key(p, 'd')
        await p.waitForSelector('.col-pdf.dual .pane-orig .page')
        await readerReady(p)
        await still(p)
        const box = (side) => p.locator(`.pane-${side} .pdf-container`)
        // 두 칸의 [맨 위에 보이는 자리(몇 쪽의 어디), 쪽 너비]. 두 칸의 너비가 1px 달라 굴린 픽셀은 쪽마다 조금씩 벌어진다
        const at = async () => Promise.all(['orig', 'main'].map((s) => box(s).evaluate((e) => {
          const top = e.getBoundingClientRect().top
          const d = [...e.querySelectorAll('.page')].find((d) => d.getBoundingClientRect().bottom > top)
          const r = d.getBoundingClientRect()
          return [Number(d.dataset.pageNumber) + (top - r.top) / r.height, Math.round(r.width)]
        })))
        for (const side of ['main', 'orig']) {
          const from = await at()
          const b = await box(side).boundingBox()
          await p.mouse.move(b.x + b.width / 2, b.y + 300)
          await p.mouse.wheel(0, 700)
          await until(async () => { const [o, m] = await at(); return Math.min(o[0] - from[0][0], m[0] - from[1][0]) > 0.3 && Math.abs(o[0] - m[0]) < 0.005 }, `${side} 쪽을 굴리면 둘이 같은 자리로`, 20000)
          await still(p)
        }
        const [[, wo], [, wm]] = await at()
        await key(p, '=')
        await until(async () => { const [o, m] = await at(); return m[1] > wm && o[1] === m[1] }, '두 쪽이 같은 크기로 커짐', 20000)
        await key(p, '0')
        await until(async () => { const [o, m] = await at(); return o[1] === wo && m[1] === wm }, '둘 다 너비 맞춤으로', 20000)
        await key(p, 'd')
        await p.waitForSelector('.col-pdf:not(.dual)')
      },
    },
  },
  표시: {
    start: (p) => openPaper(p, small, 2, 'pdf'),
    steps: {
      'M1 글 고르기 막대': async (p) => {
        await pickLine(p)
        same(await p.locator('.floatbar [data-sc]').evaluateAll((l) => l.map((e) => e.dataset.sc)), ['sel-memo', 'sel-translate', 'sel-explain', 'sel-ask'], '막대 단추')
        same(await p.locator('.floatbar .fb-dots > *').count() >= 4, true, '색 동그라미')
      },
      'M2 형광펜(단축키·색)': async (p) => {
        await key(p, 'h')
        await until(async () => (await marks(small)).filter((m) => m.kind === 'hl').length === 1, '형광펜 저장')
        await p.waitForSelector('.pane-main .pl-mk')
        await pickLine(p, 1)
        await key(p, 'g')
        await until(async () => (await marks(small)).some((m) => m.kind === 'hl' && m.color === 'green'), '초록 형광펜')
      },
      'M3 밑줄': async (p) => {
        await pickLine(p, 2)
        await key(p, 'Shift+b')
        await until(async () => (await marks(small)).some((m) => m.kind === 'ul' && m.color === 'blue'), '파란 밑줄')
      },
      'M4 표시 눌러 색 바꾸기·지우기': async (p) => {
        const hit = async () => {
          const r = await until(() => p.locator('.pane-main .pl-mk').first().boundingBox(), '표시')
          await p.mouse.click(r.x + 20, r.y + r.height / 2)
          await p.waitForSelector('.floatbar [data-sc="mark-delete"]')
        }
        const n = (await marks(small)).length
        const pinks = async () => (await marks(small)).filter((m) => m.color === 'pink').length
        await hit()
        await p.click('[data-sc="mark-pink"]')
        await until(async () => (await pinks()) === 1, '분홍으로')
        await p.mouse.click(5, 300)
        await hit()
        await key(p, 'Delete')
        await until(async () => (await marks(small)).length === n - 1, '하나 지워짐')
      },
      'M5 고른 글에 메모, 고치고 지우기': async (p) => {
        await pickLine(p, 3)
        await key(p, 'm')
        await p.fill('.pl-memo-edit', '시험 메모')
        await p.mouse.click(5, 300)
        const m = await until(async () => (await marks(small)).find((m) => m.note === '시험 메모'), '메모 저장')
        const card = `.pane-main .pl-memo[data-memo="${m.id}"]`
        await p.locator(`${card} .pl-memo-text`).click()
        await p.fill('.pl-memo-edit', '고친 메모')
        await p.mouse.click(5, 300)
        await until(async () => (await marks(small)).some((m) => m.note === '고친 메모'), '고친 메모 저장')
        await p.locator(`${card} .pl-memo-text`).click()
        await p.click('.pl-memo-del')
        await until(async () => !(await marks(small)).some((x) => x.id === m.id), '메모 지워짐')
      },
      'M6 누른 자리에 메모 붙이기': async (p) => {
        await key(p, 'm')
        await p.waitForSelector('.notice.region')
        const b = await p.locator('.pane-main .page[data-page-number="2"]').boundingBox()
        await p.mouse.click(b.x + b.width - 60, Math.max(b.y, 60) + 150)
        await p.fill('.pl-memo-edit', '붙인 메모')
        await p.mouse.click(5, 300)
        await until(async () => (await marks(small)).some((m) => m.note === '붙인 메모' && m.page === 2), '메모 저장')
      },
      'M7 다시 열어도 남아 있음': async (p) => {
        const n = (await marks(small)).length
        await p.reload()
        await readerReady(p)
        await p.waitForSelector('.pane-main .pl-memo')
        await p.waitForSelector('.pane-main .pl-mk')
        same((await marks(small)).length, n, '표시 수')
      },
      'M10 메모 카드 끌어 옮기기': async (p) => {
        const m = (await marks(small)).find((m) => m.kind === 'memo')
        const card = p.locator(`.pane-main .pl-memo[data-memo="${m.id}"]`)
        await card.scrollIntoViewIfNeeded()
        await still(p)
        const to = await dragCard(p, card, card.locator('.pl-memo-bar'), -160, 90)
        await until(async () => { const n = (await marks(small)).find((x) => x.id === m.id); return near([n.x, n.y], to) }, '옮긴 자리 저장')
        await p.reload()
        await readerReady(p)
        await card.waitFor()
        must(near(await cardAt(card), to), '다시 열면 다른 자리')
      },
      'M11 번역 글에 형광펜, 원문 쪽 짝(AI)': async (p) => {
        await key(p, '3')
        await view(p, 'split')
        await still(p)
        const r = await p.evaluate(() => {
          const box = document.querySelector('.translation-pane').getBoundingClientRect()
          const e = [...document.querySelectorAll('.translation-pane .tp-ko')].find((e) => { const y = e.getBoundingClientRect().top; return y > box.top + 60 && y < box.bottom - 250 && !e.querySelector('.mxw') && /([가-힣]+\s+){6}/.test(e.textContent) })
          return e && e.getBoundingClientRect().toJSON()
        })
        must(r, '고를 번역 문단이 없음')
        await p.mouse.move(r.x + 2, r.y + 10)
        await p.mouse.down()
        await p.mouse.move(r.x + r.width * 0.7, r.y + 10, { steps: 6 })
        await p.mouse.up()
        await p.waitForSelector('.floatbar .fb-dots')
        const old = (await marks(small)).map((m) => m.id)
        await key(p, 'h')
        const m = await until(async () => (await marks(small)).find((m) => !old.includes(m.id)), '형광펜 저장')
        must(m.kind === 'hl' && m.ko?.length === 1 && !m.rects?.length, `번역 글에 붙은 형광펜: ${JSON.stringify(m)}`)
        await until(() => p.evaluate(([n, q]) => [...(CSS.highlights.get(n) || [])].some((r) => r.toString().replace(/\s/g, '') === q), ['pl-' + m.color, m.ko[0].q]), '번역 글에 칠해짐')
        await key(p, '1')
        await view(p, 'pdf')
        await goPage(p, m.page)
        const pair = await until(async () => (await marks(small)).find((x) => x.id === m.id).enPair, '원문 쪽 짝')
        must(pair.length > 0, '짝인 원문 자리가 빔')
        const [page, x0, y0] = pair[0]
        await until(() => p.locator(`.pane-main .page[data-page-number="${page}"]`).evaluate((e, [x0, y0]) => {
          const g = e.getBoundingClientRect()
          return [...e.querySelectorAll('.pl-mk')].some((k) => { const r = k.getBoundingClientRect(); return Math.abs((r.x - g.x) / g.width - x0) < 0.01 && Math.abs((r.y - g.y) / g.height - y0) < 0.01 })
        }, [x0, y0]), '원문 그 자리에 칠해짐')
      },
      'M8 노트 쓰기·저장': async (p) => {
        await key(p, 'n')
        await p.fill('.note-text', '시험 노트')
        await until(async () => (await get(`/api/papers/${small}/marks`)).note?.content === '시험 노트', '노트 저장')
        await until(async () => (await p.locator('.note-save').textContent()).startsWith('저장됨'), "'저장됨'")
        await p.reload()
        await readerReady(p)
        await key(p, 'n')
        await until(async () => (await p.locator('.note-text').first().inputValue().catch(() => '')) === '시험 노트', '다시 열어도')
      },
      'M9 노트에 그림·표 넣기': async (p) => {
        await p.locator('.note-tools .btn').first().click()
        await p.locator('.note-choice').first().click()
        await p.waitForSelector('.note-sec img')
        await until(async () => { const c = (await get(`/api/papers/${small}/marks`)).note.content; return c.startsWith('시험 노트') && c.length > 10 }, '그림이 든 노트 저장')
      },
    },
  },
  고른글AI: {
    start: (p) => openPaper(p, small2, 2, 'pdf'),
    steps: {
      'A1 고른 글 번역(AI)': async (p) => {
        await pickLine(p)
        await key(p, 't')
        await until(async () => (await get(`/api/papers/${small2}/messages`)).messages.some((m) => m.role === 'assistant' && m.action === 'translate' && m.content.includes('시험')), '번역 답')
        await answered(p)
      },
      'A2 쉽게 설명 → 전구 카드(AI)': async (p) => {
        await pickLine(p, 1)
        await key(p, 'e')
        await until(async () => (await p.locator('.pane-main .pl-memo .pl-ask-a').allTextContents()).some((t) => t.includes('정해진 시험 답입니다')), '카드의 답')
        await answered(p)
      },
      'A3 질문하기 → 질문 카드, 이어 묻기(AI)': async (p) => {
        await goPage(p, 3)
        await pickLine(p)
        await key(p, 'q')
        await p.fill('.pl-ask-box .pl-ask-input', '시험 질문')
        await key(p, 'Enter')
        const card = p.locator('.pane-main .pl-memo', { hasText: '시험 질문' })
        await until(async () => (await card.locator('.pl-ask-a').allTextContents()).some((t) => t.includes('둘째')), '카드의 답')
        await answered(p)
        await card.locator('.pl-ask-input').fill('둘째 질문')
        await key(p, 'Enter')
        await until(async () => (await card.locator('.pl-ask-a').count()) === 2 && (await card.locator('.pl-ask-a').last().textContent()).includes('둘째'), '이어 물은 답')
        await answered(p)
      },
      'A4 영역 질문(AI)': async (p) => {
        await p.locator('.pl-ask-input:focus').evaluateAll((l) => l.forEach((e) => e.blur())) // 글 칸에서는 단축키가 듣지 않는다
        await key(p, 'r')
        await p.waitForSelector('.notice.region')
        const b = await p.locator('.pane-main .pdf-container').boundingBox()
        await p.mouse.move(b.x + 250, b.y + 150)
        await p.mouse.down()
        await p.mouse.move(b.x + 600, b.y + 330, { steps: 6 })
        await p.mouse.up()
        await p.waitForSelector('.floatbar [data-sc="tool-ask"]')
        const n = (await get(`/api/papers/${small2}/messages`)).messages.length
        await p.click('[data-sc="tool-explain"]')
        await until(async () => (await get(`/api/papers/${small2}/messages`)).messages.length >= n + 2, '설명 답')
        await answered(p)
      },
      'A6 그림 눌러 질문하기(AI)': async (p) => {
        const st = await get(`/api/papers/${small2}/structure`)
        const b = st.blocks.find((b) => b.kind === 'figure' && b.bbox[3] - b.bbox[1] > 60)
        await goPage(p, b.page)
        const { w, h } = st.pages[b.page - 1]
        const at = () => p.locator(`.pane-main .page[data-page-number="${b.page}"]`).evaluate((e, [x, y]) => { const r = e.querySelector('.textLayer').getBoundingClientRect(); return [r.x + r.width * x, r.y + r.height * y] }, [(b.bbox[0] + b.bbox[2]) / 2 / w, (b.bbox[1] + b.bbox[3]) / 2 / h])
        const [, y] = await at()
        await p.locator('.pane-main .pdf-container').evaluate((e, d) => e.scrollBy(0, d), y - 400)
        await still(p)
        await p.mouse.click(...(await at()))
        await p.waitForSelector('.floatbar [data-sc="tool-ask"]')
        same(await p.locator('.floatbar [data-sc="tool-memo"], .floatbar [data-sc="tool-explain"]').count(), 2, '메모·쉽게 설명 단추')
        await p.click('[data-sc="tool-ask"]')
        await p.fill('.pl-ask-box .pl-ask-input', '그림 질문')
        await key(p, 'Enter')
        await until(async () => (await p.locator('.pane-main .pl-memo', { hasText: '그림 질문' }).locator('.pl-ask-a').allTextContents()).some((t) => t.includes('둘째')), '그림 옆 카드의 답')
        await answered(p)
        await p.locator('.pl-ask-input:focus').evaluateAll((l) => l.forEach((e) => e.blur()))
      },
      'A7 질문 카드 끌기, 접은 물음표 옮기기': async (p) => {
        const card = p.locator('.pane-main .pl-memo.pl-ask', { hasText: '그림 질문' })
        const id = Number(await card.getAttribute('data-memo'))
        const pos = async () => { const { x, y } = (await marks(small2)).find((m) => m.id === id); return [x, y] }
        const was = await pos()
        await dragCard(p, card, card.locator('.pl-memo-bar'), -120, 40)
        await p.waitForTimeout(500)
        same(await pos(), was, '펼친 카드는 비켜 두기만 하고 저장하지 않음')
        await card.locator('.pl-memo-fold').click()
        const icon = p.locator(`.pane-main .pl-memo.folded[data-memo="${id}"]`)
        await until(async () => (await marks(small2)).find((m) => m.id === id).folded, '접힘 저장')
        await still(p)
        const to = await dragCard(p, icon, icon, -90, 60)
        await until(async () => near(await pos(), to), '물음표 옮긴 자리 저장')
        same(await icon.count(), 1, '끌기만 하면 펼쳐지지 않음')
      },
      'A5 질문 탭: 묻기·근거 누르기·대화 지우기(AI)': async (p) => {
        if (!(await p.locator('.col-ai').count())) await key(p, 'a')
        await p.locator('.ai-panel [role="tab"]').nth(1).click()
        await p.fill('.chat-input textarea', '패널에서 묻기')
        await key(p, 'Enter')
        const last = p.locator('.ai-panel .answer').last()
        await until(async () => (await last.textContent()).includes('둘째'), '답')
        await answered(p)
        await last.locator('button.cite').first().click()
        await until(async () => (await pageNo(p)) === '1', '근거 자리로')
        await last.locator('li').first().click({ clickCount: 3 }) // 답의 한 줄을 골라 인용해 다시 묻기
        await p.locator('.floatbar button').first().click()
        await p.waitForSelector('.attached')
        await p.fill('.chat-input textarea', '인용해 묻기')
        await key(p, 'Enter')
        await until(async () => (await get(`/api/papers/${small2}/messages`)).messages.some((m) => m.payload?.answerQuote?.text?.includes('첫째')), '인용한 질문')
        await answered(p)
        await p.locator('.chat-actions .btn.ghost').click()
        await until(async () => !(await get(`/api/papers/${small2}/messages`)).messages.length, '대화 비워짐')
      },
    },
  },
  번역요약: {
    start: async (p) => { await openPaper(p, config.ai.paper, 1, 'overlay'); await key(p, 'i') },
    steps: {
      'T1 번역 지우기': async (p) => {
        await p.locator('.ai-panel .btn.danger').click()
        await until(async () => !Object.keys((await get(`/api/papers/${config.ai.paper}/translations`)).items).length, '번역 없어짐')
      },
      'T2 전체 번역 시작 → 진행 → 취소(AI)': async (p) => {
        await p.getByRole('button', { name: '전체 번역 시작' }).first().click()
        await until(async () => Object.keys((await get(`/api/papers/${config.ai.paper}/translations`)).items).length > 0, '몇 문단 번역됨')
        await p.getByRole('button', { name: '취소', exact: true }).first().click()
        await p.getByRole('button', { name: '남은 문단 번역' }).first().waitFor()
        await until(async () => !(await one(config.ai.paper)).jobs.length, '작업 끝남')
      },
      'T3 남은 문단만 번역(AI)': async (p) => {
        const tr = async () => (await get(`/api/papers/${config.ai.paper}/translations`)).items
        const before = await tr()
        await p.getByRole('button', { name: '남은 문단 번역' }).first().click()
        await until(async () => !(await p.getByRole('button', { name: '남은 문단 번역' }).count()) && !(await one(config.ai.paper)).jobs.length, '번역 끝남')
        const after = await tr()
        must(Object.keys(after).length > Object.keys(before).length, `번역된 문단 ${Object.keys(before).length} → ${Object.keys(after).length}`)
        await until(async () => (await p.locator('.pane-main .pl-tr-text').first().textContent()).includes('시험'), '화면에 번역')
      },
      'T4 요약 다시 만들기, 근거 누르기(AI)': async (p) => {
        await key(p, 's')
        await p.getByRole('button', { name: '다시 만들기' }).click()
        await until(async () => (await p.locator('.summary .answer').textContent().catch(() => '')).includes('정해진 시험 답입니다'), '새 요약')
        await goPage(p, 3)
        const from = await scrollTop(p)
        await p.locator('.summary button.cite').first().click()
        await until(async () => (await scrollTop(p)) !== from, '근거 자리로')
      },
      'T5 다시 분석': async (p) => {
        const n = Object.keys((await get(`/api/papers/${config.ai.paper}/translations`)).items).length
        await key(p, 'i')
        await p.getByRole('button', { name: '다시 분석', exact: true }).click()
        await until(async () => (await one(config.ai.paper)).status !== 'ready', '분석 시작')
        await until(async () => (await one(config.ai.paper)).status === 'ready', '분석 끝')
        same(Object.keys((await get(`/api/papers/${config.ai.paper}/translations`)).items).length, n, '번역 문단 수')
        const left = await p.getByRole('button', { name: '남은 문단 번역' }).count()
        same(left, 0, '다시 번역할 문단')
      },
      "T6 '이전 번역' 딱지, 그 문단만 다시 번역(AI)": async (p) => {
        const tr = async () => (await get(`/api/papers/${config.ai.paper}/translations`)).items
        const ids = Object.keys(await tr()).slice(3, 5)
        const db = new DatabaseSync(join(process.env.PL_DATA, 'paperlens.db')) // 시험 서버의 복사본 자료: 번역할 때의 원문이 지금과 달랐던 것으로
        db.exec('PRAGMA busy_timeout=30000')
        for (const id of ids) db.prepare('UPDATE translations SET src_hash=? WHERE paper_id=? AND seg_id=?').run('old', config.ai.paper, id)
        db.close()
        const before = await tr()
        same(Object.keys(before).filter((id) => before[id].stale), ids, '원문이 달라진 문단')
        await p.reload()
        await readerReady(p)
        await key(p, '3')
        await view(p, 'split')
        await until(async () => (await p.locator('.translation-pane .tp-stale').count()) === 2, '딱지 두 개')
        for (const id of ids) same(await p.locator(`.translation-pane [data-seg="${id}"] .tp-stale`).textContent(), '이전 번역', `${id}의 딱지`)
        if (!(await p.locator('.col-ai').count())) await key(p, 'i')
        await p.getByRole('button', { name: '남은 문단 번역' }).first().click()
        await until(async () => !(await p.locator('.translation-pane .tp-stale').count()), '다시 번역하면 딱지가 없어짐')
        await until(async () => !(await one(config.ai.paper)).jobs.length, '작업 끝남')
        const after = await tr()
        same(Object.keys(after).filter((id) => after[id].at !== before[id].at), ids, '다시 번역한 문단')
      },
    },
  },
  여러논문: {
    opts: { ls: { 'pl-lib-tab': 'chats' } },
    start: async (p) => { await go(p); await p.waitForSelector('.nav-item.mc-lib-back') },
    steps: {
      'C1 두 편 골라 묻기(AI)': async (p) => {
        await p.locator('.mc-seg [role="tab"]').nth(1).click()
        for (const id of [paper, paper2]) await p.locator('.mc-pk-row', { hasText: (await one(id)).title }).click()
        await p.fill('.mc-cmp textarea', '두 논문 비교')
        await p.click('.mc-cmp-send')
        await until(async () => (await p.locator('.mc-conv .answer').last().textContent().catch(() => '')).includes('둘째'), '답')
        await chatIdle(p)
        const c = (await get('/api/chats')).chats[0]
        same((await get(`/api/chats/${c.id}`)).chat.papers.length, 2, '대화의 논문 수')
      },
      'C2 이어 묻기, 다시 열어도 남음(AI)': async (p) => {
        await p.fill('.mc-cmp textarea', '이어서')
        await key(p, 'Enter')
        await until(async () => (await p.locator('.mc-conv .answer').count()) === 2 && (await p.locator('.mc-conv .answer').last().textContent()).includes('둘째'), '둘째 답')
        await chatIdle(p)
        await p.reload()
        await until(async () => (await p.locator('.mc-conv .answer').count()) === 2, '다시 열어도 두 답')
      },
      'C4 관련 논문 찾기, 주소로 가져와 대화에 더하기': async (p) => {
        // 바깥 인터넷 대신 정해 둔 답(서버 쪽은 tests/의 시험이 본다). 가져온 논문은 서재에 이미 있는 것으로 답한다
        const sent = []
        const fake = (path, body) => p.route('**' + path, (r) => { sent.push(r.request().postDataJSON()); return r.fulfill({ contentType: 'application/json', body: JSON.stringify(body) }) })
        const f = (title, o) => ({ title, authors: 'Kim Test', year: 2020, venue: '', cited: 3, abstract: '', url: '', pdf: '', inLibrary: null, ...o })
        const pdf = 'https://example.org/found.pdf'
        await fake('/api/related/search', { results: [f('시험 찾은 논문', { pdf }), f('시험 서재 논문', { inLibrary: paper }), f('시험 PDF 없는 논문')], source: 'OpenAlex' })
        await fake('/api/papers/import-url', { paper: await one(small) })
        const c = (await get('/api/chats')).chats[0]
        await (await into(p.locator('.mc-papers-btn'))).click()
        await p.locator('.mc-pp-foot').getByText('관련 논문').click()
        await p.waitForSelector('.mc-related .mc-search')
        await until(async () => !(await p.locator('.mc-related .spinner').count()), '서재의 관련 논문')
        await p.fill('.mc-search input', 'beam test')
        await key(p, 'Enter')
        const found = (title) => p.locator('.mc-found li', { hasText: title })
        await found('시험 찾은 논문').waitFor()
        same(await found('시험 서재 논문').locator('.chip').allTextContents(), ['서재에 있음', '대화에 있음'], '이미 있는 논문')
        same(await found('시험 PDF 없는 논문').locator('button').count(), 0, 'PDF가 없으면 가져오기 단추 없음')
        await found('시험 찾은 논문').locator('button').click()
        await found('시험 찾은 논문').locator('.chip').waitFor()
        same(sent, [{ query: 'beam test' }, { url: pdf }], '보낸 것')
        await found('시험 찾은 논문').locator('button').click() // '대화에 추가'
        await until(async () => (await get(`/api/chats/${c.id}`)).chat.papers.some((x) => x.id === small), '대화에 든 논문')
        await p.locator('.mc-related-head button').click()
        await p.waitForSelector('.mc-related', { state: 'detached' })
      },
      'C3 근거 누르면 그 논문으로': async (p) => {
        await p.locator('.mc-conv .answer a.mc-ct-p').first().click()
        await p.waitForURL(/#\/paper\//)
        await readerReady(p)
      },
    },
  },
  설정: {
    start: async (p) => { await go(p, '#/settings/model'); await p.waitForSelector('.dlg .st-sec') },
    steps: {
      'S1 모델·effort 바꾸면 저장': async (p) => {
        const s = p.locator('.dlg select.model').first()
        await until(async () => (await s.locator('option').count()) > 1, '모델 목록')
        const was = await s.inputValue()
        const other = (await s.locator('option').evaluateAll((l) => l.map((e) => e.value))).find((v) => v !== was)
        await s.selectOption(other)
        await until(async () => JSON.stringify((await get('/api/settings')).settings).includes(other), '서버에 저장')
        await p.reload()
        await p.waitForSelector('.dlg select.model')
        same(await p.locator('.dlg select.model').first().inputValue(), other, '다시 열어도')
        await p.locator('.dlg select.model').first().selectOption(was)
      },
      'S2 화면 색·번역 글꼴': async (p) => {
        await go(p, '#/settings/screen')
        const bg = () => p.evaluate(() => getComputedStyle(document.body).backgroundColor)
        await p.waitForSelector('.st-opts.three input')
        const a = await bg()
        await p.locator('.st-opts.three input').nth(1).check({ force: true })
        await until(async () => (await bg()) !== a, '어두워짐')
        await p.locator('.st-opts.three input').nth(0).check({ force: true })
        await until(async () => (await bg()) === a, '다시 밝게')
      },
      'S3 단축키 바꾸기': async (p) => {
        await go(p, '#/settings/keys')
        await p.click('[data-sck="ai"]')
        await key(p, 'z')
        await until(async () => (await p.locator('[data-sck="ai"]').textContent()) === 'Z', '새 키')
        await openPaper(p, paper, 1, 'pdf')
        await key(p, 'z')
        await p.waitForSelector('.col-ai')
        await key(p, 'z')
        await p.waitForSelector('.col-ai', { state: 'detached' })
        await key(p, 'a')
        await p.waitForTimeout(300)
        same(await p.locator('.col-ai').count(), 0, '예전 키는 듣지 않음')
      },
      'S4 AI 연결 확인(AI)': async (p) => {
        same((await api('POST', '/api/engine/test')).ok, true, '연결 시험')
        await go(p, '#/settings/ai')
        await p.waitForSelector('.dlg .st-sec')
      },
      'S5 화면 언어 영어로': async (p) => {
        await go(p, '#/settings/screen')
        await p.locator('.dlg .lang-sel select').first().selectOption('en')
        await until(async () => /Settings/.test(await p.locator('.dlg').textContent()), '영어 글')
        await until(async () => (await get('/api/settings')).settings.uiLanguage === 'en', '서버에 저장')
        await p.locator('.dlg .lang-sel select').first().selectOption('ko')
        await until(async () => /설정/.test(await p.locator('.dlg').textContent()), '다시 한국어')
      },
      'S6 피드백 창(게시판에 못 닿음): 쓰던 글이 남는다': async (p) => {
        await go(p, '#/feedback')
        await p.fill('.fb-dock .fb-title', '시험 글입니다')
        await p.click('.fb-dock .fb-send-end')
        await p.waitForSelector('.fb-dock .fb-err')
        await p.focus('.fb-dock .fb-title')
        await key(p, 'Escape')
        await p.waitForSelector('.fb-dock', { state: 'detached' })
        await go(p, '#/feedback')
        same(await p.inputValue('.fb-dock .fb-title'), '시험 글입니다', '쓰던 글')
        await p.fill('.fb-dock .fb-title', '')
        await key(p, 'Escape')
      },
      'S7 API 키 넣기·지우기(AI)': async (p) => {
        const set = () => get('/api/settings')
        const engine = (n, name) => p.locator('input[name="st-engine"]').nth(n).check({ force: true }).then(() => until(async () => (await set()).settings.engine === name, name))
        await go(p, '#/settings/ai')
        await p.waitForSelector('.dlg input[name="st-engine"]')
        await engine(1, 'api')
        const put = async (v, kind) => { await p.fill('.dlg input[type="password"]', v); await p.locator('.st-list .btn.primary').click(); await p.waitForSelector('.st-list .st-result.' + kind) }
        await put('틀린-키', 'err')
        same((await set()).key.storedKeyExists, false, '틀린 키는 저장하지 않음')
        const fake = 'sk-ant-' + 'test-not-real-'.repeat(4) // 가짜 키: 복사본 자료 폴더에만 저장되고 AI 서버 답도 가짜
        await put(fake, 'ok')
        same(await p.inputValue('.dlg input[type="password"]'), '', '칸이 비워짐')
        const v = await set()
        same([v.key.storedKeyExists, JSON.stringify(v).includes(fake)], [true, false], '저장되고 다시 내보내지 않음')
        await p.locator('.st-list .btn.small.danger').click()
        await p.locator('.st-confirm .fill-danger').click()
        await until(async () => !(await set()).key.storedKeyExists, '키 지워짐')
        await engine(0, 'claude_code')
      },
    },
  },
  안내: {
    opts: { ls: { 'pl.onboarded.v1': null } },
    start: (p) => openPaper(p, paper, 1, 'overlay'),
    steps: {
      'G1 처음 안내를 끝까지': async (p) => {
        await p.waitForSelector('.tour-card')
        for (let i = 0; i < 4; i++) await p.locator('.tour-card .btn.primary').click()
        await p.waitForSelector('.tour-card', { state: 'detached' })
        await p.reload()
        await readerReady(p)
        await p.waitForTimeout(1500)
        same(await p.locator('.tour-card').count(), 0, '다시 뜨지 않음')
      },
      'G2 사용 가이드': async (p) => {
        await p.click('.r3-guide')
        await p.waitForSelector('.guide-modal')
        await key(p, 'Escape')
        await p.waitForSelector('.guide-modal', { state: 'detached' })
      },
    },
  },
}

const DEMO = {
  체험판: {
    start: async (p) => { await go(p); await p.waitForSelector('.lp-hero') },
    steps: {
      'D1 첫 화면 → 앱': async (p) => {
        await go(p, '#/app')
        await p.waitForSelector('.welcome-a')
      },
      'D2 샘플 논문': async (p) => {
        await go(p, '#/paper/sample')
        await readerReady(p)
        await p.waitForSelector('.pane-main .pl-tr')
        await key(p, '3')
        await view(p, 'split')
      },
      'D3 논문 올리기 → 번역(AI)': async (p) => {
        await go(p, '#/app')
        await p.waitForSelector('.welcome-a')
        await p.locator('input[type="file"]').first().setInputFiles(SAMPLE)
        await p.waitForURL(/#\/paper\/[0-9a-f]{20}/)
        await p.getByRole('button', { name: '전체 번역 시작' }).first().click()
        await key(p, '2')
        await until(() => p.locator('.pane-main .pl-tr-text', { hasText: '시험' }).count(), '번역이 보임')
      },
    },
  },
}

// ---- 돌리기 ----
const groups = Object.entries(process.env.PL_DEMO ? DEMO : LOCAL).filter(([n]) => !ONLY.length || ONLY.includes(n))
const result = {}
const t0 = Date.now()
const browser = await launch()
if (!process.env.PL_DEMO) await warm()
const runGroup = async ([, g]) => {
  const p = await open(browser, { ls: { 'pl.barPin': '1', 'pl.aiOpen': '0', ...g.opts?.ls } })
  p.setDefaultTimeout(180000)
  p.on('dialog', (d) => d.accept())
  let broken = ''
  await g.start(p).catch((e) => { broken = '화면을 열지 못함: ' + String(e).split('\n')[0] })
  for (const [title, run] of Object.entries(g.steps)) {
    const t = Date.now()
    let why = broken
    if (!why) {
      try {
        await run(p)
        if (p.errors.length) why = '화면 오류 ' + p.errors.splice(0)[0]
        else if (await p.locator('.page-error').count()) why = '오류 화면이 떴다'
      } catch (e) {
        why = String(e).split('\n').slice(0, 3).join(' ')
        mkdirSync(dirname(OUT), { recursive: true })
        await p.screenshot({ path: join(dirname(OUT), title.split(' ')[0] + '.failed.jpg'), type: 'jpeg' }).catch(() => {})
        await key(p, 'Escape').catch(() => {})
      }
    }
    result[title] = why ? '실패' : '통과'
    console.log(`${why ? '✗' : '✓'} ${title} (${((Date.now() - t) / 1000).toFixed(1)}초)${why ? '\n    ' + why : ''}`)
  }
  await p.context().close()
}
// 설정(모델·언어·단축키)은 서버 하나에 걸려 함께 도는 다른 묶음의 화면까지 바꾸므로 마지막에 혼자
await pool(groups.filter(([n]) => n !== '설정'), Number(process.env.PL_JOBS || 4), runGroup)
await pool(groups.filter(([n]) => n === '설정'), 1, runGroup)
await browser.close()
mkdirSync(dirname(OUT), { recursive: true })
writeFileSync(OUT, JSON.stringify(Object.fromEntries(Object.entries(result).sort()), null, 1))
const bad = Object.values(result).filter((v) => v !== '통과').length
console.log(`기능 ${Object.keys(result).length - bad}/${Object.keys(result).length}개 통과, ${Math.round((Date.now() - t0) / 1000)}초`)
process.exit(bad ? 1 : 0)
