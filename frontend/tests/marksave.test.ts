// 형광펜·메모의 고침과 지우기를 저장하는 길(src/reader/marks/marksave.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test, type TestContext } from 'node:test'
import { markSaver } from '../src/reader/marks/marksave.ts'
import type { Mark } from '../src/shared/types.ts'

type Net = 'ok' | 'down' | 'lost' | 'hold' | number
/** 서버와 브라우저 보관을 흉내 낸다. net: down은 닿지 않음, lost는 됐는데 답을 잃음, hold는 늦게 닿음(held를 불러야. 숫자를 주면 그 상태로 거절), 숫자는 그 상태로 거절 */
function world(t: TestContext) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1_000_000 })
  const now = () => Date.now() / 1000
  const w = { marks: [{ id: 1, kind: 'memo', color: 'yellow', page: 1, x: 0.1, y: 0.1, seg: 's1', note: '옛 글', quote: '', createdAt: 0, updatedAt: 0 }] as Mark[], net: 'ok' as Net, kept: '', puts: [] as Partial<Mark>[], held: [] as ((how?: Net) => void)[] }
  const go = <T>(act: () => T) =>
    new Promise<T>((ok, no) => {
      const { net } = w
      const land = (how: Net = net) => {
        if (typeof how === 'number') return no(Object.assign(new Error('거절'), { status: how }))
        try {
          const got = act()
          if (net === 'lost') no(new Error('답을 잃음'))
          else ok(got)
        } catch (e) {
          no(e)
        }
      }
      if (net === 'down') no(new Error('offline'))
      else if (net === 'hold') w.held.push(land)
      else land()
    })
  const find = (id: number) => {
    const m = w.marks.find((x) => x.id === id)
    if (!m) throw Object.assign(new Error('없음'), { status: 404 })
    return m
  }
  const write = (id: number, f: Partial<Mark>) => Object.assign(find(id), f, { updatedAt: now() })
  let page = 0
  /** 읽기 화면을 연다. 다시 부르면 새로고침(앞 화면은 답도 못 받고 보관도 못 한다) */
  const open = async () => {
    const me = ++page
    const live = <T>(p: Promise<T>) => new Promise<T>((ok, no) => p.then((x) => me === page && ok(x), (e) => me === page && no(e)))
    const s = markSaver({
      list: () => live(go(() => w.marks.map((m) => ({ ...m })))),
      put: (id, f) => (w.puts.push(f), live(go(() => ({ ...write(id, f) })))),
      del: (id) => live(go(() => (find(id), (w.marks = w.marks.filter((m) => m.id !== id))))),
      keep: { set: (v) => me === page && (w.kept = v), left: async () => w.kept },
    })
    const v = { s, told: [] as string[], shown: [] as Mark[] }
    s.watch({ tell: (x) => v.told.push(x), mark: (m) => v.shown.push(m) })
    const list = await s.load()
    await settle()
    return Object.assign(v, { list: s.overlay(list) })
  }
  return { w, open, write }
}
const settle = async () => {
  for (let i = 0; i < 12; i++) await Promise.resolve()
}
const run = async (t: TestContext, ms: number) => {
  for (let i = 0; i < ms; i += 100) {
    t.mock.timers.tick(100)
    await settle()
  }
}
const RETRY = '아직 저장하지 못했습니다. 연결되면 저절로 다시 저장합니다.'
const SAVED = '저장하지 못했던 것을 저장했습니다.'
const NEWER = '다른 창이나 기기에서 고친 것이 있어 그것을 남겼습니다.'

test('메모 글은 모아서 한 번, 색은 바로 보내고 끝나면 아무것도 남기지 않는다', async (t) => {
  const { w, open } = world(t)
  const v = await open()
  for (const note of ['새', '새 글']) v.s.edit(1, { note })
  assert.equal(JSON.parse(w.kept)[1].fields.note, '새 글')
  await run(t, 800)
  v.s.edit(1, { color: 'pink' })
  await run(t, 100)
  assert.deepEqual([w.puts, w.kept, v.told], [[{ note: '새 글' }, { color: 'pink' }], '', []])
})

