import { t } from '../i18n'
import type { Folder, Paper } from '../shared/types'

// 서재 폴더·보기·정렬(화면 없는 함수). Library와 MultiChat이 함께 쓴다.
// 폴더 안에 폴더가 들 수 있다(parentId). 형제끼리의 차례는 서버가 준 목록 차례(position), 폴더는 하위 폴더의 논문도 담는다.

/** 서재에서 보는 범위: 전체, 꼭 읽을 논문(별), 폴더 없음, 폴더 번호 */
export type View = 'all' | 'star' | 'none' | number

/** 이 폴더와 그 안의 모든 하위 폴더 번호 */
export function subtree(folders: Folder[], id: number): Set<number> {
  const out = new Set([id])
  for (let grew = true; grew; ) {
    grew = false
    for (const f of folders)
      if (f.parentId != null && out.has(f.parentId) && !out.has(f.id)) {
        out.add(f.id)
        grew = true
      }
  }
  return out
}

/** 논문이 그 보기에 드는지(논문 하나는 여러 폴더에 들 수 있다. 폴더는 하위 폴더에 든 논문도) */
export function inView(p: Paper, v: View, folders: Folder[]): boolean {
  if (v === 'all') return true
  if (v === 'star') return !!p.mustRead
  if (v === 'none') return !p.folderIds?.length
  const sub = subtree(folders, v)
  return !!p.folderIds?.some((id) => sub.has(id))
}

/** 사이드바 차례의 폴더 한 줄: 깊이(맨 위 0), 하위 폴더 수(모든 깊이) */
export type TreeRow = { f: Folder; depth: number; kids: number }

/** 폴더 나무를 위에서 아래로 편 목록(부모 바로 밑에 자식들, 형제는 목록 차례). 없는 부모를 가리키면 맨 위로 */
export function folderTree(folders: Folder[]): TreeRow[] {
  const has = new Set(folders.map((f) => f.id))
  const out: TreeRow[] = []
  const walk = (parent: number | null, depth: number) => {
    for (const f of folders) {
      if ((f.parentId != null && has.has(f.parentId) ? f.parentId : null) !== parent) continue
      const row = { f, depth, kids: 0 }
      out.push(row)
      const before = out.length
      walk(f.id, depth + 1)
      row.kids = out.length - before
    }
  }
  walk(null, 0)
  return out
}

/** 접은 폴더의 하위 폴더를 뺀 줄들 */
export function visibleRows(rows: TreeRow[], collapsed: Set<number>): TreeRow[] {
  const out: TreeRow[] = []
  let hideBelow = Infinity
  for (const r of rows) {
    if (r.depth > hideBelow) continue
    hideBelow = r.kids && collapsed.has(r.f.id) ? r.depth : Infinity
    out.push(r)
  }
  return out
}

/** 폴더마다 든 논문 수(하위 폴더에 든 논문도, 겹치지 않게) */
export function folderCounts(papers: Paper[], folders: Folder[]): Map<number, number> {
  const parent = new Map(folders.map((f) => [f.id, f.parentId]))
  const n = new Map<number, number>()
  for (const p of papers) {
    const up = new Set<number>()
    for (const id of p.folderIds || []) for (let x: number | null | undefined = id; x != null && parent.has(x) && !up.has(x); x = parent.get(x)) up.add(x)
    for (const x of up) n.set(x, (n.get(x) || 0) + 1)
  }
  return n
}

/** 폴더를 옮겨 넣을 수 있는 곳(자기와 자기 하위 폴더는 뺀 나무 차례) */
export const moveTargets = (folders: Folder[], id: number) => {
  const sub = subtree(folders, id)
  return folderTree(folders).filter((r) => !sub.has(r.f.id))
}

