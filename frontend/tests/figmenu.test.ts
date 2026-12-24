// 그림·표를 누르면 뜨는 막대(src/reader/pdf/figmenu.ts)와 그림 질문 카드의 대화(marks.askThread) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { drawnFigure, figureAt, figureRequest, figureTarget, noteFigure, paperFigures } from '../src/reader/pdf/figmenu.ts'
import { askPoint, askThread } from '../src/reader/marks/marks.ts'
import type { Mark, Message, Structure } from '../src/shared/types.ts'

const block = (id: string, kind: string, bbox: number[], seg: string | null = id, page = 1) => ({ id, page, bbox: bbox as [number, number, number, number], kind, seg })
const seg = (id: string, kind: string, text: string) => ({ id, kind, level: 0, page: 1, blocks: [id], text, plain: text, translatable: true })
const doc = (blocks: ReturnType<typeof block>[], segs: ReturnType<typeof seg>[]) => ({ pages: [{ w: 600, h: 800 }], blocks, segments: segs }) as unknown as Structure

const st = doc(
  [
    block('t1', 'text', [50, 40, 550, 90]),
    block('f1', 'figure', [60, 100, 540, 300], null),
    block('c1', 'caption', [50, 305, 550, 325]),
    block('c2', 'caption', [50, 340, 550, 360]),
    block('tb2', 'table', [50, 365, 550, 500], null),
    block('t2', 'text', [50, 510, 550, 560]),
    block('f3', 'figure', [100, 600, 300, 700], null),
    block('t3', 'text', [320, 600, 550, 700]),
  ],
  [
    seg('t1', 'text', 'Body.'),
    seg('c1', 'caption', 'Fig. 1. Mode <i>shapes</i> of the   plate.'),
    seg('c2', 'caption', 'Table 1 Natural frequencies'),
    seg('t2', 'text', 'Body.'),
    seg('t3', 'text', 'Side text.'),
  ],
)

test('누른 자리의 그림·표: 그림 블록·캡션을 눌러도 캡션과 그림을 합친 영역, 본문은 아님', () => {
  const fig = { type: 'fig', page: 1, box: [46, 96, 554, 329], seg: 'c1' }
  assert.deepEqual(figureAt(st, 1, 300, 200), fig) // 그림 한가운데
  assert.deepEqual(figureAt(st, 1, 300, 315), fig) // 캡션 글
  assert.deepEqual(figureAt(st, 1, 300, 420), { type: 'table', page: 1, box: [46, 336, 554, 504], seg: 'c2' }) // 표 칸
  assert.equal(figureAt(st, 1, 300, 60), null) // 그림 위 본문
  assert.equal(figureAt(st, 1, 300, 530), null) // 표 아래 본문
  assert.equal(figureAt(st, 2, 300, 200), null) // 다른 쪽
  // 캡션을 못 찾은 그림 블록은 그 블록만(둘레 4pt), 옆 본문은 아님
  assert.deepEqual(figureAt(st, 1, 200, 650), { type: 'fig', page: 1, box: [96, 596, 304, 704], seg: null })
  assert.equal(figureAt(st, 1, 400, 650), null)
})

test('그림·표로 물을 것: 쪽 비율 영역, 캡션 글(태그·빈칸 정리), 질문 표시·메모 기준점은 그림 맨 위 가운데', () => {
  const f = figureRequest(st, figureAt(st, 1, 300, 200)!)
  assert.deepEqual(f.region, { page: 1, bbox: [0.0767, 0.12, 0.9233, 0.4113] })
  assert.equal(f.sel.text, 'Fig. 1. Mode shapes of the plate.')
  assert.deepEqual(f.sel.segIds, ['c1'])
  assert.deepEqual(f.sel.at, { page: 1, x: 0.5, y: 0.1275 })
  assert.equal(f.label, f.sel.text)
  assert.deepEqual(f.memo, { page: 1, x: 0.5, y: 0.1275, seg: 'c1' })
  // 캡션이 없으면 고른 글 없이 영역만, 이름은 '그림 (p.1)'
  const g = figureRequest(st, figureAt(st, 1, 200, 650)!)
  assert.equal(g.sel.text, '')
  assert.deepEqual(g.sel.segIds, [])
  assert.equal(g.label, '그림 (p.1)')
  assert.equal(g.memo.seg, null)
})

