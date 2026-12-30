import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { test } from 'node:test'
import { demoUploadDecision, libraryHash, parseRoute, parseSettingsTab } from '../src/routes.ts'

test('웹 모드 라우팅: 빈 해시는 랜딩, #/app은 서재, #/paper/sample은 샘플 리더', () => {
  assert.deepEqual(parseRoute('', true), { name: 'landing' })
  assert.deepEqual(parseRoute('#/', true), { name: 'landing' })
  assert.deepEqual(parseRoute('#/welcome', true), { name: 'landing' })
  assert.deepEqual(parseRoute('#/app', true), { name: 'library' })
  assert.deepEqual(parseRoute('#/app?action=upload', true), { name: 'library', action: 'upload' })
  assert.deepEqual(parseRoute('#/paper/sample', true), { name: 'paper', id: 'sample', seg: undefined, chat: undefined })
  assert.deepEqual(parseRoute('#/paper/abc123/s4?chat=7', true), { name: 'paper', id: 'abc123', seg: 's4', chat: 7 })
  assert.equal(libraryHash(true), '#/app')
})

test('로컬 모드 라우팅: 빈 해시는 기존대로 서재 직행, #/welcome은 랜딩 미리보기', () => {
  assert.deepEqual(parseRoute('', false), { name: 'library' })
  assert.deepEqual(parseRoute('#/', false), { name: 'library' })
  assert.deepEqual(parseRoute('#/welcome', false), { name: 'landing' })
  assert.equal(libraryHash(false), '#/')
})

test('설정 해시 파싱', () => {
  assert.equal(parseSettingsTab('#/settings'), '')
  assert.equal(parseSettingsTab('#/settings/shortcuts'), 'shortcuts')
  assert.equal(parseSettingsTab('#/app'), null)
})

test('코드가 여는 설정 탭 이름은 모두 있는 탭', () => {
  const src = new URL('../src/', import.meta.url)
  const read = (f: string) => readFileSync(new URL(f, src), 'utf8')
  const tabs = [...read('settings/Settings.tsx').matchAll(/\{ id: '(\w+)', Icon/g)].map((m) => m[1])
  assert.ok(tabs.includes('keys'))
  for (const f of readdirSync(src, { recursive: true, encoding: 'utf8' })) {
    if (!/\.tsx?$/.test(f)) continue
    for (const m of read(f.replace(/\\/g, '/')).matchAll(/(?:onOpenSettings|openSettings|onTab)\('(\w+)'\)|#\/settings\/(\w+)/g))
      assert.ok(tabs.includes(m[1] || m[2]), `${f}: ${m[1] || m[2]}`)
  }
})

test('웹 체험판 논문 수 제한 판단', () => {
  assert.equal(demoUploadDecision(0, 1, true, 1), 'allow')
  assert.equal(demoUploadDecision(0, 3, true, 1), 'trim')
  assert.equal(demoUploadDecision(1, 1, true, 1), 'limit')
  assert.equal(demoUploadDecision(50, 10, false, 1), 'allow')
})