test('끊긴 동안 고친 것은 이어지면 다시 보내고, 그새 또 고친 새 값이 이긴다', async (t) => {
  for (const net of ['down', 503] as Net[]) {
    const { w, open } = world(t)
    const v = await open()
    w.net = net
    v.s.edit(1, { note: '첫째', color: 'blue' })
    await run(t, 12000)
    v.s.edit(1, { note: '둘째' })
    await run(t, 12000)
    assert.deepEqual([w.marks[0].note, v.told], ['옛 글', [RETRY]]) // 알림은 되풀이하지 않는다
    assert.equal(v.s.overlay(w.marks)[0].note, '둘째') // 다시 읽어도 고친 글이 보인다
    w.net = 'ok'
    await run(t, 5000)
    assert.deepEqual([w.marks[0].note, w.marks[0].color, v.told, w.kept], ['둘째', 'blue', [RETRY, SAVED], ''])
    const n = w.puts.length
    await run(t, 20000)
    assert.equal(w.puts.length, n) // 저장되면 그만 보낸다
    t.mock.timers.reset()
  }
})

test('보내는 중에 또 고치면 답을 기다렸다가 보내 옛 값이 뒤에 닿지 않는다', async (t) => {
  const { w, open } = world(t)
  const v = await open()
  w.net = 'hold'
  v.s.edit(1, { note: '첫째' })
  await run(t, 700)
  v.s.edit(1, { note: '둘째' })
  v.s.flush(1) // 메모 닫기
  v.s.flushAll() // 화면을 떠남
  await run(t, 1000)
  assert.equal(w.puts.length, 1)
  w.net = 'ok'
  w.held.shift()!()
  await settle()
  assert.deepEqual([w.marks[0].note, w.puts.length, w.kept], ['둘째', 2, ''])

  // 앞엣것이 실패해도 새 값이 이기고, 앞엣것에만 든 칸도 남는다
  w.net = 'hold'
  v.s.edit(1, { note: '셋째', color: 'green' })
  await run(t, 700)
  v.s.edit(1, { note: '넷째' })
  await run(t, 700)
  w.net = 'ok'
  w.held.shift()!(503)
  await run(t, 6000)
  assert.deepEqual([w.marks[0].note, w.marks[0].color], ['넷째', 'green'])
})

test('4xx는 알리고 되풀이하지 않는다. 다음에 고칠 때 함께 보낸다', async (t) => {
  const { w, open } = world(t)
  const v = await open()
  w.net = 400
  v.s.edit(1, { note: '거절될 글' })
  await run(t, 30000)
  assert.deepEqual([w.puts.length, v.told], [1, ['메모를 저장하지 못했습니다: 거절']])
  w.net = 'ok'
  v.s.edit(1, { color: 'pink' })
  await run(t, 100)
  assert.deepEqual([w.marks[0].note, w.marks[0].color], ['거절될 글', 'pink'])
  // 다른 곳에서 지운 표시(404)도 한 번만
  w.marks = []
  v.s.edit(1, { note: '없는 메모' })
  await run(t, 30000)
  assert.deepEqual([w.puts.length, w.kept], [3, ''])
})

test('창을 닫을 때는 앞 답을 기다리지 않고 보내고, 못 보냈으면 다시 열 때 되살린다', async (t) => {
  const { w, open } = world(t)
  let v = await open()
  w.net = 'down'
  v.s.edit(1, { note: '닫기 전 글' })
  v.s.flushAll(true)
  await settle()
  await run(t, 60000)
  w.net = 'ok'
  v = await open()
  assert.equal(v.list[0].note, '닫기 전 글')
  await settle()
  assert.deepEqual([w.marks[0].note, w.kept], ['닫기 전 글', ''])

  w.net = 'hold'
  v.s.edit(1, { note: '하나', color: 'blue' })
  await run(t, 700)
  v.s.edit(1, { note: '둘' })
  v.s.flushAll(true)
  assert.deepEqual(w.puts.at(-1), { note: '둘', color: 'blue' })
  // 닿았지만 답은 못 받은 채 닫힘: 헛알림도 다시 보내기도 없다
  await run(t, 60000)
  for (const land of w.held.splice(0)) land()
  w.net = 'ok'
  const n = w.puts.length
  v = await open()
  assert.deepEqual([v.list[0].note, v.told, w.puts.length, w.kept], ['둘', [], n, ''])
})

