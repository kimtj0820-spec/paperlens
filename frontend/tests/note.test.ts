// 노트의 글·그림 자리표와 저장(src/reader/marks/note.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addFig, bothNotes, figName, moveFig, noteAsText, noteSaver, readNote, removeFig, sameFig, setText } from '../src/reader/marks/note.ts'
import type { NoteFig, PaperNote } from '../src/shared/types.ts'

const A: NoteFig = { label: 'Fig. 3', page: 5, bbox: [0.0767, 0.12, 0.9233, 0.4113] }
const B: NoteFig = { label: 'TABLE II', page: 7, bbox: [0, 0.5, 1, 0.75] }
const C: NoteFig = { label: 'Fig. A.1', page: 11, bbox: [0.1, 0.2, 0.5, 0.6] }
const line = (f: NoteFig) => addFig('', f).content

test('예전 노트(그림 없음)는 한 글자도 바뀌지 않는다', () => {
  for (const old of ['', '첫 줄\n\n- 식 (3)\n- 𝑃(ω)는?', '[[메모]] | p.3\n끝 빈칸  \n', '\n\n앞 빈 줄', '[12] 다시 보기\n[[Fig. 3]]', '줄\r\n바꿈']) {
    assert.deepEqual(readNote(old), { texts: [old], figs: [] })
    assert.equal(setText(old, 0, old), old)
  }
})

test('넣은 그림은 쪽·영역 그대로 읽히고, 그림 앞뒤 글 칸은 빈 줄 없이 그대로', () => {
  const one = addFig('앞 글', A)
  assert.equal(one.index, 0)
  assert.equal(one.content, '앞 글\n[[Fig. 3 | p.5 | 0.0767,0.12,0.9233,0.4113]]\n') // 저장 형식: 바꾸면 저장된 노트를 못 읽는다
  assert.deepEqual(readNote(one.content), { texts: ['앞 글', ''], figs: [A] })
  const two = addFig(one.content, B) // 사이에 글이 없어도
  assert.equal(two.index, 1)
  assert.deepEqual(readNote(two.content), { texts: ['앞 글', '', ''], figs: [A, B] })
  assert.deepEqual(readNote(line(B)), { texts: ['', ''], figs: [B] })

  // 글 칸마다 무엇을 써도(앞뒤 줄 바꿈, 수학 글자) 다른 칸은 그대로
  const typed = ['머리말\n', '\n𝑃 가 커진다\n\n', '표는 [12]와 비교\n']
  let c = two.content
  typed.forEach((t, k) => (c = setText(c, k, t)))
  assert.deepEqual(readNote(c), { texts: typed, figs: [A, B] })
})

test('커서 자리에 넣기는 그 줄 아래에(글 가운데·수학 글자를 자르지 않고), 빼면 원래 글 그대로', () => {
  for (const old of ['첫 줄 𝑃𝑄 끝\n둘째 줄\n\n셋째 줄', '끝 줄 바꿈\n', '\n앞 줄 바꿈', '가\n\n', '\n', '']) {
    for (let pos = 0; pos <= old.length; pos++) {
      const got = addFig(old, A, { text: 0, pos })
      assert.equal(removeFig(got.content, 0), old, `${JSON.stringify(old)} pos ${pos}`)
      for (const t of readNote(got.content).texts) for (const l of t.split('\n')) assert.ok(old.split('\n').includes(l) || !l, `pos ${pos}: ${l}`)
    }
    assert.equal(removeFig(addFig(old, A).content, 0), old)
  }
  assert.deepEqual(readNote(addFig('첫 줄 𝑃𝑄 끝\n둘째\n\n셋째', A, { text: 0, pos: 2 }).content).texts, ['첫 줄 𝑃𝑄 끝', '둘째\n\n셋째'])
  // 두 그림 사이의 글 칸에
  const base = setText(addFig(addFig('위', A).content, B).content, 1, '가\n나')
  const mid = addFig(base, C, { text: 1, pos: 1 })
  assert.equal(mid.index, 1)
  assert.deepEqual(readNote(mid.content), { texts: ['위', '가', '나', ''], figs: [A, C, B] })
})

