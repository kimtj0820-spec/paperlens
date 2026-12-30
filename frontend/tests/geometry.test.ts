// 겹쳐 보기 상자 자리(src/reader/pdf/overlay.ts buildGeometry) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { balance, buildGeometry, layoutSegment, overlaid } from '../src/reader/pdf/overlay.ts'

test('바로 위 문단에 붙은 블록은 첫 줄에 높은 기호가 있어도 원문 기준선에서 시작한다(윗문단 마지막 줄을 덮지 않게)', () => {
  // 실제 논문(Vibro-acoustic analysis of complex systems, 18쪽): (iv) 항목 바로 아래 (v) 항목의 첫 줄에 D^(m)_dir이 있어
  // 글 영역 위가 높다. 보통 깊이까지만 내리면 번역 (v) 첫 줄이 2pt 떠서 (iv)의 마지막 줄과 겹쳤다
  const blk = (id: string, tb: [number, number, number, number], bl: number, nl: number, seg: string) =>
    ({ id, page: 1, kind: 'list', seg, bbox: tb, lay: { fs: 11, tb, bl, nl, lp: 12.98, al: 'j' } })
  const structure = {
    stats: { bodySize: 11 },
    pages: [{ w: 539, h: 737 }],
    blocks: [
      blk('a', [42.5, 400, 496.8, 440], 408.8, 3, 's1'), // 보통 깊이(8.8pt)인 블록들
      blk('b', [42.5, 483.1, 496.8, 523.1], 491.91, 3, 's2'),
      blk('c', [45.5, 519.9, 496.9, 650.6], 530.74, 10, 's3'),
    ],
  } as never
  const g = buildGeometry(structure)
  const b = g.get('b')!, c = g.get('c')!
  assert.ok(c.near && Math.abs(c.base0 - (530.74 - 519.9)) < 1e-6, `c.base0=${c.base0}`)
  assert.ok(c.top0 >= 523.1 - 1.1 - 1e-6 && b.floor <= c.top0)
  // 위에 붙은 블록이 없으면 그대로 보통 깊이까지만 내린다
  const a = g.get('a')!
  assert.ok(!a.near && Math.abs(a.base - 8.8) < 0.01)
})

test('겹쳐 보기 나눠 담기: 다음 칸이 짧아 넓이 비율 몫이 넘치면 뒤 칸 몫을 줄여 나눈다(빈 덮개가 남지 않게)', () => {
  // 가짜 재기: 글자 하나 = 글자 크기 폭, 줄 수 × 줄 높이
  const m = { grow: 0, height: (html: string, o: { w: number; fpx: number; lh: number }) => Math.ceil(html.length / Math.floor(o.w / o.fpx)) * o.lh * o.fpx }
  const ctx = { m, sf: 1, font: 'serif' } as any
  const geo = (page: number, h: number) => ({ page, text: [0, 0, 100.5, h], fmax: 10, lh: 1.2, bold: false, indent: 0, floor: Infinity, base: 0, base0: 0, near: false, top0: -Infinity }) as any
  const tokens = Array(8).fill('abcd')
  // 앞 칸(네 줄)에 다 들어가지만 뒤 칸(한 줄)이 비면: 넓이 비율로는 뒤 칸에 세 낱말(두 줄)이라 넘쳐, 두 낱말로 줄인다
  assert.deepEqual(balance(ctx, [geo(1, 50), geo(2, 19)], tokens, 1), [[0, 6], [6, 8]])
})

