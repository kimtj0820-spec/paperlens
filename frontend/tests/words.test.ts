// 수식이 든 낱말 묶기(src/reader/text/words.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { groupWords, parseRich, wordKey, type Node } from '../src/reader/text/words.ts'

const ref = { idx: -1, group: -1, page: 1, rect: [0, 0, 10, 10] as [number, number, number, number], base: 8, fs: 10 }

test('수식이 없는 글은 한 덩어리로 남는다(Fig. 3, Eq. (24) 같은 참조를 알아보도록)', () => {
  assert.deepEqual(groupWords(parseRich('자세한 내용은 Eq. (24)와 Fig. 3을 보라')).children, ['자세한 내용은 Eq. (24)와 Fig. 3을 보라'])
})

test('원문 낱말과 맞는 부분은 그림 하나(w)로, 붙은 조사는 뒤 글로 두고 줄이 갈라지지 않게 묶는다(g)', () => {
  const words = new Map([[wordKey('ns(2ns − 1)'), ref]])
  const out = groupWords(parseRich('결과는 n<sub>s</sub>(2n<m><sub>s</sub> − 1</m>)회의 계산, Eq. (5) 참조'), words).children
  assert.equal(out[0], '결과는 ')
  const g = out[1] as Node
  assert.equal(g.tag, 'g')
  const [w, rest] = g.children as [Node, string]
  assert.equal(w.tag, 'w')
  assert.equal(w.ref, ref)
  assert.equal(w.nm, 1) // 그림 안에 든 <m> 조각 수(그만큼 수식 짝 순서를 건너뛴다)
  assert.equal(rest, '회의')
  assert.equal(out[2], ' 계산, Eq. (5) 참조')
})

test('맞는 원문 낱말이 없으면 수식 조각이 든 덩어리만 묶는다', () => {
  const out = groupWords(parseRich('값 2n<m><sub>s</sub></m>을 쓴다'), null).children
  assert.equal(out[0], '값 ')
  assert.equal((out[1] as Node).tag, 'g')
  assert.equal((out[1] as Node).children.length, 3) // '2n', <m>, '을'
  assert.equal(out[2], ' 쓴다')
})

test('열쇠는 빈칸과 악센트를 뺀다(분석기 ˜M, 화면 M̃이 같은 열쇠)', () => {
  assert.equal(wordKey('˜M f'), wordKey('M̃f'))
})

test('낱말 열쇠는 악센트를 지우지 않고 한 꼴로 맞춘다(M̃_f와 M_f는 다른 그림이다)', () => {
  assert.equal(wordKey('˜M f'), wordKey('M̃f'))
  assert.equal(wordKey('¯𝐩'), '𝐩̄')
  assert.notEqual(wordKey('M̃f'), wordKey('Mf'))
})

test('바로 붙은 아래·위첨자는 쌓아 보이게 묶고(글자 차례는 그대로), 수식 조각·□가 든 첨자는 묶지 않는다', () => {
  const r = parseRich('Φ<sub>det</sub><sup>(i)</sup>는 x<sub>i</sub> y<sup>2</sup>')
  const ss = r.children.find((c) => typeof c !== 'string' && c.tag === 'ss') as Node
  assert.ok(ss)
  assert.deepEqual(ss.children.map((c) => (typeof c === 'string' ? c : c.tag)), ['sub', 'sup'])
  assert.equal(r.children.filter((c) => typeof c !== 'string' && c.tag === 'ss').length, 1)
  const r2 = parseRich('y<sub>□</sub><sup>2</sup>')
  assert.ok(!r2.children.some((c) => typeof c !== 'string' && c.tag === 'ss'))
})

test('원문의 굵은 한 글자 변수는 글자만 든 낱말에서도 원문 그림으로(R은, (R,), 영어 낱말 속 글자는 아니다', () => {
  const words = new Map([['R', ref]])
  const kids = (s: string) => (groupWords(parseRich(s), words) as Node).children
  const g = kids('R은 연성 행렬이고 (R, K) RMS FRF') 
  const ws = JSON.stringify(g).match(/"tag":"w"/g) || []
  assert.equal(ws.length, 2)
})