test('두 단 논문의 왼쪽 단 그림: 질문 표시·메모는 옆 단이 아니라 쪽 왼쪽 여백에(캡션이 그림 위인 논문)', () => {
  const two = doc(
    [block('c5', 'caption', [54, 70, 248, 89]), block('f5', 'figure', [51, 99, 300, 280]), block('c6', 'caption', [315, 70, 552, 102]), block('f6', 'figure', [319, 111, 554, 281])],
    [seg('c5', 'caption', 'FIGURE 2 Physical part.'), seg('c6', 'caption', 'FIGURE 4 Complete model.')],
  )
  const left = figureRequest(two, figureAt(two, 1, 150, 200)!)
  assert.equal(left.sel.segIds[0], 'c5')
  assert.ok(askPoint(two, 1, left.memo.x, left.memo.y).x < 54 / 600)
  const right = figureRequest(two, figureAt(two, 1, 400, 200)!)
  assert.equal(right.sel.segIds[0], 'c6')
  assert.ok(askPoint(two, 1, right.memo.x, right.memo.y).x > 554 / 600)
})

test('그림 질문 카드: 같은 영역의 영역 질문(카드에서 이어 물은 것)을 잇고, 질문 없는 첫 차례는 쉽게 설명', () => {
  const region = { page: 1, bbox: [0.1, 0.12, 0.9, 0.41] }
  const caption = { text: 'Fig. 1. Mode shapes.', page: 1, segIds: ['c1'] }
  const u = (id: number, action: Message['action'], payload: any): Message => ({ id, role: 'user', action, content: payload.question || payload.selection?.text || '', payload, createdAt: id })
  const a = (id: number): Message => ({ id, role: 'assistant', action: 'region', content: `답 ${id}`, payload: {}, createdAt: id })
  const messages = [
    u(1, 'region', { selection: caption, question: '', region }),
    a(2),
    u(3, 'ask', { selection: { text: 'Other text.', page: 1, segIds: ['t1'] }, question: '다른 질문' }),
    a(4),
    u(5, 'region', { selection: caption, question: '축은 무엇인가요?', region: { ...region, bbox: [...region.bbox] } }),
    a(6),
    u(7, 'region', { selection: { text: '' }, question: '그린 영역', region: { page: 1, bbox: [0.2, 0.5, 0.4, 0.6] } }),
    a(8),
  ]
  const mark = { id: 1, kind: 'ask', msg: 1, color: 'blue', page: 1, x: 0.92, y: 0.12, seg: 'c1', quote: caption.text, note: '', createdAt: 0, updatedAt: 0 } as Mark
  const t = askThread(mark, messages)
  assert.deepEqual(t.map((x) => [x.id, x.q, x.a?.id]), [[1, '쉽게 설명', 2], [5, '축은 무엇인가요?', 6]])
  // 캡션이 없는 그림(고른 글 없음)도 영역으로 잇는다
  const bare = messages.map((m) => (m.role === 'user' && m.action === 'region' && m.id !== 7 ? { ...m, payload: { ...m.payload, selection: { text: '', page: 1, segIds: [] } } } : m))
  assert.deepEqual(askThread({ ...mark, quote: '' }, bare).map((x) => x.id), [1, 5])
})

test('그림 블록이 본문까지 덮은 PDF: 본문 문단을 누르면 그림 막대를 띄우지 않는다(그림 속 짧은 이름은 그대로)', () => {
  const long = 'This paragraph is ordinary body text that runs well past sixty characters in length.'
  const st2 = doc(
    [block('f1', 'figure', [50, 60, 550, 500], null), block('t1', 'text', [50, 80, 550, 250]), block('l1', 'text', [100, 300, 300, 310]), block('c1', 'caption', [50, 505, 550, 520]), block('f2', 'figure', [50, 550, 550, 780], null), block('t2', 'text', [50, 600, 550, 700])],
    [seg('t1', 'text', long), seg('l1', 'text', '(a) Aerodynamic noise'), seg('c1', 'caption', 'Fig. 5. Sound pressure.'), seg('t2', 'text', long)],
  )
  assert.equal(figureAt(st2, 1, 300, 150), null)
  assert.equal(figureAt(st2, 1, 200, 305)?.seg, 'c1')
  // 캡션 없는 그림 블록이 본문 문단을 품으면 잘못 잡힌 블록이라 그 블록의 빈 곳을 눌러도 띄우지 않는다
  assert.equal(figureAt(st2, 1, 300, 760), null)
})