test('순서는 밑에 쓴 글과 함께 바뀌고, 빼기는 글을 남긴다', () => {
  let c = addFig(addFig(addFig('머리', A).content, B).content, C).content
  for (const [k, t] of [[1, '가'], [2, '나\n'], [3, '다']] as const) c = setText(c, k, t)
  const up = moveFig(c, 2, -1)
  assert.deepEqual(readNote(up), { texts: ['머리', '가', '다', '나\n'], figs: [A, C, B] })
  assert.equal(moveFig(up, 1, 1), c)
  assert.equal(moveFig(c, 0, -1), c)
  assert.equal(moveFig(c, 2, 1), c)
  assert.deepEqual(readNote(removeFig(c, 1)), { texts: ['머리', '가\n나\n', '다'], figs: [A, C] })
  assert.equal(removeFig(removeFig(removeFig(c, 2), 1), 0), '머리\n가\n나\n\n다')
  assert.equal(noteAsText(c), '머리\n\n[Fig. 3, p.5]\n\n가\n\n[TABLE II, p.7]\n\n나\n\n[Fig. A.1, p.11]\n\n다')
})

test('직접 그린 영역: 표시가 남고, 자동 영역이나 조금 고쳐 그린 것과는 다른 그림', () => {
  const drawn: NoteFig = { ...A, exact: true }
  const c = addFig(addFig('앞', A).content, drawn).content
  assert.match(c, /\| exact\]\]\n$/) // 저장 형식: 예전 자리표 뒤에 덧붙이기만
  assert.deepEqual(readNote(c), { texts: ['앞', '', ''], figs: [A, drawn] })
  assert.equal(noteAsText(c), '앞\n\n[Fig. 3, p.5]\n\n[Fig. 3, p.5]')
  assert.ok(!sameFig(A, drawn))
  assert.ok(sameFig(drawn, { ...drawn, bbox: [0.0768, 0.12, 0.9233, 0.4113] }))
  assert.ok(!sameFig(drawn, { ...drawn, bbox: [0.0767, 0.12, 0.9233, 0.425] })) // 아래를 12pt쯤 넓혀 다시 그림
  assert.deepEqual(readNote(bothNotes('', line(drawn), '남의 글')).figs, [drawn]) // 갈림 합치기에서도 그림으로
})

test('같은 그림인지: 다시 분석해 영역이 조금 달라도 같고, 영역이 같은 나란한 그림은 이름으로 가른다', () => {
  assert.ok(sameFig(A, { ...A, bbox: [0.08, 0.121, 0.92, 0.41] }))
  for (const other of [{ ...A, page: 6 }, { ...A, label: 'Fig. 4' }, C]) assert.ok(!sameFig(A, other))
})

test('두 글 모두 남기기: 저장된 글 뒤에 새로 쓴 줄만, 안 바뀐 줄은 겹치지 않고 지운 남의 줄은 되살리지 않는다', () => {
  assert.equal(bothNotes('a\nb\nc\nd', 'a 내\nb\nc 내\nd', 'a\nb 남\nc\nd'), 'a\nb 남\nc\nd\na 내\nc 내')
  assert.equal(bothNotes('남김\n지울 줄', '남김\n지울 줄\n내 줄', '남김'), '남김\n내 줄')
  assert.equal(bothNotes('a', 'a\n같은 줄', 'a\n같은 줄\n남의 줄'), 'a\n같은 줄\n남의 줄')
  assert.equal(bothNotes('a', 'a\n- \n- ', 'a'), 'a\n- \n- ') // 같은 글의 줄 둘
  assert.equal(bothNotes('', '내 글', ''), '내 글')
  const both = bothNotes('머리', '머리' + line(A) + '내 생각', '머리' + line(B))
  assert.deepEqual(readNote(both), { texts: ['머리', '', '내 생각'], figs: [B, A] })
  assert.deepEqual(readNote(bothNotes('', line(A) + line(C), line(B))).figs, [B, A, C]) // 글 없이 그림끼리 만나도
})

