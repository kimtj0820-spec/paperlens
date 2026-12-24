// 예전 번역의 한국어 참조 표기를 원문 표기로 되돌리기(src/reader/xref.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildXrefIndex, groupCites, linkParts, restoreRefs, splitRefs, supCite, type RefPart } from '../src/reader/xref.ts'

test('다른 종류의 참조 사이 이음말은 앞 참조에 붙이지 않는다', () => {
  const src = 'The natural frequencies of the problem and errors are shown in Fig. 18 and Table 5.'
  assert.equal(restoreRefs('고유진동수와 오차는 그림 18과 표 5에 나타내었다.', src), '고유진동수와 오차는 Fig. 18과 Table 5에 나타내었다.')
})

test('같은 묶음의 번호는 원문 표기 그대로 되돌린다', () => {
  assert.equal(restoreRefs('그림 3과 4에서 볼 수 있다', 'as seen in Figs. 3 and 4.'), 'Figs. 3 and 4에서 볼 수 있다')
  assert.equal(restoreRefs('그림 3과 그림 4를 보라', 'see Fig. 3 and Fig. 4.'), 'Figs. 3 and 4를 보라') // 한국어 쪽이 한 묶음이면 복수형으로
  assert.equal(restoreRefs('식 (2)와 (3)으로부터', 'from Eqs. (2) and (3):'), 'Eqs. (2) and (3)으로부터')
  // 괄호 없는 점 번호(교재 'Equation 3.55')
  assert.equal(restoreRefs('식 3.2와 3.56으로부터 속도는', 'From Equations 3.2 and 3.56, the velocity is,'), 'Equations 3.2 and 3.56으로부터 속도는')
  assert.equal(restoreRefs('식 3.55의 해는', 'Equation 3.55 has the solution'), 'Equation 3.55의 해는')
  assert.equal(restoreRefs('식 2개를 빼면', 'subtracting Equation 2'), '식 2개를 빼면')
})

test('번호만 있는 캡션보다 설명이 붙은 캡션을 그림 자리로 삼는다(자기 번호가 링크로 보이지 않게)', () => {
  const b = (id: string, y: number, kind: string, seg: string) => ({ id, page: 1, bbox: [50, y, 300, y + 10], kind, seg })
  const structure = {
    pages: [{ w: 600, h: 800 }],
    blocks: [b('b1', 100, 'caption', 's1'), b('b2', 120, 'figure', ''), b('b3', 400, 'caption', 's3')],
    segments: [
      { id: 's1', kind: 'caption', page: 1, blocks: ['b1'], text: 'Fig. A.24.' },
      { id: 's3', kind: 'caption', page: 1, blocks: ['b3'], text: 'Fig. A.24. Mean and standard deviation of the FRF' },
    ],
  }
  assert.equal(buildXrefIndex(structure as any).get('fig', 'A.24')?.seg, 's3')
  // 설명 캡션이 없으면 번호만 있는 캡션이라도 쓴다
  structure.segments.pop()
  assert.equal(buildXrefIndex(structure as any).get('fig', 'A.24')?.seg, 's1')
})

// 링크가 될 식 참조만 뽑는다(번호 키)
const eqKeys = (text: string, bare = true) => splitRefs(text, bare).filter((p): p is RefPart => typeof p !== 'string' && p.type === 'eq').map((p) => p.key)

test('앞말 없이 괄호 번호만 쓴 식 참조: 한국어는 조사·참조가 바로 붙을 때', () => {
  assert.deepEqual(eqKeys('위의 두 표기 (16)과 (18)을 대입한다'), ['16', '18'])
  assert.deepEqual(eqKeys('방정식 문제 (1)-(2)에 대한 해'), ['1', '2'])
  assert.deepEqual(eqKeys('구해야 하기 때문이며((22) 참조), 이는'), ['22'])
  assert.deepEqual(eqKeys('순문제 (2.1)–(2.2)의 해'), ['2.1', '2.2'])
  // 목록 번호(뒤에 빈칸)와 함수 꼴 f(1)은 아니다
  assert.deepEqual(eqKeys('(1) Figs. 3은 결과를, (2) ISM과 FE는'), [])
  assert.deepEqual(eqKeys('값 f(1)과 x(2)를 비교'), [])
})

