import test from 'node:test'
import assert from 'node:assert/strict'
import { canInstallHere, installPercent, isThisPc, needsReload, safeLink, showUpdate } from '../src/library/update'
import type { InstallStatus, UpdateInfo } from '../src/shared/types'

const info: UpdateInfo = { enabled: true, current: '0.2.0', latest: '0.3.0', newer: true, url: 'https://github.com/a/b/releases/latest', notes: null, kind: 'setup', canInstall: true }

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

test('업데이트 버튼: 설치할 수 있는 새 버전을 이 PC에서 볼 때만', () => {
  assert.equal(canInstallHere(info, '127.0.0.1'), true)
  assert.equal(canInstallHere({ ...info, canInstall: false }, '127.0.0.1'), false)
  assert.equal(canInstallHere({ ...info, newer: false }, '127.0.0.1'), false)
  assert.equal(canInstallHere(info, 'pc.tail1234.ts.net'), false)
  assert.equal(canInstallHere(null, '127.0.0.1'), false)
})

const at = (state: InstallStatus['state'], done = 0, total = 0): InstallStatus => ({ state, done, total, error: null })

test('업데이트 진행: 퍼센트', () => {
  assert.equal(installPercent(at('downloading')), 0)
  assert.equal(installPercent(at('downloading', 999, 1000)), 99)
  assert.equal(installPercent(at('downloading', 1001, 1000)), 100)
})

test('업데이트 진행: 새로 켜진 앱이 답할 때만 새로 고친다', () => {
  assert.equal(needsReload(at('installing'), at('idle')), true)
  assert.equal(needsReload(at('downloading'), at('idle')), true) // 설치 중을 못 보고 끊긴 때
  assert.equal(needsReload(at('installing'), at('installing')), false)
  assert.equal(needsReload(at('installing'), at('error')), false)
  assert.equal(needsReload(at('idle'), at('idle')), false)
  assert.equal(needsReload(at('error'), at('idle')), false)
})