type Net = 'ok' | 'down' | 'lost' | 'hold'
/** 서버(바탕이 낡은 저장은 거절, 마지막에 쓴 것이 누구인지 기억)와 브라우저 보관을 흉내 낸다. net: lost는 저장됐는데 답을 잃음, hold는 요청이 늦게 닿음 */
function world(content = '', updatedAt: number | null = 1) {
  const w = { note: { content, updatedAt } as PaperNote, kept: '', net: 'ok' as Net, puts: [] as string[], held: [] as (() => void)[], slowGet: null as Promise<void> | null, getDown: false }
  const write = (text: string, by?: string) => (w.note = { content: text, updatedAt: (w.note.updatedAt ?? 0) + 1, by })
  let page = 0
  /** 읽기 화면 하나: ui는 글 칸에 보이는 글. 다시 부르면 새로고침(앞 화면의 저장기는 죽는다: 보내지도 남기지도 못한다) */
  const open = () => {
    const me = ++page
    const live = () => me === page
    const gone = new Promise<PaperNote>(() => {})
    const s = noteSaver(
      {
        get: async () => {
          if (!live()) return gone
          if (w.getDown) throw new Error('offline')
          const got = { ...w.note }
          await w.slowGet
          return got
        },
        put: (text, base, over, by) =>
          new Promise<PaperNote>((ok, no) => {
            if (!live()) return
            w.puts.push(text)
            if (w.net === 'down') return no(new Error('offline'))
            const lost = w.net === 'lost'
            const land = () => {
              if (text.length > 100) return no(Object.assign(new Error('노트가 너무 깁니다'), { status: 400 }))
              const stale = w.note.updatedAt !== base
              if (stale && !(w.note.by === by && (w.note.content === text || w.note.content === over))) return no(Object.assign(new Error('바뀜'), { status: 409 }))
              if (!stale || w.note.content !== text) write(text, by)
              if (!live()) return
              if (lost) no(new Error('답을 잃음'))
              else ok({ ...w.note })
            }
            if (w.net === 'hold') w.held.push(land)
            else land()
          }),
        keep: { set: (v) => (live() ? (w.kept = v) : ''), left: async () => w.kept },
      },
      100,
    )
    const v = { s, ui: '', state: null as string | null, why: undefined as string | undefined, type: (text: string) => ((v.ui = text), s.edit(text)) }
    s.watch({ save: (x) => ((v.state = x.state), (v.why = x.why)), note: (n) => (v.ui = n.content) })
    return v
  }
  return { w, open, write }
}
const settle = async () => {
  for (let i = 0; i < 4; i++) await new Promise<void>((r) => setImmediate(r))
}
type Clock = { mock: { timers: { tick: (ms: number) => void } } }
/** 기다리던 저장·다시 보내기가 모두 돌 만큼 */
const run = async (t: Clock, times = 12) => {
  for (let i = 0; i < times; i++) {
    t.mock.timers.tick(100)
    await settle()
  }
}
const start = async (content: string) => {
  const it = world(content)
  const v = it.open()
  await v.s.load()
  return { ...it, v }
}

test('저장은 한 번에 하나: 보내는 사이 더 쓴 글은 끝난 뒤에 보내 마지막 글이 남는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, v } = await start('예전 글')
  w.net = 'hold'
  v.type('예전 글 1')
  await run(t, 1)
  v.type('예전 글 12')
  await run(t, 1)
  assert.deepEqual(w.puts, ['예전 글 1']) // 앞엣것이 끝나기 전
  w.net = 'ok'
  w.held.shift()!()
  await settle()
  assert.deepEqual([w.note.content, w.kept, v.state], ['예전 글 12', '', 'saved'])
})

