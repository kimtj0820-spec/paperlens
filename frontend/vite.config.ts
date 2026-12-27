import { defineConfig, runnerImport, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

const outDir = resolve(__dirname, '../paperlens/static')

// pdf.js가 쓰는 글꼴/문자표/wasm 파일을 그대로 복사한다(인터넷 없이 동작하도록).
function copyPdfjsAssets(): Plugin {
  return {
    name: 'copy-pdfjs-assets',
    closeBundle() {
      for (const dir of ['cmaps', 'standard_fonts', 'wasm', 'iccs']) {
        const src = resolve(__dirname, 'node_modules/pdfjs-dist', dir)
        if (existsSync(src)) cpSync(src, resolve(outDir, 'pdfjs', dir), { recursive: true })
      }
    },
  }
}

// pdf.js가 글리프 이름 u1D458(𝑘)을 String.fromCharCode로 만들어 16비트로 자른다(원문에서 고른 글이 한글 '푘'). 워커를 고쳐 싣는다.
// shortcut: 줄인 워커의 한 식을 바꿔치기(빌드 때만), pdf.js 판을 올려 그 식이 없으면 빌드가 멈춘다 — 그때 pdf.js가 고쳤는지 보고 뺀다
function fixPdfjsGlyphNames(): Plugin {
  const cut = '-1!==s&&n.set(+r,String.fromCharCode(s))'
  return {
    name: 'fix-pdfjs-glyph-names',
    apply: 'build',
    enforce: 'pre',
    load(id) {
      if (!id.endsWith('pdf.worker.min.mjs?url')) return null
      const src = readFileSync(id.slice(0, -'?url'.length), 'utf-8')
      if (src.split(cut).length !== 2) throw new Error('pdf.js 워커에서 고칠 자리(adjustType1ToUnicode)를 못 찾음')
      const source = src.replace(cut, '-1!==s&&s<=0x10ffff&&n.set(+r,String.fromCodePoint(s))')
      const ref = this.emitFile({ type: 'asset', name: 'pdf.worker.min.mjs', source })
      return `export default import.meta.ROLLUP_FILE_URL_${ref}`
    },
  }
}

// 랜딩 미리보기 캡처(public/landing, 약 42MB(대부분 기능 페이지 영상))는 웹 체험판(VITE_PL_MODE=web)의 소개 화면에만 쓴다.
// 다른 빌드에서는 빼서 static.zip(git에 들어감)과 연구실 배포판을 가볍게 둔다(설치판의 #/welcome에서는 그림이 안 보인다).
// 공개 페이지에서만 쓰는 boot.js와 네이버 소유 확인 파일도 함께 뺀다
function dropLandingShots(): Plugin {
  let dir = ''
  return {
    name: 'drop-landing-shots',
    apply: 'build',
    configResolved(c) {
      dir = resolve(c.root, c.build.outDir)
    },
    closeBundle() {
      if (process.env.VITE_PL_MODE === 'web' || !dir) return
      for (const name of ['landing', 'boot.js', 'naver2cebd1bc01e3e9ee9b388fa92ff8005c.html']) rmSync(resolve(dir, name), { recursive: true, force: true })
    },
  }
}

// index.html의 애드센스 스크립트는 웹 체험판에만 둔다(설치판은 광고가 없고 CSP가 막아 콘솔 오류만 남는다)
function dropAds(): Plugin {
  return {
    name: 'drop-ads',
    transformIndexHtml: (html) => (process.env.VITE_PL_MODE === 'web' ? html : html.replace(/.*pagead2\.googlesyndication\.com.*\n/, '')),
  }
}

// 웹 체험판(VITE_PL_MODE=web)의 공개 페이지를 자바스크립트 없이도 보이는 HTML로 찍는다: 빌드가 끝난 index.html을 틀로
// src/welcome/publicPages.ts의 페이지마다 파일 하나(찍는 일은 src/welcome/prerender.tsx). 주소와 파일은 서버(server/main.py)가 짝짓는다
function publicPages(): Plugin {
  let root = ''
  let dir = ''
  return {
    name: 'public-pages',
    apply: (_c, { command }) => command === 'build' && process.env.VITE_PL_MODE === 'web',
    configResolved(c) {
      root = c.root
      dir = resolve(c.root, c.build.outDir)
    },
    async closeBundle(error) {
      if (error) return
      const { module } = await runnerImport<typeof import('./src/welcome/prerender')>('./src/welcome/prerender.tsx', { root, configFile: false, mode: 'production', logLevel: 'warn' })
      const template = readFileSync(resolve(dir, 'index.html'), 'utf-8')
      const boot = '/boot.js?v=' + createHash('sha256').update(readFileSync(resolve(dir, 'boot.js'))).digest('hex').slice(0, 8)
      const og = ['ko', 'en'].filter((l) => existsSync(resolve(dir, `landing/og-${l}.png`)))
      for (const p of module.PUBLIC_PAGES) writeFileSync(resolve(dir, p.file), module.renderPage(p, template, boot, og))
    },
  }
}

export default defineConfig({
  base: '/',
  plugins: [fixPdfjsGlyphNames(), react(), copyPdfjsAssets(), dropLandingShots(), dropAds(), publicPages()],
  build: {
    outDir,
    emptyOutDir: true,
    chunkSizeWarningLimit: 3000,
    target: 'es2022',
  },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8765' },
  },
})
