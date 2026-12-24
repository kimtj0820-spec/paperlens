// 읽기 화면 단축키(src/shared/shortcuts.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { keyOf, resetScKeys, SC_ACTIONS, scAction, scKey, setScKey } from '../src/shared/shortcuts.ts'

const ev = (code: string, mods: Partial<Record<'ctrlKey' | 'metaKey' | 'altKey' | 'shiftKey', boolean>> = {}) => ({ code, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...mods })

test('누른 자리로 키 이름을 만든다(한/영 상태와 상관없음)', () => {
  assert.equal(keyOf(ev('KeyP')), 'P')
  assert.equal(keyOf(ev('KeyP', { shiftKey: true })), 'Shift+P')
  assert.equal(keyOf(ev('KeyC', { metaKey: true })), 'Ctrl+C')
  assert.equal(keyOf(ev('Digit1', { shiftKey: true })), 'Shift+1')
  assert.equal(keyOf(ev('Numpad3')), '3')
  assert.equal(keyOf(ev('Equal')), '=')
  assert.equal(keyOf(ev('NumpadSubtract')), '-')
  assert.equal(keyOf(ev('Backspace')), 'Backspace')
  assert.equal(keyOf(ev('ShiftLeft', { shiftKey: true })), '')
  assert.equal(keyOf(ev('')), '')
})

test('기본 키는 같은 때 쓰는 작업끼리 겹치지 않는다', () => {
  const seen = new Set<string>()
  for (const a of SC_ACTIONS) {
    const k = `${a.group}|${a.key}`
    assert.ok(!seen.has(k), k)
    seen.add(k)
  }
  assert.equal(scAction('sel', 'Shift+P')?.id, 'sel-ul-pink')
  assert.equal(scAction('reader', 'Shift+P'), undefined)
})

test('키를 바꾸면 같은 때 그 키를 쓰던 작업은 꺼지고, 기본값·전체 되돌리기', () => {
  resetScKeys()
  const taken = setScKey('ai', 'S')
  assert.deepEqual(
    taken.map((a) => a.id),
    ['tab-summary'],
  )
  assert.equal(scKey('ai'), 'S')
  assert.equal(scKey('tab-summary'), '')
  assert.equal(scAction('reader', 'S')?.id, 'ai')
  // 다른 때(글을 골랐을 때) 쓰는 같은 키는 그대로
  setScKey('toc', 'H')
  assert.equal(scKey('sel-hl'), 'H')
  // 기본값으로: 그 키(A)를 쓰는 작업이 없으니 그대로 돌아간다
  setScKey('ai', null)
  assert.equal(scKey('ai'), 'A')
  setScKey('memo', '')
  assert.equal(scAction('reader', 'M'), undefined)
  resetScKeys()
  assert.equal(scKey('tab-summary'), 'S')
  assert.equal(scKey('memo'), 'M')
})
