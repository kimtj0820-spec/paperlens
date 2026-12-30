import assert from 'node:assert/strict'
import test from 'node:test'
import { afterPost, blankDraft, errorText, extraPayload, guessCategory, isLate, label, metaRows, postPayload, similarPosts } from '../src/feedback/feedback.ts'
import { ApiError } from '../src/shared/api.ts'
import type { FeedbackPost } from '../src/shared/types.ts'

const post = (p: Partial<FeedbackPost>): FeedbackPost => ({
  id: 'x',
  category: 'bug',
  status: 'new',
  visibility: 'public',
  title: '',
  description: '',
  author_alias: '익명 테스터',
  source_lang: 'en',
  target_lang: 'ko',
  issue_tags: [],
  has_private_data: false,
  consent_training: false,
  upvote_count: 0,
  comment_count: 0,
  created_at: '',
  updated_at: '',
  ...p,
})
const seg = { segId: 's1', sourceText: 'The blocked force.', modelOutput: '차단된 힘.', layout: { page: 5, blocks: [] } }

test('원문·번역 발췌는 체크해야만 간다. 레이아웃 좌표와 활용 동의도 발췌에 묶인다', () => {
  const d = { ...blankDraft(), ...seg, title: '용어가 어색합니다', consent: true }
  const off = postPayload(d, 'desktop', 'ko')
  assert.equal(off.private_payload, undefined)
  assert.equal(off.consent_training, false)
  assert.ok(!JSON.stringify(off).includes('blocked'))
  assert.equal(extraPayload({ ...d, posted: post({}) }), null)

  const on = postPayload({ ...d, excerpt: true }, 'desktop', 'ko')
  assert.deepEqual(on.private_payload, { source_text: 'The blocked force.', model_output: '차단된 힘.', layout_payload: seg.layout })
  assert.equal(on.consent_training, true)
  // 발췌 글을 다 지우면 좌표만 가지 않는다
  assert.equal(postPayload({ ...d, excerpt: true, sourceText: ' ', modelOutput: '' }, 'desktop', 'ko').private_payload, undefined)
})

test('올릴 것: 종류를 안 골랐으면 제목으로, 닉네임을 비우면 익명, 비공개', () => {
  const p = postPayload({ ...blankDraft(), title: ' 저자별로 거를 수 있으면 좋겠습니다 ', secret: true }, 'mobile', 'en')
  assert.equal(p.title, '저자별로 거를 수 있으면 좋겠습니다')
  assert.equal(p.category, 'feature')
  assert.equal(p.author_alias, '익명 테스터')
  assert.equal(p.visibility, 'private')
  assert.equal(p.target_lang, 'en')
  assert.equal(postPayload({ ...blankDraft(), title: '번역이 이상함', category: 'bug' }, 'desktop', 'ko').category, 'bug')
})

test('종류 짐작', () => {
  assert.equal(guessCategory('PDF 저장이 멈춥니다'), 'bug')
  assert.equal(guessCategory('표시가 사라집니다'), 'bug') // '표시'는 표가 아니다
  assert.equal(guessCategory('2단 논문의 읽는 순서가 섞입니다'), 'layout')
  assert.equal(guessCategory('용어를 문단마다 다르게 옮깁니다'), 'translation_ai')
  assert.equal(guessCategory('I wish I could filter by author'), 'feature')
  assert.equal(guessCategory('Table cells are cut off'), 'layout')
})

test('비슷한 글: 낱말이 둘 넘게 겹치는 공개 글만, 조사가 달라도, 세 개까지', () => {
  const posts = [
    post({ id: 'a', title: '번역본을 PDF로 저장하면 90%에서 멈춥니다' }),
    post({ id: 'b', title: 'PDF가 안 열립니다' }),
    post({ id: 'c', title: 'PDF 저장이 멈춤', visibility: 'private' }),
    post({ id: 'd', title: 'PDF 저장이 멈춤', hidden: true }),
    post({ id: 'e', title: '저장이 느립니다', description: 'PDF 저장이 자꾸 멈춰요', upvote_count: 3 }),
  ]
  assert.deepEqual(similarPosts('PDF 저장이 멈춥니다', posts).map((p) => p.id), ['a', 'e'])
  assert.deepEqual(similarPosts('PDF', posts), [])
  assert.deepEqual(similarPosts('논문을 읽는 경우 너무 좋습니다', posts), [])
  assert.equal(similarPosts('PDF 저장이 멈춥니다', Array.from({ length: 9 }, () => posts[0])).length, 3)
  assert.equal(similarPosts('Overlay crashes on iPad', [post({ title: 'iPad: overlay crash' })]).length, 1)
})