test('앞말 없이 괄호 번호만 쓴 식 참조: 영어는 바로 앞에 낱말이 있을 때(관사가 이어지는 목록은 아님)', () => {
  assert.deepEqual(eqKeys('the boundary condition (2) is used'), ['2'])
  assert.deepEqual(eqKeys('In (23), the mean and'), ['23'])
  assert.deepEqual(eqKeys('defined by (1)-(2) we multiply'), ['1', '2'])
  assert.deepEqual(eqKeys('as follows: (1) the model and (2) the solver'), [])
  assert.deepEqual(eqKeys('we consider (1) the model'), [])
  assert.deepEqual(eqKeys(' (3) where M is'), []) // 수식 바로 뒤의 자기 번호
})

test('괄호 하나 안의 범위·또는·띄어 쓴 한국어 낱말 사이의 식 번호(Concepts for Frequency Sweeps 3쪽)', () => {
  assert.deepEqual(eqKeys('본 논문은 Eqs. (7–9)를 풀거나 Eq. (1)을 (3) 또는 (6)과 결합하여'), ['7', '9', '1', '3', '6'])
  assert.deepEqual(eqKeys('While (7–9) consider a full'), ['7', '9'])
  assert.deepEqual(eqKeys('구조가 진공 중에서 진동하여 (1) 유체의 경계조건을'), ['1'])
  assert.deepEqual(eqKeys('Eq. 6 shows'), ['6']) // 괄호 없는 번호
  // 문단에 앞뒤 번호가 함께 있으면 목록(가운데에 다른 참조가 끼어도)
  assert.deepEqual(eqKeys('(1) Section 4.4에서 정의된 approach와 (2) 질량 연산자의 approach'), [])
  // 글자 그대로 이어 붙는다
  assert.equal(splitRefs('Eqs. (7–9)를', true).map((p) => (typeof p === 'string' ? p : p.text)).join(''), 'Eqs. (7–9)를')
})

test('한국어 식·독일어 Gl. 표기도 식 참조. 원문 표기 되돌리기에는 괄호 번호만 쓴 것을 넣지 않는다', () => {
  assert.deepEqual(eqKeys('식 (2)와 (3)으로부터', false), ['2', '3'])
  assert.deepEqual(eqKeys('방정식 (4)를 풀면', false), [])
  assert.deepEqual(eqKeys('방정식 (4)를 풀면'), ['4'])
  assert.deepEqual(eqKeys('식 2개를 세운다'), [])
  assert.deepEqual(eqKeys('nach Gl. (5) und Gln. (6) und (7)', false), ['5', '6', '7'])
  assert.deepEqual(eqKeys('the boundary condition (2) is used', false), [])
})

test('식 번호가 수식 조각 안에 붙어 들어온 식도 찾는다(앞뒤가 띄어진 번호만)', () => {
  const structure = {
    pages: [{ w: 600, h: 800 }],
    blocks: [{ id: 'b1', page: 1, bbox: [50, 100, 500, 120], kind: 'formula', seg: 's1' }],
    segments: [{ id: 's1', kind: 'formula', page: 1, blocks: ['b1'], text: '<m>X(ω) = ΦQ(ω) (1)</m> <m>y = x(2)</m>' }],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('eq', '1')?.seg, 's1')
  assert.equal(idx.get('eq', '2'), null) // 함수 꼴 x(2)는 식 번호가 아니다
})

test('참고문헌 목록: 같은 번호는 문서 끝의 목록을 쓴다', () => {
  const b = (id: string, y: number) => ({ id, page: 1, bbox: [50, y, 500, y + 10], kind: 'reference', seg: id })
  const structure = {
    pages: [{ w: 600, h: 800 }],
    blocks: [b('s1', 100), b('s2', 600), b('s3', 620)],
    segments: [
      { id: 's1', kind: 'reference', page: 1, blocks: ['s1'], text: '(1) 기존 방식은 사용하지 않는다' },
      { id: 's2', kind: 'reference', page: 1, blocks: ['s2'], text: '(1) Islam, R., 2014, …' },
      { id: 's3', kind: 'reference', page: 1, blocks: ['s3'], text: '[2] Craig RR, …' },
    ],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('ref', '1')?.seg, 's2')
  assert.equal(idx.get('ref', '2')?.seg, 's3')
})

