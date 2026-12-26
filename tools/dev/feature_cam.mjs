// 화면을 한 장씩 찍어 영상으로 만드는 틀(쓰는 곳: feature_shots.mjs). 앱의 시간(타이머·rAF·CSS 움직임·부드러운 스크롤)을
// 멈춰 두고 1/30초씩 밀면서 찍는다. 그래서 글자가 선명하고, PC가 느려도 움직임이 고르다.
// (화면 전송 Page.startScreencast는 1배로만 나와 쓰지 않는다)
import { spawn } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { createRequire } from 'node:module'
import { homedir } from 'node:os'
import { basename, join } from 'node:path'

export const URL_ = process.env.PL_URL || 'http://127.0.0.1:8799'
export const FPS = 30

/** npx 캐시의 playwright-core (check/browser.mjs와 같음) */
export function playwright() {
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

/** 샘플 논문의 읽기 화면을 연다 */
export async function openSample(browser, { width, height, dsf, ai = 0, lang = 'ko' }) {
  const ctx = await browser.newContext({
    viewport: { width, height }, deviceScaleFactor: dsf, locale: lang === 'ko' ? 'ko-KR' : 'en-US', colorScheme: 'light', reducedMotion: 'no-preference',
  })
  await ctx.addInitScript(([lang, ai]) => {
    // PDF 원문은 투명하지 않은 그림판에 그려져 --disable-lcd-text를 안 따른다: 찍을 때만 투명한 그림판으로 바꿔 글자의 색 테두리를 없앤다
    const get = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (k, o) { return get.call(this, k, k === '2d' && o ? { ...o, alpha: true } : o) }
    for (const [k, v] of [['pl.onboarded.v1', '1'], ['pl.aha.dismissed.v1', '1'], ['pl.barHint', '1'], ['pl.lang', lang], ['pl.aiOpen', ai], ['pl.theme', 'light']]) localStorage.setItem(k, v)
  }, [lang, String(ai)])
  const p = await ctx.newPage()
  p.setDefaultTimeout(10000)
  await p.goto(URL_ + '/#/paper/sample')
  await p.mouse.move(width / 2, 27) // 위 띠의 빈 곳(화면 가운데면 그 문단에 마우스 올림 표시가 찍힌다)
  await p.waitForSelector('.pl-tr-layer .pl-tr', { timeout: 30000 })
  await p.waitForTimeout(1500)
  return p
}

const CURSOR = `<svg width="26" height="26" viewBox="0 0 26 26" style="display:block;filter:drop-shadow(0 1px 2px rgba(0,0,0,.45))"><path d="M3 2v18.5l4.9-4.6 3 7 3.4-1.5-3-6.8h6.7z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>`

/** 시간을 멈추고 한 장씩 찍는 감독. clip은 {x,y,width,height} 또는 (지난 ms) => 네모. touch: 커서 없이 누름 동그라미만 */
export class Take {
  constructor(p, clip, touch = false) { this.p = p; this.clip = clip; this.touch = touch; this.frames = []; this.x = 0; this.y = 0 }

  async start(x, y) {
    const p = this.p
    await p.evaluate(([svg, touch]) => {
      const c = document.createElement('div')
      c.id = 'cam-cursor'
      c.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;margin:-2px 0 0 -3px'
      c.innerHTML = `<i style="position:absolute;left:3px;top:2px;width:36px;height:36px;margin:-18px 0 0 -18px;border-radius:50%;background:rgba(0,103,192,.18);box-shadow:0 0 0 2px rgba(0,103,192,.75);opacity:0"></i>${touch ? '' : svg}`
      document.documentElement.append(c)
      // 부드러운 스크롤은 브라우저가 제 시간으로 움직인다: 찍는 시계를 따르게 바꾼다(모양은 같음)
      const real = Element.prototype.scrollTo
      Element.prototype.scrollTo = function (o, y) {
        if (o?.behavior !== 'smooth') return real.call(this, o, y)
        const t0 = this.scrollTop, l0 = this.scrollLeft, t1 = o.top ?? t0, l1 = o.left ?? l0
        const d = 550
        window.__cam.push((dt) => {
          this.__e = (this.__e ?? 0) + dt
          const k = Math.min(1, this.__e / d), e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2
          real.call(this, { top: t0 + (t1 - t0) * e, left: l0 + (l1 - l0) * e })
          if (k === 1) this.__e = undefined
          return k < 1
        })
      }
      window.__cam = []
      window.__camStep = (dt) => {
        for (const a of document.getAnimations()) {
          if (a.playState === 'finished') continue
          a.pause()
          const end = a.effect.getComputedTiming().endTime
          const t = (a.currentTime ?? 0) + dt
          if (t >= end) a.finish()
          else a.currentTime = t
        }
        window.__cam = window.__cam.filter((f) => f(dt))
      }
    }, [CURSOR, this.touch])
    await p.clock.install()
    await p.clock.pauseAt(new Date(Date.now() + 1000))
    this.rest = [x, y]
    await this.to(x, y)
  }

  async to(x, y) {
    this.x = x; this.y = y
    await this.p.mouse.move(x, y)
    await this.cursor(x, y)
  }

  async cursor(x, y) {
    await this.p.evaluate(([x, y]) => (document.getElementById('cam-cursor').style.transform = `translate(${x}px,${y}px)`), [x, y])
  }

  async shot() {
    const clip = typeof this.clip === 'function' ? this.clip((this.frames.length * 1000) / FPS) : this.clip
    this.frames.push(await this.p.screenshot({ clip, type: 'png', animations: 'allow' }))
  }

  /** 시간을 한 장만큼 민다 */
  async tick(ms = 1000 / FPS) {
    await this.p.clock.runFor(Math.round(ms))
    await this.p.evaluate((ms) => window.__camStep(ms), ms)
  }

  /** 움직임이 있을 수 있는 동안 */
  async run(ms) { for (let i = 0; i < Math.round((ms * FPS) / 1000); i++) { await this.tick(); await this.shot() } }

  /** 멈춘 장면: 시간만 밀고 한 장을 되풀이한다 */
  async still(ms) {
    const n = Math.round((ms * FPS) / 1000)
    await this.tick(); await this.shot()
    for (let i = 1; i < n; i++) this.frames.push(this.frames.at(-1))
  }

  async move(x, y, ms = 600) {
    if (this.touch) { this.x = x; this.y = y; return this.run(150) } // 손가락은 끌고 가지 않는다
    const x0 = this.x, y0 = this.y, n = Math.round((ms * FPS) / 1000)
    for (let i = 1; i <= n; i++) {
      const k = i / n, e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2
      await this.to(x0 + (x - x0) * e, y0 + (y - y0) * e)
      await this.tick(); await this.shot()
    }
  }

  async ring(on) { await this.p.evaluate((on) => (document.querySelector('#cam-cursor i').style.opacity = on), on) }

  /** 누른 채 끌기(글 고르기): 지금 자리에서 path의 점들을 고른 속도로 지난다. 손가락(touch)은 동그라미가 따라간다 */
  async drag(path, ms = 900) {
    const pts = [[this.x, this.y], ...path]
    const len = pts.slice(1).map(([x, y], i) => Math.hypot(x - pts[i][0], y - pts[i][1]))
    const total = len.reduce((a, b) => a + b, 0), n = Math.round((ms * FPS) / 1000)
    await this.cursor(this.x, this.y); await this.ring(1); await this.run(130)
    await this.p.mouse.move(this.x, this.y); await this.p.mouse.down()
    if (!this.touch) await this.ring(0)
    for (let i = 1; i <= n; i++) {
      const k = i / n
      let d = (k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2) * total, j = 0
      while (j < len.length - 1 && d > len[j]) d -= len[j++]
      const f = Math.min(1, d / len[j])
      await this.to(pts[j][0] + (pts[j + 1][0] - pts[j][0]) * f, pts[j][1] + (pts[j + 1][1] - pts[j][1]) * f)
      await this.tick(); await this.shot()
    }
    await this.p.mouse.up(); await this.run(100); await this.ring(0)
  }

  /** 누르기: 동그라미가 뜨고, 눌리고, 사라진다 */
  async click() {
    await this.cursor(this.x, this.y)
    await this.ring(1); await this.run(130)
    if (this.touch) await this.p.mouse.move(this.x, this.y)
    await this.p.mouse.down(); await this.p.mouse.up()
    if (this.touch) await this.p.mouse.move(...this.rest)
    await this.run(170); await this.ring(0)
  }
}

const run = (args, input) => new Promise((ok, no) => {
  const f = spawn('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...args], { stdio: ['pipe', 'inherit', 'inherit'] })
  f.on('close', (c) => (c ? no(new Error('ffmpeg ' + c)) : ok()))
  f.stdin.on('error', () => {})
  ;(async () => { for (const b of input) if (!f.stdin.write(b)) await new Promise((r) => f.stdin.once('drain', r)); f.stdin.end() })()
})

// 화질은 고정이고 용량 한도는 없다(2026-12-26 사용자: 글자가 선명한 것이 먼저). 고른 까닭은 feature_shots.mjs 머리글
const CRF = 18
// 크기를 바꾸지 않는다(찍은 픽셀 그대로). 짝수로만 맞춘다. 색은 bt709로 바꾸고 그렇게 적는다: 안 적으면 브라우저가 다른 색으로 읽어
// 사진과 영상의 파랑이 달라진다. accurate_rnd가 없으면 흰 바탕이 253이 된다. 원색·전달 특성은 ffmpeg 9에서 -color_primaries/-color_trc만으로는
// 파일에 안 적혀 setparams로도 적는다(화소는 그대로)
const YUV = 'crop=trunc(iw/2)*2:trunc(ih/2)*2:0:0,scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_inp,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709'

/** 장들 → mp4와 첫 사진(webp). cut이 있으면 그 장에서 다음 장면으로 0.27초 겹쳐 넘긴다. poster는 첫 사진으로 쓸 장 번호(보통 0) */
export async function encode(frames, out, { cut, poster = 0 }) {
  const F = 8, tb = `setpts=PTS-STARTPTS,settb=1/${FPS},fps=${FPS}`
  // xfade는 yuv444p로 바꾼다(사파리에서 재생 안 됨): 아래 -pix_fmt yuv420p를 꼭 준다
  const vf = cut
    ? ['-filter_complex', `[0]${YUV},split[a][b];[a]trim=end_frame=${cut + F},${tb}[A];[b]trim=start_frame=${cut + F},${tb}[B];[A][B]xfade=duration=${F / FPS}:offset=${cut / FPS}[v]`, '-map', '[v]']
    : ['-vf', YUV]
  await run(['-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'png', '-i', '-', ...vf, '-an',
    '-c:v', 'libx264', '-preset', 'slow', '-tune', 'animation', '-crf', String(CRF), '-pix_fmt', 'yuv420p',
    '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-movflags', '+faststart', out + '.mp4'], frames)
  console.log(basename(out) + '.mp4', Math.round(statSync(out + '.mp4').size / 1024) + 'KB', (frames.length / FPS).toFixed(1) + '초')
  await still(frames[poster], out)
}
/** 손실 없는 webp: 글자뿐인 화면이라 화질 90보다 오히려 작다 */
export async function still(png, out) {
  await run(['-f', 'image2pipe', '-c:v', 'png', '-i', '-', '-frames:v', '1', '-c:v', 'libwebp', '-lossless', '1', '-quality', '100', '-compression_level', '6', out + '.webp'], [png])
  console.log(basename(out) + '.webp', Math.round(statSync(out + '.webp').size / 1024) + 'KB')
}