test('올린 뒤 보태기: 채운 칸만 보내고, 받은 그림만 붙인다', () => {
  const sent = afterPost({ ...blankDraft(), ...seg, title: 'x', excerpt: true, alias: '나', comments: { q: '쓰던 댓글' } }, post({ id: 'n', category: 'translation_ai' }))
  assert.equal(sent.title, '')
  assert.equal(sent.alias, '나')
  assert.equal(sent.comments.q, '쓰던 댓글')
  assert.equal(sent.excerptSent, true)
  assert.equal(sent.sourceText, '') // 이미 보낸 발췌를 또 보내지 않는다
  assert.equal(extraPayload(sent), null)
  assert.equal(sent.shotsSent, 0)
  assert.equal(afterPost({ ...blankDraft(), ...seg }, post({})).sourceText, seg.sourceText)

  const at = { path: 'p1', mime: 'image/webp' }
  const shot = { blob: new Blob([]), url: 'blob:1', width: 1, height: 1 }
  assert.deepEqual(extraPayload({ ...sent, issueTags: ['terminology'], shots: [{ ...shot, sent: at }, shot] }), {
    issue_tags: ['terminology'],
    private_payload: { attachments: [at] },
    consent_training: false,
  })
})

test('처음 올릴 때도 사진이 함께 간다. 서버가 받은 것만, 활용 동의는 사진에도', () => {
  const at = { path: 'p1', mime: 'image/webp' }
  const shot = { blob: new Blob([]), url: 'blob:1', width: 1, height: 1 }
  const d = { ...blankDraft(), title: '표가 깨집니다', consent: true, shots: [{ ...shot, sent: at }] }
  const p = postPayload(d, 'desktop', 'ko')
  assert.deepEqual(p.private_payload, { attachments: [at] })
  assert.equal(p.consent_training, true)
  const after = afterPost(d, post({ id: 'n' }))
  assert.deepEqual([after.shots.length, after.shotsSent, after.excerptSent], [0, 1, false]) // 이미 붙은 사진은 다시 보내지 않고 수만 센다
  assert.equal(extraPayload(after), null)
})

test('오류 글: 서버가 붙인 code가 있으면 그 글, 없으면 연결 안내', () => {
  assert.equal(errorText(new ApiError('오늘 다 썼습니다', 429, 'feedback_limit')), '오늘 다 썼습니다')
  assert.match(errorText(new ApiError('요청 실패 (502)', 502)), /서버에 연결하지 못했습니다/)
  assert.match(errorText(new TypeError('Failed to fetch')), /서버에 연결하지 못했습니다/)
  assert.equal(isLate(new ApiError('늦음', 504, 'feedback_timeout')), true)
  assert.equal(isLate(new ApiError('못 닿음', 502, 'feedback_unreachable')), false)
})

test('함께 가는 정보: 아는 것만 보인다', () => {
  const rows = metaRows({ app_version: '0.2.0', ai_engine: 'claude_code', llm_model: 'sonnet', llm_effort: 'low', layout_engine: 'own', layout_model: 'full-v4', viewport: 'desktop', view_mode: 'split' })
  assert.deepEqual(rows, [
    ['앱 버전', '0.2.0'],
    ['AI 연결', 'Claude 구독'],
    ['AI 모델', 'sonnet (low)'],
    ['레이아웃 분석', 'own / full-v4'],
    ['보던 화면', '대조'],
    ['화면 크기', '컴퓨터 크기'],
  ])
})

test('모르는 id는 그대로 보인다. 객체에 원래 있는 이름(__proto__ 등)이어도 글이다', () => {
  assert.equal(label({ omission: '빠진 문장' }, 'omission'), '빠진 문장')
  for (const id of ['__proto__', 'constructor', 'toString', 'new_tag']) assert.equal(label({ omission: '빠진 문장' }, id), id)
})
