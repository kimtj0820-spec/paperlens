// 글자 층의 언어, 쪽에서 보이는 구간(src/reader/pdf/pagedom.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { seenSpan, textLayerLang } from '../src/reader/pdf/pagedom.ts'

test('PDF에 언어가 없으면 글자 층은 en(빈 값이면 화면 언어의 글꼴로 밀린다), 있으면 PDF의 것 그대로', () => {
  assert.equal(textLayerLang(''), 'en')
  assert.equal(textLayerLang('ko-KR'), 'ko-KR')
})

test('쪽이 칸에 다 들면 구간이 없고(카드는 쪽 안 제자리), 넓으면 칸에 보이는 부분만(쪽 왼쪽 끝에서 px)', () => {
  assert.equal(seenSpan({ left: 20, width: 349 }, { left: 0, width: 390 }), null)
  assert.deepEqual(seenSpan({ left: -567, width: 1190 }, { left: 0, width: 390 }), [575, 949])
  assert.deepEqual(seenSpan({ left: -112, width: 1587 }, { left: 701, width: 684 }), [821, 1489]) // 원문 나란히의 오른쪽 칸
})
