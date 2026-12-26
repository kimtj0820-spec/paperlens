// 요약 근거 문장 찾기(src/reader/citeflash.ts)와 근거 칩(src/shared/markdown.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { findSentence, quoteBlock, sentenceRanges } from '../src/reader/citeflash.ts'
import { renderAnswer } from '../src/shared/markdown.ts'

const para =
  'The wave propagation can be recovered by solving the equations in Fig. 3 of Ref. [4]. The above work on enrichment methods is developed for frequency domain problems. However, wave equations in the time domain can deal with a much wider range of applications (e.g. pulses).'

test('문장 나누기: Fig.·Ref.·e.g. 같은 줄임말에서는 끊지 않는다', () => {
  const s = sentenceRanges(para).map(([a, b]) => para.slice(a, b))
  assert.equal(s.length, 3)
  assert.ok(s[0].endsWith('Ref. [4].'))
  assert.ok(s[2].startsWith('However'))
  assert.deepEqual(
    sentenceRanges('첫 문장이다. 둘째 문장은 Fig. 3을 본다. 셋째').map(([a, b]) => '첫 문장이다. 둘째 문장은 Fig. 3을 본다. 셋째'.slice(a, b)),
    ['첫 문장이다.', '둘째 문장은 Fig. 3을 본다.', '셋째'],
  )
})

test('옮긴 글이 든 문장을 찾는다(빈칸·하이픈·대소문자 차이는 견딘다)', () => {
  const f = findSentence(para, 'developed for frequency-domain problems')
  assert.equal(f?.index, 1)
  assert.equal(para.slice(f!.range[0], f!.range[1]), 'The above work on enrichment methods is developed for frequency domain problems.')
  assert.equal(findSentence(para, 'TIME DOMAIN can deal')?.index, 2)
  assert.equal(findSentence(para, 'not in this paragraph at all'), null)
  assert.equal(findSentence(para, 'wave'), null) // 너무 짧으면 고르지 않는다
})

test('여러 쪽에 걸친 문단: 근거 문장이 있을 쪽의 블록을 고른다', () => {
  const b = (id: string, page: number, h: number) => ({ id, page, bbox: [50, 100, 290, 100 + h] as [number, number, number, number], kind: 'text', seg: 's1' })
  const src = 'The first sentence is here. The second sentence is here. The third sentence is here. The fourth sentence is here.'
  const two = [b('a', 6, 60), b('b', 7, 60)]
  assert.equal(quoteBlock(two, src, 'The first sentence is').id, 'a')
  assert.equal(quoteBlock(two, src, 'The fourth sentence is').id, 'b')
  assert.equal(quoteBlock([b('a', 6, 20), b('b', 7, 100)], src, 'The second sentence is').id, 'b') // 넓이대로 나눈다
  assert.equal(quoteBlock(two, src, 'not in this paragraph').id, 'a')
  assert.equal(quoteBlock([b('a', 6, 60), b('b', 6, 60)], src, 'The fourth sentence is').id, 'a') // 한 쪽이면 문단 처음
})

test('근거 칩: 옮긴 글을 data-quote로 달고, 같은 쪽은 한 칩만', () => {
  const lookup = (id: string) => ({ s1: { page: 2, text: 'a' }, s2: { page: 2, text: 'b' }, s3: { page: 5, text: 'c' } })[id] || null
  const html = renderAnswer('- 요점 [[s1:"frequency domain problems", s2:"x", s3]]\n- 예전 형식 [[s3]]', [], lookup)
  assert.match(html, /data-seg="s1" data-page="2" data-quote="frequency domain problems"/)
  assert.doesNotMatch(html, /data-seg="s2"/)
  assert.match(html, /data-seg="s3" data-page="5" data-quote=""/)
  assert.doesNotMatch(html, /\[\[|title=/)
})

test('근거 칩: 옮긴 글 안의 ]와 따옴표를 견디고, 앞 표시가 뒤 표시를 삼키지 않는다', () => {
  const lookup = (id: string) => ({ page: Number(id.slice(1)), text: '' })
  const chips = (md: string) => [...renderAnswer(md, [], lookup).matchAll(/data-seg="(\w+)"[^>]*? data-quote="([^"]*)"/g)].map((m) => [m[1], m[2]])
  const quotes: [string, string][][] = [
    [['s129', 'The selected frozen-layer configurations are [1,2] for G45']],
    [['s129', 'only one frozen layer, [1], is the best choice']],
    [['s152', 'a conjugate gradient method [53] was implemented from scratch'], ['s30', 'gradients are approximated by finite differences']],
    [['s16', 'possible to add “detail” to an SEA model']],
    [['s32', 'direct field radiation impedance” and a random “diffuse reverberant loading”']],
    [['s106', 'Time [s]|43438.96|0.5182|']],
  ]
  const mark = (q: [string, string][]) => `[[${q.map(([s, t]) => `${s}:"${t}"`).join(',')}]]`
  for (const q of quotes) assert.deepEqual(chips(`가 ${mark(q)} 나`), q)
  const line = renderAnswer(`가 ${quotes.map(mark).join(' 나 ')} 다`, [], lookup)
  assert.deepEqual(chips(`가 ${quotes.map(mark).join(' 나 ')} 다`), quotes.flat())
  assert.doesNotMatch(line, /\[\[|\]\]/)
  // 덜 닫힌 표시는 글자로 남고 뒤 표시는 그대로 칩이 된다
  assert.deepEqual(chips('가 [[s1:"not closed 나 [[s2:"closed [3]"]] 다 [[s4]]'), [['s2', 'closed [3]'], ['s4', '']])
})

test('PDF 글자 층의 합자(ﬂ)가 든 문장도 찾는다', () => {
  const layer = 'This is first. We are interested in the inﬂuence of this uncertainty on the estimate. Next one.'
  assert.equal(findSentence(layer, 'interested in the influence of this')?.index, 1)
})
