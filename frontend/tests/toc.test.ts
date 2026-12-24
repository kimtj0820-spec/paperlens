// 목차 제목에 절 번호 붙이기(src/reader/toc.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { tocLabel } from '../src/reader/toc.ts'

test('제목 문단의 번호를 적힌 모양 그대로 붙인다', () => {
  assert.equal(tocLabel('Introduction', '1. Introduction'), '1. Introduction')
  assert.equal(tocLabel('Joint Parametrization', '2.2 Joint Parametrization'), '2.2 Joint Parametrization')
  assert.equal(tocLabel('Workflow', '2.6. Workflow'), '2.6. Workflow')
  assert.equal(tocLabel('RESULTS', 'IV. RESULTS'), 'IV. RESULTS')
  assert.equal(tocLabel('Free plate', 'A. Free plate'), 'A. Free plate')
  // 대소문자·빈칸·구두점은 따지지 않는다
  assert.equal(tocLabel('Sobol’ decomposition of the PCE', "3.1 Sobol' decomposition  of the PCE"), '3.1 Sobol’ decomposition of the PCE')
})

test('번호를 엉뚱하게 붙이지 않는다', () => {
  assert.equal(tocLabel('1. Introduction', '1. Introduction'), '1. Introduction') // 이미 번호가 있으면 그대로
  assert.equal(tocLabel('Introduction', undefined), 'Introduction') // 이어진 문단이 없으면 그대로
  assert.equal(tocLabel('Introduction', 'Introduction'), 'Introduction')
  assert.equal(tocLabel('Conclusion', '4 Conclusion and outlook'), 'Conclusion') // 제목이 다르면
  assert.equal(tocLabel('Study of plates', 'A Study of plates'), 'Study of plates') // 글자 번호는 마침표가 있어야
  assert.equal(tocLabel('Workshop results', '2020 Workshop results'), 'Workshop results') // 연도
  assert.equal(tocLabel('', '1. Introduction'), '')
})