test('참고문헌 항목 여럿이 한 문단으로 묶여 뽑혀도 뒤 항목 번호를 찾는다(바로 다음 번호만, 자리는 글자 비율로)', () => {
  const structure = {
    pages: [{ w: 600, h: 800 }],
    blocks: [{ id: 'b1', page: 1, bbox: [40, 100, 500, 200], kind: 'reference', seg: 's1' }],
    segments: [{ id: 's1', kind: 'reference', page: 1, blocks: ['b1'], text: '[27] R.R. Craig, Substructure Coupling, NASA (1977). [28] P. Nachtergaele, see also [12] here. [29] J. Herrmann, M. Maess.' }],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('ref', '27')?.y, 100)
  assert.equal(idx.get('ref', '28')?.seg, 's1')
  assert.ok(idx.get('ref', '28')!.y > 130 && idx.get('ref', '29')!.y > idx.get('ref', '28')!.y)
  assert.equal(idx.get('ref', '12'), null) // 항목 안에서 다른 항목을 가리키는 번호는 아니다
  // 두 단이 섞여 순서가 엉킨 목록: 번호 뒤에 저자 이름이 오면 받는다. '1. …' 목록은 바로 다음 번호만('21. Springer'는 아니다)
  structure.segments[0].text = '[8] A. Laghrouche, Some aspects of the pufem [40] M. Mahmood, Implementation [9] C. Silva, Uncertainty.'
  assert.deepEqual(['40', '9'].map((k) => buildXrefIndex(structure as any).get('ref', k)?.seg), ['s1', 's1'])
  structure.segments[0].text = '3. Smith, J. Methods, vol. 21. Springer, 2015, 88, 30–52. [CrossRef] 4. Wang, C.; Qiu, Z. Interval.'
  const idx2 = buildXrefIndex(structure as any)
  assert.equal(idx2.get('ref', '4')?.seg, 's1')
  assert.equal(idx2.get('ref', '21'), null)
})

test("'References' 제목이 읽히지 않아 각주·목록으로 분류된 참고문헌 목록도 쓴다(끝쪽의 '[3] Liu X, …' 문단이 셋 넘을 때)", () => {
  const b = (id: string, page: number, y: number, kind: string) => ({ id, page, bbox: [40, y, 550, y + 20], kind, seg: id })
  const seg = (id: string, page: number, kind: string, text: string) => ({ id, kind, page, blocks: [id], text })
  const structure = {
    pages: Array(5).fill({ w: 600, h: 800 }),
    blocks: [b('s1', 1, 100, 'footnote'), b('s2', 1, 200, 'list'), b('s3', 4, 640, 'footnote'), b('s4', 4, 700, 'footnote'), b('s5', 5, 50, 'list'), b('s6', 5, 80, 'list')],
    segments: [
      seg('s1', 1, 'footnote', '[9] Note on page one, not a reference list.'), // 앞쪽의 떨어진 각주는 아니다
      seg('s2', 1, 'list', '(1) first step of the method [12] Smith'),
      seg('s3', 4, 'footnote', 'Data availability [2] El Khatiri W, Cherif R. Experimental study.'),
      seg('s4', 4, 'footnote', '[1] Liu Z, Gao D. Numerical framework.'),
      seg('s5', 5, 'list', '[3] Liu X, Thompson D. Measurement.'),
      seg('s6', 5, 'list', '[4] Van der Seijs MV. General framework.'),
    ],
  }
  const idx = buildXrefIndex(structure as any)
  assert.deepEqual(['1', '2', '3', '4'].map((k) => idx.get('ref', k)?.seg), ['s4', 's3', 's5', 's6'])
  assert.equal(idx.get('ref', '9'), null)
  assert.equal(idx.get('ref', '12'), null)
})

test('참고문헌 번호: 대괄호와 괄호 위첨자. 구간·괄호 없는 위첨자·본문 괄호는 아니다', () => {
  const refKeys = (text: string, sup = false) => linkParts(text, sup).filter((p): p is RefPart => typeof p !== 'string' && p.type === 'ref').map((p) => p.key)
  assert.deepEqual(refKeys('as shown in [3] and [1, 4–6].'), ['3', '1', '4', '6'])
  assert.deepEqual(refKeys('the interval [0, 1] and [10]'), ['10'])
  assert.deepEqual(refKeys('(1~3)', true), ['1', '3'])
  assert.deepEqual(refKeys('2', true), []) // m² 같은 거듭제곱
  assert.deepEqual(refKeys('연구(10)에서'), []) // 위첨자가 아니면 참고문헌으로 보지 않는다
  assert.deepEqual(eqKeys('연구 (10)에서'), ['10']) // 식 참조는 그대로
})

