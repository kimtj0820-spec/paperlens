// 기능 페이지(frontend/src/welcome/Features.tsx)의 영상·사진 → frontend/public/landing/features/{ko,en}-<장면>[-m].{mp4,webp}
// -m은 휴대폰·좁은 칸용(4:5), 없는 것은 컴퓨터용(8:5). 화면에 보이는 논문은 KAN 샘플뿐이어야 한다: 실제 data 복사본으로 켠 서버에는 돌리지 않는다.
//
// 1) 빈 폴더로 체험판 시험 서버를 켠다(논문은 KAN 샘플뿐, AI는 안 부른다)
//      .venv\Scripts\python.exe tools\dev\test_server.py <빈 폴더> --demo --fake-ai --build --port 8799
// 2) node tools/dev/feature_shots.mjs [ko|en …] [장면 이름 …]   예: node tools/dev/feature_shots.mjs ko overlay overlay-m (안 쓰면 전부)
//    네 장면씩 함께 찍는다. 장면을 나눠 두세 개를 함께 돌려도 된다. SHEET=<폴더>를 주면 영상마다 8장을 뽑는다(훑어보기용)
// 3) 공유용 그림 og-ko.png·og-en.png(1200×630): 서버 없이 `node tools/dev/feature_shots.mjs og` (landing/{ko,en}-ft-overlay.webp를 쓴다)
// 주소는 환경 변수 PL_URL(기본 http://127.0.0.1:8799). playwright-core는 npx 캐시의 것, 브라우저는 엣지, ffmpeg는 PATH의 것.
//
// 화질은 용량보다 먼저다(2026-12-26 사용자). 영상 crf 18 고정, 사진 손실 없는 webp, 찍은 픽셀 그대로(틀은 feature_cam.mjs).
// - crf 0·16·18·20·23·27을 Edge에서 틀어 원본과 4배로 견줬다: 18까지는 구분이 안 되고, 20부터 글자 둘레에 옅은 얼룩, 23·27은 뚜렷하다.
// - 글자의 색 테두리(ClearType)를 끈다(--disable-lcd-text + 그림판 alpha): 영상은 색을 반으로 줄여 담아 번진다. 색은 bt709로 바꾸고 파일에 적는다.
//
// 영상은 보통 첫 장(=첫 사진)이 결과 모습이고 끝나면 그 자리로 이어진다: 움직임을 끈 사람은 첫 사진만 보기 때문. overlay만 다르다(사용자 결정).
// 원문 보기 등은 단추 대신 단축키라 언어와 상관없다. 영어 화면은 pl.lang=en. 샘플 논문의 번역은 영어 화면에서도 한국어다(요약과 답만 영어):
// 그래서 영어 장면은 번역이 주제(overlay·dual·sync)가 아니면 논문을 원문 보기로 찍는다(영어 방문자가 근거 문장을 읽을 수 있게).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { Take, encode, openSample, playwright, still } from './feature_cam.mjs'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '../..')
const OUT = join(ROOT, 'frontend/public/landing/')
const FEATURES = join(OUT, 'features')

