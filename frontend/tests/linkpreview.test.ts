// 링크 미리보기(src/reader/linkpreview.ts)의 종류 판별·참고문헌 항목 경계·그림/표 영역 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { areaKind, citeGroup, eqGroup, supGroup, destKind, EQ_PAD, equationBox, figureBox, linesOf, linkJump, orderLines, padBox, refEntry, textKind, type Line } from '../src/reader/linkpreview.ts'
import { figureAt } from '../src/reader/pdf/figmenu.ts'
import { buildXrefIndex } from '../src/reader/xref.ts'
import type { Structure } from '../src/shared/types.ts'

test('PDF 링크 대상 이름의 접두어로 종류를 정한다(애매한 짧은 이름은 다음 단계로)', () => {
  assert.equal(destKind('figure.caption.3'), 'fig')
  assert.equal(destKind('fig3'), 'fig')
  assert.equal(destKind('webFig1'), 'fig')
  assert.equal(destKind('table.caption.1'), 'table')
  assert.equal(destKind('tbl2'), 'table')
  assert.equal(destKind('tab1'), 'table')
  assert.equal(destKind('cite.Kim2020'), 'ref')
  assert.equal(destKind('bib12'), 'ref')
  assert.equal(destKind('equation.2.5'), 'eq')
  assert.equal(destKind('section.3'), 'sec')
  assert.equal(destKind('tblfn1'), null) // 표 각주
  assert.equal(destKind('b12'), null)
  assert.equal(destKind('lf3'), null)
})

test('링크 위 글자로 종류와 번호를 정한다', () => {
  assert.deepEqual(textKind('Fig. 3'), { type: 'fig', key: '3' })
  assert.deepEqual(textKind('Figure 12'), { type: 'fig', key: '12' })
  assert.deepEqual(textKind('Table 2'), { type: 'table', key: '2' })
  assert.deepEqual(textKind('[12]'), { type: 'ref', key: '12' })
  assert.deepEqual(textKind('[3, 5]'), { type: 'ref', key: '3' })
  assert.deepEqual(textKind('[3,4].'), { type: 'ref', key: '3' }) // 링크가 뒤의 마침표까지 덮은 PDF
  assert.deepEqual(textKind('Kim et al., 2020'), { type: 'ref' })
  assert.deepEqual(textKind('2020a'), { type: 'ref' })
  assert.equal(textKind('Eq. (5)')?.type, 'eq')
  assert.deepEqual(textKind('(33)'), { type: 'eq', key: '33' })
  assert.equal(textKind('12'), null) // 번호만: 그림 번호일 수도 있다
  assert.equal(textKind(''), null)
})

// 줄 하나: x0, top, 글(높이 10, 너비는 글자 수 × 5)
const L = (x0: number, top: number, text: string, page = 1, kind = 'reference'): Line => ({ page, x0, x1: x0 + text.length * 5, top, bottom: top + 10, text, kind })

test('번호식 참고문헌: 다음 번호에서 끊고, 단이 바뀌어도 이어 읽는다', () => {
  const lines = [
    L(50, 100, '[1] A. Author, First paper title, J. Sound Vib. 12 (2001)'),
    L(60, 112, '100–110.'),
    L(50, 124, '[2] B. Author, Second paper that runs to the bottom of'),
    L(60, 136, 'the column and continues'),
    // 오른쪽 단 맨 위: [2]의 나머지
    L(320, 100, 'in the next column, 2005.'),
    L(310, 112, '[3] C. Author, Third.'),
  ]
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 98 }, { num: '1' }), '[1] A. Author, First paper title, J. Sound Vib. 12 (2001) 100–110.')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 123 }, { num: '2' }), '[2] B. Author, Second paper that runs to the bottom of the column and continues in the next column, 2005.')
  assert.equal(refEntry(lines, { page: 1, x: null, y: 112 }, { num: '3' }), '[3] C. Author, Third.')
  // 대상 자리가 한 줄 위에 찍혀 있어도 링크 글자의 번호로 시작하는 줄을 고른다
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 113 }, { num: '2' })?.slice(0, 15), '[2] B. Author, ')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 113 })?.slice(0, 15), '[2] B. Author, ') // 번호를 몰라도 앞 항목의 끝 줄에서 시작하지 않는다
  // 링크 글자의 번호와 시작 줄의 번호가 다르면 보여 주지 않는다
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 98 }, { num: '7' }), null)
  // 두 단에 걸친 줄이 있어도 단을 섞지 않는다(오른쪽 단의 같은 높이 항목을 고르지 않음)
  const wide = [L(50, 40, 'A full width paragraph line above the reference list that spans both columns of the page'), L(310, 97, '[9] Right column entry.'), ...lines]
  assert.equal(refEntry(wide, { page: 1, x: 50, y: 98 })?.slice(0, 15), '[1] A. Author, ')
})

test('첫 줄을 들여 쓴 번호식 목록((1) 저자 …)', () => {
  const lines = [L(52, 63, '(1) Islam, R. and Husain, I., 2010, Analytical Model'), L(42, 77, 'for Predicting Noise, Vol. 46, No. 6.'), L(52, 91, '(2) Torregrossa, D., 2011, Multiphysics'), L(42, 105, 'Modeling, Vol. 26, No. 2, pp.'), L(42, 119, '490~500.'), L(52, 133, '(3) Sathyan, S., 2020.')]
  assert.equal(refEntry(lines, { page: 1, x: 42, y: 91 }, { num: '2' }), '(2) Torregrossa, D., 2011, Multiphysics Modeling, Vol. 26, No. 2, pp. 490~500.')
})