test('못 보낸 사이 다른 창·기기에서 고쳤으면 바로 뒤여도 덮지 않고 그것을 보이며 알린다', async (t) => {
  for (const how of ['그대로', '새로고침', '닫으며 겹쳐 보냄', '서재에 다녀옴', '예전 꼴로 남은 것']) {
    const { w, open, write } = world(t)
    write(1, { note: '옛 글' }) // 만든 뒤 고친 적이 있는 표시
    let v = await open()
    w.net = 'down'
    v.s.edit(1, { note: '이 창의 고침' })
    await run(t, 1000)
    write(1, { note: '폰의 고침' })
    if (how === '닫으며 겹쳐 보냄') w.net = 'ok'
    if (how === '새로고침' || how === '닫으며 겹쳐 보냄') v.s.flushAll(true)
    await settle()
    if (how === '예전 꼴로 남은 것') w.kept = JSON.stringify({ 1: { fields: { note: '이 창의 고침' }, at: Date.now() / 1000 } })
    if (how === '서재에 다녀옴') {
      v.s.watch(null)
      w.net = 'ok'
      await run(t, 20000)
      assert.match(w.kept, /이 창의 고침/) // 알릴 화면이 없으면 버리지 않고 기다린다
      v.s.watch({ tell: (x) => v.told.push(x), mark: (m) => v.shown.push(m) })
    }
    w.net = 'ok'
    if (how !== '그대로' && how !== '서재에 다녀옴') v = await open()
    await run(t, 6000)
    assert.deepEqual([w.marks[0].note, w.kept, v.told.at(-1), v.shown[0].note], ['폰의 고침', '', NEWER, '폰의 고침'], how)
    v.s.edit(1, { note: '보고 다시 고침' }) // 본 것은 덮어도 된다
    await run(t, 1000)
    assert.equal(w.marks[0].note, '보고 다시 고침', how)
    t.mock.timers.reset()
  }
})

test('다른 창이 다른 칸만 고쳤으면 둘 다 남는다', async (t) => {
  const { w, open, write } = world(t)
  const v = await open()
  w.net = 'down'
  v.s.edit(1, { note: '이 창의 글' })
  await run(t, 1000)
  write(1, { color: 'pink' })
  w.net = 'ok'
  await run(t, 6000)
  assert.deepEqual([w.marks[0].note, w.marks[0].color, v.told], ['이 창의 글', 'pink', [RETRY, SAVED]])
})

test('겹친 칸만 다른 창의 것을 남기고 나머지 고침은 저장한다. 자리는 한 묶음', async (t) => {
  const cases: [mine: Partial<Mark>, his: Partial<Mark>, left: Partial<Mark>][] = [
    [{ note: '긴 글', x: 0.3, y: 0.3, seg: 's3' }, { x: 0.8, y: 0.8, seg: 's8' }, { note: '긴 글', x: 0.8, y: 0.8, seg: 's8' }],
    [{ note: '긴 글', x: 0.3, y: 0.3, seg: 's3' }, { y: 0.8 }, { note: '긴 글', x: 0.1, y: 0.8, seg: 's1' }], // 내 x와 남의 y를 섞지 않는다
    [{ note: '긴 글', color: 'pink' }, { color: 'green' }, { note: '긴 글', color: 'green' }],
    [{ note: '긴 글', color: 'pink', x: 0.3 }, { note: '남의 글' }, { note: '남의 글', color: 'pink', x: 0.3 }],
  ]
  for (const reload of [false, true])
    for (const [mine, his, left] of cases) {
      const { w, open, write } = world(t)
      write(1, { note: '옛 글' })
      let v = await open()
      w.net = 'down'
      v.s.edit(1, mine)
      await run(t, 1000)
      write(1, his)
      w.net = 'ok'
      if (reload) v = await open()
      await run(t, 6000)
      const what = JSON.stringify([reload, mine, his])
      for (const m of [w.marks[0], v.shown[0], v.s.overlay(w.marks)[0]]) assert.deepEqual({ ...m, ...left }, m, what)
      // 버린 것이 있다는 알림을 '저장했습니다'가 바로 덮지 않는다
      assert.deepEqual([w.kept, v.told.at(-1), v.told.filter((x) => x === NEWER).length], ['', NEWER, 1], what)
      t.mock.timers.reset()
    }
})

