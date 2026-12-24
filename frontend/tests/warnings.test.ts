// 분석기 경고 띠의 언어별 글(src/reader/warnings.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { warnDetail, warnText } from '../src/reader/warnings.ts'
import type { Warning } from '../src/shared/types.ts'

const w = (code: string, message: string, extra: Partial<Warning> = {}): Warning => ({ code, level: 'info', message, ...extra })

test('한국어 화면은 저장된 글 그대로', () => {
  const x = w('tables', '표 3개: 표는 원문 이미지로 보여 주고 캡션만 번역합니다. 셀 단위 번역은 지원하지 않습니다.')
  assert.equal(warnText(x, 'ko'), x.message)
  assert.equal(warnDetail('모델이 자신 없는 영역이 많음', 'ko'), '모델이 자신 없는 영역이 많음')
})

test('영어 화면은 code와 숫자로 다시 쓴다', () => {
  assert.match(warnText(w('tables', '표 3개: …'), 'en'), /^3 tables: /)
  assert.match(warnText(w('figures', '그림 1개: …'), 'en'), /^1 figure: /)
  const pages = Array.from({ length: 14 }, (_, i) => i + 1)
  assert.match(warnText(w('scanned', '…', { level: 'warn', pages }), 'en'), /^14 scanned \(image-only\) pages \(1, 2, .*, 12 and 2 more\)/)
  const f = warnText(w('formulas', '수식: 수식 블록 4개는 원문 이미지로 보존, 문장 속 수식·기호 54곳은 원문 기호 그대로 유지(…).'), 'en')
  assert.match(f, /^Equations: 4 equation blocks kept as images of the original, 54 equations or symbols in sentences/)
  assert.match(warnText(w('formulas', '수식: 문장 속 수식·기호 1곳은 원문 기호 그대로 유지(…).'), 'en'), /^Equations: 1 equation or symbol in sentences/)
  assert.match(warnText(w('unknown_symbols', '수식 기호 약 12곳이 PDF 안에 …'), 'en'), /^About 12 equation symbols/)
  assert.equal(warnDetail('어느 문단에도 안 든 글이 많음, 식처럼 보이는 글을 번역함', 'en'), 'much text belongs to no paragraph, translates text that looks like equations')
})

test('모르는 code나 숫자가 없으면 저장된 글', () => {
  assert.equal(warnText(w('new_kind', '새 경고'), 'en'), '새 경고')
  assert.equal(warnText(w('tables', '예전 꼴의 표 경고'), 'en'), '예전 꼴의 표 경고')
  assert.equal(warnText(w('scanned', '스캔 페이지'), 'en'), '스캔 페이지') // 쪽 목록이 없음
})
