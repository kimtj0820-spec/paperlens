import test from 'node:test'
import assert from 'node:assert/strict'
import { buildFeedbackPayload, createDraft, langLabel, summarizeAutoMeta, validateDraft } from '../src/feedback/feedback.ts'

test('기본 드래프트: 언어 쌍 en->ko, 민감 발췌 opt-in 기본 해제', () => {
  const d = createDraft('테스터A', {
    mode: 'compose',
    category: 'translation_ai',
    sourceText: 'The blocked force characterizes the active source.',
    modelOutput: '차단된 힘은 능동 소스를 특징짓는다.',
    llmModel: 'sonnet',
    segmentKind: 'text',
  })
  assert.equal(d.sourceLang, 'en')
  assert.equal(d.targetLang, 'ko')
  assert.equal(langLabel(d.sourceLang), '영어')
  assert.equal(langLabel(d.targetLang), '한국어')
  assert.equal(d.includeExcerpt, false)
  assert.equal(d.consentTraining, true)

  // includeExcerpt=false일 때는 원문·번역이 private_payload에 포함되지 않아야 한다
  d.title = '전문용어 번역 어색함'
  const payload = buildFeedbackPayload(d, 'desktop')
  assert.equal(payload.source_lang, 'en')
  assert.equal(payload.target_lang, 'ko')
  assert.equal(payload.private_payload, undefined)
})

test('opt-in 발췌 및 수정안 첨부 시 private_payload에 분리 포함', () => {
  const d = createDraft('', {
    category: 'translation_ai',
    sourceText: 'The blocked force characterizes the source.',
    modelOutput: '차단된 힘은 소스를 특징짓는다.',
  })
  d.title = 'blocked force 용어 유지 요청'
  d.rating = 2
  d.issueTags = ['terminology', 'unnatural_korean']
  d.academicDomain = 'mechanical_acoustics'
  d.includeExcerpt = true
  d.userCorrection = 'blocked force는 소스의 특성을 나타낸다.'
  d.sourceLang = 'de'
  d.targetLang = 'ko'

  assert.equal(validateDraft(d), null)
  const payload = buildFeedbackPayload(d, 'mobile')
  assert.equal(payload.author_alias, '익명 테스터')
  assert.equal(payload.source_lang, 'de')
  assert.equal(payload.rating, 2)
  assert.deepEqual(payload.issue_tags, ['terminology', 'unnatural_korean'])
  assert.equal(payload.private_payload.source_text, 'The blocked force characterizes the source.')
  assert.equal(payload.private_payload.model_output, '차단된 힘은 소스를 특징짓는다.')
  assert.equal(payload.private_payload.user_correction, 'blocked force는 소스의 특성을 나타낸다.')
})

test('입력 검증 및 자동 메타데이터 요약', () => {
  const d = createDraft()
  assert.ok(validateDraft(d)?.includes('2자 이상'))
  d.title = '정상 제목'
  d.category = 'translation_ai'
  d.rating = 6
  assert.ok(validateDraft(d)?.includes('1~5점'))
  d.rating = 4
  assert.equal(validateDraft(d), null)

  const rows = summarizeAutoMeta({
    app_version: '0.1.0',
    ai_engine: 'claude_code',
    llm_model: 'sonnet',
    llm_effort: 'low',
    prompt_version: '2026-12-06.1',
    analysis_version: 45,
    layout_engine: 'own',
    layout_model: 'full-v4',
  })
  assert.ok(rows.some(([k, v]) => k === 'AI 모델' && v === 'sonnet (effort: low)'))
  assert.ok(rows.some(([k, v]) => k === '레이아웃' && v === 'own / full-v4'))
})
