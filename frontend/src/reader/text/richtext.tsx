import { Fragment, type CSSProperties, type ReactNode } from 'react'
import { composeAccents } from './accents'
import { bareCount, fitPieces, mathAdjacency, mathBoxStyle, mathContents, type MathIndex, type MathOcc, type MathRef } from './mathimg'
import { groupWords, nodeToPlain, parseRich, skipWord, type Node, loneOperator } from './words'
import { groupCites, linkParts, supCite, type RefPart, type XrefIndex } from '../xref'

// 분석기/번역 결과의 작은 마크업(<m>수식</m>, <sup>, <sub>)만 해석하고 나머지는 글자로 보여 준다(마크업 읽기는 words.ts).

/** 수식 조각을 원문 그림으로 바꿔 보여 줄 때 쓰는 정보 */
export type MathCtx = { index: MathIndex; src: (ref: MathRef) => string | null; lh?: number }
type MathPass = { occ: MathOcc[]; cursor: number; bare: (MathRef | null)[] | null; bcursor: number; src: (ref: MathRef) => string | null; lh?: number }
/** 본문 속 상호 참조(Fig. 3, Eq. (5) …)를 누를 수 있게. self: 이 문단(자기 자신을 가리키는 번호는 링크로 만들지 않는다) */
export type RefCtx = { index: XrefIndex; self?: string }

function textWithRefs(text: string, key: number | string, refs?: RefCtx | null, sup: boolean | 'cite' = false): ReactNode {
  if (!refs || !text) return <Fragment key={key}>{text}</Fragment>
  const parts = linkParts(text, sup)
  if (parts.length === 1 && typeof parts[0] === 'string') return <Fragment key={key}>{text}</Fragment>
  const linkable = (p: string | RefPart): boolean => {
    if (typeof p === 'string') return false
    const t = refs.index.get(p.type, p.key)
    return !!t && t.seg !== refs.self
  }
  const one = (p: string | RefPart, i: number) =>
    typeof p !== 'string' && linkable(p) ? (
      <span key={i} className="xref" data-xt={p.type} data-xk={p.key}>
        {p.text}
      </span>
    ) : (
      <Fragment key={i}>{typeof p === 'string' ? p : p.text}</Fragment>
    )
  return (
    <Fragment key={key}>
      {groupCites(parts).map((p, i) => {
        if (typeof p === 'string' || !('group' in p)) return one(p, i)
        if (!p.group.some(linkable)) return <Fragment key={i}>{p.group.map(one)}</Fragment>
        // 인용 묶음 '20, 21'은 한 덩어리 링크로(마우스를 올리면 묶음 전체가 칠해진다)
        return (
          <span key={i} className="xref-group">
            {p.group.map(one)}
          </span>
        )
      })}
    </Fragment>
  )
}

function mathImg(r: MathRef, key: number, src: string | null, text: string, hidden = false, lh?: number) {
  return (
    <span key={key} className="mxw" style={hidden ? { width: 0 } : (mathBoxStyle(r, lh) as CSSProperties)}>
      {src && !hidden ? <img src={src} alt="" loading="lazy" decoding="async" draggable={false} /> : null}
      {text ? <span className="mxt">{text}</span> : null}
    </span>
  )
}

/** prev: 바로 앞 글(위첨자 숫자가 인용인지 볼 때) */
function render(n: Node | string, key: number, math?: MathPass, inM = false, refs?: RefCtx | null, sup: boolean | 'cite' = false, prev = ''): ReactNode {
  if (typeof n === 'string') {
    // 수식 밖의 □: 원문의 같은 순서 □ 그림으로
    if (math?.bare && !inM && n.includes('□')) {
      const out: ReactNode[] = []
      n.split('□').forEach((piece, i) => {
        if (i > 0) {
          const r = math.bare![math.bcursor++]
          out.push(r ? mathImg(r, i * 2, r.absorbed ? null : math.src(r), '□', !!r.absorbed, math.lh) : '□')
        }
        if (piece) out.push(textWithRefs(piece, i * 2 + 1, refs))
      })
      return <Fragment key={key}>{out}</Fragment>
    }
    return inM ? <Fragment key={key}>{n}</Fragment> : textWithRefs(n, key, refs, sup)
  }
  if (n.tag === 'w' && math && n.ref && loneOperator(nodeToPlain(n))) {
    skipWord(math, n)
    return <Fragment key={key}>{nodeToPlain(n)}</Fragment>
  }
  if (n.tag === 'w' && math && n.ref) {
    skipWord(math, n)
    return mathImg(n.ref, key, math.src(n.ref), nodeToPlain(n), false, math.lh)
  }
  if (n.tag === 'm' && math) {
    const o = math.occ[math.cursor++]
    if (o && !loneOperator(nodeToPlain(n))) {
      const text = nodeToPlain(n)
      return (
        <Fragment key={key}>
          {o.refs.map((r, i) => mathImg(r, i, o.hide[i] ? null : math.src(r), i === 0 ? text : '', o.hide[i], math.lh))}
        </Fragment>
      )
    }
  }
  if (n.tag === 'ss') {
    // 위아래로 쌓인 첨자: 위첨자를 위에, 아래첨자를 아래에(words.stackScripts)
    const kids2 = [...n.children].sort((x) => (typeof x !== 'string' && x.tag === 'sup' ? -1 : 1))
    return (
      <span key={key} className="ss">
        {kids2.map((c, i) => render(c, i, math, inM, refs, false))}
      </span>
    )
  }
  const supMode = n.tag === 'sup' ? (supCite(refs?.index, prev, refs?.self) ? 'cite' : true) : false
  const before = (i: number) => (i ? ((c) => (typeof c === 'string' ? c : nodeToPlain(c)))(n.children[i - 1]) : prev)
  // 한두 글자 기호 바로 뒤의 위첨자 '(1)'은 인용 번호가 아니라 첨자다('X⁽¹⁾', 'SS⁽¹⁾'). overlay.appendText와 같은 규칙
  const kidRefs = supMode === true && /(^|[^A-Za-z])[A-Za-z]{1,2}$/.test(prev) ? null : refs
  const kids = n.children.map((c, i) => render(c, i, math, inM || n.tag === 'm', kidRefs, supMode, before(i)))
  switch (n.tag) {
    case 'm':
      return (
        <span key={key} className="mx">
          {kids}
        </span>
      )
    case 'sup':
      return <sup key={key}>{kids}</sup>
    case 'sub':
      return <sub key={key}>{kids}</sub>
    case 'g':
      return (
        <span key={key} className="mxg">
          {kids}
        </span>
      )
    default:
      return <Fragment key={key}>{kids}</Fragment>
  }
}

export function RichText({ text, math, refs }: { text: string; math?: MathCtx | null; refs?: RefCtx | null }) {
  if (!text) return null
  const composed = math ? math.index.fit(composeAccents(text)) : fitPieces(composeAccents(text), () => false, [], null)
  const bare = math?.index.bare && bareCount(composed) === math.index.bare.length ? math.index.bare : null
  const pass = math ? { occ: math.index.assign(mathContents(composed), mathAdjacency(composed)), cursor: 0, bare, bcursor: 0, src: math.src, lh: math.lh } : undefined
  return <>{render(groupWords(parseRich(composed), math?.index.words), 0, pass, false, refs)}</>
}
