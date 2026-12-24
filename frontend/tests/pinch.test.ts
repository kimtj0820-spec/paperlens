// 두 손가락 확대·축소(src/reader/pdf/pinch.ts)에서 손을 뗀 뒤의 자리 계산 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { pinchSpot } from '../src/reader/pdf/pinch.ts'

// 폭 400·높이 800인 칸. 쪽 3개(각 360×500)가 14px 여백을 두고 쌓여 있고, 손가락은 둘째 쪽 한가운데에 있다.
const geo = { cl: 0, ct: 40, cw: 400, ch: 800, pw: 360, ph: 500, fx: 0.5, fy: 0.5, maxW: 360, sumAbove: 500, fixedAbove: 28, sumAll: 1500, fixedAll: 162 }

test('확대: 손가락 가운데를 그대로 따라간다', () => {
  assert.deepEqual(pinchSpot(geo, 2, 200, 400), [200, 400])
  assert.deepEqual(pinchSpot(geo, 2, 230, 380), [230, 380])
})

test('축소해서 쪽이 칸보다 좁아지면 가로는 가운데로 간다', () => {
  // 쪽 폭 180 → 왼쪽 끝 110, 손가락 자리는 그 가운데 200. 손가락이 옆으로 가도 따라가지 않는다
  assert.equal(pinchSpot(geo, 0.5, 60, 400)[0], 200)
})

test('문서 맨 위·맨 끝을 넘어서 놓이지 않는다', () => {
  // 맨 위: 스크롤 0이면 둘째 쪽 가운데는 칸 위에서 28 + 500 + 250 = 778
  assert.equal(pinchSpot(geo, 1, 200, 900)[1], 40 + 778)
  // 맨 끝: 문서 높이 1662, 칸 800 → 스크롤은 862를 넘지 못한다
  assert.equal(pinchSpot(geo, 1, 200, -200)[1], 40 + 778 - 862)
})
