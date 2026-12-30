// 서재 폴더·보기·정렬(src/library/folders.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { folderCounts, folderTree, inView, moveTargets, needsAi, pickRows, placeFolder, SORT_FN, subtree, visibleRows, withFolder, withoutFolder } from '../src/library/folders.ts'
import type { Folder, Paper } from '../src/shared/types.ts'

const p = (id: string, x: Partial<Paper>) => ({ id, title: id, addedAt: 0, folderIds: [], mustRead: false, ...x }) as Paper
// 서버 차례(position)대로: 1 A, 2 B(A 안), 3 C, 4 D(B 안), 5 E(A 안)
//   A ─ B ─ D
//     └ E
//   C
const f = (id: number, parentId: number | null) => ({ id, name: 'ABCDE'[id - 1], parentId, path: '', position: id, createdAt: 0 }) as Folder
const FS = [f(1, null), f(2, 1), f(3, null), f(4, 2), f(5, 1)]

test('보기: 전체·꼭 읽을 논문·폴더 없음·폴더(여러 폴더에 든 논문)', () => {
  const a = p('a', { folderIds: [1, 2], mustRead: true })
  const b = p('b', {})
  assert.deepEqual([inView(a, 'all', FS), inView(a, 'star', FS), inView(a, 'none', FS), inView(a, 1, FS), inView(a, 2, FS), inView(a, 3, FS)], [true, true, false, true, true, false])
  assert.deepEqual([inView(b, 'all', FS), inView(b, 'star', FS), inView(b, 'none', FS), inView(b, 1, FS)], [true, false, true, false])
})

test('폴더 나무: 하위 폴더, 편 목록, 접기, 하위 폴더의 논문까지 센 수', () => {
  assert.deepEqual([...subtree(FS, 1)].sort(), [1, 2, 4, 5])
  assert.deepEqual([...subtree(FS, 4)], [4])
  const rows = folderTree(FS)
  assert.deepEqual(rows.map((r) => [r.f.id, r.depth, r.kids]), [[1, 0, 3], [2, 1, 1], [4, 2, 0], [5, 1, 0], [3, 0, 0]])
  assert.deepEqual(visibleRows(rows, new Set([2])).map((r) => r.f.id), [1, 2, 5, 3])
  assert.deepEqual(visibleRows(rows, new Set([1, 2])).map((r) => r.f.id), [1, 3])
  assert.deepEqual(visibleRows(rows, new Set([4])).map((r) => r.f.id), [1, 2, 4, 5, 3]) // 하위 폴더가 없는 폴더는 접을 것이 없다
  assert.deepEqual(folderTree([f(2, 9), f(3, null)]).map((r) => [r.f.id, r.depth]), [[2, 0], [3, 0]]) // 없는 부모는 맨 위로
  const d = p('d', { folderIds: [4] })
  const be = p('be', { folderIds: [2, 5] }) // A 안에서 두 곳: A는 한 번만 센다
  const c = p('c', { folderIds: [3, 1] })
  assert.deepEqual(Object.fromEntries(folderCounts([d, be, c, p('x', {})], FS)), { 1: 3, 2: 2, 3: 1, 4: 1, 5: 1 })
  assert.deepEqual([inView(d, 1, FS), inView(d, 2, FS), inView(d, 5, FS), inView(d, 3, FS)], [true, true, false, false])
})