test('인용 묶음은 첫 번호부터 끝 번호까지(사이 쉼표·물결 포함) 한 덩어리로, 괄호와 번호 하나짜리는 그대로', () => {
  const show = (t: string, sup = false) =>
    groupCites(linkParts(t, sup)).map((p) => (typeof p === 'string' ? p : 'group' in p ? '{' + p.group.map((q) => (typeof q === 'string' ? q : q.key)).join('') + '}' : '<' + p.key + '>'))
  assert.deepEqual(show('결과 [20, 21] 와 [3].'), ['결과 ', '[', '{20, 21}', ']', ' 와 ', '[', '<3>', ']', '.'])
  assert.deepEqual(show('see [2–5]'), ['see ', '[', '{2–5}', ']'])
  assert.deepEqual(show('(1~3)', true), ['(', '{1~3}', ')'])
})

test('저자·연도 인용은 첫 저자의 성과 연도로 참고문헌 목록에 잇는다(번역의 등·과도)', () => {
  const keys = (t: string) => linkParts(t).filter((p): p is RefPart => typeof p !== 'string' && p.type === 'ref').map((p) => p.key)
  assert.deepEqual(keys('is written as (Ohayon and Soize, 1998; Pierce, 1989; Lighthill, 1978)'), ['ohayon1998', 'ohayon1998', 'pierce1989', 'pierce1989', 'lighthill1978', 'lighthill1978'])
  assert.deepEqual([...new Set(keys('Durand et al. (2004, 2005b) and Géradin and Rixen (1994)'))], ['durand2004', 'durand2005b', 'geradin1994'])
  assert.deepEqual([...new Set(keys('Durand 등(2005a)은 Ohayon과 Soize, 1998을 따랐다'))], ['durand2005a', 'ohayon1998'])
  // 번호 참조·식 번호는 그대로
  assert.deepEqual(linkParts('see [3] and Eq. (5)').filter((p) => typeof p !== 'string').map((p) => (p as RefPart).type), ['ref', 'eq'])
  const block = (id: string, y: number) => ({ id, page: 14, bbox: [40, y, 290, y + 10], kind: 'reference', seg: id })
  const structure = {
    pages: [],
    blocks: [block('r1', 100), block('r2', 120), block('r3', 140), block('r4', 160)],
    segments: [
      { id: 'r1', kind: 'reference', page: 14, blocks: ['r1'], text: 'Soize, C. (2005a). “A comprehensive overview,” Comput. Methods 194, 1333–1366.' },
      { id: 'r2', kind: 'reference', page: 14, blocks: ['r2'], text: 'Adams, R., Townsend, S., Soe, S., 2022. Finite element-based optimisation.' },
      { id: 'r3', kind: 'reference', page: 14, blocks: ['r3'], text: 'Géradin, M., and Rixen, D. (1994). Mechanical Vibrations.' },
      { id: 'r4', kind: 'reference', page: 14, blocks: ['r4'], text: 'LeBot, A. (2002). “Energy transfer,” J. Sound Vib. 250. Van den Nieuwenhof, B., and Coyette, J. P. (2003). “Modal approaches.” Comput. 39, 1–10.' },
    ],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('ref', 'soize2005a')?.seg, 'r1')
  assert.equal(idx.get('ref', 'adams2022')?.seg, 'r2')
  assert.equal(idx.get('ref', 'geradin1994')?.seg, 'r3')
  // 한 문단에 붙은 뒤 항목, 두 낱말 성('Le Bot', 'van den Nieuwenhof')
  assert.equal(idx.get('ref', 'lebot2002')?.seg, 'r4')
  assert.equal(idx.get('ref', 'nieuwenhof2003')?.seg, 'r4')
  const keys2 = linkParts('(Le Bot; 2002) and van den Nieuwenhof and Coyette (2003), von Wysocki et al. (2021), (Dadras Eslamlou and Huang, 2022)').filter((p) => typeof p !== 'string').map((p) => (p as RefPart).key)
  assert.deepEqual([...new Set(keys2)], ['lebot2002', 'nieuwenhof2003', 'wysocki2021', 'eslamlou2022'])
})

