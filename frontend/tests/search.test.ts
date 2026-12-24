// 서재 검색(src/library/search.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { acronym, matchPaper, searchWords } from '../src/library/search.ts'
import type { Paper } from '../src/shared/types.ts'

const paper = {
  id: 'p',
  title: 'Uncertainty quantiﬁcation of vibro-acoustic systems',
  authors: 'K. Sepahvand, S. Marburg',
  journal: 'Applied Acoustics',
  year: '2012',
  method: 'gPC',
  keywords: ['Polynomial chaos', 'Composite plates'],
  topKeywords: ['Polynomial chaos'],
} as Paper

test('낱말마다 어느 칸이든 맞아야 하고, 제목 밖에서 맞은 칸을 돌려준다', () => {
  assert.deepEqual(matchPaper(paper, searchWords('QUANTIFICATION vibroacoustic')), []) // 합자·대소문자·줄표 무시, 제목에서 맞음
  assert.deepEqual(matchPaper(paper, searchWords('marburg applied')), [
    ['저자', 'K. Sepahvand, S. Marburg'],
    ['학술지', 'Applied Acoustics'],
  ])
  assert.deepEqual(matchPaper(paper, searchWords('chaos 2012')), [
    ['키워드', 'Polynomial chaos'],
    ['연도', '2012'],
  ])
  assert.deepEqual(matchPaper(paper, searchWords('acoustic')), []) // 제목에도 있으면 따로 알리지 않는다
  assert.equal(matchPaper(paper, searchWords('marburg sound')), null) // 하나라도 없으면 안 맞음
  assert.equal(matchPaper({ ...paper, journal: null } as Paper, searchWords('applied')), null)
  // 짧은 쪽을 지우는 것은 학술지만: 맞은 키워드는 둘 다 보인다
  const two = { ...paper, keywords: ['Polynomial chaos', 'Polynomial chaos expansions'], topKeywords: null } as Paper
  assert.deepEqual(matchPaper(two, searchWords('chaos')), [
    ['키워드', 'Polynomial chaos'],
    ['키워드', 'Polynomial chaos expansions'],
  ])
})

test('학술지는 풀네임·논문에 적힌 약어·머리글자로 모두 찾는다', () => {
  const mssp = { ...paper, journal: 'Mechanical Systems and Signal Processing', journalAbbr: '' } as Paper
  assert.equal(acronym('Mechanical Systems and Signal Processing'), 'MSSP')
  assert.equal(acronym('J. Acoust. Soc. Am.'), 'JASA')
  assert.equal(acronym('Acoustics'), '')
  assert.deepEqual(matchPaper(mssp, searchWords('MSSP')), [['학술지', 'Mechanical Systems and Signal Processing (MSSP)']])
  assert.deepEqual(matchPaper(mssp, searchWords('signal mssp')), [['학술지', 'Mechanical Systems and Signal Processing (MSSP)']]) // 둘 다 맞으면 긴 쪽만
  const ijnme = { ...paper, journal: 'International Journal for Numerical Methods in Engineering', journalAbbr: 'Int. J. Numer. Meth. Engng' } as Paper
  assert.deepEqual(matchPaper(ijnme, searchWords('int j numer')), [['학술지', 'International Journal for Numerical Methods in Engineering (Int. J. Numer. Meth. Engng)']])
  assert.ok(matchPaper(ijnme, searchWords('IJNME')))
  const jasa = { ...paper, journal: 'J. Acoust. Soc. Am.', journalAbbr: '' } as Paper
  assert.ok(matchPaper(jasa, searchWords('jasa')) && matchPaper(jasa, searchWords('J Acoust Soc')))
})
