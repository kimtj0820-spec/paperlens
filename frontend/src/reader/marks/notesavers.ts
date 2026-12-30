// 논문마다 하나뿐인 노트 저장·표시 저장(읽기 화면보다 오래 산다)과, 저장 전 것을 이 브라우저에 남겨 두는 일
import { get, send } from '../../shared/api'
import { dropPref, pref, setPref } from '../../shared/theme'
import type { Mark, PaperNote } from '../../shared/types'
import { markSaver, type MarkSaver } from './marksave'
import { noteSaver, type NoteSaver } from './note'

// 저장 전 노트 글과 표시의 고침은 창마다 따로 남기고, 닫힌 창의 것만 되살린다(열린 창이 쓰는 중인 글을 가로채거나 덮지 않게).
// 열린 창은 잠금을 쥐고 있고, 닫히면 브라우저가 놓는다
const PAGE = Math.random().toString(36).slice(2)
navigator.locks?.request(`pl.page.${PAGE}`, () => new Promise(() => {})).catch(() => {})
function keepIn(head: string) {
  const mine = head + PAGE
  return {
    set: (v: string) => (v ? setPref(mine, v) : dropPref(mine)),
    left: async () => {
      const open = new Set((await navigator.locks?.query())?.held?.map((l) => l.name))
      const key = Object.keys(localStorage).find((k) => k.startsWith(head) && k !== mine && !open.has(`pl.page.${k.slice(head.length)}`))
      if (!key) return ''
      const v = pref(key, '')
      setPref(mine, v)
      if (pref(mine, '') === v) dropPref(key)
      return v
    },
  }
}

// 노트 저장은 읽기 화면보다 오래 산다: 논문을 바꾼 뒤에 저장이 끝나고, 바로 돌아와도 쓰던 글이 보인다
const noteSavers = new Map<string, NoteSaver>()
export function noteSaverOf(pid: string) {
  let s = noteSavers.get(pid)
  if (s) return s
  s = noteSaver({
    get: async () => (await get<{ note: PaperNote }>(`/api/papers/${pid}/marks`)).note,
    // 작으면 늘 keepalive: 저장을 보낸 뒤 창을 닫아도 끝까지 간다
    put: async (content, base, over, by) => (await send<{ note: PaperNote }>('PUT', `/api/papers/${pid}/note`, { content, base, over, by }, content.length + (over?.length ?? 0) < 20000)).note,
    keep: keepIn(`pl.note.${pid}.`),
  })
  noteSavers.set(pid, s)
  return s
}

// 형광펜·메모의 고침도 같은 까닭으로 읽기 화면보다 오래 산다
const markSavers = new Map<string, MarkSaver>()
export function markSaverOf(pid: string) {
  let s = markSavers.get(pid)
  if (s) return s
  const url = `/api/papers/${pid}/marks`
  s = markSaver({
    list: async () => (await get<{ marks: Mark[] }>(url)).marks,
    put: async (id, fields) => (await send<{ mark: Mark }>('PUT', `${url}/${id}`, fields, (fields.note?.length ?? 0) < 20000)).mark,
    del: (id) => send('DELETE', `${url}/${id}`, undefined, true),
    keep: keepIn(`pl.marks.${pid}.`),
  })
  markSavers.set(pid, s)
  return s
}
