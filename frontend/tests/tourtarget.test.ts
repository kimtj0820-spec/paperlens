// 빠른 안내 2단계가 가리킬 문단 고르기(src/reader/tourtarget.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { tourCandidates } from '../src/reader/tourtarget.ts'
import type { Segment } from '../src/shared/types.ts'

const seg = (id: string, kind: string, plain = '', translatable = true): Segment =>
  ({ id, kind, level: 0, page: 1, blocks: [], text: plain, plain, translatable }) as Segment

test('초록 문단이 있으면 그 두 번째 문장, 다음으로 서론 첫 문단', () => {
  const segs = [
    seg('s1', 'title', 'KAN'),
    seg('s2', 'heading', 'Abstract'),
    seg('s3', 'abstract', 'One. Two.'),
    seg('s4', 'heading', '1. Introduction'),
    seg('s5', 'text', 'Intro.'),
  ]
  assert.deepEqual(tourCandidates(segs), [
    { seg: 's3', sentence: 1 },
    { seg: 's5', sentence: 0 },
  ])
})

test('초록이 본문 종류로만 있으면 Abstract 제목 다음 문단', () => {
  const segs = [seg('s1', 'heading', 'ABSTRACT:'), seg('s2', 'figure', '', false), seg('s3', 'text', 'Body.')]
  assert.deepEqual(tourCandidates(segs), [{ seg: 's3', sentence: 1 }])
})

test('초록이 없으면 서론(로마 숫자·한국어 제목도), 둘 다 없으면 빈 목록', () => {
  assert.deepEqual(tourCandidates([seg('s1', 'heading', 'I. INTRODUCTION'), seg('s2', 'text', 'A.')]), [{ seg: 's2', sentence: 0 }])
  assert.deepEqual(tourCandidates([seg('s1', 'heading', '1. 서론'), seg('s2', 'text', '가.')]), [{ seg: 's2', sentence: 0 }])
  // 제목 바로 다음에 다른 제목이 오면 그 절의 문단으로 보지 않는다
  assert.deepEqual(tourCandidates([seg('s1', 'heading', 'Introduction'), seg('s2', 'heading', '1.1 Scope'), seg('s3', 'text', 'x.')]), [])
  assert.deepEqual(tourCandidates([seg('s1', 'heading', 'Methods'), seg('s2', 'text', 'x.')]), [])
})
