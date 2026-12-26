// '읽던 곳으로'가 뜰 자리 고르기: 아래 → 옆 → 위에서 글을 가장 적게 가리는 곳, 칸 밖이면 가장자리
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { placeBack, targetBox, textView, type Box } from '../src/reader/backspot'

const box = (left: number, top: number, right: number, bottom: number): Box => ({ left, top, right, bottom })
const pane = box(0, 0, 1000, 800)
const size = { w: 200, h: 40 }

test('아래가 비었으면 바로 아래', () => {
  assert.deepEqual(placeBack(box(100, 100, 500, 200), [box(100, 100, 500, 200)], pane, size), { x: 100, y: 208 })
})

test('아래가 글이면 비어 있는 옆 여백, 옆도 글이면 비어 있는 위', () => {
  const target = box(300, 300, 700, 400)
  const below = box(300, 405, 700, 700)
  assert.deepEqual(placeBack(target, [target, below], pane, size), { x: 708, y: 300 })
  const right = box(705, 0, 1000, 800)
  assert.deepEqual(placeBack(target, [target, below, right], pane, size), { x: 92, y: 300 })
  const left = box(0, 0, 295, 800)
  assert.deepEqual(placeBack(target, [target, below, right, left], pane, size), { x: 300, y: 252 })
})

test('모두 글이면 가장 적게 가리는 곳, 같으면 앞의 것(아래)', () => {
  const target = box(100, 300, 900, 400)
  const page = [target, box(0, 0, 1000, 290), box(0, 410, 1000, 800)]
  assert.deepEqual(placeBack(target, page, pane, size), { x: 100, y: 408 })
  // 위쪽 글이 짧아 덜 가린다
  assert.deepEqual(placeBack(target, [target, box(100, 0, 150, 290), box(0, 410, 1000, 800)], pane, size), { x: 100, y: 252 })
})

test('기준을 가리는 자리는 다른 곳이 있으면 고르지 않는다', () => {
  // 칸 폭을 꽉 채운 기준: 옆은 기준을 덮는다
  const p = placeBack(box(0, 100, 1000, 300), [box(0, 300, 1000, 800), box(0, 0, 1000, 100)], pane, size)
  assert.equal(p.y, 308)
})

test('기준보다 단추가 크면 옆에서는 가운데', () => {
  const target = box(300, 300, 700, 320)
  assert.deepEqual(placeBack(target, [box(300, 322, 700, 800), box(300, 0, 700, 298)], pane, size), { x: 708, y: 290 })
})

test('기준이 칸 밖이면 나간 쪽 가장자리에 붙고, 옆으로도 칸 안', () => {
  assert.deepEqual(placeBack(box(100, -500, 300, -300), [], pane, size), { x: 100, y: 0 })
  assert.deepEqual(placeBack(box(100, 900, 300, 1000), [], pane, size), { x: 100, y: 760 })
  assert.equal(placeBack(box(950, 100, 990, 120), [], pane, size).x, 800)
})

test('긴 기준이 칸을 다 채우면 옆 여백, 여백이 없으면 칸 안', () => {
  assert.deepEqual(placeBack(box(300, -100, 700, 900), [], pane, size), { x: 708, y: 0 })
  const p = placeBack(box(0, -100, 1000, 900), [], pane, size)
  assert.ok(p.x >= 0 && p.x <= 800 && p.y >= 0 && p.y <= 760)
})

const st = (blocks: any[], kind = 'text') => ({ pages: [{ w: 600, h: 800 }], segments: [{ id: 'a', kind, plain: '' }], blocks }) as any

test('옮겨 간 곳의 영역: 참고문헌 항목은 다음 항목 앞까지, 줄마다 나뉜 식은 합친다', () => {
  const ref = st([{ seg: 'a', page: 1, kind: 'text', bbox: [50, 100, 300, 500] }])
  assert.deepEqual(targetBox(ref, { seg: 'a', page: 1, y: 200, y1: 230 }), [50, 200, 300, 230])
  const eq = st([
    { seg: 'a', page: 1, kind: 'formula', bbox: [50, 100, 300, 120] },
    { seg: 'a', page: 1, kind: 'formula', bbox: [60, 125, 320, 140] },
  ])
  assert.deepEqual(targetBox(eq, { seg: 'a', page: 1, y: 100 }), [50, 100, 320, 140])
  assert.deepEqual(targetBox(null, { seg: '', page: 1, y: 10, box: [1, 2, 3, 4] }), [1, 2, 3, 4])
})

test('번역 칸의 지금 자리: 위에서 60px 줄에 걸친 문단과 그 안 비율', () => {
  const seg = (id: string, offsetTop: number, offsetHeight: number) => ({ offsetTop, offsetHeight, dataset: { seg: id } })
  const at = (scrollTop: number, els = [seg('a', 40, 100), seg('b', 160, 400)]) => textView({ scrollTop, querySelectorAll: () => els } as unknown as HTMLElement)
  assert.deepEqual(at(360), { seg: 'b', at: 0.5 })
  assert.deepEqual(at(0), { seg: 'a', at: -0.4 }) // 문단 위에 틈이 보이는 자리도 그대로
  assert.deepEqual(at(100), { seg: 'b', at: -0.15 }) // 60px 줄 위로 지나간 문단은 건너뛴다
  assert.deepEqual(at(700), { seg: 'b', at: 1.35 }) // 마지막 문단 뒤(끝의 여백)
  assert.equal(at(0, []), null)
})
