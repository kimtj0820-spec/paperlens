// 화면을 떠나도 남는 상태(src/library/kept.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { clearKept, getKept, setKept } from '../src/library/kept.ts'

test('남는 상태: 처음 값은 늘 같은 객체, 떠난 화면이 쓴 값이 남고, 모두 지우면 처음 값', () => {
  const first = getKept<Record<string, number>>('k', {})
  assert.equal(getKept('k', {}), first) // 부를 때마다 새 {}면 화면이 끝없이 다시 그려진다
  setKept<Record<string, number>>('k', (old) => ({ ...old, a: 1 }))
  setKept<Record<string, number>>('k', (old) => ({ ...old, b: 2 }))
  assert.deepEqual(getKept('k', {}), { a: 1, b: 2 })
  assert.equal(getKept('other', null), null)
  clearKept()
  assert.deepEqual(getKept('k', {}), {})
})