const wait = (p, ms) => p.waitForTimeout(ms)
const box = async (p, sel) => { const r = await p.locator(sel).first().boundingBox(); return { ...r, cx: r.x + r.width / 2, cy: r.y + r.height / 2 } }
const pane = '.pane-main .pdf-container'
const zoom = async (p, n) => { for (let i = 0; i < n; i++) { await p.keyboard.press('='); await wait(p, 200) } await wait(p, 900) }
// display:none이면 안 된다: '읽던 곳으로'(BackBar)가 아래 막대의 자리를 재서 그 위에 뜨므로, 자리는 남기고 안 보이게만 한다
const hideDock = (p) => p.addStyleTag({ content: '.r3-dock,.r3-dock *{visibility:hidden!important}' })
const scrollTo = async (p, top, left) => { await p.evaluate(([s, t, l]) => { const c = document.querySelector(s); c.scrollTop = t; if (l != null) c.scrollLeft = l }, [pane, top, left]); await wait(p, 900) }
/** at(선택자나 네모를 주는 함수)이 화면 y에 오게 굴린다. 앱이 연 직후 '읽던 자리'로 되돌릴 수 있어 되풀이 */
const bring = async (p, at, y) => {
  const get = typeof at === 'function' ? at : () => box(p, at)
  for (let i = 0; i < 5; i++) {
    const r = await get()
    if (Math.abs(r.y - y) < 2) return r
    await p.evaluate(([s, d]) => (document.querySelector(s).scrollTop += d), [pane, r.y - y])
    await wait(p, 700)
  }
  return get()
}
/** root 안에서 글 find가 차지한 네모 */
const textBox = (p, root, find) => p.evaluate(([root, find]) => {
  for (const e of document.querySelectorAll(root)) {
    const walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT)
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const i = n.textContent.indexOf(find)
      if (i < 0) continue
      const r = document.createRange()
      r.setStart(n, i); r.setEnd(n, i + find.length)
      const q = r.getClientRects()[0]
      return { x: q.left, y: q.top, width: q.width, height: q.height, cx: q.left + q.width / 2, cy: q.top + q.height / 2 }
    }
  }
  throw new Error('글을 못 찾음: ' + find)
}, [root, find])
/** 글 find의 왼쪽 끝(end면 오른쪽 끝), 높이 가운데 */
const textPoint = async (p, root, find, end = false) => { const r = await textBox(p, root, find); return { x: end ? r.x + r.width : r.x, y: r.cy } }
const ease = (k) => (k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2)
const FIG = '.pl-tr .xref[data-xt="fig"]'
const seg = (s) => `.pl-tr[data-seg="${s}"]`
const REF = seg('s7') + ' .xref:not([data-xt="fig"])' // 참고문헌 [3]
/** 영어 장면: 시작할 때 원문 보기(단축키 1)로. 링크는 번역 상자 대신 원문 글자를 누른다 */
const original = async (p, w) => { if (w === WORDS.en) { await p.keyboard.press('1'); await wait(p, 1200) } }
const figLink = (p, w) => () => (w === WORDS.en ? textBox(p, '.textLayer', 'Fig. 1') : box(p, FIG))
const refLink = (p, w) => () => (w === WORDS.en ? textBox(p, '.textLayer', '[3]') : box(p, REF))
const caption = (w) => (w === WORDS.en ? '.textLayer span:has-text("Fig. 1. Multi-Layer")' : seg('s12'))
const clickFig = async (p, w, y) => {
  const r = await bring(p, caption(w), y)
  await p.mouse.move(r.cx, r.y - 150); await wait(p, 200)
  await p.mouse.click(r.cx, r.y - 130); await wait(p, 900)
}
const dockBtn = (p, name) => p.locator('.r3-dock button:visible').filter({ hasText: name }).first().boundingBox()