test('저자-연도식 참고문헌: 내어쓰기 모양으로 항목을 가른다(한 줄짜리 항목도)', () => {
  const lines = [
    L(50, 100, 'Adams, R., Smith, J., 2019. A long title that wraps onto'),
    L(62, 112, 'a second line. J. Acoust. Soc. Am. 145, 1–10.'),
    L(50, 124, 'Brown, K., 2020. One line entry.'),
    L(50, 136, 'Choi, H., Kim, S., 2021. Another entry with a'),
    L(62, 148, 'continuation and a broken URL https://doi.org/10.1016/'),
    L(62, 160, 'j.jsv.2021.01.001'),
    L(50, 172, 'Davis, M., 2022. Last. J. Sound Vib. 3'),
    L(62, 184, '(12), 2067.'), // 들여 쓴 권·호 줄이 번호처럼 보여도 번호식 목록으로 보지 않는다
    L(50, 196, 'Evans, A., 2023. Another. Comput. 2'),
    L(62, 208, '(2), 202–210.'),
    L(50, 220, 'Fox, B., 2024. Third. Comm. ACM 60'),
    L(62, 232, '(11), 139–144.'),
  ]
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 100 }), 'Adams, R., Smith, J., 2019. A long title that wraps onto a second line. J. Acoust. Soc. Am. 145, 1–10.')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 124 }), 'Brown, K., 2020. One line entry.')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 111 }), 'Brown, K., 2020. One line entry.') // 한 줄 위에 찍힌 대상 자리
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 196 }), 'Evans, A., 2023. Another. Comput. 2 (2), 202–210.')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 136 }), 'Choi, H., Kim, S., 2021. Another entry with a continuation and a broken URL https://doi.org/10.1016/j.jsv.2021.01.001')
})

test('들여쓰기가 없는 목록은 다른 링크 대상 자리와 넓은 줄 간격으로 가르고, 다음 쪽으로 이어진 항목도 읽는다', () => {
  const lines = [
    L(50, 100, 'Adams R. A title that wraps'),
    L(50, 112, 'onto two lines.'),
    L(50, 124, 'Brown K. Next.'),
    L(50, 700, 'Choi H. Runs over the'),
    L(50, 80, 'page break, 2021.', 2),
    L(50, 92, 'Davis M. Last.', 2),
  ]
  const starts = [
    { page: 1, x: 50, y: 124 },
    { page: 1, x: 50, y: 700 },
    { page: 2, x: 50, y: 92 },
  ]
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 100 }, { starts }), 'Adams R. A title that wraps onto two lines.')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 700 }, { starts }), 'Choi H. Runs over the page break, 2021.')
})

test('참고문헌이 아닌 줄(제목·캡션)에서 시작하거나 끝을 못 찾으면 보여 주지 않는다', () => {
  assert.equal(refEntry([L(50, 100, 'References', 1, 'heading'), L(50, 120, '[1] A.')], { page: 1, x: 50, y: 99 }), null)
  // 본문 블록의 줄은 'References' 제목 뒤일 때(loose)만
  const body = [L(50, 100, 'Body text at the top of the page.', 1, 'text'), L(50, 112, 'More body text.', 1, 'text')]
  assert.equal(refEntry(body, { page: 1, x: null, y: 0 }), null)
  assert.equal(refEntry([L(50, 100, 'Adams, R., 2019. Title.', 1, 'list')], { page: 1, x: null, y: 99 }, { loose: true }), 'Adams, R., 2019. Title.')
  // 번호로 링크했는데 시작 줄에 번호가 없으면 보여 주지 않는다
  assert.equal(refEntry([L(50, 100, 'quently, a unique random variable')], { page: 1, x: null, y: 99 }, { num: '30' }), null)
  const long = Array.from({ length: 40 }, (_, i) => L(50, 100 + i * 12, 'same indent line without any boundary cue at all'))
  assert.equal(refEntry(long, { page: 1, x: 50, y: 100 }), null)
})

test('pdf.js 글자 조각을 줄로 묶는다(같은 기준선, 띄어 쓴 조각 사이에 빈칸)', () => {
  const m = [1, 0, 0, -1, 0, 800] // PDF 좌표(아래 원점) → 위 원점
  const it = (str: string, x: number, y: number, w: number) => ({ str, transform: [10, 0, 0, 10, x, y], width: w })
  const lines = linesOf([it('[1]', 50, 700, 15), it('A. Author,', 68, 700, 50), it('title', 50, 688, 25), it('', 0, 0, 0), it('B. Writer 1977', 78, 600, 70), it('13.', 62, 600, 12)], m, 1)
  assert.deepEqual(
    lines.map((l) => [l.text, l.top, l.bottom]),
    [
      ['[1] A. Author,', 90, 100],
      ['title', 102, 112],
      ['13. B. Writer 1977', 190, 200], // 따로 그려진 항목 번호는 같은 기준선의 글 앞에 붙인다
    ],
  )
})

test('두 단에 걸쳐 잡힌 블록은 왼쪽 단을 다 읽고 오른쪽 단을 읽는다', () => {
  const blocks = [{ id: 'b1', page: 1, bbox: [38, 600, 560, 740] as [number, number, number, number], kind: 'footnote', seg: 's1' }]
  const lines = [L(310, 640, '[2] El Khatiri W. Experimental study of component-based'), L(38, 641, 'Data availability'), L(323, 648, 'transfer path analysis.'), L(41, 702, '[1] Liu Z.')]
  assert.deepEqual(
    orderLines(lines, blocks).map((l) => l.text),
    ['Data availability', '[1] Liu Z.', '[2] El Khatiri W. Experimental study of component-based', 'transfer path analysis.'],
  )
})

const block = (id: string, kind: string, bbox: number[], seg: string | null = id, page = 1) => ({ id, page, bbox: bbox as [number, number, number, number], kind, seg })
const seg = (id: string, kind: string, text: string) => ({ id, kind, level: 0, page: 1, blocks: [id], text, plain: text, translatable: true })
const doc = (blocks: ReturnType<typeof block>[], segs: ReturnType<typeof seg>[]) => ({ pages: [{ w: 600, h: 800 }], blocks, segments: segs }) as unknown as Structure

