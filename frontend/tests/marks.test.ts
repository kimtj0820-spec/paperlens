// 형광펜·메모(src/reader/marks/marks.ts)의 자리 계산 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { askPoint, askSpot, askThread, explainCard, freeSpot, isExplain, isPaint, koHighlightName, koPartsOf, mergeLines, segAt, segPoint } from '../src/reader/marks/marks.ts'
import type { Mark, Message, Structure } from '../src/shared/types.ts'

const structure = {
  pages: [{ w: 600, h: 800 }],
  blocks: [
    { id: 'b1', page: 1, bbox: [50, 40, 550, 60], kind: 'header', seg: 's0' },
    { id: 'b2', page: 1, bbox: [50, 100, 290, 300], kind: 'text', seg: 's1' },
    { id: 'b3', page: 1, bbox: [310, 100, 550, 300], kind: 'text', seg: 's2' },
    { id: 'b4', page: 1, bbox: [310, 320, 550, 400], kind: 'text', seg: 's2' },
  ],
} as unknown as Structure

test('쪽 위의 점에서 가장 가까운 문단(머리말·꼬리말은 빼고)', () => {
  assert.equal(segAt(structure, 1, 100 / 600, 150 / 800), 's1') // 문단 안
  assert.equal(segAt(structure, 1, 580 / 600, 350 / 800), 's2') // 오른쪽 여백: 가까운 블록
  assert.equal(segAt(structure, 1, 300 / 600, 50 / 800), 's1') // 머리말 위는 머리말이 아니라 본문 문단
  assert.equal(segAt(structure, 2, 0.5, 0.5), null) // 없는 쪽
})

test('번역 칸에서 붙인 메모는 그 문단 첫 블록의 오른쪽 위에', () => {
  assert.deepEqual(segPoint(structure, 's2'), { page: 1, x: 550 / 600, y: 100 / 800 })
  assert.equal(segPoint(structure, 's9'), null)
})

test('질문 표시는 고른 글이 든 문단 바깥 여백에(왼쪽 단은 왼쪽, 오른쪽 단은 오른쪽), 높이는 그대로', () => {
  const near = (p: { x: number; y: number }, x: number, y: number) => assert.ok(Math.abs(p.x - x) < 1e-9 && p.y === y, JSON.stringify(p))
  near(askPoint(structure, 1, 200 / 600, 0.2), 50 / 600 - 0.066, 0.2) // 왼쪽 단 문단 안 → 왼쪽 여백
  near(askPoint(structure, 1, 400 / 600, 0.45), 550 / 600 + 0.006, 0.45) // 오른쪽 단(b4) → 오른쪽 여백
  near(askPoint(structure, 1, 552 / 600, 0.2), 550 / 600 + 0.006, 0.2) // 번역 칸에서 고른 글(문단 오른쪽 위 점)도 같은 여백
  near(askPoint(structure, 1, 200 / 600, 0.2, 0.05, 0.01), 50 / 600 - 0.06, 0.2) // 물음표 크기는 화면에 그린 쪽 너비 비율로
  near(askPoint(structure, 1, 200 / 600, 0.2, 0.1, 0.01), 0, 0.2) // 왼쪽 여백이 모자라면 쪽 왼쪽 끝(자리는 0~1)
  assert.deepEqual(askPoint(structure, 2, 0.5, 0.5), { x: 0.5, y: 0.5 }) // 쪽 정보가 없으면 그대로
  assert.deepEqual(askPoint(null, 1, 0.5, 0.5), { x: 0.5, y: 0.5 })
})

test('원문에서 고른 글의 네모는 줄마다 하나로 합친다', () => {
  const rs = mergeLines([
    [1, 0.1, 0.2, 0.3, 0.22],
    [1, 0.29, 0.201, 0.5, 0.221], // 같은 줄, 붙어 있음
    [1, 0.1, 0.23, 0.4, 0.25], // 다음 줄
    [2, 0.1, 0.2, 0.3, 0.22], // 다른 쪽
  ])
  assert.deepEqual(rs, [
    [1, 0.1, 0.2, 0.5, 0.221],
    [1, 0.1, 0.23, 0.4, 0.25],
    [2, 0.1, 0.2, 0.3, 0.22],
  ])
})

