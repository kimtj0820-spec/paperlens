import test from 'node:test'
import assert from 'node:assert/strict'
import { answerSponsor, onSponsorQuiet, quietSponsor, showSponsor, SPONSOR_KEY, sponsorQuiet } from '../src/library/sponsor'
import { sponsorsFor } from '../src/release'

test('후원할 곳: 한국어는 리틀리, 영어는 Ko-fi·GitHub 중 있는 것, 없으면 다른 쪽, 모두 비면 빈 목록', () => {
  const ko = { id: 'litt.ly', url: 'K' }
  const kofi = { id: 'kofi', url: 'F' }
  const github = { id: 'github', url: 'G' }
  assert.deepEqual(sponsorsFor('ko', 'K', 'F', 'G'), [ko])
  assert.deepEqual(sponsorsFor('ko', '', 'F', ''), [kofi])
  assert.deepEqual(sponsorsFor('ko', '', 'F', 'G'), [kofi, github])
  assert.deepEqual(sponsorsFor('en', 'K', '', ''), [ko])
  assert.deepEqual(sponsorsFor('en', 'K', 'F', ''), [kofi])
  assert.deepEqual(sponsorsFor('en', 'K', '', 'G'), [github])
  assert.deepEqual(sponsorsFor('en', 'K', 'F', 'G'), [kofi, github])
  assert.deepEqual(sponsorsFor('en', '', '', ''), [])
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