test('그림은 캡션 위의 그림 블록까지, 표는 캡션 아래의 표 블록까지 합친다(다른 캡션·본문에서 멈춤)', () => {
  const st = doc(
    [
      block('t1', 'text', [50, 40, 550, 90]),
      block('f1', 'figure', [60, 100, 540, 300]),
      block('c1', 'caption', [50, 305, 550, 325]),
      block('c2', 'caption', [50, 340, 550, 360]),
      block('tb2', 'table', [50, 365, 550, 500]),
      block('t2', 'text', [50, 510, 550, 560]),
    ],
    [seg('t1', 'text', 'Body.'), seg('c1', 'caption', 'Fig. 1. Mode shapes.'), seg('c2', 'caption', 'Table 1 Natural frequencies'), seg('t2', 'text', 'Body.')],
  )
  assert.deepEqual(figureBox(st, 'c1', 'fig'), { page: 1, box: [46, 96, 554, 329] })
  assert.deepEqual(figureBox(st, 'c2', 'table'), { page: 1, box: [46, 336, 554, 504] })
  // 'Table 1'만 따로 잡힌 캡션과 표 사이의 짧은 주석 줄은 넣고, 표가 이어지지 않으면 넣지 않는다
  const st2 = doc(
    [block('c4', 'caption', [40, 53, 62, 58]), block('n4', 'text', [40, 61, 505, 85]), block('tb4', 'table', [44, 89, 505, 196]), block('t4', 'text', [40, 226, 505, 242])],
    [seg('c4', 'caption', 'Table 1'), seg('n4', 'text', '*More methods exist.'), seg('t4', 'text', 'Body.')],
  )
  assert.deepEqual(figureBox(st2, 'c4', 'table'), { page: 1, box: [36, 49, 509, 200] })
  // 눕혀 찍은 표의 세로 캡션(교재 'Table 3.2'): 바로 옆의 표 전체
  const stRot = doc([block('c6', 'caption', [59, 426, 68, 636]), block('tb6', 'table', [78, 56, 406, 636])], [seg('c6', 'caption', 'Table 3.2 Acoustic modes')])
  assert.deepEqual(figureBox(stRot, 'c6', 'table'), { page: 1, box: [55, 52, 410, 640] })
  // 그림·표 블록도 넓은 빈 자리도 없으면(캡션만) 보여 주지 않는다
  assert.equal(figureBox(doc([block('t0', 'text', [50, 60, 550, 95]), block('c3', 'caption', [50, 100, 550, 120]), block('t3', 'text', [50, 130, 550, 200])], [seg('c3', 'caption', 'Fig. 3. Alone.')]), 'c3', 'fig'), null)
  // 그림을 블록으로 못 잡았어도 캡션 위가 넓게 비어 있으면 그 자리를 그림으로
  assert.deepEqual(figureBox(doc([block('t5', 'text', [50, 40, 550, 90]), block('c5', 'caption', [200, 300, 400, 310]), block('t6', 'text', [50, 330, 550, 400])], [seg('c5', 'caption', 'Figure 2. Plate.')]), 'c5', 'fig'), { page: 1, box: [46, 90, 554, 314] })
  // 표 아래에 바로 붙은 그림은 표에 넣지 않는다
  const st3 = doc(
    [block('c9', 'caption', [50, 100, 550, 110]), block('tb9', 'table', [60, 115, 540, 200]), block('f9', 'figure', [60, 210, 540, 400]), block('t9', 'text', [50, 420, 550, 500])],
    [seg('c9', 'caption', 'Table IV. Retained modes.'), seg('t9', 'text', 'Body.')],
  )
  assert.deepEqual(figureBox(st3, 'c9', 'table'), { page: 1, box: [46, 96, 554, 204] })
  // 빈 자리 너머가 다른 그림의 캡션이면(캡션이 그림 위에 오는 논문에서 앞 그림의 자리) 쓰지 않는다
  assert.equal(
    figureBox(doc([block('c7', 'caption', [50, 100, 550, 120]), block('c8', 'caption', [50, 300, 550, 310]), block('t8', 'text', [50, 318, 550, 400])], [seg('c7', 'caption', 'FIGURE 1 Model.'), seg('c8', 'caption', 'FIGURE 2 Load.')]), 'c8', 'fig'),
    null,
  )
  // 그림 블록 하나에 두 그림이 잡혀 사이에 다음 그림의 캡션이 끼어 있으면 그 캡션 앞에서 자른다(캡션이 그림 위, 아래 둘 다)
  const st4 = doc(
    [block('c10', 'caption', [315, 69, 560, 113]), block('f10', 'figure', [311, 122, 565, 446]), block('c11', 'caption', [315, 261, 558, 308]), block('t10', 'text', [315, 464, 560, 520])],
    [seg('c10', 'caption', 'FIGURE 2 Point masses.'), seg('c11', 'caption', 'FIGURE 3 Complete model.'), seg('t10', 'text', 'Body.')],
  )
  assert.deepEqual(figureBox(st4, 'c10', 'fig'), { page: 1, box: [307, 65, 569, 259] })
  const st5 = doc(
    [block('f12', 'figure', [60, 100, 540, 500]), block('c12', 'caption', [50, 280, 550, 300]), block('c13', 'caption', [50, 505, 550, 520]), block('t12', 'text', [50, 530, 550, 600])],
    [seg('c12', 'caption', 'Fig. 1. Mesh.'), seg('c13', 'caption', 'Fig. 2. Modes.'), seg('t12', 'text', 'Body.')],
  )
  assert.deepEqual(figureBox(st5, 'c13', 'fig'), { page: 1, box: [46, 302, 554, 524] })
})

test('캡션이 그림 위에 오는 논문은 캡션 아래의 그림을 잡는다(위쪽 앞 그림이 아니라)', () => {
  const st = doc(
    [
      block('c7', 'caption', [315, 70, 558, 114]),
      block('f7', 'figure', [311, 122, 562, 188]),
      block('c8', 'caption', [315, 214, 553, 235]),
      block('f8', 'figure', [312, 243, 561, 396]),
      block('t9', 'text', [315, 498, 560, 566]),
    ],
    [seg('c7', 'caption', 'FIGURE 7 PDF examples.'), seg('c8', 'caption', 'FIGURE 8 Measured PDF.'), seg('t9', 'text', 'Body.')],
  )
  assert.deepEqual(figureBox(st, 'c8', 'fig'), { page: 1, box: [308, 210, 565, 400] })
  assert.deepEqual(figureBox(st, 'c7', 'fig'), { page: 1, box: [307, 66, 566, 192] })
})

test('대상 자리의 문서 구조로 종류를 정한다(References 제목 뒤의 목록도 참고문헌)', () => {
  const st = doc(
    [block('c1', 'caption', [50, 100, 550, 120]), block('h1', 'heading', [50, 400, 300, 415]), block('l1', 'list', [50, 420, 300, 700])],
    [seg('c1', 'caption', 'Table 2. Results'), seg('h1', 'heading', 'References'), seg('l1', 'list', 'Adams, R., 2019.')],
  )
  assert.equal(areaKind(st, { page: 1, x: 60, y: 98 }), 'table')
  assert.equal(areaKind(st, { page: 1, x: 60, y: 430 }), 'ref')
  assert.equal(areaKind(st, { page: 1, x: 60, y: 300 }), null)
})

