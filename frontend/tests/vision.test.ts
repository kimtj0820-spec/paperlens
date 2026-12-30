// Vision LLM 모드 띠의 상태(src/reader/vision.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { bandHides, onlyOcr, visionBand } from '../src/reader/vision.ts'
import type { Job } from '../src/shared/types.ts'

const job = (status: Job['status']) => ({ id: 'j', kind: 'vision', status }) as Job

test('띠의 상태', () => {
  assert.equal(visionBand(undefined, undefined), null) // 정상 논문
  assert.equal(visionBand(undefined, undefined, true), null)
  assert.equal(visionBand('ask', undefined), 'ask')
  assert.equal(visionBand('ask', job('running')), 'running')
  assert.equal(visionBand('done', job('running')), 'running')
  assert.equal(visionBand('partial', job('cancelled')), 'partial')
  assert.equal(visionBand('partial', job('error')), 'error')
  assert.equal(visionBand('ask', job('error')), 'error')
  assert.equal(visionBand('done', job('error')), null)
  assert.equal(visionBand('declined', undefined), null)
  assert.equal(visionBand('few', undefined), null)
  assert.equal(visionBand('declined', undefined, true), 'ask') // 분석 정보 탭에서 연 때
  assert.equal(visionBand('few', undefined, true), 'ask')
  assert.equal(visionBand('done', job('done')), null)
  assert.equal(visionBand('declined', job('error')), null) // 오류 띠를 '나중에'로 닫은 뒤
  assert.equal(visionBand('declined', job('error'), true), 'ask')
})

test("불량 쪽이 모두 'ocr'일 때만 부정확한 글자를 묻는 말", () => {
  assert.equal(onlyOcr({ '1': 'ocr', '2': 'ocr' }), true)
  assert.equal(onlyOcr({ '1': 'ocr', '2': 'scan' }), false)
  assert.equal(onlyOcr({}), false)
  assert.equal(onlyOcr(undefined), false) // GET /vision의 답이 아직 없음
})

test('물음 띠가 뜨면 같은 뜻의 경고 띠를 숨긴다', () => {
  for (const code of ['scanned', 'no_text', 'bad_text']) assert.equal(bandHides('ask', code), true)
  assert.equal(bandHides('ask', 'garbled'), false)
  assert.equal(bandHides('partial', 'scanned'), false)
  assert.equal(bandHides(null, 'bad_text'), false)
})
