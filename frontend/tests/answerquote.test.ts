// AI 답에서 고른 글을 인용해 다시 묻기(src/reader/answerquote.ts)의 글 다듬기 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CHIP_MARK, QUOTE_MAX, locateQuote, quotePreview, tidyQuote } from '../src/reader/answerquote.ts'

test('고른 답의 글: 줄 안의 빈칸은 하나로, 빈 줄은 하나까지, 앞뒤는 빼고 줄 바꿈은 남긴다', () => {
  assert.equal(tidyQuote('  모드 수는  12개입니다.  \n\n\n\n- 첫째   이유 \n- 둘째\t이유  '), '모드 수는 12개입니다.\n\n- 첫째 이유\n- 둘째 이유')
  assert.equal(tidyQuote(' \n \t '), '')
  assert.equal(tidyQuote('$\\omega_n$ 은 고유 진동수'), '$\\omega_n$ 은 고유 진동수') // TeX는 그대로
})

test('근거 칩(p.3)을 뺀 자리: 문장 부호 앞이면 칩 앞 빈칸까지 지우고, 아니면 빈칸 하나', () => {
  assert.equal(tidyQuote(`표현됩니다 ${CHIP_MARK}. 이름의`), '표현됩니다. 이름의')
  assert.equal(tidyQuote(`결과는 ${CHIP_MARK} 그리고${CHIP_MARK}${CHIP_MARK}다음`), '결과는 그리고 다음')
  assert.equal(tidyQuote(`끝입니다.${CHIP_MARK}`), '끝입니다.')
})

test('너무 길면 한도에서 자르고 줄임표를 붙인다', () => {
  const long = '가'.repeat(QUOTE_MAX + 50)
  const t = tidyQuote(long)
  assert.equal(t.length, QUOTE_MAX)
  assert.ok(t.endsWith('…'))
  assert.equal(tidyQuote('가나다라마', 3), '가나…')
  assert.equal(tidyQuote('가나다', 3), '가나다')
})

test('입력창 위·말풍선의 한 줄 인용', () => {
  assert.equal(quotePreview('첫 줄\n\n둘째   줄'), '첫 줄 둘째 줄')
  assert.equal(quotePreview('가'.repeat(10), 4), '가가가가…')
})

test('인용한 답으로 옮겨 갈 때: 답의 글 마디(근거 칩·수식 뺌)에서 인용한 부분을 빈칸 차이와 상관없이 찾는다', () => {
  const texts = ['논문은 이 기법을 ', '"anchored regularization"', '이라 부르고,\n사전학습 초기값', '에서 벗어난 정도에 벌점을 주는 방식으로 설명합니다.']
  // 마디를 넘는 인용(줄 바꿈·빈칸이 달라도)
  assert.deepEqual(locateQuote(texts, '"anchored regularization"이라 부르고, 사전학습 초기값에서'), { start: [1, 0], end: [3, 2] })
  // 수식(TeX)은 답의 글에 없으므로 수식 밖 조각들을 가까이 붙여 찾는다
  assert.deepEqual(locateQuote(['식은 ', '와 ', ' 사이 거리의 L2 노름입니다.'], '식은 $\\theta$와 $\\theta_0$ 사이 거리의 L2 노름입니다.'), { start: [0, 0], end: [2, 17] })
  // 수식으로 시작하는 인용
  assert.deepEqual(locateQuote(['와 ', ' 사이'], '$\\theta$와 $\\theta_0$ 사이'), { start: [0, 0], end: [1, 3] })
  // 수식으로 시작해 첫 조각이 짧으면('와') 앞쪽의 다른 '와'를 잡지 않고 긴 조각 바로 앞의 것을 잡는다
  assert.deepEqual(locateQuote(['논문에는 나와 있지 않습니다. ', '식은 ', '와 ', ' 사이 거리의 L2 노름'], '$\\theta$와 $\\theta_0$ 사이 거리의 L2 노름'), { start: [2, 0], end: [3, 13] })
  // 끝 조각을 못 찾으면 찾은 조각까지만, 찾지 못하거나 글이 없으면 null
  assert.deepEqual(locateQuote(['가나다라마바'], '가나다 $x$ 없는끝'), { start: [0, 0], end: [0, 3] })
  assert.equal(locateQuote(['가나다'], '없는 글'), null)
  assert.equal(locateQuote(['가나다'], '$x$'), null)
})