test('PDF 링크를 누르면 옮겨 갈 곳: 번호를 알면 색인 자리, 모르면 도착점 자리', () => {
  const st = doc(
    [
      block('f1', 'figure', [50, 100, 550, 300]),
      block('c1', 'caption', [50, 310, 550, 330]),
      block('e1', 'formula', [50, 400, 550, 430]),
      block('t1', 'text', [50, 440, 550, 500]),
      block('h1', 'heading', [50, 520, 300, 535]),
      block('r1', 'reference', [50, 540, 550, 560]),
      block('r2', 'reference', [50, 560, 550, 580]),
    ],
    [
      seg('c1', 'caption', 'Fig. 1. Mesh.'),
      seg('e1', 'formula', 'a = b (3)'),
      seg('t1', 'text', 'Body.'),
      seg('h1', 'heading', 'References'),
      seg('r1', 'reference', 'Adams, R., 2019. Title.'),
      seg('r2', 'reference', 'Kim, S., 2020. Title.'),
    ],
  )
  const go = (name: string, text: string, y: number, page = 1) => {
    const j = linkJump(st, buildXrefIndex(st), { at: { page, x: 50, y }, name, text })
    return [j.seg, j.page, j.y]
  }
  assert.deepEqual(go('fig1', 'Fig. 1', 310), ['c1', 1, 100]) // 도착점은 캡션이어도 그림 맨 위부터
  assert.deepEqual(go('fig9001', 'Fig.', 305), ['c1', 1, 100]) // 번호 없이 'Fig.'만 덮은 링크
  assert.deepEqual(go('fd3', '3)', 390), ['e1', 1, 400])
  assert.deepEqual(go('fd3', '3)', 90, 2), ['', 2, 90]) // 짐작한 번호는 도착점과 쪽이 다르면 믿지 않는다
  assert.deepEqual(go('fd3', 'Eq. (3)', 90, 2), ['e1', 1, 400]) // 글자가 말한 번호는 믿는다
  assert.deepEqual(go('b0010', 'Kim, 2020', 559), ['r2', 1, 559]) // 앞 항목 아래 끝에 걸친 도착점
  assert.deepEqual(go('aff1', 'a', 436), ['t1', 1, 436])
})

test('식: 한 수식 블록에 번호가 여럿이면 그 번호 줄 둘레만, 번호를 모르면 대상 자리 아래의 식', () => {
  const st = doc([block('f1', 'formula', [60, 500, 500, 560], 's1'), block('t1', 'text', [50, 600, 550, 700], 't1')], [seg('s1', 'formula', 'a (16) b (17) c (18)'), seg('t1', 'text', 'Body (5)')])
  const eqLines = [L(150, 505, 'x = y + z', 1, 'formula'), L(470, 505, '(16)', 1, 'formula'), L(150, 523, 'u = v', 1, 'formula'), L(470, 523, '(17)', 1, 'formula'), L(150, 541, 'p = q', 1, 'formula'), L(470, 541, '(18)', 1, 'formula')]
  // (16) 줄 505~515(꼬리까지 517.5), (17) 523~533, (18) 541~551: (17)은 빈 한가운데 519·537에서 자르고 여백 1pt
  assert.deepEqual(equationBox(st, { page: 1, x: 60, y: 500 }, '17', eqLines, 's1'), { page: 1, box: [55, 518, 505, 538], num: '17' })
  // 한가운데가 글자에 걸리면 가장 가까운 빈 틈에서
  const tall = [...eqLines, L(150, 510, 'sub', 1, 'formula'), L(150, 537, 'sup', 1, 'formula')]
  assert.deepEqual(equationBox(st, { page: 1, x: 60, y: 500 }, '17', tall, 's1')?.box, [55, 521.5, 505, 537.5])
  // 번호를 모르면(PDF 대상 자리만) 그 자리 바로 아래 번호의 식
  assert.equal(equationBox(st, { page: 1, x: null, y: 520 }, undefined, eqLines)?.num, '17')
  // 블록에 다른 번호만 있으면(색인이 식 속 '(4)'를 번호로 잘못 읽은 것) 그 수식이 아니다
  assert.equal(equationBox(st, { page: 1, x: 60, y: 500 }, '4', eqLines, 's1'), null)
  // '1'을 찾는데 블록에 '1a'·'1b'만 있으면 그 묶음 전체
  const subLines = [L(150, 505, 'x = y', 1, 'formula'), L(470, 505, '(1a)', 1, 'formula'), L(150, 541, 'p = q', 1, 'formula'), L(470, 541, '(1b)', 1, 'formula')]
  assert.deepEqual(equationBox(st, { page: 1, x: 60, y: 500 }, '1', subLines, 's1')?.box, [55, 495, 505, 565])
  // 'ð5Þ'처럼 괄호를 다른 글자로 그린 PDF의 번호도 읽는다
  assert.equal(equationBox(st, { page: 1, x: null, y: 500 }, '5', [L(470, 523, 'ð5Þ', 1, 'formula')])?.num, '5')
  // 수식 블록으로 잡히지 않은 식: 그 번호로 끝나는 줄 둘레(너비는 그 줄이 든 블록)
  const inText = [L(60, 640, 'E = m c^2 (5)', 1, 'text')]
  assert.deepEqual(equationBox(st, { page: 1, x: null, y: 636 }, '5', inText), { page: 1, box: [45, 625, 555, 661], num: '5' })
  // 근처에 그 번호가 없으면 보여 주지 않는다
  assert.equal(equationBox(st, { page: 1, x: null, y: 636 }, '9', inText), null)
})

test('대괄호 인용 묶음: 쉼표는 하나씩, 범위는 사이 번호까지 모두', () => {
  const t = 'as shown in [33,34] and [33–36], also [2, 5-7] but [3] alone.'
  assert.deepEqual(citeGroup(t, t.indexOf('34'))?.nums, ['33', '34'])
  assert.deepEqual(citeGroup(t, t.indexOf('[33,') + 1)?.nums, ['33', '34']) // 묶음 안 어디든(괄호 포함)
  assert.deepEqual(citeGroup(t, t.indexOf('36'))?.nums, ['33', '34', '35', '36'])
  assert.deepEqual(citeGroup(t, t.indexOf('5-7'))?.nums, ['2', '5', '6', '7'])
  assert.equal(citeGroup(t, t.indexOf('[3]') + 1), null) // 하나뿐이면 묶음이 아니다
  assert.equal(citeGroup(t, t.indexOf('also')), null) // 묶음 밖
  assert.equal(citeGroup('[9–3]', 1), null) // 거꾸로 된 범위
  assert.equal(citeGroup('[1–60]', 1)?.nums.length, 20) // 넓은 범위는 20개까지
})