test('밑줄은 형광펜과 같은 칠하는 표시: 번역 글에서는 다른 Highlight 이름', () => {
  const base = { id: 1, color: 'pink', page: 2, x: 0, y: 0, seg: null, note: '', quote: '', createdAt: 0, updatedAt: 0 } as const
  const ul = { ...base, kind: 'ul', ko: [{ seg: 's1', q: '글', pre: '' }] } as Mark
  const hl = { ...base, kind: 'hl', rects: [[2, 0.1, 0.2, 0.3, 0.22]] } as Mark
  assert.deepEqual([isPaint(ul), isPaint(hl), isPaint({ ...base, kind: 'memo' } as Mark), isPaint({ ...base, kind: 'ask' } as Mark)], [true, true, false, false])
  assert.equal(koHighlightName(ul), 'pl-ul-pink')
  assert.equal(koHighlightName(hl), 'pl-pink')
})

test('쉽게 설명: 전구 카드에 설명과 이어 물은 질문, 같은 글은 전구 하나, 질문은 물음표 그대로', () => {
  const sel = (text: string, seg = 's9') => ({ text, page: 1, segIds: [seg] })
  const u = (id: number, action: Message['action'], selection: object, question = '') => ({ id, role: 'user', action, content: question || '고른 글 전체', payload: { selection, question }, createdAt: 0 }) as Message
  const a = (id: number) => ({ id, role: 'assistant', action: 'ask', content: `답 ${id}`, payload: {}, createdAt: 0 }) as Message
  const messages = [
    u(1, 'explain', sel('모드 중첩법')), a(2),
    u(3, 'ask', sel('다른 글'), '다른 질문'), a(4),
    u(5, 'ask', sel('모드 중첩법'), '왜 빨라?'), a(6), // 카드에서 이어 물음(새로고침 뒤에는 이렇게 남는다)
    u(7, 'translate', sel('모드 중첩법')), a(8),
    u(9, 'explain', sel('모드 중첩법')), a(10), // 다시 누름
  ]
  const base = { color: 'blue', page: 1, x: 0.9, y: 0.2, seg: 's9', createdAt: 0, updatedAt: 0, kind: 'ask' } as const
  const bulb = { ...base, id: 1, msg: 1, quote: '모드 중첩법', note: '' } as Mark
  const question = { ...base, id: 2, msg: 3, quote: '다른 글', note: '다른 질문' } as Mark
  assert.deepEqual(askThread(bulb, messages).map((t) => [t.id, t.q, t.a?.id]), [[1, '쉽게 설명', 2], [5, '왜 빨라?', 6], [9, '쉽게 설명', 10]])
  assert.deepEqual(askThread(question, messages).map((t) => [t.id, t.q]), [[3, '다른 질문']])
  assert.equal(askThread({ ...bulb, msg: 99, quote: '없는 글' }, messages)[0].q, '쉽게 설명')
  assert.deepEqual([isExplain(bulb), isExplain(question), isExplain({ ...bulb, kind: 'memo' })], [true, false, false])
  assert.equal(explainCard([question, bulb], messages, sel('모드\n 중첩법'))?.id, 1)
  assert.equal(explainCard([question, bulb], messages, sel('모드 중첩법', 's20')), undefined) // 다른 문단의 같은 글
  assert.equal(explainCard([question, bulb], messages, sel('다른 글')), undefined) // 물음표만 있으면 전구를 새로
})

