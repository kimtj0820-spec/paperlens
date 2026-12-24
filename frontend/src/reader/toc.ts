// 목차에 보일 제목: 책갈피 목차는 번호가 없는 일이 많아('Introduction') 이어진 제목 문단의 절 번호를 논문에 적힌 모양 그대로 붙인다('1. Introduction').
// 분석기(build_toc)는 고치지 않는다: 저장된 분석을 다시 만들면 걸린 번역을 옮기거나 다시 해야 한다.

// 절 번호: 아라비아('1.'·'2.3'·'2.3.'), 로마 숫자('IV.'), 글자('A.'). build_toc의 level_of와 같은 범위(글자·로마 숫자는 마침표가 있어야)
// 아라비아는 자리마다 두 자리까지만(연도 '2020 …'를 번호로 보지 않게)
const NUM = /^\s*(?:([IVX]+)|([A-Z])|(\d{1,2}(?:\.\d{1,2})*))(\.?)\s+/

const numbered = (t: string) => {
  const m = NUM.exec(t)
  return m && (m[3] || m[4]) ? m : null
}
const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')

/** 목차 제목(title)에 번호가 없고 이어진 제목 문단 글(plain)이 '번호 + 같은 제목'이면 번호를 붙인 제목, 아니면 그대로 */
export function tocLabel(title: string, plain: string | undefined): string {
  if (!plain || numbered(title)) return title
  const m = numbered(plain)
  // 번호 뒤 글이 목차 제목과 (대소문자·빈칸·구두점 빼고) 같을 때만: 'Conclusion' ↔ '4 Conclusion and outlook'은 붙이지 않는다
  if (!m || !norm(title) || norm(plain.slice(m[0].length)) !== norm(title)) return title
  return `${m[1] || m[2] || m[3]}${m[4]} ${title}`
}