// 화면 말에 따라 찾을 단추 이름과 적을 글. '10배'는 요약에서 근거를 누를 문장을 찾는 말
const WORDS = {
  ko: { overlay: '겹쳐 보기', dual: '원문 나란히', notes: '노트', slow: '10배', think: '활성화 함수가 엣지에 있다' },
  en: { overlay: 'Overlay', dual: 'Side by side', notes: 'Notes', slow: '10x slower', think: 'Activations sit on the edges' },
}
const mid = (b) => [b.x + b.width / 2, b.y + b.height / 2]
const dualBtn = (p, w) => p.locator('button:visible').filter({ hasText: w.dual }).first().boundingBox()
/** n장 동안 마우스 휠로 부드럽게 d만큼 굴린다 */
const glide = async (t, p, d, n) => {
  for (let i = 0, y = 0; i < n; i++) { const to = Math.round(d * ease((i + 1) / n)); await p.mouse.wheel(0, to - y); y = to; await t.tick(); await t.shot() }
}
/** 원문에서 시작하는 겹쳐 보기만: 끝에 첫 장을 붙여 겹쳐 넘기고, 첫 사진(poster)은 그 직전의 '나란히' 모습 */
const tail = (t) => { t.poster = t.frames.length - 1; t.cut = t.frames.length - 8; t.frames.push(...Array(12).fill(t.frames[0])) }
/** 끝의 결과 모습을 앞에도 두어 첫 장(=첫 사진)으로 삼는다. 거기서 처음 장면으로 겹쳐 넘긴다 */
const lead = (t) => { t.frames.unshift(...t.frames.slice(-36)); t.frames.splice(-28); t.cut = 28 }
/** 그림 창이 떠 있음 → 참고문헌 [3]에 올리면 그 창으로 → 다시 Fig. 1. 링크에 1초 머물러야 창이 뜬다 */
const preview = async (t, p, w, up) => {
  const l = await figLink(p, w)(), k = await refLink(p, w)()
  // 창은 마우스가 처음 닿은 글자에 맞춰 뜬다: 첫 장과 마지막 장이 이어지게 두 번 다 같은 길로 들어온다
  const out = up ? [k.cx - 90, k.cy - 40] : [l.cx + 60, l.cy + 2], into = up ? 500 : 300
  await t.start(...out)
  await t.move(l.cx, l.cy + 2, into); await t.run(1300)
  t.frames = []
  await t.still(1200)
  await t.move(k.cx, k.cy + 2, 500); await t.run(1300); await t.still(1100)
  if (up) { await t.move(...out, 300); await t.run(500) } // [3]의 창이 아랫줄의 Fig. 1을 덮으면: 위로 빠져 닫고 간다
  await t.move(l.cx, l.cy + 2, 500); await t.run(1300); await t.still(400)
}
/** (칠해진 근거 문장) ⤳ 요약의 p.2 → 누름 → 논문이 옮겨 감 → 근거 문장이 노랗게 */
const chipOf = (p, w, down = 150) => p.evaluate(([slow, down]) => {
  const li = [...document.querySelectorAll('.col-ai li')].find((e) => e.textContent.includes(slow))
  const c = [...li.querySelectorAll('button,a,span')].find((e) => !e.children.length && e.textContent.trim() === 'p.2')
  li.scrollIntoView({ block: 'end' })
  document.querySelector('.col-ai .summary').parentElement.scrollTop += down
  const r = c.getBoundingClientRect()
  return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
}, [w.slow, down])
const summaryPrep = async (p, w, z = 2, left = 146, top = 330) => { await hideDock(p); await original(p, w); await zoom(p, z); await scrollTo(p, top, left) }

/** 참고문헌 [3]을 눌러 간 모습(첫 장) → '읽던 곳으로' → 읽던 자리 → [3]을 누름 → 첫 장과 같은 모습.
 *  Eq. (1)은 참조 바로 근처라 거의 안 움직인다(식이 누르기 전에도 보인다): 1쪽에서 2쪽 끝으로 가는 [3]을 쓴다 */
async function jump(p, w, clip, rest, y, touch) {
  const ref = refLink(p, w)
  await bring(p, ref, y)
  if (touch) {
    const { x } = w === WORDS.en ? await ref() : await box(p, seg('s7')) // 단의 왼쪽 끝(원문은 [3]이 줄 첫머리)
    await p.evaluate(([s, d]) => (document.querySelector(s).scrollLeft += d), [pane, x - 12]); await wait(p, 900)
  }
  const k = mid(await ref())
  await p.mouse.click(...k); await wait(p, 4000) // 도착해 잠깐 칠하는 것이 끝날 때까지
  const back = mid(await p.locator('.back-float button').first().boundingBox())
  await p.mouse.move(...rest); await wait(p, 300)
  const t = new Take(p, clip, touch)
  await t.start(...rest)
  await t.still(1200)
  await t.move(...back, 500); await t.click(); await t.run(900); await t.still(800)
  await t.move(...k, 600); await t.click(); await t.run(900)
  await t.move(...rest, 500); await t.run(300); await t.still(900)
  t.cut = t.frames.length - 8; t.frames.push(...Array(8).fill(t.frames[0])) // 도착 직후의 노란 칠이 남아 있다: 첫 장으로 겹쳐 넘긴다
  return t
}