test("위첨자 번호 참고문헌(¹ Marburg, S. …: 글자 줄로 1 Marburg): 다음 번호에서 끊고, 권·호 줄 9 (4), …은 이어 읽는다", () => {
  const lines = [
    L(50, 100, '8 Marburg, S. Developments in structural optimization. Archives'),
    L(50, 112, '9 (4), 291–370, 2002.'),
    L(50, 124, '10 Koopmann, G. H. and Fahnline, J. B. Designing Quiet Structures.'),
    L(50, 136, '11 van Ophem, S. Stable model order reduction. 2017.'),
    L(50, 148, '12 Cai, Y. Model order reduction. 2020.'),
  ]
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 98 }, { num: '8' }), '8 Marburg, S. Developments in structural optimization. Archives 9 (4), 291–370, 2002.')
  assert.equal(refEntry(lines, { page: 1, x: 50, y: 134 }, { num: '11' }), '11 van Ophem, S. Stable model order reduction. 2017.')
  // '[1]' 목록에서는 '12 Journal …' 같은 이어지는 줄을 새 항목으로 보지 않는다
  const br = [L(50, 100, '[1] A. Author, Title,'), L(50, 112, '12 Journal of Sound, 2001.'), L(50, 124, '[2] B. Author, Next.'), L(50, 136, '[3] C. Author, Third.')]
  assert.equal(refEntry(br, { page: 1, x: 50, y: 98 }, { num: '1' }), '[1] A. Author, Title, 12 Journal of Sound, 2001.')
})

test('식 번호 범위: 괄호 하나 안(7–9)과 괄호 둘(13)–(16)은 사이 번호까지, 범위가 아니거나 너무 넓으면 null', () => {
  const t = 'solve either Eqs. (7–9) or Eqs. (13)–(16) and (1) or (3)'
  assert.deepEqual(eqGroup(t, t.indexOf('7'))?.nums, ['7', '8', '9'])
  assert.deepEqual(eqGroup(t, t.indexOf('16'))?.nums, ['13', '14', '15', '16'])
  assert.equal(eqGroup(t, t.indexOf('(1)')), null)
  assert.equal(eqGroup('(1–20)', 1), null)
})

test('식 번호 범위: 점 붙은 번호(교재)는 괄호 없이 식 표기 뒤에서도, 앞부분이 다르면 null', () => {
  const t = 'based on Equations 5.29 and 5.30 and Equations 5.32–5.35. Then'
  assert.deepEqual(eqGroup(t, t.indexOf('5.32') + 3)?.nums, ['5.32', '5.33', '5.34', '5.35'])
  assert.equal(eqGroup(t, t.indexOf('5.35'))?.start, t.lastIndexOf('Equations'))
  assert.equal(eqGroup(t, t.indexOf('5.29')), null)
  assert.deepEqual(eqGroup('Eqs. (A.1)–(A.3)', 6)?.nums, ['A.1', 'A.2', 'A.3'])
  assert.deepEqual(eqGroup('식 (2.4–2.6)에서', 4)?.nums, ['2.4', '2.5', '2.6'])
  assert.equal(eqGroup('Equations 5.9–6.2', 12), null)
  assert.equal(eqGroup('sampled 5.32–5.35 Hz', 10), null)
})

test('위첨자 인용 묶음: 범위는 사이 번호까지, 쉼표·괄호도, 번호 하나면 null', () => {
  assert.deepEqual(supGroup('12–15')?.nums, ['12', '13', '14', '15'])
  assert.deepEqual(supGroup('47,48')?.nums, ['47', '48'])
  assert.deepEqual(supGroup('(4, 6–7)')?.nums, ['4', '6', '7'])
  assert.equal(supGroup('199'), null)
})

const long = 'This paragraph is ordinary body text that runs well past sixty characters in length.'

test('그림 블록이 넓게 잡힌 PDF: 블록 속 본문 앞에서 자르고, 캡션을 품은 블록은 캡션 쪽 부분만 쓴다', () => {
  // 그림 블록이 위쪽 본문 문단까지 덮음(SIX BOUNDARY ELEMENTS 11쪽)
  const st = doc(
    [block('f1', 'figure', [50, 60, 550, 500], null), block('t1', 'text', [50, 80, 550, 250]), block('c1', 'caption', [50, 505, 550, 520])],
    [seg('t1', 'text', long), seg('c1', 'caption', 'Fig. 5. Sound pressure.')],
  )
  assert.deepEqual(figureBox(st, 'c1', 'fig'), { page: 1, box: [46, 252, 554, 524] })
  // 그림 블록 하나가 그림 셋과 가운데 캡션까지 품음(23쪽 Fig. 13~15): 가운데 그림은 위 캡션 아래부터 자기 캡션까지
  const st2 = doc(
    [block('f2', 'figure', [50, 50, 550, 700], null), block('c13', 'caption', [50, 240, 550, 260]), block('c14', 'caption', [50, 440, 550, 460]), block('c15', 'caption', [50, 680, 550, 695])],
    [seg('c13', 'caption', 'Fig. 13. A.'), seg('c14', 'caption', 'Fig. 14. B.'), seg('c15', 'caption', 'Fig. 15. C.')],
  )
  assert.deepEqual(figureBox(st2, 'c14', 'fig'), { page: 1, box: [46, 262, 554, 464] })
})

test('캡션이 그림 옆에 붙은 논문(JASA): 옆의 그림 블록을 잡는다. 나란한 두 표는 쪽 가운데에서 나눈다', () => {
  const st = doc(
    [block('t0', 'text', [306, 400, 558, 580]), block('f1', 'figure', [30, 590, 385, 775], null), block('c1', 'caption', [410, 640, 555, 710])],
    [seg('t0', 'text', long), seg('c1', 'caption', 'FIG. 1. (Color online) Two meshes.')],
  )
  assert.deepEqual(figureBox(st, 'c1', 'fig'), { page: 1, box: [26, 586, 559, 779] })
  // 두 단에 걸친 표 블록 하나에 두 표가 들어감(a479c7 11쪽 Table 2·3)
  const st2 = doc(
    [block('c2', 'caption', [38, 439, 271, 452]), block('c3', 'caption', [307, 439, 538, 452]), block('tb', 'table', [44, 463, 553, 606], null), block('t9', 'text', [38, 620, 290, 700]), block('t8', 'text', [307, 620, 563, 700])],
    [seg('c2', 'caption', 'Table 2 Optimal solutions (α = 0.8).'), seg('c3', 'caption', 'Table 3 Optimal solutions (α = 0.2).'), seg('t9', 'text', long), seg('t8', 'text', long)],
  )
  assert.deepEqual(figureBox(st2, 'c2', 'table'), { page: 1, box: [34, 435, 304, 610] })
  assert.deepEqual(figureBox(st2, 'c3', 'table'), { page: 1, box: [296, 435, 567, 610] })
})

