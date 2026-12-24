import { test } from 'node:test'
import assert from 'node:assert/strict'
import { tokenize } from '../src/reader/text/tokens.ts'

test('줄·칸 사이에서 갈라지면 안 되는 덩어리는 한 토큰', () => {
  assert.deepEqual(tokenize('이 결과는 Fig. 13(a)의 결과와 같다'), ['이', '결과는', 'Fig. 13(a)의', '결과와', '같다'])
  assert.deepEqual(tokenize('보였다 [7, 8]. 문헌'), ['보였다', '[7, 8].', '문헌'])
  assert.deepEqual(tokenize('분할된다 (N<sub>s</sub> = 6).'), ['분할된다', '(N<sub>s</sub> = 6).'])
  // 길게 열린 괄호는 그대로 나눈다
  assert.equal(tokenize('(이것은 아주 긴 괄호 설명으로 사십 자를 훌쩍 넘어서 닫히지 않는 경우를 시험한다)').length > 3, true)
})
