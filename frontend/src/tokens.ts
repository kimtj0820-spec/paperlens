// 번역문을 줄·칸에 나눠 담을 토큰으로 자르기(overlay.ts에서 쓴다)

/** 태그 바깥의 빈칸에서만 나눈 낱말 목록(수식·첨자 안에서는 나누지 않는다) */
export function tokenize(rich: string): string[] {
  const out: string[] = []
  let depth = 0
  let cur = ''
  const re = /<(\/?)(m|sup|sub)>|\s+|[^<\s]+|</g
  let m: RegExpExecArray | null
  while ((m = re.exec(rich))) {
    const t = m[0]
    if (m[2]) {
      depth = Math.max(0, depth + (m[1] ? -1 : 1))
      cur += t
    } else if (/^\s+$/.test(t)) {
      // 태그가 닫히지 않은 채 길어지면(번역문의 태그가 깨진 경우) 그냥 나눈다
      if (depth === 0 || cur.length > 120) {
        if (cur) out.push(cur)
        cur = ''
      } else cur += ' '
    } else cur += t
  }
  if (cur) out.push(cur)
  return keepTogether(out)
}

/** 줄·칸 사이에서 갈라지면 안 되는 덩어리를 한 토큰으로(안의 빈칸은 줄바꿈 없는 빈칸):
 *  참조 이름과 번호('Fig. 13(a)'), 짧은 괄호 묶음('[7, 8]', '(N_s = 6)', '{P1, P2, …, PM}') */
export function keepTogether(tokens: string[]): string[] {
  const plain = (t: string) => t.replace(/<[^>]+>/g, '')
  const bal = (t: string) => (plain(t).match(/[([{]/g) || []).length - (plain(t).match(/[)\]}]/g) || []).length
  const out: string[] = []
  for (let i = 0; i < tokens.length; i++) {
    let t = tokens[i]
    let j = i
    if (/^(?:Figs?|Eqs?|Tables?|Refs?|Sec|Section|Algorithm)\.?$/.test(plain(t)) && j + 1 < tokens.length && /^\(?\d/.test(plain(tokens[j + 1]))) t += ' ' + tokens[++j]
    let b = bal(t)
    if (b > 0) {
      let k = j
      let len = plain(t).length
      while (b > 0 && k + 1 < tokens.length && len <= 40) {
        k++
        b += bal(tokens[k])
        len += plain(tokens[k]).length + 1
      }
      if (b <= 0 && len <= 40) {
        for (let q = j + 1; q <= k; q++) t += ' ' + tokens[q]
        j = k
      }
    }
    out.push(t)
    i = j
  }
  return out
}
