// 악센트 붙이기: 번역문을 보여 줄 때와 수식 조각을 원문 조각과 짝지을 때 같은 방식으로 쓴다.
// TeX로 만든 PDF는 M̃, Ā, n̄ 같은 기호의 악센트(˜ ¯ ˆ)를 글자와 따로 저장하는 경우가 많아
// '<m><sup>˜</sup></m>M'처럼 추출된다. 화면에 보일 때 악센트를 글자 위에 붙여 준다.
const ACCENT_MARK: Record<string, string> = {
  '˜': '̃',
  '¯': '̄',
  'ˆ': '̂',
  '˙': '̇',
  '¨': '̈',
  'ˇ': '̌',
  '˘': '̆',
}
const ACC = '[˜¯ˆ˙¨ˇ˘]'
const LETTER = '[A-Za-z\\u0391-\\u03A9\\u03B1-\\u03C9\\u03D0-\\u03F5]'
const ACCENT_RES: RegExp[] = [
  new RegExp(`<m>\\s*<sup>(${ACC})</sup>\\s*</m>\\s?(${LETTER})`, 'g'), // <m><sup>˜</sup></m>M
  new RegExp(`<m>\\s*(${ACC})\\s*</m>\\s?(${LETTER})`, 'g'), // <m>¯</m>n
  new RegExp(`<sup>(${ACC})</sup>\\s?(${LETTER})`, 'g'), // <sup>˜</sup>Ξ
]

export function composeAccents(s: string): string {
  let out = s
  for (const re of ACCENT_RES) out = out.replace(re, (_m, a: string, l: string) => l + ACCENT_MARK[a])
  // 한 글자 기호와 첨자 사이의 빈칸(N <sup>s</sup> <sub>d</sub>)을 붙여서 N^s_d처럼 보이게 한다
  out = out.replace(/(^|[^A-Za-zΑ-ω])([A-Za-zΑ-ω][̀-ͯ]?) (?=<su[bp]>)/g, '$1$2')
  // 첨자로 시작하는 수식 조각 앞도 같다(N <m><sub>d</sub><sup>s</sup> ≪</m> → N_d^s ≪)
  out = out.replace(/(^|[^A-Za-zΑ-ω])([A-Za-zΑ-ω][̀-ͯ]?) (?=<m>\s*<su[bp]>)/g, '$1$2')
  out = out.replace(/(<\/su[bp]>) (?=<su[bp]>)/g, '$1')
  return out
}