test('위첨자 번호 참고문헌 목록(Concepts for Frequency Sweeps): 색인, 문단 안에 붙은 항목, 괄호 없는 위첨자 인용', () => {
  const blk = (id: string, y: number) => ({ id, page: 12, bbox: [50, y, 300, y + 20], kind: 'reference', seg: id })
  const seg = (id: string, kind: string, text: string) => ({ id, kind, page: 12, blocks: [id], text })
  const structure = {
    pages: [],
    blocks: ['a', 'b', 'c', 'd', 'e'].map((id, i) => blk(id, 100 + 30 * i)),
    segments: [
      seg('a', 'reference', '<sup>1</sup> Marburg, S. Developments in optimization. 2002.'),
      seg('b', 'reference', '<sup>2</sup> Koopmann, G. H. Designing Quiet Structures. 1997.'),
      seg('c', 'reference', 'Fluid Mechanics, 664, 238–264, 2010. <sup>3</sup> Araujo, J. C. Title. 2017.'),
      seg('d', 'text', 'Zhen Li,<sup>1</sup> and others'),
      seg('e', 'authors', 'Zhen Li,<sup>1</sup> Bilong Liu,<sup>2</sup>'),
    ],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('ref', '1')?.seg, 'a')
  assert.equal(idx.get('ref', '3')?.seg, 'c') // 앞 항목 끝과 붙은 문단 안의 항목
  assert.ok(supCite(idx, 'formulated as follows.', 'd'))
  assert.ok(supCite(idx, 'Koopmann and Fahnline', 'd'))
  assert.ok(supCite(idx, '저자의 리뷰 논문', 'd'))
  assert.ok(supCite(idx, 'formulation of', 'd'))
  assert.ok(supCite(idx, '', 'd')) // 문단 맨 앞('¹⁹⁹에서 제안된 …')
  assert.ok(!supCite(idx, 'will require 10', 'd')) // 거듭제곱
  assert.ok(!supCite(idx, 'kg/m', 'd')) // 단위
  assert.ok(!supCite(idx, 'Zhen Li,', 'e')) // 저자 소속 번호
  assert.deepEqual(linkParts('47,48', 'cite').filter((p) => typeof p !== 'string').map((p) => (p as RefPart).key), ['47', '48'])
  assert.deepEqual(linkParts('4', true), ['4']) // 'cite'가 아니면 괄호 없는 숫자는 첨자
  // 위첨자 번호 목록이 아닌 논문은 위첨자 숫자를 인용으로 보지 않는다
  assert.ok(!supCite(buildXrefIndex({ pages: [], blocks: [], segments: [] } as any), 'as follows.'))
})

test('식 번호 범위는 한 덩어리 링크로 칠한다(Eqs. (7–9), (13)–(16)). 와·또는으로 이은 번호는 따로', () => {
  const groups = (s: string) => groupCites(linkParts(s)).filter((p) => typeof p !== 'string' && 'group' in p).length
  assert.equal(groups('Eqs. (7–9)를 풀거나'), 1)
  assert.equal(groups('Eqs. (13)–(16) give'), 1)
  assert.equal(groups('Eq. (1)을 (3) 또는 (6)과'), 0)
})

test('낱말로 쓴 참고문헌 번호: Ref. 94, Refs. 93 and 94, 번역의 문헌 94도. 수를 세는 문헌 5편은 아님', () => {
  const refs = (s: string) => linkParts(s).filter((p): p is RefPart => typeof p !== 'string' && p.type === 'ref').map((p) => p.key)
  assert.deepEqual(refs('이에 대해서는 문헌 94도 참조하라. 문헌 93에 따르면'), ['94', '93'])
  assert.deepEqual(refs('see Ref. 94 and Refs. 93 and 95'), ['94', '93', '95'])
  assert.deepEqual(refs('참고문헌 12, 13을 보라'), ['12', '13'])
  assert.deepEqual(refs('관련 문헌 5편을 비교했다'), [])
  assert.deepEqual(refs('선행문헌 3'), [])
})