test('저장에 실패해도 글이 남는다: 저절로 다시 보내고, 새로고침 뒤에도 되살린다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let { w, open, v } = await start('예전 글')
  w.net = 'down'
  v.type('예전 글 + 𝑃')
  await run(t, 1)
  assert.deepEqual([v.state, w.note.content, JSON.parse(w.kept).content], ['error', '예전 글', '예전 글 + 𝑃'])
  v = open() // 새로고침
  await v.s.load()
  assert.equal(v.ui, '예전 글 + 𝑃')
  w.net = 'ok'
  await run(t)
  assert.deepEqual([w.note.content, w.kept], ['예전 글 + 𝑃', ''])
})

test('예전 꼴(보낸 글 목록)로 남은 글도 되살려 저장한다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const it = world('옛 글')
  it.w.kept = JSON.stringify({ id: 'old', content: '옛 글 더', from: { content: '옛 글', updatedAt: 1 }, sent: ['옛 글 ㄷ', '옛 글 더'] })
  const v = it.open()
  await v.s.load()
  await run(t)
  assert.deepEqual([v.ui, it.w.note.content, it.w.kept, v.state], ['옛 글 더', '옛 글 더', '', 'saved'])
})

test('논문을 바꿨다가 바로 돌아와도 저장 중인 글이 보이고 저장 표시가 풀린다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, v } = await start('옛')
  w.net = 'hold'
  v.type('새 글')
  v.s.watch(null) // 떠남
  v.s.flush(true)
  w.held.shift()!()
  await settle()
  let state = null as string | null
  v.s.watch({ save: (x) => (state = x.state), note: (n) => (v.ui = n.content) }) // 돌아옴
  await v.s.load()
  assert.deepEqual([w.note.content, v.ui, w.kept, state], ['새 글', '새 글', '', 'saved'])
})

test('다른 기기의 글을 덮지도, 쓰는 중인 칸을 바꾸지도 않는다: 멈추고 알린 뒤 둘 다 남긴다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, write, v } = await start('바탕')
  write('바탕\nPC 문단') // 이 창은 모른다
  v.type('바탕 폰')
  await run(t)
  assert.deepEqual([w.note.content, v.ui, v.state], ['바탕\nPC 문단', '바탕 폰', 'clash'])
  v.type('바탕 폰!') // 갈린 동안 쓴 것도 남는다
  await run(t)
  await v.s.load() // 창으로 돌아와도 그대로
  assert.deepEqual([v.ui, v.state, JSON.parse(w.kept).content], ['바탕 폰!', 'clash', '바탕 폰!'])
  await v.s.join()
  await run(t)
  const both = '바탕\nPC 문단\n바탕 폰!'
  assert.deepEqual([w.note.content, v.ui, v.state, w.kept], [both, both, 'saved', ''])
})

test('쓰지 않던 창은 다른 기기의 글을 그대로 보인다(쓰다 되돌린 창도)', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { write, v } = await start('바탕')
  write('바탕\nPC 문단')
  await v.s.load()
  assert.equal(v.ui, '바탕\nPC 문단')
  v.type('바탕\nPC 문단!')
  v.type('바탕\nPC 문단')
  write('바탕\nPC 문단\n더')
  await v.s.load()
  assert.deepEqual([v.ui, v.state], ['바탕\nPC 문단\n더', 'saved'])
})

test('저장됐는데 답을 잃어도 두 벌·헛알림이 없다(이어 쓰고 또 실패, 새로고침까지)', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  for (const reload of [false, true]) {
    let { w, open, v } = await start('P1')
    w.net = 'lost'
    v.type('P1 둘')
    await run(t, 1)
    w.net = 'down'
    v.type('P1 둘 셋')
    await run(t, 1)
    w.net = 'ok'
    if (reload) v = open()
    await v.s.load()
    await run(t)
    assert.deepEqual([w.note.content, v.ui, v.state], ['P1 둘 셋', 'P1 둘 셋', 'saved'], `reload ${reload}`)
  }
})

