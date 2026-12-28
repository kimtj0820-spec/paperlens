import test from 'node:test'
import assert from 'node:assert/strict'
import { answerSponsor, onSponsorQuiet, quietSponsor, showSponsor, SPONSOR_KEY, sponsorQuiet } from '../src/library/sponsor'
import { sponsorUrlFor } from '../src/release'

test('후원 주소: 화면 언어의 것, 비었으면 다른 쪽, 둘 다 비면 빈 글', () => {
  assert.equal(sponsorUrlFor('ko', 'K', 'E'), 'K')
  assert.equal(sponsorUrlFor('en', 'K', 'E'), 'E')
  assert.equal(sponsorUrlFor('ko', '', 'E'), 'E')
  assert.equal(sponsorUrlFor('en', 'K', ''), 'K')
  assert.equal(sponsorUrlFor('ko', '', ''), '')
})

const DAY = 24 * 3600
const now = 1_800_000_000 // 초(서버의 addedAt과 같은 단위)
const papers = [1, 8, 2, 3, 0].map((d) => ({ addedAt: now - d * DAY }))
const ok = { papers, now, url: 'https://example.com', answered: false, web: false }

test('후원 안내: 5편 이상이고 첫 논문이 7일 넘게 지났을 때만', () => {
  assert.equal(showSponsor(ok), true)
  assert.equal(showSponsor({ ...ok, papers: papers.slice(0, 4) }), false)
  assert.equal(showSponsor({ ...ok, papers: [] }), false)
  assert.equal(showSponsor({ ...ok, now: now - DAY }), false) // 꼭 7일
  assert.equal(showSponsor({ ...ok, now: now - DAY + 1 }), true)
})

test('후원 안내: 주소가 없거나, 답했거나, 웹 체험판이면 안 보인다', () => {
  assert.equal(showSponsor({ ...ok, url: '' }), false)
  assert.equal(showSponsor({ ...ok, answered: true }), false)
  assert.equal(showSponsor({ ...ok, web: true }), false)
})

test("후원 안내: '나중에'는 앱을 새로 열 때까지만, 답은 저장까지. 저장을 거부해도 떠 있는 띠에 알린다", () => {
  const saved: string[] = []
  let refuse = false
  Object.assign(globalThis, { localStorage: { setItem: (k: string) => { if (refuse) throw new Error('no'); saved.push(k) } } })
  let told = 0
  const off = onSponsorQuiet(() => told++)
  assert.equal(sponsorQuiet(), false)
  quietSponsor()
  assert.deepEqual([sponsorQuiet(), told, saved], [true, 1, []])
  answerSponsor()
  assert.deepEqual([told, saved], [2, [SPONSOR_KEY]])
  refuse = true
  answerSponsor()
  off()
  quietSponsor()
  assert.equal(told, 3)
})
