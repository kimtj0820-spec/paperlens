// 샘플 논문의 영어 글(samplePaper.en.ts)이 한국어 글과 같은 근거를 대는지. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { EN_ANSWER, EN_SUMMARY, EN_WORDS, enReply, type Topic } from '../src/welcome/samplePaper.en.ts'
import { handleSampleGet, handleSampleStream, SAMPLE_STRUCTURE, SAMPLE_SUMMARY } from '../src/welcome/samplePaper.ts'

const cites = (s: string) => s.match(/\[\[s\d+:".*?"\]\]/g) || []
const TOPICS: Topic[] = ['translate', 'compare', 'structure', 'spline', 'speed', 'theorem', 'explain', 'other']
// 한국어로 물어 그 답을 고르게 하는 말
const ASK: Record<Topic, [string, string, string?]> = {
  translate: ['translate', '', 'x'],
  compare: ['ask', '차이'],
  structure: ['ask', '구조'],
  spline: ['ask', '스플라인'],
  speed: ['ask', '속도'],
  theorem: ['ask', '정리'],
  explain: ['explain', '', 'x'],
  other: ['ask', '?'],
}

test('영어 글의 근거 표시는 한국어 글과 글자까지 같고 원문에 있다', async () => {
  const plain = new Map(SAMPLE_STRUCTURE.segments.map((s) => [s.id, s.plain]))
  const first = (handleSampleGet('/api/papers/sample/messages') as any).messages
  const pairs: [string, string][] = [
    [EN_SUMMARY, SAMPLE_SUMMARY.markdown],
    [EN_ANSWER, first[1].content],
  ]
  for (const k of TOPICS) {
    const [action, question, text] = ASK[k]
    let ko = ''
    await handleSampleStream('/api/papers/sample/ask', { action, question, selection: text ? { text } : undefined }, (e) => (ko += e.type === 'text' ? e.text : ''))
    pairs.push([enReply(k, text), ko])
  }
  for (const [en, ko] of pairs) {
    assert.ok(cites(en).length > 0)
    assert.deepEqual(cites(en), cites(ko))
    assert.ok(!/[가-힣]/.test(en), en)
    for (const c of cites(en)) {
      const [, id, quote] = c.match(/^\[\[(s\d+):"(.*)"\]\]$/)!
      assert.ok(plain.get(id)?.includes(quote), c)
    }
  }
})

test('영어 질문의 낱말로 답을 고른다', () => {
  const pick = (q: string) => TOPICS.find((k) => EN_WORDS[k]?.test(q))
  assert.equal(pick('How does it differ from a normal network?'), 'compare')
  assert.equal(pick('What happens on the edges?'), 'structure')
  assert.equal(pick('When should I use one?'), 'speed')
  assert.equal(pick('Explain the equation'), 'theorem')
  assert.equal(pick('What is the main contribution?'), undefined)
})