test('답만 잃은 내 저장을 다른 창의 것으로 보지 않는다(이어 고침, 새로고침, 이 창에서 만든 표시)', async (t) => {
  for (const reload of [false, true])
    for (const made of [false, true]) {
      const { w, open } = world(t)
      let v = await open()
      const id = made ? 2 : 1
      if (made) v.s.overlay([(w.marks[1] = { ...w.marks[0], id, note: '', createdAt: 1000, updatedAt: 1000 })]) // 이 창에서 만들어 서버의 답으로 받은 표시
      w.net = 'lost'
      v.s.edit(id, { note: '첫째' })
      await run(t, 1000)
      w.net = 'down'
      v.s.edit(id, { note: '둘째', color: 'blue' })
      await run(t, 30000)
      w.net = 'ok'
      if (reload) v = await open()
      await run(t, 6000)
      const m = () => w.marks.find((x) => x.id === id)!
      assert.deepEqual([m().note, m().color, v.told.includes(NEWER), w.kept], ['둘째', 'blue', false, ''], `${reload} ${made}`)
      // 저장된 뒤에 또 끊겨도 헛알림이 없다
      for (const f of [{ color: 'green' }, { note: '셋째' }, { x: 0.123456789 }, { x: 0.5 }] as Partial<Mark>[]) {
        w.net = 'lost'
        v.s.edit(id, f)
        await run(t, 1000)
        w.net = 'ok'
        await run(t, 6000)
      }
      assert.deepEqual([m().note, m().color, m().x, v.told.includes(NEWER), w.kept], ['셋째', 'green', 0.5, false, ''], `${reload} ${made}`)
      t.mock.timers.reset()
    }
})

test('지우기: 실패하면 오류를 던지고 못 보낸 고침을 이어 저장한다. 404는 지워진 것', async (t) => {
  const { w, open } = world(t)
  const v = await open()
  w.net = 'down'
  v.s.edit(1, { note: '지우려다 만 글' })
  const failed = v.s.remove(1)
  assert.deepEqual(v.s.overlay(w.marks), []) // 지우는 중에 다시 읽어도 되살아나지 않는다
  await assert.rejects(failed)
  assert.equal(v.s.overlay(w.marks)[0].note, '지우려다 만 글')
  w.net = 'ok'
  await run(t, 6000)
  assert.equal(w.marks[0].note, '지우려다 만 글')

  // 첫 저장을 보내는 중에 또 고치고 지우려다 실패: 되돌린 뒤의 고침을 다른 창의 것과 헷갈리지 않는다
  w.net = 'hold'
  v.s.edit(1, { color: 'blue' })
  await run(t, 100)
  v.s.edit(1, { note: '되돌린 뒤' })
  w.net = 'down'
  const seen = v.s.overlay(w.marks)
  await assert.rejects(v.s.remove(1))
  v.s.overlay(seen)
  w.held.shift()!()
  await run(t, 1000)
  w.net = 'ok'
  await run(t, 6000)
  assert.deepEqual([w.marks[0].note, w.marks[0].color, v.told.includes(NEWER)], ['되돌린 뒤', 'blue', false])

  // 저장을 보내는 중에 지움: 늦게 온 답이 다시 보내기를 만들지 않는다
  w.net = 'hold'
  v.s.edit(1, { color: 'pink' })
  await run(t, 100)
  w.net = 'ok'
  await v.s.remove(1)
  w.held.shift()!()
  const n = w.puts.length
  await run(t, 20000)
  assert.deepEqual([w.marks, w.puts.length, w.kept], [[], n, ''])
  await v.s.remove(1) // 이미 없다
})