test('새 표시는 다른 질문 표시에 가리지 않게 한 칸씩 아래로', () => {
  const at = (id: number, y: number, kind: Mark['kind'] = 'ask', page = 1) => ({ id, kind, page, x: 0.9, y }) as Mark
  const spot = { x: 0.9, y: 0.2 }
  const y = (marks: Mark[]) => Math.round(freeSpot(marks, 1, spot, 0.06, 0.05).y * 1000) / 1000
  assert.equal(y([]), 0.2)
  assert.equal(y([at(1, 0.2)]), 0.25)
  assert.equal(y([at(1, 0.2), at(2, 0.25)]), 0.3)
  assert.equal(y([at(1, 0.2, 'memo'), at(2, 0.2, 'ask', 2)]), 0.2)
})

test('질문 표시의 대화: 같은 자리의 질문들과 이어 친 질문을 차례대로, 다른 글을 고르면 끊는다', () => {
  const sel = (text: string) => ({ selection: { text, page: 1, segIds: ['s9'] }, question: '' })
  const none = { selection: { text: '', page: null, segIds: [] }, question: '' }
  const u = (id: number, q: string, payload: any, action: Message['action'] = 'ask') => ({ id, role: 'user', action, content: q, payload: { ...payload, question: q }, createdAt: 0 }) as Message
  const a = (id: number, text: string) => ({ id, role: 'assistant', action: 'ask', content: text, payload: {}, createdAt: 0 }) as Message
  const messages = [
    u(1, '앞 질문', none), a(2, '앞 답'),
    u(3, '이산화 오차가 뭐야?', sel('이산화 오차를 줄일 뿐')), a(4, '답 1'),
    u(5, '그럼 메시를 줄이면?', none), a(6, '답 2'),
    u(7, '다른 글 질문', sel('다른 글')), a(8, '답 3'),
    u(9, '그 뒤에 친 질문', none), a(10, '답 4'),
    u(11, '같은 글에 다시', sel('이산화 오차를 줄일 뿐')), a(12, '답 5'),
    u(13, '설명', sel('x'), 'explain'),
  ]
  const base = { color: 'blue', page: 1, x: 0, y: 0, createdAt: 0, updatedAt: 0, note: '' } as const
  const m1 = { ...base, id: 1, kind: 'ask', msg: 3, seg: 's9', quote: '이산화 오차를\n 줄일 뿐' } as Mark
  const m2 = { ...base, id: 2, kind: 'ask', msg: 7, seg: 's9', quote: '다른 글' } as Mark
  const m3 = { ...base, id: 3, kind: 'ask', msg: 11, seg: 's9', quote: '이산화 오차를 줄일 뿐' } as Mark
  const t1 = askThread(m1, messages)
  assert.deepEqual(t1.map((t) => [t.id, t.q, t.a?.content]), [
    [3, '이산화 오차가 뭐야?', '답 1'],
    [5, '그럼 메시를 줄이면?', '답 2'],
    [11, '같은 글에 다시', '답 5'],
  ])
  assert.deepEqual(askThread(m3, messages).map((t) => t.id), [3, 5, 11]) // 같은 자리면 어느 표시에서 펼쳐도 같은 대화
  assert.deepEqual(askThread(m2, messages).map((t) => t.id), [7, 9])
  // 답이 아직 없을 때(쓰는 중이 아니라 아직 안 온 경우), 대화에서 못 찾을 때
  assert.deepEqual(askThread(m3, messages.slice(0, 11)).map((t) => [t.id, t.a]), [[3, messages[3]], [5, messages[5]], [11, null]])
  assert.deepEqual(askThread({ ...m2, msg: 99, quote: '없는 글', note: '지운 질문' }, messages), [{ id: 99, q: '지운 질문', a: null }])
  // 카드 안에서 이어 물은 질문: 표시는 새로 붙이지 않고 같은 글을 골라 보낸 질문. 답을 받기 전 임시 번호(음수)여도 맨 끝에
  const more = [...messages, u(-5, '카드에서 이어 묻기', sel('이산화 오차를 줄일 뿐')), { ...a(-6, ''), streaming: true }]
  const t = askThread(m1, more)
  assert.deepEqual(t.map((x) => x.id), [3, 5, 11, -5])
  assert.equal(t[3].a?.streaming, true)
  // 카드의 답에서 골라 인용해 이어 물은 질문: 같은 대화에 들고 인용한 글을 함께 돌려준다(인용 없는 질문엔 quote가 없다)
  const quoted = [...messages, u(17, '이 부분은 왜?', { ...sel('이산화 오차를 줄일 뿐'), answerQuote: { text: '답 1의 일부', msg: 4 } }), a(18, '그 까닭은')]
  const tq = askThread(m1, quoted)
  assert.deepEqual(tq.map((x) => [x.id, x.quote]), [[3, undefined], [5, undefined], [11, undefined], [17, '답 1의 일부']])
  assert.equal(tq[3].quoteMsg, 4) // 그 답의 번호(누르면 그 답으로)
  assert.equal('quote' in tq[0], false)
  // 표시의 seg가 (예전에 끌어 옮겨) 바뀌었어도 물은 자리는 질문 메시지의 문단으로 본다. 다른 문단의 같은 글은 묶지 않는다
  const moved = { ...m1, seg: 's50' }
  assert.deepEqual(askSpot(moved, messages), { text: m1.quote, page: 1, segIds: ['s9'] })
  assert.deepEqual(askThread(moved, messages).map((x) => x.id), [3, 5, 11])
  const other = [...messages, { ...u(15, '다른 문단', sel('이산화 오차를 줄일 뿐')), payload: { selection: { text: '이산화 오차를 줄일 뿐', page: 2, segIds: ['s20'] }, question: '다른 문단' } }]
  assert.deepEqual(askThread(m1, other).map((x) => x.id), [3, 5, 11])
  assert.deepEqual(askSpot({ ...m2, msg: 99, seg: 's4' }, messages).segIds, ['s4']) // 메시지가 없으면 표시의 seg
})