/** 폴더를 놓는 자리: target 앞·뒤(target과 같은 부모 안), 또는 target 안의 맨 뒤 */
export type Place = 'before' | 'after' | 'into'
/** 폴더 id를 target의 place 자리로 옮긴 새 부모와 새 폴더 차례(서버 PUT /api/folders/order의 ids). target이 null이면 맨 위의 맨 뒤.
 *  자기나 자기 하위 폴더에 놓거나 target이 없으면 null */
export function placeFolder(folders: Folder[], id: number, target: number | null, place: Place): { parent: number | null; ids: number[] } | null {
  const t = target == null ? null : folders.find((f) => f.id === target)
  if (t === undefined || (t && subtree(folders, id).has(t.id))) return null
  const end = !t || place === 'into'
  const ids = folders.map((f) => f.id).filter((x) => x !== id)
  ids.splice(end ? ids.length : ids.indexOf(t.id) + (place === 'after' ? 1 : 0), 0, id)
  return { parent: end ? (t?.id ?? null) : t.parentId, ids }
}

/** 폴더 번호를 더한다(이미 있으면 같은 배열을 그대로 돌려준다: 바뀌지 않았음을 ===로 안다) */
export const withFolder = (ids: number[], fid: number) => (ids.includes(fid) ? ids : [...ids, fid])
/** 폴더 번호를 뺀다(없으면 같은 배열 그대로) */
export const withoutFolder = (ids: number[], fid: number) => (ids.includes(fid) ? ids.filter((x) => x !== fid) : ids)

export type Sort = 'opened' | 'added' | 'year' | 'title'
/** 정렬 이름(화면 언어로) */
export const sortLabel = (s: Sort) => t(`fd.sort.${s}`)
/** 정렬 id → 이름. 값은 읽을 때마다 화면 언어로 바뀐다(id 목록·Object.hasOwn 확인에도 그대로 쓴다) */
export const SORTS: Record<Sort, string> = {
  get opened() {
    return sortLabel('opened')
  },
  get added() {
    return sortLabel('added')
  },
  get year() {
    return sortLabel('year')
  },
  get title() {
    return sortLabel('title')
  },
}
/** 정렬 비교 함수. 서버가 최근에 연 순서로 주므로 'opened'는 그대로 두고(sort는 같은 값의 차례를 지킨다), 연도가 같으면 최근 연 순 */
export const SORT_FN: Record<Sort, (a: Paper, b: Paper) => number> = {
  opened: () => 0,
  added: (a, b) => b.addedAt - a.addedAt,
  year: (a, b) => (Number(b.year) || 0) - (Number(a.year) || 0),
  title: (a, b) => a.title.localeCompare(b.title, 'ko', { sensitivity: 'base' }),
}

/** 요약이나 전체 번역이 남은 논문인가(분석 중이면 끝난 뒤 할 것이 있다고 본다. 원문이 출력 언어면 번역은 세지 않는다) */
export function needsAi(p: Paper): boolean {
  if (p.status !== 'ready') return p.status === 'analyzing'
  return !p.hasSummary || (p.translatable !== false && (p.translatedSegments ?? 0) < (p.translatableSegments ?? 0))
}

/** 여러 편 고르기에서 id를 누른 뒤 고른 것. range(Shift)면 앞에 누른 from부터 id까지(ids: 보이는 차례)를 from과 같은 상태로.
 *  from이 보이지 않거나 보이는 것 가운데 고른 것이 없으면(고르기를 새로 시작함) 이을 곳이 없으니 id 하나를 고른다 */
export function pickRows(picked: Set<string>, ids: string[], from: string | null, id: string, range: boolean): Set<string> {
  const next = new Set(picked)
  const a = from === null ? -1 : ids.indexOf(from)
  const b = ids.indexOf(id)
  if (range && (a < 0 || !ids.some((x) => picked.has(x)))) next.add(id)
  else if (range && a !== b) for (const x of ids.slice(Math.min(a, b), Math.max(a, b) + 1)) picked.has(from!) ? next.add(x) : next.delete(x)
  else if (!next.delete(id)) next.add(id)
  return next
}