/** 그림 누름 → '노트에 넣기' → 노트에 그림 → 생각을 적음. 빈 노트에서 시작한다. 적는 글은 재생 단추에 가리지 않게 짧게 */
async function note(t, p, w) {
  await hideDock(p); await original(p, w); await zoom(p, 2)
  await p.locator('.col-ai button').filter({ hasText: w.notes }).first().click(); await wait(p, 500)
  await p.evaluate(() => (document.documentElement.spellcheck = false)) // 브라우저의 맞춤법 빨간 줄은 앱 것이 아니다
  await p.locator('.col-ai textarea').first().fill(''); await p.mouse.click(600, 30); await wait(p, 1200)
  await scrollTo(p, 700, 146); const c = await bring(p, caption(w), 600)
  await t.start(c.cx + 60, c.y + 40)
  await t.still(600)
  await t.move(c.cx, c.y - 130, 500); await t.click(); await t.run(400); await t.still(300)
  const b = await box(p, '[data-sc="tool-note"]')
  await t.move(b.cx, b.cy, 500); await t.click(); t.from = t.frames.length
  await t.run(900)
  for (const ch of w.think) { await p.keyboard.type(ch); await t.tick(); await t.shot() }
  await t.run(300); await t.still(1400)
}

/** 대조 보기: 번역 문장에 올림 → 원문의 짝 표시 → 다른 문장 → 표시도 옮겨 감 → 처음 문장(=첫 장).
 *  번역 칸이 스크롤되면 원문도 따라 움직이므로 원문을 먼저 맞추고 번역 칸을 맞춘 뒤 올린다. 휴대폰은 위(원문)·아래(번역) */
async function sync(p, z, clip, at, touch) {
  await hideDock(p); await p.keyboard.press('3'); await wait(p, 1500); await zoom(p, z)
  for (let i = 0; i < 3; i++) {
    const e = await textPoint(p, '.textLayer', at.en.find)
    await p.evaluate(([s, x, y]) => document.querySelector(s).scrollBy(x, y), [pane, e.x - at.en.x, e.y - at.en.y])
    await wait(p, 900)
  }
  const ko = '.tp-seg[data-seg="s7"] .tp-ko'
  const a0 = await textPoint(p, ko, '보편 근사')
  await p.evaluate((d) => (document.querySelector('.tp-scroll').scrollTop += d), a0.y - at.ko); await wait(p, 1200)
  const a = await textPoint(p, ko, '보편 근사'), b = await textPoint(p, ko, '보듯')
  const t = new Take(p, clip, touch)
  await t.start(a.x, a.y)
  await p.mouse.move(a.x + 6, a.y); await wait(p, 600); await t.to(a.x + 6, a.y)
  // 휴대폰은 손가락을 끌지 않고 눌러 옮긴다
  const go = async (q) => {
    if (!touch) return t.move(q.x, q.y, 800)
    await t.cursor(q.x, q.y); await t.ring(1); await t.run(200); await p.mouse.move(q.x, q.y); await t.run(200); await t.ring(0)
  }
  await t.still(1300)
  await go(b); await t.still(1500)
  await go({ x: a.x + 6, y: a.y }); await t.run(200); await t.still(700)
  return t
}

/** 컴퓨터: 원문의 두 줄짜리 문장을 끌어 고름 → '쉽게 설명' → 문장 옆에 답 카드. 'MLP'가 든 문장이라야 샘플에 적어 둔 답만 나온다
 *  (다른 문장은 "웹 샘플 체험용 즉시 응답입니다…"가 붙는다: samplePaper.ts의 topicOf) */