test('답을 못 받은 내 글을 다른 기기가 지웠으면 되살리지 않고 알린다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  for (const how of ['창으로 돌아옴', '저절로 다시 보냄', '새로고침', '겹쳐 보낸 뒤 새로고침']) {
    let { w, open, write, v } = await start('제목')
    w.net = how.includes('새로고침') ? 'hold' : 'lost'
    v.type('제목\n첫 줄')
    await run(t, 1)
    if (how === '겹쳐 보낸 뒤 새로고침') {
      v.type('제목\n첫 줄\n둘째 줄')
      v.s.flush(true)
    }
    if (how.includes('새로고침')) {
      v = open()
      for (const land of w.held) land() // 둘 다 저장됐지만 답은 못 받음
    }
    await settle()
    const gone = how === '겹쳐 보낸 뒤 새로고침' ? '제목\n첫 줄' : '제목'
    write(gone) // 다른 기기에서 마지막 줄을 지움
    w.net = 'ok'
    if (how !== '저절로 다시 보냄') await v.s.load()
    await run(t)
    assert.deepEqual([w.note.content, v.state], [gone, 'clash'], how)
  }
})

test('다른 기기가 지운 뒤에 늦게 닿은 내 앞 요청이, 글이 같다고 지운 줄을 되살리는 발판이 되지 않는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let { w, open, write, v } = await start('제목')
  w.net = 'hold'
  v.type('제목\n첫 줄')
  await run(t, 1)
  v.type('제목\n첫 줄\n둘째 줄')
  v.s.flush(true)
  v = open() // 새로고침
  w.held[1]() // 나중 요청이 먼저
  write('제목\n첫 줄')
  w.held[0]()
  w.net = 'ok'
  await v.s.load()
  await run(t)
  assert.deepEqual([w.note.content, v.state], ['제목\n첫 줄', 'clash'])
})

test('같은 글을 겹쳐 보내고 한쪽 답만 잃어도, 이어 쓴 것이 헛알림 없이 저장된다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, v } = await start('바탕')
  w.net = 'hold'
  v.type('바탕 A')
  await run(t, 1)
  w.net = 'lost'
  v.s.flush(true) // 같은 글을 또 보냄: 저장되고 답만 잃음
  w.net = 'ok'
  w.held.shift()!()
  await settle()
  v.type('바탕 A B')
  await run(t)
  assert.deepEqual([w.note.content, v.state], ['바탕 A B', 'saved'])
})

test('새로고침 전에 보낸 저장이 늦게 닿아도 이어 쓴 글이 그대로 저장된다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let { w, open, v } = await start('바탕')
  w.net = 'hold'
  v.type('바탕\n첫')
  await run(t, 1)
  v = open() // 새로고침: 앞 요청은 아직 가는 중
  await v.s.load()
  w.net = 'ok'
  w.held.shift()!()
  await settle()
  v.type('바탕\n첫째')
  await run(t)
  assert.deepEqual([w.note.content, v.ui, v.state], ['바탕\n첫째', '바탕\n첫째', 'saved'])
})

test('저장 중에 되돌리면(Ctrl+Z) 되돌린 글이 남는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, v } = await start('원래')
  w.net = 'hold'
  v.type('원래 실수')
  await run(t, 1)
  w.net = 'ok'
  v.type('원래')
  await v.s.load() // 창으로 돌아옴
  w.held.shift()!()
  await run(t)
  assert.deepEqual([w.note.content, v.ui], ['원래', '원래'])
})

test('창을 닫느라 겹쳐 보낸 저장: 어느 차례로 닿아도 새 글이 남는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  for (const newerFirst of [false, true]) {
    const { w, v } = await start('')
    w.net = 'hold'
    v.type('v1')
    await run(t, 1)
    v.type('v12')
    v.s.flush(true) // 닫힘
    assert.equal(w.held.length, 2)
    w.net = 'ok'
    for (const i of newerFirst ? [1, 0] : [0, 1]) {
      w.held[i]()
      await settle()
    }
    await run(t)
    assert.deepEqual([w.note.content, v.ui, v.state], ['v12', 'v12', 'saved'], `newerFirst ${newerFirst}`)
  }
})

