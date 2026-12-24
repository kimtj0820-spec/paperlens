// 요약 근거 문장 찾기(src/reader/citeflash.ts)와 근거 칩(src/shared/markdown.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { findSentence, sentenceRanges } from '../src/reader/citeflash.ts'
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

test('근거 칩: 옮긴 글을 data-quote로 달고, 같은 쪽은 한 칩만', () => {
  const lookup = (id: string) => ({ s1: { page: 2, text: 'a' }, s2: { page: 2, text: 'b' }, s3: { page: 5, text: 'c' } })[id] || null
  const html = renderAnswer('- 요점 [[s1:"frequency domain problems", s2:"x", s3]]\n- 예전 형식 [[s3]]', [], lookup)
  assert.match(html, /data-seg="s1" data-page="2" data-quote="frequency domain problems"/)
  assert.doesNotMatch(html, /data-seg="s2"/)
  assert.match(html, /data-seg="s3" data-page="5" data-quote=""/)
  assert.doesNotMatch(html, /\[\[|title=/)
})

test('PDF 글자 층의 합자(ﬂ)가 든 문장도 찾는다', () => {
  const layer = 'This is first. We are interested in the inﬂuence of this uncertainty on the estimate. Next one.'
  assert.equal(findSentence(layer, 'interested in the influence of this')?.index, 1)
})