test("'Fig. 2.1'·'Fig. 2.2'로만 나뉜 그림: 'Fig. 2'는 첫 조각으로, 따로 있는 'Fig. 1'은 그대로", () => {
  const b = (id: string, y: number) => ({ id, page: 1, bbox: [50, y, 300, y + 10], kind: 'caption', seg: 's' + id })
  const structure = {
    pages: [{ w: 600, h: 800 }],
    blocks: [b('1', 100), b('2', 200), b('3', 300), b('4', 400)],
    segments: [
      { id: 's1', kind: 'caption', page: 1, blocks: ['1'], text: 'Fig. 1. Example 1: beam.' },
      { id: 's2', kind: 'caption', page: 1, blocks: ['2'], text: 'Fig. 2.1. Mean value of H.' },
      { id: 's3', kind: 'caption', page: 1, blocks: ['3'], text: 'Fig. 2.2. Standard deviation of H.' },
      { id: 's4', kind: 'caption', page: 1, blocks: ['4'], text: 'Fig. 1.1. Detail.' },
    ],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('fig', '2')?.seg, 's2')
  assert.equal(idx.get('fig', '2.2')?.seg, 's3')
  assert.equal(idx.get('fig', '1')?.seg, 's1')
})

test("번역이 대괄호 안에 '참조'를 넣은 인용도 번호마다 링크", () => {
  const refs = (t: string) => linkParts(t).filter((p): p is RefPart => typeof p !== 'string').map((p) => p.type + p.key)
  assert.deepEqual(refs('고속 해법([20 참조])과 방법 [48,49 참조]'), ['ref20', 'ref48', 'ref49'])
})

test('원문이 한국어인 논문은 참조 표기를 되돌리지 않는다', () => {
  assert.equal(restoreRefs('식 (3)과 식 (4)를 대입하면', '식 (3)과 식 (4)를 대입하면'), '식 (3)과 식 (4)를 대입하면')
})

test("문단 첫머리에 이어 쓴 절 제목('2.3.1. Methodology …')도 Section 링크 자리. 제목 문단이 먼저, 한 단계 목록 번호는 아님", () => {
  const b = (id: string, y: number) => ({ id, page: 1, bbox: [50, y, 300, y + 10], kind: 'text', seg: 's' + id })
  const structure = {
    pages: [{ w: 600, h: 800 }],
    blocks: [b('1', 100), b('2', 200), b('3', 300), b('4', 400), b('5', 500)],
    segments: [
      { id: 's1', kind: 'text', page: 1, blocks: ['1'], text: '2.3.1. Methodology for the construction. This section …' },
      { id: 's5', kind: 'text', page: 1, blocks: ['5'], text: '2.3.2 Ensemble of random matrices. This ensemble …' }, // 번호 뒤 마침표가 없어도(목차 규칙과 같게)
      { id: 's2', kind: 'text', page: 1, blocks: ['2'], text: '2.4. A list item that comes first' },
      { id: 's3', kind: 'heading', page: 1, blocks: ['3'], text: '2.4. Results' },
      { id: 's4', kind: 'text', page: 1, blocks: ['4'], text: '3. The third step is …' },
    ],
  }
  const idx = buildXrefIndex(structure as any)
  assert.equal(idx.get('sec', '2.3.1')?.seg, 's1')
  assert.equal(idx.get('sec', '2.3.2')?.seg, 's5')
  assert.equal(idx.get('sec', '2.4')?.seg, 's3')
  assert.equal(idx.get('sec', '3'), null)
})

test("교재의 괄호 없는 점 번호 식 참조('Equation 3.8', 'Equations 5.1 and 5.2')는 그 번호로. 'Eq. (5) and 10 samples'의 10은 아님", () => {
  const eqKeys = (t: string) => linkParts(t).filter((p): p is RefPart => typeof p !== 'string' && p.type === 'eq').map((p) => p.key)
  assert.deepEqual(eqKeys('as given in Equation 3.8, the'), ['3.8'])
  assert.deepEqual(eqKeys('Equations 5.1 and 5.2 give'), ['5.1', '5.2'])
  assert.deepEqual(eqKeys('Eq. (5) and 10 samples'), ['5'])
})

test('한국어가 아닌 번역은 참조 표기를 그대로 둔다', () => {
  assert.equal(restoreRefs('Figure 3 and Table 2 show the result.', 'Fig. 3 and Table 2 show the result.', 'en'), 'Figure 3 and Table 2 show the result.')
  assert.equal(restoreRefs('그림 3에서 볼 수 있다', 'as seen in Fig. 3.', 'en'), '그림 3에서 볼 수 있다')
})