test('읽는 사이 저장이 끝나면 다시 읽고, 늦게 온 옛 읽기는 쓰지 않는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  for (const saveDuring of [true, false]) {
    const { w, write, v } = await start('옛')
    let release = () => {}
    w.slowGet = new Promise((r) => (release = r))
    const reading = v.s.load()
    await settle()
    if (saveDuring) {
      v.type('새')
      v.s.flush()
      await settle()
      w.slowGet = null
    } else {
      w.slowGet = null
      write('새')
      await v.s.load()
    }
    release()
    await reading
    assert.deepEqual([v.ui, w.note.content], ['새', '새'], `saveDuring ${saveDuring}`)
  }
})

test('갈렸는지 다시 읽다 실패해도 저장을 멈추지 않는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, write, v } = await start('A')
  write('A\n남')
  w.getDown = true
  v.type('A 내')
  await run(t)
  w.getDown = false
  await run(t)
  assert.equal(v.state, 'clash')
})

test('서버가 거절한 글(너무 긺)은 되풀이해 보내지 않고 까닭을 알리며, 고치면 저장한다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const { w, v } = await start('')
  v.type('가'.repeat(101))
  await run(t)
  assert.deepEqual([w.puts.length, v.state, v.why], [1, 'error', '노트가 너무 깁니다'])
  // 거절이 오기 전에 줄였어도 저장된다
  w.net = 'hold'
  v.type('나'.repeat(101))
  await run(t, 1)
  w.net = 'ok'
  v.type('짧게')
  await run(t, 1)
  w.held.shift()!()
  await run(t)
  assert.deepEqual([w.note.content, v.state], ['짧게', 'saved'])
})

test('한 창에서 아무렇게나 끊겨도(실패·답 잃음·되돌리기·새로고침·전환) 쓴 글 그대로이고 헛알림이 없다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let seed = 7
  const pick = (n: number) => Math.floor(((seed = (seed * 16807) % 2147483647) / 2147483647) * n)
  for (let round = 0; round < 150; round++) {
    let { w, open, v } = await start('옛 글')
    const history = ['옛 글']
    for (let step = 0; step < 14; step++) {
      const op = pick(11)
      w.net = (['ok', 'ok', 'down', 'lost'] as const)[pick(4)]
      if (op < 4) v.type((history.push(history[history.length - 1] + String.fromCharCode(0xac00 + step)), history[history.length - 1]))
      else if (op === 4 && history.length > 1) v.type((history.pop(), history[history.length - 1]))
      else if (op < 7) await run(t, 1 + pick(7))
      else if (op === 7) {
        v = open() // 새로고침
        await v.s.load()
        assert.equal(v.ui, history[history.length - 1], `round ${round} step ${step}`)
      } else if (op === 8) v.s.flush(true)
      else await v.s.load()
      await settle()
      assert.notEqual(v.state, 'clash', `round ${round} step ${step}`)
    }
    w.net = 'ok'
    await v.s.load()
    await run(t)
    const want = history[history.length - 1]
    assert.deepEqual([w.note.content, v.ui], [want, want], `round ${round}`)
  }
})

test('캡션 없이 고른 이름은 어느 화면 언어로 넣었든 같은 이름', () => {
  const ko: NoteFig = { ...A, label: '그림' }
  assert.ok(sameFig(ko, { ...ko, label: 'Figure' }))
  assert.ok(sameFig({ ...ko, label: '그린 영역', exact: true }, { ...ko, label: 'Drawn region', exact: true }))
  assert.ok(!sameFig(ko, { ...ko, label: 'Table' }))
  assert.ok(!sameFig(A, { ...A, label: 'Fig. 4' }))
  assert.equal(figName('Figure'), '그림') // 시험의 화면 언어는 한국어
  assert.equal(figName('Fig. 3'), 'Fig. 3')
})