test('캡션이 그림 위인 논문에서 그림을 블록으로 못 잡았으면 다음 캡션까지의 빈 자리를 그림으로', () => {
  const st = doc(
    [block('c1', 'caption', [315, 70, 558, 100]), block('f1', 'figure', [312, 110, 561, 260], null), block('c2', 'caption', [315, 451, 558, 482]), block('c3', 'caption', [315, 640, 509, 647])],
    [seg('c1', 'caption', 'FIGURE 0 Mesh.'), seg('c2', 'caption', 'FIGURE 1 Finite Element model.'), seg('c3', 'caption', 'FIGURE 2 Excitation load case.')],
  )
  assert.deepEqual(figureBox(st, 'c2', 'fig'), { page: 1, box: [311, 447, 562, 640] })
})

test('표 내용이 글·수식 블록으로 잡힌 표는 캡션 아래 짧은 블록들까지, 여백 글자는 다른 쪽에서 잡힌 자리로 빼고', () => {
  const row = (id: string, y: number, nl: number, kind = 'text') => ({ ...block(id, kind, [51, y, 548, y + 10 * nl]), lay: { nl } })
  const st = doc(
    [block('c4', 'caption', [51, 357, 322, 365]), row('r1', 377, 1), row('r2', 388, 1), row('r3', 399, 2), row('f1', 425, 2, 'formula'), row('r4', 450, 1), row('p1', 520, 6), block('t2', 'text', [51, 600, 548, 700])],
    [seg('c4', 'caption', 'TABLE IV. Stochastic frequency transformation steps.'), seg('r1', 'text', 'Step 1: Initial frequency characterization:'), seg('p1', 'text', 'A long paragraph after the table.')],
  )
  assert.deepEqual(figureBox(st, 'c4', 'table'), { page: 1, box: [47, 353, 552, 464] })
  // 쪽 끝까지 잡힌 그림 블록: 다른 쪽의 세로 여백 글자 자리(2.5~17.7pt)는 넣지 않는다
  const st2 = doc(
    [block('f1', 'figure', [0, 100, 480, 300], null), block('c1', 'caption', [50, 305, 480, 320]), block('m2', 'margin', [2.5, 100, 17.7, 500], null, 2)],
    [seg('c1', 'caption', 'Fig. 7. Sound pressure.')],
  )
  assert.deepEqual(figureBox(st2, 'c1', 'fig'), { page: 1, box: [18.7, 96, 484, 324] })
})

test('다시 점검(2026-11-21): 아래 그림까지 덮은 표 블록은 그림 블록 위끝에서 나누고, 머리글 띠의 그림 블록·머리글 줄은 빼고, 그림 블록이 없는 옆 캡션은 옆 빈 자리까지', () => {
  // 표 블록이 Fig. 7 그래프까지 덮음(A Three-Dimensional Ring Model … 18쪽): 표는 그림 블록 위까지, 그림은 그 아래 부분
  const a = doc(
    [block('c3', 'caption', [155, 302, 386, 322]), block('t3', 'table', [118.6, 332, 421.9, 557]), block('f7', 'figure', [57.4, 417.2, 119, 474.9]), block('c7', 'caption', [54.4, 566, 486.3, 585.7]), block('p', 'text', [54, 614, 486, 666])],
    [seg('c3', 'caption', 'Table 3. Mean and distribution of the input variables.'), seg('c7', 'caption', 'Fig. 7. Distributions of out-of-plane natural frequencies.'), seg('p', 'text', 'Meanwhile, the effectiveness of the method is shown here in a long paragraph of text.')],
  )
  assert.deepEqual(figureBox(a, 'c3', 'table'), { page: 1, box: [50, 298, 490, 415.2] })
  assert.deepEqual(figureBox(a, 'c7', 'fig'), { page: 1, box: [50, 407.2, 490.3, 589.7] })
  // 그림으로 잡힌 머리글('38 S. Marburg')은 그림이 아니고, 그림 블록이 머리글까지 감쌌으면 다른 쪽에서 잡힌 머리글 자리 아래부터
  const pages = [1, 2, 3].map(() => ({ w: 544, h: 738 }))
  const heads = [block('h2', 'header', [54, 50, 120, 59], null, 2), block('h3', 'header', [54, 50, 120, 59], null, 3)]
  const body = seg('t', 'text', 'In general, we observe greater error values for the elements of the coarse mesh here.')
  const b = { pages, blocks: [block('g1', 'figure', [53, 50, 120, 59]), block('f1', 'figure', [60, 80, 480, 230], null), block('c1', 'caption', [54, 241, 487, 274]), block('t', 'text', [54, 294, 487, 318]), ...heads],
    segments: [seg('g1', 'figure', '38 S. Marburg'), seg('c1', 'caption', 'Fig. 8. Sound pressure at surface.'), body] } as unknown as Structure
  assert.deepEqual(figureBox(b, 'c1', 'fig'), { page: 1, box: [50, 76, 491, 278] })
  const b2 = { pages, blocks: [block('f1', 'figure', [60, 50, 480, 230], null), block('c1', 'caption', [54, 241, 487, 274]), block('t', 'text', [54, 294, 487, 318]), ...heads],
    segments: [seg('c1', 'caption', 'Fig. 10. Convergence.'), body] } as unknown as Structure
  assert.deepEqual(figureBox(b2, 'c1', 'fig'), { page: 1, box: [50, 60, 491, 278] })
  // 그림 블록이 없는 JASA 옆 캡션(FIG. 4): 캡션 왼쪽의 빈 자리(두 단에 걸친 그림)까지, 위아래 블록에 닿을 때까지
  const c = { pages: [{ w: 612, h: 810 }],
    blocks: [block('h', 'header', [152, 35, 274, 42], null), block('c4', 'caption', [428, 119, 554, 164]), block('hd', 'heading', [51, 230, 158, 239]), block('tl', 'text', [51, 248, 295, 269]), block('tr', 'text', [310, 230, 554, 422])],
    segments: [seg('c4', 'caption', 'FIG. 4. The SPL (a) and energy density level (b) are evaluated.'), seg('hd', 'heading', 'C. Sound pressure data'),
      seg('tl', 'text', 'To assess the performance of the multi-fidelity GP, four cases are investigated.'), seg('tr', 'text', 'LF and HF models. Consequently, we obtain a SNR of 20.85 dB in the SPL analysis here.')] } as unknown as Structure
  assert.deepEqual(figureBox(c, 'c4', 'fig'), { page: 1, box: [47, 43, 558, 229] })
})

