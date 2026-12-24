// 랜딩 미리보기(frontend/src/welcome/Landing.tsx)에 쓰는 실제 앱 화면 캡처 → frontend/public/landing/{ko,en}-*.webp
// 실행: 1) 체험판 시험 서버: .venv\Scripts\python.exe tools\dev\test_server.py <빈 폴더> --demo --build --port 8799
//       2) Claude Code의 Playwright 도구 browser_run_code_unsafe에 filename=tools/dev/landing_shots.js
//       (저장 경로는 저장소 폴더 기준. 브라우저 안에서 WebP로 바꿔 내려받기로 저장한다: 이 실행 환경은 파일을 직접 못 쓴다)
// 돌려주는 값(그림 속 근거 칩, 'Fig. 1' 링크와 미리보기 창 자리, 그림에 대한 %)은 Landing.tsx의 SUM_CHIP·HOVER_LINK·HOVER_POP에 옮겨 적는다.
// 화면 크기 1280×700(CSS px)을 1.5배로 찍는다(랜딩에서는 폭 약 920px로 줄여 보인다).
async (page) => {
  const OUT = 'frontend/public/landing/'
  // 포트 바꾸기: 시험 서버 주소를 먼저 열고(browser_navigate) 돌리면 그 서버를 찍는다
  const PAGE = (page.url().startsWith('http://127.0.0.1') ? new URL(page.url()).origin : 'http://127.0.0.1:8799') + '/#/paper/sample'
  const W = 1280
  const H = 700
  const browser = page.context().browser()

  const open = async (lang, ai, height) => {
    const ctx = await browser.newContext({ viewport: { width: W, height }, deviceScaleFactor: 1.5, locale: lang === 'ko' ? 'ko-KR' : 'en-US' })
    await ctx.addInitScript(
      ([lang, ai]) => {
        localStorage.setItem('pl.onboarded.v1', '1') // 첫 안내 끔
        localStorage.setItem('pl.aha.dismissed.v1', '1') // 설치 권유 카드 끔
        localStorage.setItem('pl.barHint', '1') // '도구 막대를 숨겼습니다' 알림 끔
        localStorage.setItem('pl.lang', lang)
        localStorage.setItem('pl.aiOpen', ai ? '1' : '0')
      },
      [lang, ai],
    )
    const p = await ctx.newPage()
    await p.goto(PAGE)
    // 마우스는 위 띠의 빈 곳에(처음 자리는 화면 가운데라 그 문단에 마우스 올림 표시가 찍힌다)
    await p.mouse.move(660, 27)
    await p.waitForSelector('.pl-tr-layer .pl-tr', { timeout: 20000 })
    await p.waitForTimeout(1500)
    return { ctx, p }
  }

  // PNG로 찍어 브라우저에서 WebP로 바꿔 저장
  const save = async (p, name, png) => {
    const [dl] = await Promise.all([
      p.waitForEvent('download'),
      p.evaluate(
        async ({ b64, name }) => {
          const img = new Image()
          img.src = 'data:image/png;base64,' + b64
          await img.decode()
          const c = document.createElement('canvas')
          c.width = img.naturalWidth
          c.height = img.naturalHeight
          c.getContext('2d').drawImage(img, 0, 0)
          const blob = await new Promise((r) => c.toBlob(r, 'image/webp', 0.84))
          const a = document.createElement('a')
          a.href = URL.createObjectURL(blob)
          a.download = name
          document.body.appendChild(a)
          a.click()
          a.remove()
        },
        { b64: png.toString('base64'), name },
      ),
    ])
    await dl.saveAs(OUT + name)
  }
  const shot = (p) => p.screenshot({ clip: { x: 0, y: 0, width: W, height: H }, type: 'png' })
  const scrollBy = (p, dy) => p.evaluate((dy) => (document.querySelector('.pane-main .pdf-container').scrollTop += dy), dy)
  const pct = (r) => ({ x: +((r.x / W) * 100).toFixed(2), y: +((r.y / H) * 100).toFixed(2), w: +((r.width / W) * 100).toFixed(2), h: +((r.height / H) * 100).toFixed(2) })

  const spots = {}
  for (const lang of ['ko', 'en']) {
    // ① 겹쳐 보기 / 원문: 같은 자리에서 보기만 바꿔 찍는다(비교 막대가 두 그림을 나눠 보인다). 도구 막대는 숨긴다
    {
      const { ctx, p } = await open(lang, false, H)
      await p.addStyleTag({ content: '.r3-dock{display:none!important}' })
      await scrollBy(p, 110) // 제목부터
      await p.waitForTimeout(600)
      await save(p, `${lang}-overlay.webp`, await shot(p))
      await p.keyboard.press('1') // 원문 보기
      await p.waitForTimeout(1200)
      await save(p, `${lang}-orig.webp`, await shot(p))
      await ctx.close()
    }
    // ② 요약 근거: 요약의 p.2 칩('약 10배 느리다')을 누른 뒤(근거 문장이 노랗게 칠해짐)와 누르기 전을 같은 자리에서 찍는다.
    //    누른 뒤를 먼저 찍고, 그때의 본문 스크롤을 새 창에 그대로 두고 누르기 전을 찍는다(랜딩은 둘을 겹쳐 바꿔 보인다)
    {
      const chipRect = (p) =>
        p.evaluate((word) => {
          const li = [...document.querySelectorAll('.col-ai li')].find((e) => e.textContent.includes(word))
          const chip = [...(li?.querySelectorAll('button, a, span') || [])].find((e) => e.children.length === 0 && e.textContent.trim() === 'p.2')
          chip.scrollIntoView({ block: 'center' }) // 칩이 요약 칸 안에 보이게
          window.__chip = chip
          return chip.getBoundingClientRect().toJSON()
        }, lang === 'ko' ? '10배' : '10x')
      const { ctx, p } = await open(lang, true, H)
      // 칠한 색이 3초에 걸쳐 빠지므로 가장 진한 때로 멈춰 찍는다
      await p.addStyleTag({ content: '.pl-quote-flash{animation:none!important;background:rgba(255,194,61,.55)!important}' })
      const chip = await chipRect(p)
      await p.waitForTimeout(400)
      await p.evaluate(() => window.__chip.click())
      await p.waitForTimeout(1300)
      await save(p, `${lang}-summary.webp`, await shot(p))
      const top = await p.evaluate(() => document.querySelector('.pane-main .pdf-container').scrollTop)
      await ctx.close()
      const b = await open(lang, true, H)
      await chipRect(b.p)
      await b.p.evaluate((top) => (document.querySelector('.pane-main .pdf-container').scrollTop = top), top)
      await b.p.waitForTimeout(1200)
      await save(b.p, `${lang}-summary-before.webp`, await shot(b.p))
      await b.ctx.close()
      spots[lang] = { chip: pct(chip) }
    }
    // ③ 링크 미리보기: 'Fig. 1' 링크가 위쪽에 오게 두고 바탕을 찍은 뒤, 마우스를 올려 뜬 미리보기 창만 따로 찍는다
    {
      const { ctx, p } = await open(lang, false, H)
      const sel = '.pl-tr .xref[data-xt="fig"]'
      const top = await p.evaluate((sel) => document.querySelector(sel).getBoundingClientRect().top, sel)
      await scrollBy(p, top - 110) // 미리보기 창이 링크 아래에 다 들어가게(모자라면 앱이 창을 끌어올려 링크를 덮는다)
      await p.waitForTimeout(800)
      await save(p, `${lang}-hover.webp`, await shot(p))
      const link = await p.evaluate((sel) => document.querySelector(sel).getBoundingClientRect().toJSON(), sel)
      await p.hover(sel)
      await p.waitForSelector('.pl-link-pop', { state: 'visible', timeout: 5000 })
      await p.waitForTimeout(700) // 창 속 그림이 다 그려지도록
      // 창 자리만 잘라 찍는다. 가장자리 3px은 뺀다(창 테두리에 뒤 글자 조각이 비쳐 찍힌다). 둥근 모서리·그림자는 랜딩 CSS가 입힌다
      const r = await p.evaluate(() => document.querySelector('.pl-link-pop').getBoundingClientRect().toJSON())
      const pop = { x: r.x + 3, y: r.y + 3, width: r.width - 6, height: r.height - 6 }
      await save(p, `${lang}-pop.webp`, await p.screenshot({ clip: pop, type: 'png' }))
      spots[lang] = { ...spots[lang], link: pct(link), pop: pct(pop) }
      await ctx.close()
    }
  }
  return spots
}