async function ask(p, w) {
  await hideDock(p); await p.keyboard.press('1'); await wait(p, 1200); await scrollTo(p, 250, 0)
  const a = await textPoint(p, '.textLayer', 'While MLPs'), b = await textPoint(p, '.textLayer', '("weights").', true)
  const right = await p.locator('.textLayer span').filter({ hasText: 'While MLPs' }).first().boundingBox()
  const t = new Take(p, { x: 108, y: 62, width: 880, height: 550 })
  await t.start(a.x + 120, a.y + 90)
  await t.still(700)
  await t.move(a.x, a.y, 500)
  await t.drag([[right.x + right.width, a.y], [b.x, b.y]], 1100); await t.run(300); await t.still(400)
  await t.move(...mid(await p.locator('[data-sc="sel-explain"]').boundingBox()), 500); await t.click()
  await t.run(1200); await t.still(1800)
  lead(t); return t
}
/** 휴대폰: 같은 뜻의 문장이 두 단 본문에 있다(초록은 한 줄이 화면보다 넓다). 끌어 고름 → '쉽게 설명' → 답 카드.
 *  카드와 문장을 합치면 4:5보다 길어, 카드 아래 '이어 묻기' 칸은 찍는 자리 밖에 둔다 */
async function askPhone(p) {
  await hideDock(p); await p.keyboard.press('1'); await wait(p, 1200); await zoom(p, 7)
  const line = () => box(p, '.textLayer span:has-text("However, while MLPs")')
  for (let i = 0; i < 3; i++) {
    const r = await line()
    await p.evaluate(([s, x, y]) => document.querySelector(s).scrollBy(x, y), [pane, r.x - 20, r.cy - 150])
    await wait(p, 900)
  }
  const a = await textPoint(p, '.textLayer', 'However, while'), b = await textPoint(p, '.textLayer', 'in Fig. 1.', true)
  const right = await line()
  const t = new Take(p, { x: 0, y: 100, width: 390, height: 488 }, true)
  await t.start(200, 27)
  await t.still(800)
  await t.move(a.x + 1, a.y)
  await t.drag([[right.x + right.width - 2, a.y], [b.x - 1, b.y]], 1100); await t.run(300); await t.still(500)
  await t.move(...mid(await p.locator('[data-sc="sel-explain"]').boundingBox())); await t.click()
  await t.run(1200); await t.still(1800)
  lead(t); return t
}

// 나란히 장면의 찍는 자리(창 900×610): 두 칸 전부, 휴대폰용은 한 칸(쪽 하나). LEFT·RIGHT는 원문·번역 칸의 x
const FULL = { x: 7, y: 54, width: 886, height: 554 }
const PAGE = { y: 54, width: 442, height: 554 }, LEFT = 4, RIGHT = 455
// 번역 칸의 왼쪽 여백: 굴리는 동안에도 문단에 안 닿고(닿으면 테두리와 '원문' 표가 뜬다), 아래 막대 위도 아니다(거기서는 휠이 안 먹는다)
const GAP = [462, 440]
/** [ms, x] 점들 사이를 부드럽게 옮긴 x */
const pan = (at, ms) => {
  const i = at.findIndex((a) => a[0] > ms)
  if (i < 1) return at.at(i).at(1)
  const [a, b] = [at[i - 1], at[i]]
  return Math.round(a[1] + (b[1] - a[1]) * ease((ms - a[0]) / (b[0] - a[0])))
}

