// 여러 논문 대화의 근거 칩(src/shared/markdown.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cutAnswer, hidePartialMarker, renderAnswer, splitCut, type MultiLookup } from '../src/shared/markdown.ts'

const pages: Record<string, number> = { '1:s3': 2, '1:s4': 2, '1:s9': 5, '2:s1': 7 }
const lookup: MultiLookup = (n, seg) => {
  const page = pages[`${n}:${seg}`]
  if (!page) return null
  return { page, text: `문단 ${seg}`, title: `논문 ${n}`, href: n === 2 ? null : `#/paper/abc/${seg}`, who: n === 1 ? 'Cram 2023b' : 'Kim 2019' }
}

test('[[P1:s3,s9]]는 짧은 이름 + 쪽 칩 하나로(쪽마다 링크), 같은 쪽은 한 번만', () => {
  const html = renderAnswer('비교한다 [[P1:s3,s4,s9]].', [], undefined, lookup)
  assert.equal((html.match(/class="mc-ct"/g) || []).length, 1)
  assert.equal((html.match(/class="mc-ct-p"/g) || []).length, 2)
  assert.match(html, /<span class="mc-ct-who">Cram 2023b<\/span><a class="mc-ct-p" href="#\/paper\/abc\/s3" [^>]*>p\.2<\/a><span class="mc-ct-sep">,<\/span><a class="mc-ct-p" href="#\/paper\/abc\/s9"[^>]*>5<\/a>/)
})

test('이어 붙은 같은 논문의 근거는 한 칩으로 합치고 쪽은 작은 것부터', () => {
  const html = renderAnswer('값이다 [[P1:s9]][[P1:s3]] 그리고', [], undefined, lookup)
  assert.equal((html.match(/class="mc-ct"/g) || []).length, 1)
  assert.match(html, />p\.2<\/a><span class="mc-ct-sep">,<\/span><a[^>]*>5<\/a><\/span> 그리고/)
})

test('쓰는 중의 덜 고친 형식([[P1:s3, P2:s1]])도 논문마다 칩으로. 지운 논문은 링크 없이', () => {
  const html = renderAnswer('둘 다 [[ P1:s3 , P2:s1 ]]', [], undefined, lookup)
  assert.match(html, /<a class="mc-ct-p"[^>]*>p\.2<\/a><\/span> <span class="mc-ct" title="P2 · 논문 2"><span class="mc-ct-who">Kim 2019<\/span><span class="mc-ct-p gone"[^>]*>p\.7<\/span>/)
})

test('쪽을 모르는 근거와 lookup이 없을 때는 칩을 만들지 않는다', () => {
  assert.doesNotMatch(renderAnswer('없음 [[P3:s1]]', [], undefined, lookup), /mc-ct/)
  assert.doesNotMatch(renderAnswer('없음 [[P1:s3]]'), /mc-ct|P1/)
})

test('여러 논문 대화의 답은 한 줄 바꿈을 지키고, 굵은 글만 있는 줄은 작은 제목으로(다른 답은 그대로)', () => {
  const src = '**P6. 방법**\n첫 줄\n둘째 줄\n\n- **목록 속 굵은 글**'
  const multi = renderAnswer(src, [], undefined, lookup)
  assert.match(multi, /<h3>P6\. 방법<\/h3>/)
  assert.match(multi, /첫 줄<br>\s*둘째 줄/)
  assert.match(multi, /<li><strong>목록 속 굵은 글<\/strong><\/li>/)
  const plain = renderAnswer(src)
  assert.doesNotMatch(plain, /<h3>|<br>/)
  // 문단 가운데의 굵은 줄도 제목으로 떼고, 앞뒤 줄은 제 문단
  assert.match(renderAnswer('앞 줄\n**가운데**\n뒤 줄', [], undefined, lookup), /<p>앞 줄<\/p>\s*<h3>가운데<\/h3>\s*<p>뒤 줄<\/p>/)
})

test('목록(빈 줄로 띄운 것도)·인용 안의 굵은 줄과 코드 칸은 그대로', () => {
  const loose = renderAnswer('1. **Method**\n\n2. **Result**', [], undefined, lookup)
  assert.doesNotMatch(loose, /<h3>/)
  assert.match(loose, /<li>\s*<p><strong>Method<\/strong><\/p>/)
  assert.doesNotMatch(renderAnswer('> **인용 속**\n> 글', [], undefined, lookup), /<h3>/)
  const code = renderAnswer('```\n**x**\ncode\n```', [], undefined, lookup)
  assert.match(code, /<code>\*\*x\*\*\ncode\n<\/code>/)
  assert.doesNotMatch(code, /<h3>/)
})

test('괄호·문장부호로 끝나는 굵은 글 뒤에 조사가 붙어도 굵게', () => {
  for (const s of ['**파동 기반 기저 함수(wave-based basis functions)**를 쓴다', '값은 **"기준"**이다', '방법은**(주의)** 다르다', '**$O(N)$**으로 줄고 **다음**도']) {
    const html = renderAnswer(s)
    assert.match(html, /<strong>/)
    assert.doesNotMatch(html, /\*\*/)
  }
  assert.match(renderAnswer('**(가)**를 보고 **나**'), /<strong>\(가\)<\/strong>를 보고 <strong>나<\/strong>/)
  assert.doesNotMatch(renderAnswer('빈칸 ** 은 그대로, 2*(3)*4'), /<strong>|<em>/)
})

test('답을 쓰는 중 끝에 덜 온 근거 표시는 감춘다', () => {
  assert.equal(hidePartialMarker('문장이다 [[P1:s'), '문장이다 ')
  assert.equal(hidePartialMarker('문장이다 [[P1:s3]'), '문장이다 ')
  assert.equal(hidePartialMarker('문장이다 [[P1:s3]]'), '문장이다 [[P1:s3]]')
  // 옮긴 글 안에 ']'와 따옴표가 있어도 다 올 때까지 감추고, 다 온 표시는 둔다
  const whole = '문장이다 [[s152:"a “method” [53] was, [1]",s30:"gradients"]]'
  for (let i = '문장이다 [['.length; i < whole.length; i++) assert.equal(hidePartialMarker(whole.slice(0, i)), '문장이다 ', whole.slice(0, i))
  assert.equal(hidePartialMarker(whole), whole)
  assert.equal(hidePartialMarker(whole + ' 다음 글'), whole + ' 다음 글')
})

test('도중에 끊긴 답은 받은 글 뒤에 까닭을 붙이고, 다시 나눌 수 있다', () => {
  assert.equal(cutAnswer('받은 글 [[P1:s', '한도 초과'), '받은 글\n\n⚠️ 한도 초과')
  assert.equal(cutAnswer('', '한도 초과'), '⚠️ 한도 초과')
  assert.deepEqual(splitCut('둘째\n\n줄\n\n⚠️ 한도 초과\n\n자세히'), ['둘째\n\n줄', '한도 초과\n\n자세히'])
  assert.deepEqual(splitCut('⚠️ 한도 초과'), ['', '한도 초과'])
  assert.deepEqual(splitCut('표시 없는 옛 오류'), ['', '표시 없는 옛 오류'])
})
