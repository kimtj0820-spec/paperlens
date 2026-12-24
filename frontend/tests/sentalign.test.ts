// 번역 문장 ↔ 원문 문장 짝짓기(src/reader/text/sentalign.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { alignSentences } from '../src/reader/text/sentalign.ts'

test('번역이 원문 한 문장을 둘로 나누면 두 번역 문장 모두 그 원문 문장과 짝이 된다', () => {
  // 실제 논문(A novel optimization framework …)의 한 문단: 원문 첫 문장(선택이 많다 — 전체 범위를 쓸까?)을 번역이 둘로 나눴다
  const en = [
    'There are many choices to make — should the whole frequency range be used?',
    'Should all frequency lines in that range be used?',
    'Should some frequency response be taken out due to poor quality?',
    'The estimates will change depending on the choice.',
  ]
  const ko = ['선택해야 할 사항이 많다.', '전체 주파수 범위를 사용해야 하는가?', '그 범위 내의 모든 주파수 라인을 사용해야 하는가?', '품질이 낮은 일부 주파수 응답은 제외해야 하는가?', '추정값은 선택에 따라 달라질 것이다.']
  assert.deepEqual(alignSentences(en, ko), [[0], [0], [1], [2], [3]])
})

test('번역이 원문 두 문장을 한 문장으로 합치면 그 번역 문장은 두 원문 문장과 짝이 된다', () => {
  // 실제 논문(A framework for the propagation of uncertainty …): 마지막 두 원문 문장을 번역이 한 문장으로 합쳤다
  const en = [
    'As noted above, implementation of Eqs. (2) and (3) requires the operational velocity, mobility and transfer functions, each of which is uncertain.',
    'In the context of a blocked force TPA, we are interested in the influence of this uncertainty on the blocked force estimate and response prediction.',
    'This propagation of uncertainty will be considered in section 4.',
    'Also of interest are the uncertainties of the individual contributions.',
    'This issue will be discussed further in section 5.',
  ]
  const ko = [
    '앞서 언급했듯이 Eqs. (2) and (3)을 구현하려면 작동 속도, 모빌리티와 전달 함수가 필요하며, 이들은 모두 불확실하다.',
    '블로킹 힘 TPA의 맥락에서 우리는 이러한 불확실성이 블로킹 힘 추정값과 응답 예측값에 미치는 영향에 관심을 둔다.',
    '이러한 불확실성의 전파는 section 4에서 다룬다.',
    '개별 기여도의 불확실성 또한 관심 대상이며, 이 문제는 section 5에서 더 논의한다.',
  ]
  assert.deepEqual(alignSentences(en, ko), [[0], [1], [2], [3, 4]])
})

test('문장이 하나뿐이면 모두 그 문장과 짝이다', () => {
  assert.deepEqual(alignSentences(['One sentence only.'], ['첫째.', '둘째.']), [[0], [0]])
  assert.deepEqual(alignSentences(['A first.', 'A second.'], ['합친 한 문장.']), [[0, 1]])
})