const BODY = 'The approximate model technology acts as a proxy for the real physical model to improve the efficiency.'
const sized = (id: string, kind: string, bbox: number[], fs: number, nl: number, seg: string | null = id, page = 2) => ({ ...block(id, kind, bbox, seg, page), lay: { fs, nl } })

test('표 제목 바로 밑에 그림으로 잡힌 표는 그 표: 아래 그림에 붙지 않고, 표도 그림까지 내려가지 않는다', () => {
  // Sparse polynomial chaos … 6쪽: Table 1(그림 블록으로 잡힘) 바로 밑이 Fig. 5
  const st = doc(
    [block('t1', 'caption', [307, 60, 331, 65]), block('t1b', 'caption', [307, 69, 390, 75]), block('f1', 'figure', [306, 85, 558, 111]), block('f5', 'figure', [324, 143, 546, 313]), block('c5', 'caption', [307, 321, 558, 335]), block('p', 'text', [307, 349, 558, 387])],
    [seg('t1', 'caption', 'Table 1'), seg('t1b', 'caption', "2-DOF system's characteristic."), seg('c5', 'caption', 'Fig. 5. Spectrum of the eigenvalues.'), seg('p', 'text', BODY)],
  )
  assert.deepEqual(figureBox(st, 'c5', 'fig')?.box, [303, 139, 562, 339])
  assert.deepEqual(figureBox(st, 't1', 'table')?.box, [302, 56, 562, 115])
  // 표 제목이 없으면 위아래 두 조각은 한 그림 그대로
  const two = doc(st.blocks.filter((b) => b.seg !== 't1' && b.seg !== 't1b'), st.segments)
  assert.deepEqual(figureBox(two, 'c5', 'fig')?.box, [302, 81, 562, 339])
})

test('쪽 위에 뜬 그림의 이름표가 글·제목으로 잡혀도(본문과 글자 크기가 다름) 그림 전체', () => {
  const pages = [1, 2].map(() => ({ w: 544, h: 743 }))
  const head = block('h', 'header', [39, 35, 507, 41], null, 2)
  const cap = (top: number, bottom: number, x0 = 39, x1 = 507) => sized('c', 'caption', [x0, top, x1, bottom], 7.2, 2)
  const below = (top: number) => sized('p', 'text', [39, top, 508, top + 74], 8, 20)
  // Uncertainty optimization … 14쪽 Fig. 9: 신경망 그림의 이름표가 제목·본문, 그림 블록은 맨 아래 조각뿐
  const labels = [
    sized('l1', 'heading', [122, 71, 197, 81], 7.3, 1), sized('l2', 'heading', [61, 96, 197, 106], 7.3, 1), sized('l3', 'text', [52, 121, 492, 156], 7.3, 4),
    sized('l4', 'text', [84, 167, 492, 186], 7.3, 3), sized('l5', 'heading', [86, 296, 364, 306], 7.3, 1),
  ]
  const segs = [seg('l1', 'heading', 'Pressure of the front tire'), seg('l2', 'heading', 'Stiffness of the front bushing'), seg('l3', 'text', BODY), seg('l4', 'text', BODY), seg('l5', 'heading', 'Purelin'), seg('p', 'text', BODY)]
  const nine = { pages, blocks: [head, ...labels, block('f', 'figure', [214, 313, 396, 349], 'f', 2), cap(359, 366, 189, 360), below(419)], segments: [...segs, seg('c', 'caption', 'Fig. 9. Structure of the networks.')] } as unknown as Structure
  assert.deepEqual(figureBox(nine, 'c', 'fig')?.box, [48, 42, 496, 370])
  assert.equal(figureAt(nine, 2, 120, 140)?.seg, 'c') // 글로 잡힌 이름표를 눌러도 그 그림
  assert.equal(figureAt(nine, 2, 120, 450), null) // 진짜 본문은 그대로
  // 같은 논문 16쪽 Fig. 11: 범례가 앞 쪽에서 이어진 본문 문단으로 잡힘
  const eleven = { pages, blocks: [head, block('f', 'figure', [170, 52, 389, 236], 'f', 2), sized('lg', 'text', [97, 405, 471, 474], 9.4, 5, 'p'), cap(493, 509), below(524)], segments: [seg('p', 'text', BODY), seg('c', 'caption', 'Fig. 11. Relative contributions.')] } as unknown as Structure
  assert.deepEqual(figureBox(eleven, 'c', 'fig')?.box, [35, 42, 511, 513])
  assert.equal(figureAt(eleven, 2, 200, 420)?.seg, 'c')
  // 위 글이 본문 크기면 그림 속 글이 아니다
  const prose = { ...eleven, blocks: eleven.blocks.map((b) => (b.id === 'lg' ? sized('lg', 'text', [97, 405, 471, 474], 8, 5, 'p') : b)) } as unknown as Structure
  assert.equal(figureBox(prose, 'c', 'fig'), null)
})

const LONG = 'Body text that is long enough to count as a paragraph of the article, not a label inside a figure.'

