// 글 속 수식 그림 짝짓기(src/reader/text/mathimg.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildMathIndex, fitPieces, groupStacks, type MathRef } from '../src/reader/text/mathimg.ts'

const ref = (idx: number, rect: [number, number, number, number], base: number, fs = 8): MathRef => ({ idx, group: idx, page: 3, rect, base, fs })

test('두 줄로 쌓인 세로 벡터(q = [q_s; q_f])는 그 줄의 조각과 윗행·아랫행을 한 그림으로 묶는다', () => {
  // 실제 논문(Parametric model order reduction …, 3쪽): 글 순서가 '[q_s] q = … q_f'로 흩어져 뽑힌 조각들
  const seg = {
    id: 's44',
    text: 'Defining mass matrices <m>𝐌</m> and the vectors of degrees of freedom <m>[ 𝒒<sub>𝑠</sub> ]</m> <m>𝒒 =</m> and source terms <m>𝒔</m>, the coupled equations can be written as <m>𝒒<sub>𝑓</sub></m>',
    mb: [
      [3, 170.87, 433.68, 178.39, 440.82, 439.18, 8.0, 0], // 윗줄의 𝐌
      [3, 53.67, 435.99, 82.76, 448.18, 443.19, 8.0, 1],
      [3, 39.27, 448.93, 51.45, 456.19, 454.46, 8.0, 2],
      [3, 147.63, 449.05, 151.41, 456.05, 454.46, 8.0, 3],
      [3, 63.69, 454.38, 71.52, 462.88, 459.79, 8.0, 4],
    ],
    // 수식이 든 낱말의 원문 자리(낱말 그림): 쌓인 식에 묶인 낱말은 열쇠가 같은 다른 자리('𝒒𝑓', 첫 줄)까지 조각 쪽에 맡긴다
    mw: [
      [3, 398.39, 402.39, 406.22, 410.89, 407.8, 8.0, '𝒒𝑓'],
      [3, 170.87, 433.68, 178.39, 440.82, 439.18, 8.0, '𝐌'],
      [3, 53.67, 435.99, 82.76, 448.18, 443.19, 8.0, '[𝒒𝑠]'],
      [3, 39.27, 448.93, 51.45, 456.19, 454.46, 8.0, '𝒒='],
      [3, 147.63, 449.05, 151.41, 456.05, 454.46, 8.0, '𝒔'],
      [3, 63.69, 454.38, 71.52, 462.88, 459.79, 8.0, '𝒒𝑓'],
    ],
  }
  const ix = buildMathIndex(seg as any)!
  assert.deepEqual(ix.refs.map((r) => r!.group), [0, 1, 1, 3, 1])
  // 영역은 모두 합친 것. 다만 위로 부푼 큰 괄호의 글자 상자가 윗줄 글자까지 덮는 만큼은 뺀다(윗줄 𝐌의 기준선 + 내림 획)
  assert.deepEqual(ix.refs[2]!.rect, [39.27, 441.18, 82.76, 462.88])
  assert.equal(ix.refs[1]!.base, 454.46) // 그림은 그 줄의 기준선에 맞춰 세운다
  // 번역문에서 첫 조각 자리에 묶음 전체를 그리고 'q ='와 문단 끝의 'q_f'는 숨긴다
  const occ = ix.assign(['𝐌', '[ 𝒒<sub>𝑠</sub> ]', '𝒒 =', '𝒔', '𝒒<sub>𝑓</sub>'])
  assert.deepEqual(occ.map((o) => o!.hide[0]), [false, false, true, false, true])
  assert.deepEqual([...ix.words!.keys()], ['𝐌', '𝒔'])
  // 번역이 결합 점(r + ̇)을 한 글자(ṙ)로 돌려줘도 같은 조각
  const dot = buildMathIndex({ ...seg, text: 'a <m>p □ ṙ</m>', mb: [seg.mb[0]], mw: [] } as any)!
  assert.ok(dot.assign(['p □ ṙ'])[0])
})

test('윗줄·아랫줄 글 속에 따로 있는 조각, 윗줄 위첨자와 아랫줄 조각은 묶지 않는다', () => {
  // 사이에 그 줄이 끼어 위아래로 맞붙지 않음
  const lines = [ref(0, [100, 400, 120, 407], 405.6), ref(1, [122, 410.5, 135, 417.5], 416.1), ref(2, [102, 421, 118, 428], 426.5)]
  assert.deepEqual(groupStacks(lines), lines)
  // 알고리즘 두 줄: 윗줄의 작은 위첨자 조각과 아랫줄 조각은 글자 크기가 달라 한 식이 아니다
  const algo = [ref(0, [88.72, 489.51, 124.49, 498.67], 493.33, 5.6), ref(1, [70.87, 502.39, 81.97, 513.38], 507.96, 5.6), ref(2, [85.37, 504.13, 121.16, 513.31], 511.65)]
  assert.deepEqual(groupStacks(algo), algo)
})

test('윗행이 그 줄의 조각에 들어가고 아랫행만 따로 남은 세로 벡터(q = [q_s] 아래 q_f)도 한 그림으로 묶는다', () => {
  // 같은 논문을 고친 분석기로 뽑은 조각: 'q = [q_s]'가 한 조각, 'q_f'는 그 아래(기준선 차이 0.66 em), 다음 줄 글 속 조각은 한 줄 간격 아래
  const refs = groupStacks([
    ref(0, [39.3, 441.6, 82.8, 455.1], 454.5),
    ref(1, [147.6, 449.1, 151.1, 456.1], 454.5),
    ref(2, [63.7, 455.8, 71.5, 462.9], 459.8),
    ref(3, [60, 461.0, 70, 469.0], 467.0),
  ])
  assert.equal(refs[2]!.group, 0)
  assert.deepEqual(refs[0]!.rect, [39.3, 441.6, 82.8, 462.9])
  assert.equal(refs[1]!.group, 1)
  assert.equal(refs[3]!.group, 3)
})

test('번역이 조금 바꿔 쓴 수식 조각을 원문 조각에 맞춘다', () => {
  const keys = ['(σ)', 'θ<sub>y</sub>)', '=0,π']
  const has = (k: string) => keys.includes(k)
  // 원문 조각이 품은 괄호를 번역문의 옆 글자에서 안으로
  assert.equal(fitPieces('유동 저항률(<m>σ</m>), 회전(<m>θ<sub>y</sub></m>)', has, keys, null), '유동 저항률<m>(σ)</m>, 회전(<m>θ<sub>y</sub>)</m>')
  // 원문 조각 앞의 짧은 낱말은 밖으로
  assert.equal(fitPieces('때문에 <m>ka = 0, π</m>에서', has, keys, null), '때문에 ka<m> = 0, π</m>에서')
  // 원문에서 수식이 아닌 것(인용, 그림 번호, 한글)은 꼬리표를 벗기고, 모르는 기호는 그대로 둔다
  assert.equal(fitPieces('기법 <m>[14]</m>과 <m>Figure 11.24</m>, <m>에너지 보존</m>, <m>N</m>', has, keys, null), '기법 [14]과 Figure 11.24, 에너지 보존, <m>N</m>')
  // 인용 뒷부분, 숫자만 든 조각도 글로. 기호 순서만 바꾼 조각은 원문 조각으로
  assert.equal(fitPieces('[9, <m>16, 20–26]</m> 참조, <m>45</m>개, P <m>&gt; 300</m>', has, keys, null), '[9, 16, 20–26] 참조, 45개, P &gt; 300')
  assert.equal(fitPieces('<m>∥]</m>', (k) => k === ']∥', [']∥'], null), '<m>]∥</m>')
})