test('겹쳐 보기: 같은 단 바로 아래에 붙은 마지막 짧은 줄 칸이 비면 따로 그리지 않고 윗칸 덮개를 넓힌다', () => {
  const m = { grow: 0, height: (html: string, o: { w: number; fpx: number; lh: number }) => Math.ceil(html.length / Math.floor(o.w / o.fpx)) * o.lh * o.fpx }
  const ctx = { m, sf: 1, font: 'serif' } as any
  const geo = (id: string, text: number[], cover: number[]) =>
    ({ id, page: 1, text, cover, fmax: 10, lh: 1.2, lh0: 1.2, align: 'left', bold: false, color: null, indent: 0, base: 0, base0: 0, near: false, nl: 4, floor: Infinity, top0: -Infinity, holes: [], room: 0 }) as any
  const seg = { id: 's1', kind: 'text', plain: 'x' } as any
  const geos = [geo('b1', [0, 0, 100.5, 50], [-1, -1, 102, 51]), geo('b2', [0, 52, 40, 62], [-1, 51.5, 41, 63])]
  const parts = layoutSegment(ctx, seg, geos, 'abcd abcd abcd abcd')
  assert.equal(parts.length, 1)
  assert.deepEqual([parts[0].block, parts[0].cover, parts[0].last], ['b1', [-1, -1, 102, 63], true])
  // 다른 단으로 이어지는 칸은 그대로 따로(나눠 담기)
  const other = layoutSegment(ctx, seg, [geos[0], geo('b3', [300, 0, 400.5, 50], [299, -1, 402, 51])], 'abcd abcd abcd abcd')
  assert.equal(other.length, 2)
})

test('겹쳐 보기: 다음 줄 머리의 작은 빈 조각(따로 잡힌 낱말 하나)도 윗칸 덮개에 합친다', () => {
  const m = { grow: 0, height: (html: string, o: { w: number; fpx: number; lh: number }) => Math.ceil(html.length / Math.floor(o.w / o.fpx)) * o.lh * o.fpx }
  const ctx = { m, sf: 1, font: 'serif' } as any
  const geo = (id: string, text: number[], cover: number[]) =>
    ({ id, page: 1, text, cover, fmax: 9, lh: 1.2, lh0: 1.2, align: 'left', bold: false, color: null, indent: 0, base: 0, base0: 0, near: false, nl: 1, floor: Infinity, top0: -Infinity, holes: [], room: 0 }) as any
  const seg = { id: 's44', kind: 'text', plain: 'x' } as any
  // Uncertainty Quantification … Vehicle Body 3쪽: 'or in the standard form …, as'의 마지막 'as'가 다음 줄 머리에 8pt 조각으로 잡힘
  const parts = layoutSegment(ctx, seg, [geo('b54', [333, 69, 560.5, 79], [331.5, 68.7, 562, 79.8]), geo('b55', [315, 83, 323, 88], [313.5, 82.7, 324.5, 88.8])], 'abcd abcd')
  assert.deepEqual(parts.map((p) => [p.block, p.cover]), [['b54', [313.5, 68.7, 562, 88.8]]])
})

test('한 줄짜리 수식 문단은 수식 위치를 다 알고 영어 낱말이 있으면 겹쳐 그린다(여러 줄이거나 수식 위치를 모르면 원문 그대로)', () => {
  const sg = { id: 's', kind: 'text', level: 0, page: 1, blocks: ['b'], translatable: true, plain: '',
    text: 'where X = <m>(1, x<sub>1</sub>, x<sub>2</sub>)</m> and <m>θ<sup>T</sup> = (α, β<sub>1</sub>, β<sub>2</sub>)</m>', mb: [[1, 0, 0, 1, 1, 1, 1], [1, 0, 0, 1, 1, 1, 1]] } as never
  const at = (nl: number) => new Map([['b', { id: 'b', page: 1, kind: 'text', seg: 's', bbox: [0, 0, 1, 1], lay: { nl } } as never]])
  assert.equal(overlaid(sg, at(1)), true)
  assert.equal(overlaid(sg, at(3)), false)
  assert.equal(overlaid({ ...(sg as object), mb: [null, null] } as never, at(1)), false)
  assert.equal(overlaid({ ...(sg as object), mb: [null, null] } as never, at(1), true), true) // 되살린 쪽
})