test('번역 글의 앞 글(pre)은 수학 글자 𝑃를 반으로 자르지 않는다', () => {
  const g = globalThis as any
  const old = [g.document, g.NodeFilter]
  const data = '가중치는 𝑂(𝑁×𝑃)에서 𝑂(𝐾)로 감소한다.Convolutional neural network'
  const node = { data }
  g.NodeFilter = { SHOW_TEXT: 4 }
  g.document = { createTreeWalker: () => ({ nextNode: ((done = false) => () => (done ? null : ((done = true), node)))() }) }
  try {
    for (let at = 0; at < data.length; at++) {
      const c = data.charCodeAt(at)
      if (data[at] === ' ' || (c >= 0xdc00 && c <= 0xdfff)) continue
      const range = { intersectsNode: () => true, comparePoint: (_: unknown, i: number) => (i < at ? -1 : 0) } as unknown as Range
      const [part] = koPartsOf(range, new Map([['s69', [{} as Element]]]))
      assert.equal(new TextDecoder().decode(new TextEncoder().encode(part.pre)), part.pre, `자리 ${at}`)
      assert.ok(data.replace(/ /g, '').includes(part.pre + part.q))
    }
  } finally {
    ;[g.document, g.NodeFilter] = old
  }
})

test('쉽게 설명을 다시 눌러 같은 답이 쌓여도 카드에는 한 번만, 다른 답과 이어 물은 질문은 그대로', () => {
  const sel = { text: '같은 글', page: 1, segIds: ['s1'] }
  const say = (id: number, action: string, question: string, answer: string) => [
    { id, role: 'user', action, content: question || sel.text, payload: { selection: sel, question } },
    { id: id + 1, role: 'assistant', action, content: answer, payload: {} },
  ]
  const list = [...say(1, 'explain', '', '설명'), ...say(3, 'explain', '', '설명'), ...say(5, 'ask', '왜?', '이유'), ...say(7, 'explain', '', '설명'), ...say(9, 'explain', '', '새 설명')] as unknown as Message[]
  const card = { id: 1, kind: 'ask', msg: 7, page: 1, seg: 's1', quote: sel.text, note: '' } as unknown as Mark
  assert.deepEqual(askThread(card, list).map((x) => x.id), [1, 5, 9])
})
