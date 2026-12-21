// 시험용: 화면 코드의 확장자 없는 상대 import('./mathimg')를 .ts 파일로 찾게 한다(Vite는 알아서 찾지만 node는 못 찾는다)
import { registerHooks } from 'node:module'
registerHooks({
  resolve(spec, ctx, next) {
    // JSON import('./samplePaperData.json'): Vite는 그냥 읽지만 node는 with { type: 'json' }을 요구한다
    if (/^\.\.?\/.*\.json$/.test(spec)) return { ...next(spec, ctx), importAttributes: { ...ctx.importAttributes, type: 'json' } }
    if (/^\.\.?\//.test(spec) && !/\.[cm]?[jt]s$/.test(spec)) {
      try { return next(spec + '.ts', ctx) } catch {}
      try { return next(spec + '/index.ts', ctx) } catch {} // 폴더 import('./i18n')
    }
    return next(spec, ctx)
  },
})