test('코드 상자(code)도 그림·표처럼: 캡션 번호대로 자기 상자, 표 캡션 아래의 코드도', () => {
  // A reconstructed melanoma data set … 7쪽: 위는 Fig. 11 코드, 아래는 Fig. 12 화면 갈무리
  const st = doc(
    [block('k11', 'code', [48, 67, 426, 226]), block('c11', 'caption', [45, 233, 428, 257]), block('f12', 'figure', [141, 297, 333, 558]), block('c12', 'caption', [45, 565, 428, 614])],
    [seg('k11', 'code', 'individual.data <- read.csv()'), seg('c11', 'caption', 'Fig. 11. The R object.'), seg('f12', 'figure', ''), seg('c12', 'caption', 'Fig. 12. R output.')],
  )
  assert.deepEqual(figureBox(st, 'c11', 'fig'), { page: 1, box: [41, 63, 432, 261] })
  assert.deepEqual(figureBox(st, 'c12', 'fig'), { page: 1, box: [41, 293, 432, 618] })
  assert.equal(figureAt(st, 1, 200, 150)?.seg, 'c11') // 코드를 눌러도 그 그림
  assert.equal(areaKind(st, { page: 1, x: 60, y: 100 }), 'fig')
  const top = buildXrefIndex(st).get('fig', '11')
  assert.equal(top?.y, 67) // 번역 칸에서 누르면 코드 맨 위로
  assert.equal(top?.view, 'k11')
  // MEG and EEG data analysis with MNE-Python 3쪽 Table 1: 캡션 아래의 코드
  const mne = doc(
    [block('c1', 'caption', [45, 62, 326, 69]), block('k1', 'code', [45, 80, 448, 358]), block('t1', 'text', [45, 390, 292, 409]), block('t2', 'text', [303, 390, 550, 571])],
    [seg('c1', 'caption', 'Table 1 | From raw data to dSPM source estimates.'), seg('k1', 'code', 'import mne'), seg('t1', 'text', LONG), seg('t2', 'text', LONG)],
  )
  assert.deepEqual(figureBox(mne, 'c1', 'table'), { page: 1, box: [41, 58, 452, 362] })
  assert.equal(areaKind(mne, { page: 1, x: 100, y: 100 }), 'table') // 코드 상자의 종류는 가까운 캡션 이름대로
})

test('한 그림이 블록 여럿이면 조각을 함께(아래 단 패널, 나란한 조각), 캡션 반대쪽의 다음 그림·옆 그림의 축 이름은 빼고', () => {
  // A Programmable Dual-RNA–Guided DNA Endonuclease … 5쪽 Fig. 5(사용자 정답 상자): 캡션이 그림 오른쪽에서 아래로 이어지고 패널 D는 아래 단
  const cas9 = doc(
    [
      block('fa', 'figure', [34, 38, 462, 282]),
      block('fd', 'figure', [34, 282, 212, 380]),
      block('c5', 'caption', [467, 43, 558, 281]),
      { ...block('c5b', 'caption', [213, 283, 558, 361]), seg: 'c5' },
      block('t1', 'text', [36, 406, 202, 718]),
      block('t2', 'text', [214, 406, 380, 550]),
    ],
    [seg('c5', 'caption', 'Fig. 5. Cas9 can be programmed using a single engineered RNA molecule.'), seg('t1', 'text', LONG), seg('t2', 'text', LONG)],
  )
  assert.deepEqual(figureBox(cas9, 'c5', 'fig'), { page: 1, box: [30, 34, 562, 384] })
  // 캡션이 좁아 가운데 조각만 같은 단으로 잡히던 그림: 옆 조각까지
  const row = doc(
    [block('p1', 'figure', [50, 58, 247, 122]), block('p2', 'figure', [242, 70, 311, 100]), block('p3', 'figure', [315, 68, 490, 120]), block('cr', 'caption', [227, 134, 317, 140])],
    [seg('cr', 'caption', 'Fig. 5. Inverse substructuring.')],
  )
  assert.deepEqual(figureBox(row, 'cr', 'fig'), { page: 1, box: [46, 54, 494, 144] })
  // 캡션이 그림 아래인 쪽: 캡션 아래(다음 캡션 위)의 조각은 다음 그림의 것
  const book = doc(
    [
      block('a1', 'figure', [76, 68, 234, 212]),
      block('a2', 'figure', [266, 68, 416, 230]),
      block('ca', 'caption', [60, 241, 434, 271]),
      block('b1', 'figure', [71, 306, 136, 480]),
      block('b2', 'figure', [149, 299, 418, 515]),
      block('cb', 'caption', [60, 526, 434, 545]),
    ],
    [seg('ca', 'caption', 'Figure 11.36 Interior noise.'), seg('cb', 'caption', 'Figure 11.37 Vibrational response.')],
  )
  assert.deepEqual(figureBox(book, 'ca', 'fig'), { page: 1, box: [56, 64, 438, 275] })
  assert.deepEqual(figureBox(book, 'cb', 'fig'), { page: 1, box: [56, 295, 438, 549] })
  // 단 사이의 가는 조각(옆 그림의 세로 축 이름)과 그 옆 그림은 더 가까운 쪽의 것
  const cols = doc(
    [block('f4', 'figure', [47, 100, 301, 290]), block('c4', 'caption', [54, 300, 297, 320]), block('ax', 'figure', [309, 150, 313, 250]), block('f5', 'figure', [316, 100, 571, 290]), block('c5', 'caption', [315, 330, 556, 350])],
    [seg('c4', 'caption', 'FIGURE 4 Response admittance.'), seg('c5', 'caption', 'FIGURE 5 Average error.')],
  )
  assert.deepEqual(figureBox(cols, 'c4', 'fig'), { page: 1, box: [43, 96, 305, 324] })
})

test('식 여백 5pt: 옆 블록에 닿으면 거기서 멈춘다(옆 글줄이 딸려 오지 않게)', () => {
  const st = doc(
    [block('t0', 'text', [50, 40, 550, 98]), block('e', 'formula', [100, 100, 400, 130]), block('n', 'text', [402, 105, 550, 125]), block('t1', 'text', [50, 140, 550, 200])],
    [seg('t0', 'text', LONG), seg('e', 'formula', 'x = y (1)'), seg('n', 'text', LONG), seg('t1', 'text', LONG)],
  )
  // 왼쪽은 비어 5pt, 위는 윗글 아래끝(98), 오른쪽은 옆 글 왼끝(402), 아래는 5pt
  assert.deepEqual(padBox(st, 1, [100, 100, 400, 130], EQ_PAD), [95, 98, 402, 135])
  assert.deepEqual(equationBox(st, { page: 1, x: null, y: 100 }, undefined, [], 'e')?.box, [95, 98, 402, 135])
  assert.deepEqual(figureAt(st, 1, 200, 115)?.box, [95, 98, 402, 135])
})
