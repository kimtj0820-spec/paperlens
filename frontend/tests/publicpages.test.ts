import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'
import { PUBLIC_PAGES, isAppHash, pageIn, pageOf, withoutAds } from '../src/welcome/publicPages.ts'

const boot = readFileSync(new URL('../public/boot.js', import.meta.url), 'utf-8')

/** boot.js를 흉내 낸 브라우저에서 돌린다: 옮긴 주소, 숨겼는지, 밝기 */
function run(path: string, hash: string, saved: Record<string, string>, search = '') {
  const page = pageOf(path)
  const out = { to: '', hidden: false, theme: '' }
  vm.runInNewContext(boot, {
    document: {
      currentScript: { dataset: { lang: page.lang, pair: page.pair } },
      documentElement: { classList: { add: () => (out.hidden = true) }, setAttribute: (_: string, v: string) => (out.theme = v) },
    },
    localStorage: { getItem: (k: string) => saved[k] ?? null },
    location: { hash, search, replace: (u: string) => (out.to = u) },
  })
  return out
}

test('짝은 서로를 가리키고 이름이 같고 언어가 다르다', () => {
  for (const p of PUBLIC_PAGES.filter((q) => q.pair)) {
    const other = pageOf(p.pair!)
    assert.equal(other.pair, p.path)
    assert.equal(other.name, p.name)
    assert.notEqual(other.lang, p.lang)
  }
})

test('주소 → 페이지: 끝의 /는 없는 것과 같고, 모르는 주소는 첫 화면', () => {
  assert.equal(pageOf('/en/').path, '/en')
  assert.equal(pageOf('/index.html').path, '/')
  assert.equal(pageIn('features', 'en').path, '/en/features')
  assert.equal(pageIn('privacy', 'en').path, '/privacy')
})

test('boot.js: 앱 주소는 숨기기만 하고 옮기지 않는다(isAppHash와 같은 판단)', () => {
  for (const h of ['', '#/', '#/welcome', '#faq', '#install', '#/app', '#/app?action=upload', '#/paper/sample', '#/settings', '#/settings/ai', '#/feedback', '#/apple']) {
    assert.equal(run('/', h, {}).hidden, isAppHash(h), h)
    if (isAppHash(h)) assert.equal(run('/', h, { 'pl.lang': 'en' }).to, '', h)
  }
})

test('boot.js: 고른 언어가 다르면 짝 주소로 한 번만', () => {
  assert.equal(run('/', '#faq', { 'pl.lang': 'en' }, '?a=1').to, '/en?a=1#faq')
  assert.equal(run('/en', '#faq', { 'pl.lang': 'en' }).to, '')
  assert.equal(run('/en/features', '', { 'pl.lang': 'ko' }).to, '/features')
  assert.equal(run('/feedback', '', { 'pl.lang': 'en' }, '?p=1').to, '/en/feedback?p=1') // 글 하나를 가리키는 주소도 이어진다
  assert.equal(run('/privacy', '', { 'pl.lang': 'en' }).to, '') // 짝이 없다
  assert.equal(run('/', '', {}).to, '')
  assert.equal(run('/', '', { 'pl.lang': 'fr' }).to, '')
})

test('boot.js: 저장된 밝기만 미리 적용', () => {
  assert.equal(run('/', '', { 'pl.theme': 'dark' }).theme, 'dark')
  assert.equal(run('/', '', { 'pl.theme': 'x' }).theme, '')
})

test('광고 스크립트: 피드백 페이지에만 없다', () => {
  const template = readFileSync(new URL('../index.html', import.meta.url), 'utf-8')
  for (const p of PUBLIC_PAGES) {
    const html = withoutAds(p, template)
    assert.equal(html.includes('googlesyndication'), p.name !== 'feedback', p.path)
    assert.ok(html.includes('<title>PaperLens</title>') && html.includes('src="/src/main.tsx"'), p.path)
  }
})