test('따로 선 식: 같은 수식 문단의 블록을 합친 영역, 이름은 식 번호(괄호를 ð·Þ로 그린 PDF도), 깨진 식 글은 보내지 않음', () => {
  const eq = doc(
    [
      block('t1', 'text', [50, 40, 550, 90]),
      block('e1', 'formula', [120, 100, 480, 115]),
      { ...block('e1b', 'formula', [100, 117, 500, 130]), seg: 'e1' },
      block('e2', 'formula', [120, 150, 480, 165]),
      block('e3', 'formula', [120, 180, 480, 195]),
      block('f1', 'figure', [60, 220, 540, 400], null),
      block('c1', 'caption', [50, 405, 550, 425]),
    ],
    [
      seg('t1', 'text', 'Body.'),
      seg('e1', 'formula', '<m>(−𝜔<sup>2</sup>𝐌 + 𝐊)𝒒 = 𝐁𝑢</m> (3) <m>𝑦 = 𝐂𝒒</m>. (4)'),
      seg('e2', 'formula', 'DðxÞ ¼ K þ ixC □ x<sup>2</sup>M: ð12Þ'),
      seg('e3', 'formula', 'f(1) = 0'),
      seg('c1', 'caption', 'Fig. 1. Plate.'),
    ],
  )
  // 아래 줄 블록을 눌러도 위 줄과 합친 식 하나
  const h = figureAt(eq, 1, 300, 125)!
  assert.deepEqual(h, { type: 'eq', page: 1, box: [95, 95, 505, 135], seg: 'e1' })
  const r = figureRequest(eq, h)
  assert.equal(r.sel.text, '식 (3)–(4)')
  assert.deepEqual(r.sel.segIds, ['e1'])
  assert.equal(figureRequest(eq, figureAt(eq, 1, 300, 158)!).label, '식 (12)')
  // 번호가 없는 식(식 속 'f(1)'은 번호가 아님): 고른 글 없이 '수식 (p.1)'
  const n = figureRequest(eq, figureAt(eq, 1, 300, 188)!)
  assert.equal(n.sel.text, '')
  assert.equal(n.label, '수식 (p.1)')
  assert.equal(figureAt(eq, 1, 300, 60), null) // 식 위 본문
  assert.equal(figureAt(eq, 1, 300, 300)?.type, 'fig') // 그림은 그대로
})

test('그림 블록이 덮은 식을 누르면 식 막대, 같은 블록 속 본문은 막대 없음', () => {
  const long = 'This paragraph is ordinary body text that runs well past sixty characters in length.'
  const st2 = doc(
    [block('f1', 'figure', [50, 60, 550, 500], null), block('t1', 'text', [60, 80, 540, 200]), block('e1', 'formula', [120, 250, 480, 280])],
    [seg('t1', 'text', long), seg('e1', 'formula', 'y = Cq (2.8)')],
  )
  assert.equal(figureAt(st2, 1, 300, 265)?.type, 'eq')
  assert.equal(figureAt(st2, 1, 300, 140), null)
  assert.equal(figureAt(st2, 1, 300, 400), null)
})

test('노트에 넣을 그림·표: 누른 것과 목록에서 고른 것이 같고(쪽 비율 영역), 다시 분석해 문단 번호가 바뀌어도 그 자리로', () => {
  const list = paperFigures(st)
  assert.deepEqual(list.map((x) => x.fig.label), ['Fig. 1', 'Table 1']) // 그림 먼저, 캡션 없는 블록은 빼고
  assert.deepEqual(list[0].fig, noteFigure(st, figureAt(st, 1, 300, 200)!))
  assert.deepEqual(list[0].fig.bbox, [0.0767, 0.12, 0.9233, 0.4113])
  assert.equal(noteFigure(st, figureAt(st, 1, 200, 650)!).label, '그림')
  const again = doc(
    [block('b7', 'figure', [60, 100, 540, 300], 's41'), block('b8', 'caption', [50, 305, 550, 325], 's42'), block('b9', 'caption', [50, 340, 550, 360], 's43')],
    [seg('s42', 'caption', 'Fig. 1. Mode shapes.'), seg('s43', 'caption', 'Table 1 Natural frequencies')],
  )
  const to = figureTarget(again, list[0].fig)
  assert.deepEqual([to.seg, to.view, to.page, Math.round(to.y)], ['s42', 's41', 1, 96]) // 번역 칸은 캡션 위의 그림부터
  assert.equal(figureTarget(doc([], []), list[0].fig).seg, '') // 문단을 못 찾아도 쪽·자리는 안다
})