// 이름: [화면 폭, 높이, {dsf, ai}, 할 일 → 찍은 Take(영상) 또는 자를 네모(사진)]
const SCENES = {
  // 2.1: 원문 → '겹쳐 보기' 누름 → 번역 → 뜬 막대에서 '원문 나란히' 누름 → 두 칸에 한 쪽 전체씩.
  // 배율은 건드리지 않는다: 나란히를 켜면 앱이 폭에 맞춰 줄이고, 창 900×610이면 칸마다 한 쪽(409×530)이 통째로 들어간다(dual도 같음).
  // 한 번이라도 배율을 바꾸면 그 배율이 남아 한 단만 보인다(2026-12-28 사용자: 쪽 전체가 보여야 한다).
  // 쪽 맨 위에서 시작해야 누르자마자 쪽 전체가 보인다. '겹쳐 보기' 단추는 0.12초 머물면 막대가 뜬다
  overlay: [900, 610, { dsf: 2 }, async (p, w) => {
    await p.keyboard.press('1'); await wait(p, 900); await scrollTo(p, 0)
    const k = mid(await dockBtn(p, w.overlay))
    const t = new Take(p, FULL)
    await t.start(690, 420)
    await t.still(900)
    await t.move(...k, 500); await t.click(); await t.run(500); await t.still(900)
    await t.move(...mid(await dualBtn(p, w)), 350); await t.click(); await t.run(700)
    await t.move(...GAP, 450)
    // 막대는 더 많이 굴려야 스스로 숨는다: 쪽 끝을 가리지 않게 여기서 숨긴다. 조금 굴리는 것은 원문 칸이 번역 칸과 높이를 맞추게
    await p.addStyleTag({ content: '.r3-dock{opacity:0!important;transition:opacity .3s!important}' })
    await glide(t, p, 5, 12)
    await t.run(300); await t.still(1900)
    tail(t); return t
  }],
  // 390 폭에 두 칸이 안 들어가 컴퓨터 화면을 찍으며 찍는 자리를 옮긴다: 한 단을 크게 → 두 칸이 되면 다음 쪽으로 굴리며 원문 쪽 전체 → 번역 쪽 전체
  'overlay-m': [900, 610, {}, async (p, w) => {
    await p.keyboard.press('1'); await wait(p, 900); await scrollTo(p, 470)
    const k = mid(await dockBtn(p, w.overlay))
    let from = 0
    const t = new Take(p, () => ({ ...PAGE, x: from ? pan([[0, 22], [500, LEFT], [2900, LEFT], [3800, RIGHT]], ((t.frames.length - from) * 1000) / 30) : 22 }), true)
    await t.start(892, 300)
    await t.still(1000)
    await t.move(...k); await t.click(); await p.mouse.move(...k); await t.run(500); await t.still(1000)
    await t.move(...mid(await dualBtn(p, w))); await t.click(); from = t.frames.length
    await p.mouse.move(...GAP); await t.run(600)
    await glide(t, p, 544 - (await p.evaluate(() => [...document.querySelectorAll('.pdf-container')].at(-1).scrollTop)), 30)
    await t.run(2300); await t.still(1500)
    tail(t); return t
  }],
  // 원문에서는 [3]이 Fig. 1보다 세 줄 위라 위쪽 기준을 [3]으로
  preview: [900, 625, {}, async (p, w) => {
    await hideDock(p); await original(p, w)
    const top = await bring(p, w === WORDS.en ? refLink(p, w) : figLink(p, w), 150)
    const t = new Take(p, { x: 98, y: top.y - (w === WORDS.en ? 40 : 48), width: 800, height: 500 }) // 원문은 Fig. 1이 세 줄 아래라 그 창이 더 아래까지
    await preview(t, p, w, w === WORDS.en); return t
  }],
  'preview-m': [400, 700, {}, async (p, w) => {
    await hideDock(p); await original(p, w); await zoom(p, 7); await scrollTo(p, 560, 70)
    const top = await bring(p, w === WORDS.en ? refLink(p, w) : figLink(p, w), 104)
    const t = new Take(p, { x: 5, y: top.y - (w === WORDS.en ? 10 : 42), width: 390, height: 488 })
    await preview(t, p, w, true); return t
  }],
  // 1.2: '겹쳐 보기'에 올리면 뜨는 막대에서 '원문 나란히' → 두 칸에 한 쪽 전체씩 → 다음 쪽까지 함께 스크롤.
  // 찍는 폭이 886이라 2배(1772)로도 보이는 폭 840의 두 배를 넘는다
  dual: [900, 610, { dsf: 2 }, async (p, w) => {
    await scrollTo(p, 0)
    const k = await dockBtn(p, w.overlay)
    const t = new Take(p, FULL)
    await t.start(640, 420)
    await t.still(700)
    await t.move(k.x + k.width / 2, k.y + k.height / 2, 500); await t.run(350)
    const o = await dualBtn(p, w)
    await t.move(o.x + o.width / 2, o.y + o.height / 2, 350); await t.click(); await t.run(700)
    await t.move(...GAP, 450); await t.still(1000)
    await glide(t, p, 537, 48)
    await t.run(300); await t.still(1600)
    lead(t); return t
  }],
  // 좁은 칸에는 두 칸이 함께 안 들어간다: 번역 쪽 전체(첫 사진) → 원문 쪽 전체 → 번역으로 찍는 자리를 옮긴다
  'dual-m': [900, 610, {}, async (p) => {
    await scrollTo(p, 0); await p.keyboard.press('d'); await wait(p, 1800); await hideDock(p)
    await p.mouse.move(...GAP); await p.mouse.wheel(0, 2); await wait(p, 900) // 굴려야 원문 칸이 번역 칸과 높이를 맞춘다
    const t = new Take(p, (ms) => ({ ...PAGE, x: pan([[0, RIGHT], [1500, RIGHT], [2400, LEFT], [4200, LEFT], [5100, RIGHT]], ms) }), true)
    await t.start(890, 30); await t.run(5900); return t
  }],
  // 2.4
  sync: [900, 625, {}, (p) => sync(p, 6, { x: 44, y: 98, width: 832, height: 520 }, { en: { find: 'Kolmogorov-Arnold Networks (KANs). Whereas', x: 62, y: 205 }, ko: 215 })],
  'sync-m': [390, 700, {}, (p) => sync(p, 7, { x: 0, y: 160, width: 390, height: 488 }, { en: { find: 'Kolmogorov-Arnold Networks (KANs). Whereas', x: 16, y: 200 }, ko: 500 }, true)],
  // 1.3
  jump: [1000, 625, {}, async (p, w) => { await hideDock(p); await original(p, w); return jump(p, w, { x: 112, y: 80, width: 776, height: 486 /* 3배가 짝수여야 사진과 영상 크기가 같다 */ }, [470, 500], 300) }],
  'jump-m': [390, 700, {}, async (p, w) => { await hideDock(p); await original(p, w); await zoom(p, 7); return jump(p, w, { x: 0, y: 100, width: 390, height: 488 }, [200, 27], 340, true) }],
  // 3.1. 누르면 근거 문장 옆에 '읽던 곳으로'가 함께 뜬다
  // 한국어는 넓은 창에서 '읽던 곳으로'가 칠의 왼쪽(찍는 자리 밖)에 뜬다: 창을 좁히고 키워 칠의 아래에 뜨게 한다
  summary: [1120, 600, { ai: 1 }, async (p, w) => {
    const ko = w === WORDS.ko
    if (ko) { await p.setViewportSize({ width: 940, height: 600 }); await wait(p, 1500) }
    await summaryPrep(p, w, ko ? 4 : 2, ko ? 305 : 146, ko ? 370 : 330) // 370: 누르기 전 화면에 폭이 넓은 초록 끝줄이 반쯤 걸치지 않게
    const c = await chipOf(p, w, ko ? 158 : 150); await wait(p, 300) // 158: '다시 만들기' 단추가 아래 가장자리에 안 걸리게
    const t = new Take(p, ko ? { x: 140, y: 59, width: 800, height: 500 } : { x: 320, y: 54, width: 800, height: 500 }) // 영어는 '읽던 곳으로'가 칸 맨 위(y 59)에 뜬다
    await t.start(c.x - 130, c.y - 110)
    await t.run(200); await t.still(800)
    await t.move(c.x, c.y, 700); await t.click(); await t.run(700); await t.run(400); await t.still(1500)
    lead(t)
    return t
  }],
  // 창 폭 940에서 논문을 끝까지 오른쪽으로 밀어 두면 '읽던 곳으로'가 칠의 아래에 뜬다. 넓은 창에서는 칠의 왼쪽에 떠서 둘이 390에 안 담긴다
  'summary-m': [940, 600, { ai: 1 }, async (p, w) => {
    await summaryPrep(p, w, 4, 9999)
    const c = await chipOf(p, w); await wait(p, 300)
    // 좁은 칸에는 요약과 논문이 함께 안 들어간다: 누른 뒤 찍는 자리를 논문 쪽으로 옮긴다. 이 장면의 첫 사진은 요약이다
    let from = 0
    const t = new Take(p, () => { const k = from ? Math.min(1, (t.frames.length - from) / 18) : 0; return { x: 550 - ease(k) * 429, y: 74 - ease(k) * (w === WORDS.en ? 20 : 8), width: 390, height: 488 } })
    await t.start(c.x - 90, c.y - 110)
    await t.run(100); await t.still(1100)
    await t.move(c.x, c.y, 600); await t.click(); from = t.frames.length
    await t.run(1200); await t.still(1600)
    t.cut = t.frames.length; t.frames.push(...t.frames.slice(0, 28)) // 끝나면 첫 장(요약)으로
    return t
  }],
  // 3.2
  ask: [1000, 700, {}, ask],
  'ask-m': [390, 700, {}, askPhone],
  // 3.3: 처음부터 멈춘 사진
  figure: [1000, 625, {}, async (p, w) => { await hideDock(p); await original(p, w); await clickFig(p, w, 440); return { x: 112, y: 94, width: 776, height: 485 } }],
  'figure-m': [1000, 700, {}, async (p, w) => { await hideDock(p); await original(p, w); await clickFig(p, w, 460); return { x: 500, y: 90, width: 390, height: 488 } }],
  // 4.3
  note: [1120, 700, { ai: 1 }, async (p, w) => { const t = new Take(p, { x: 320, y: 198, width: 800, height: 500 }); await note(t, p, w); lead(t); return t }],
  'note-m': [1120, 700, { ai: 1 }, async (p, w) => {
    // 그림을 넣는 순간 찍는 자리를 논문에서 노트로 옮긴다
    const t = new Take(p, () => { const k = t.from ? Math.min(1, (t.frames.length - t.from) / 18) : 0; return { x: 322 + ease(k) * 408, y: 208, width: 390, height: 488 } })
    await note(t, p, w); lead(t); return t
  }],
}