test('폴더 옮기기: 갈 수 있는 곳, 앞·뒤·안에 놓기, 자기 안으로는 안 됨', () => {
  assert.deepEqual(moveTargets(FS, 2).map((r) => r.f.id), [1, 5, 3])
  assert.deepEqual(moveTargets(FS, 1).map((r) => r.f.id), [3])
  assert.equal(placeFolder(FS, 1, 4, 'into'), null)
  assert.equal(placeFolder(FS, 2, 2, 'before'), null)
  assert.equal(placeFolder(FS, 2, 99, 'before'), null)
  assert.deepEqual(placeFolder(FS, 5, 2, 'before'), { parent: 1, ids: [1, 5, 2, 3, 4] }) // 형제끼리 위로
  assert.deepEqual(placeFolder(FS, 2, 5, 'after'), { parent: 1, ids: [1, 3, 4, 5, 2] }) // 형제끼리 아래로
  assert.deepEqual(placeFolder(FS, 4, 3, 'before'), { parent: null, ids: [1, 2, 4, 3, 5] }) // 다른 부모의 형제 사이로
  assert.deepEqual(placeFolder(FS, 3, 4, 'into'), { parent: 4, ids: [1, 2, 4, 5, 3] })
  assert.deepEqual(placeFolder(FS, 2, null, 'into'), { parent: null, ids: [1, 3, 4, 5, 2] }) // 맨 위로 꺼내기
  // 결과를 나무로 펴 보면 놓은 자리에 있다
  const moved = (r: { parent: number | null; ids: number[] }, id: number) => r.ids.map((x) => (x === id ? { ...FS[x - 1], parentId: r.parent } : FS[x - 1]))
  assert.deepEqual(folderTree(moved(placeFolder(FS, 4, 3, 'before')!, 4)).map((r) => [r.f.id, r.depth]), [[1, 0], [2, 1], [5, 1], [4, 0], [3, 0]])
  assert.deepEqual(folderTree(moved(placeFolder(FS, 3, 4, 'into')!, 3)).map((r) => [r.f.id, r.depth]), [[1, 0], [2, 1], [4, 2], [3, 3], [5, 1]])
})

test('폴더 더하기·빼기: 겹치지 않고, 바뀌지 않으면 같은 배열', () => {
  const ids = [1, 2]
  assert.equal(withFolder(ids, 2), ids)
  assert.deepEqual(withFolder(ids, 3), [1, 2, 3])
  assert.equal(withoutFolder(ids, 3), ids)
  assert.deepEqual(withoutFolder(ids, 1), [2])
})

test('정렬: 최근 연 순은 서버 차례 그대로, 연도는 같으면 서버 차례, 제목은 대소문자 무시', () => {
  const list = [p('x', { year: '2019', addedAt: 3, title: 'beta' }), p('y', { year: '', addedAt: 9, title: 'Alpha' }), p('z', { year: '2021', addedAt: 1, title: 'gamma' }), p('w', { year: '2019', addedAt: 5, title: 'alpha2' })]
  const ids = (k: keyof typeof SORT_FN) => list.slice().sort(SORT_FN[k]).map((x) => x.id)
  assert.deepEqual(ids('opened'), ['x', 'y', 'z', 'w'])
  assert.deepEqual(ids('added'), ['y', 'w', 'x', 'z'])
  assert.deepEqual(ids('year'), ['z', 'x', 'w', 'y'])
  assert.deepEqual(ids('title'), ['y', 'w', 'x', 'z'])
})

test('여러 편 고르기: Shift는 앞에 누른 줄부터, 그 줄이 없거나 고른 것이 없으면 누른 줄 하나', () => {
  const ids = ['a', 'b', 'c', 'd', 'e']
  const pick = (picked: string, from: string | null, id: string, range = true) => [...pickRows(new Set(picked), ids, from, id, range)].sort().join('')
  assert.equal(pick('b', 'b', 'd'), 'bcd')
  assert.equal(pick('acde', 'b', 'd'), 'ae') // 앞에 뺀 줄부터면 이어서 뺀다
  assert.equal(pick('', 'b', 'd'), 'd') // 끝낸 고르기의 기준점
  assert.equal(pick('z', 'b', 'd'), 'dz') // 고른 것이 모두 숨어 있음
  assert.equal(pick('dz', 'z', 'd'), 'dz') // 기준점이 숨음: 이미 고른 줄을 빼지 않는다
  assert.equal(pick('a', null, 'd'), 'ad')
  assert.equal(pick('ad', 'a', 'd', false), 'a')
})

test('고른 논문 요약·번역: 남은 것이 있는 논문만', () => {
  const done = { status: 'ready', hasSummary: true, translatedSegments: 9, translatableSegments: 9 } as const
  const need = (x: Partial<Paper>) => needsAi(p('a', { ...done, ...x }))
  assert.equal(need({}), false)
  assert.equal(need({ hasSummary: false }), true)
  assert.equal(need({ translatedSegments: 8 }), true)
  assert.equal(need({ translatedSegments: 0, translatable: false }), false) // 원문이 출력 언어
  assert.equal(need({ status: 'analyzing' }), true)
  assert.equal(need({ status: 'error', hasSummary: false }), false)
})