test('노트에 직접 그려 넣기: 그린 영역 그대로, 이름은 영역에 든 캡션에서', () => {
  const at = (bbox: [number, number, number, number], page = 1) => ({ page, bbox })
  const fig = drawnFigure(st, at([0.05, 0.1, 0.95, 0.42]))
  assert.deepEqual(fig, { label: 'Fig. 1', page: 1, bbox: [0.05, 0.1, 0.95, 0.42], exact: true })
  assert.equal(figureTarget(st, fig).seg, figureTarget(st, paperFigures(st)[0].fig).seg)
  assert.equal(drawnFigure(st, at([0, 0, 1, 1])).label, 'Fig. 1, Table 1') // 둘을 함께 그리면 둘 다
  assert.equal(drawnFigure(st, at([0.1, 0.12, 0.9, 0.2])).label, '그린 영역') // 캡션이 안 들었으면
  assert.equal(drawnFigure(null, at([0.1, 0.1, 0.2, 0.2], 4)).label, '그린 영역') // 분석 전
  // 쪽 밖으로 조금 나간 네모도 자리표로 읽히는 0~1 값
  assert.deepEqual(drawnFigure(st, at([-0.002, 0.00001, 1.0031, 0.33333333])).bbox, [0, 0, 1, 0.3333])
})

test('한 단 쪽에 나란한 두 그림: 영역이 같아지지 않고 오른쪽을 누르면 오른쪽 그림', () => {
  const long = 'This paragraph is ordinary body text that runs well past sixty characters in length, full width.'
  const row = doc(
    [block('t', 'text', [50, 40, 550, 90]), block('f1', 'figure', [50, 110, 280, 280], null), block('f2', 'figure', [320, 110, 550, 280], null), block('c1', 'caption', [50, 285, 280, 300]), block('c2', 'caption', [320, 285, 550, 300]), block('t2', 'text', [50, 320, 550, 420])],
    [seg('t', 'text', long), seg('t2', 'text', long), seg('c1', 'caption', 'Fig. 2. Mean value.'), seg('c2', 'caption', 'Fig. 3. Standard deviation.')],
  )
  const [left, right] = paperFigures(row).map((x) => x.fig)
  assert.ok(left.bbox[2] < 0.52 && right.bbox[0] > 0.48, JSON.stringify([left, right]))
  assert.equal(noteFigure(row, figureAt(row, 1, 430, 200)!).label, 'Fig. 3')
  assert.equal(noteFigure(row, figureAt(row, 1, 160, 200)!).label, 'Fig. 2')
})

test('번호 뒤에 붙은 말·해는 번호가 아니다(Fig. 2.3D, Table 1.2019)', () => {
  const name = (text: string) => noteFigure(doc([], [seg('c', 'caption', text)]), { type: 'fig', page: 1, box: [0, 0, 100, 100], seg: 'c' }).label
  assert.equal(name('Fig. 2.3D model'), 'Fig. 2')
  assert.equal(name('Table 1.2019 survey'), 'Table 1')
  assert.equal(name('Fig. 11.2. Deviation'), 'Fig. 11.2')
})

test('번호에 소수가 든 그림(Fig. 2.1·2.2)은 이름이 따로', () => {
  const two = doc(
    [block('f1', 'figure', [50, 60, 290, 250], null), block('c1', 'caption', [50, 255, 290, 270]), block('f2', 'figure', [310, 60, 550, 250], null), block('c2', 'caption', [310, 255, 550, 270])],
    [seg('c1', 'caption', 'Fig. 2.1. Mean value.'), seg('c2', 'caption', 'Fig. 2.2. Standard deviation.')],
  )
  assert.deepEqual(paperFigures(two).map((x) => x.fig.label), ['Fig. 2.1', 'Fig. 2.2'])
})