/** 공유용 그림: 왼쪽에 로고와 한 줄, 오른쪽에 겹쳐 보기 사진. 밝은 화면 색 */
async function og(browser, lang) {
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

const args = process.argv.slice(2)
const langs = args.filter((a) => /^(ko|en)$/.test(a))
if (!langs.length) langs.push('ko', 'en')
const only = args.filter((a) => !/^(ko|en)$/.test(a))
const isOg = only[0] === 'og'
const bad = only.filter((n) => !isOg && !SCENES[n])
if (bad.length) throw new Error(`없는 장면: ${bad.join(' ')} (있는 것: og, ${Object.keys(SCENES).join(' ')})`)

// --disable-lcd-text: 글자 가장자리의 색 테두리(ClearType)를 끈다(영상에서 번진다). og는 예전 그대로
const browser = await playwright().chromium.launch({ channel: 'msedge', headless: true, args: isOg ? [] : ['--disable-lcd-text'] })
if (isOg) {
  for (const lang of langs) await og(browser, lang)
} else {
  mkdirSync(FEATURES, { recursive: true })
  const one = async ([lang, name]) => {
    const [width, height, opt, fn] = SCENES[name], id = `${lang}-${name}`
    let p
    try {
      p = await openSample(browser, { width, height, dsf: 3, lang, ...opt })
      const r = await fn(p, WORDS[lang])
      if (r instanceof Take) {
        await encode(r.frames, join(FEATURES, id), { cut: r.cut, poster: r.poster })
        if (process.env.SHEET) for (let i = 0; i < 8; i++) writeFileSync(join(process.env.SHEET, `${id}-${i}.png`), r.frames[Math.floor((i / 7.01) * r.frames.length)])
      } else await still(await p.screenshot({ clip: r }), join(FEATURES, id))
    } catch (e) { console.log(id, '실패:', e.message.split('\n')[0]); process.exitCode = 1 }
    await p?.context().close()
  }
  const jobs = langs.flatMap((l) => (only.length ? only : Object.keys(SCENES)).map((n) => [l, n]))
  for (let i = 0; i < jobs.length; i += 4) await Promise.all(jobs.slice(i, i + 4).map(one))
}
await browser.close()
