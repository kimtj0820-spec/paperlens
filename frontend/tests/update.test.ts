import test from 'node:test'
import assert from 'node:assert/strict'
import { isThisPc, safeLink, showUpdate } from '../src/library/update'
import type { UpdateInfo } from '../src/shared/types'

const info: UpdateInfo = { enabled: true, current: '0.2.0', latest: '0.3.0', newer: true, url: 'https://github.com/a/b/releases/latest', notes: null, kind: 'setup' }

test('새 버전 알림: 나중에 누른 버전만 숨기고 더 새 버전은 다시 보인다', () => {
  assert.equal(showUpdate(info, '', '127.0.0.1'), true)
  assert.equal(showUpdate(info, '0.3.0', '127.0.0.1'), false)
  assert.equal(showUpdate({ ...info, latest: '0.4.0' }, '0.3.0', 'localhost'), true)
})

test('새 버전 알림: 보이지 않는 때', () => {
  assert.equal(showUpdate(null, '', '127.0.0.1'), false)
  assert.equal(showUpdate({ ...info, newer: false }, '', '127.0.0.1'), false)
  assert.equal(showUpdate({ ...info, enabled: false }, '', '127.0.0.1'), false)
  assert.equal(showUpdate({ ...info, latest: null }, '', '127.0.0.1'), false)
  assert.equal(showUpdate(info, '', 'pc.tail1234.ts.net'), false)
  assert.equal(isThisPc('[::1]'), true)
})

test('새 버전 알림: GitHub 주소만 링크로 쓴다', () => {
  for (const url of [null, '', 'http://github.com/a/b', 'https://github.com.evil.example/x', 'javascript:alert(1)']) {
    assert.equal(safeLink(url), null)
    assert.equal(showUpdate({ ...info, url }, '', '127.0.0.1'), false)
  }
  assert.equal(safeLink(info.url), info.url)
})
