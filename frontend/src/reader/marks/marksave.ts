// 형광펜·밑줄·메모·질문 표시의 고침과 지우기를 저장한다. 화면 요소는 다루지 않는다(node --test로 시험)
import { t } from '../../i18n'
import type { Mark } from '../../shared/types'

/** 표시 하나의 저장 안 된 고침. sent: 보내고 답을 기다리는 것, fields: 그 뒤에 고친 것,
 *  known: 서버에 있어도 내가 아는 값들(맨 앞은 고치기 전에 보이던 값, 뒤는 보냈는데 답을 못 받은 것),
 *  failed: 못 보내서 다시 보낼 차례를 기다림, gone: 지우는 중 */
type Edit = { fields: Partial<Mark>; sent: Partial<Mark> | null; known: Partial<Mark>[]; timer?: ReturnType<typeof setTimeout>; failed?: boolean; gone?: boolean }
export type MarkSaver = ReturnType<typeof markSaver>

const RETRY = 5000
const keys = (f: Partial<Mark>) => Object.keys(f) as (keyof Mark)[]
const some = (f: Partial<Mark>) => keys(f).length > 0
/** m에서 f가 고치는 칸만 */
const pick = (m: Partial<Mark> | undefined, f: Partial<Mark>): Partial<Mark> => (m ? Object.fromEntries(keys(f).map((k) => [k, m[k]])) : {})
/** 서버의 표시가 이미 이 값들인가. 자리는 서버가 반올림한다 */
const has = (m: Mark, f: Partial<Mark>) => Object.entries(pick(m, f)).every(([k, got]) => got === f[k as keyof Mark] || (typeof got === 'number' && Math.abs(got - Number(f[k as keyof Mark])) < 1e-4))
const PLACE: (keyof Mark)[] = ['x', 'y', 'seg']
/** 고치려는 칸 가운데 내가 모르는 값이 있는 칸: 못 보낸 사이 다른 창·기기에서 고쳤다. 자리는 한 묶음 */
const changed = (m: Mark, { fields, known }: Edit) => {
  const theirs = keys(fields).filter((k) => ![fields, ...known].some((f) => k in f && has(m, { [k]: f[k] })))
  return theirs.some((k) => PLACE.includes(k)) ? [...theirs, ...PLACE] : theirs
}

/** 메모 글은 잠깐 모아, 나머지는 바로 보낸다. 표시마다 한 번에 하나씩 보내 옛 값이 새 값 뒤에 닿지 않게 한다(창을 닫을 때만 겹쳐 보냄).
 *  한 번 못 보낸 것은 서버의 것을 먼저 읽어, 그새 다른 창·기기에서 고친 것을 덮지 않을 때만 다시 보낸다. 이 브라우저에도 남긴다.
 *  논문마다 하나이고 읽기 화면보다 오래 산다(다른 화면으로 간 뒤에도 다시 보낸다) */
export function markSaver(
  io: {
    list: () => Promise<Mark[]>
    put: (id: number, fields: Partial<Mark>) => Promise<Mark>
    del: (id: number) => Promise<unknown>
    /** 브라우저 보관. left: 닫힌 창이 저장하지 못하고 남긴 것 */
    keep: { set: (v: string) => void; left: () => Promise<string> }
  },
  wait = 700,
) {
  const edits = new Map<number, Edit>()
  const shown = new Map<number, Mark>() // 화면에 보이는 표시(저장 안 된 고침은 빼고)
  const saved = new Map<number, Mark>() // 저장하고 받은 표시: 그 전에 읽기 시작한 목록이 화면을 옛 값으로 되돌리지 않게
  let retry: ReturnType<typeof setTimeout> | undefined
  let recovered: Promise<void> | null = null
  let screen: { tell: (text: string) => void; mark: (m: Mark) => void } | null = null

  const store = () => {
    const left = [...edits].filter(([, e]) => !e.gone && (e.sent || some(e.fields)))
    io.keep.set(left.length ? JSON.stringify(Object.fromEntries(left.map(([id, e]) => [id, { fields: { ...e.sent, ...e.fields }, known: e.sent ? [...e.known, e.sent] : e.known }]))) : '')
  }
  const again = () => {
    retry ??= setTimeout(() => {
      retry = undefined
      io.list().then(resend, (err) => {
        if (!refused(err)) again()
      })
    }, RETRY)
  }
  const refused = (err: any) => err?.status >= 400 && err?.status < 500

  /** 못 보낸 것들을 서버의 표시들과 견줘 다시 보낸다 */
  function resend(list: Mark[]) {
    for (const [id, e] of [...edits]) {
      if (!e.failed || e.sent || e.gone) continue
      const m = list.find((x) => x.id === id)
      const theirs = m ? changed(m, e) : []
      if (m && theirs.length) {
        if (!screen) continue // 내 고침을 버린다고 알릴 화면이 없다: 다시 열릴 때(watch)까지 남긴다
        for (const k of theirs) delete e.fields[k]
        shown.set(id, m)
        screen.mark({ ...m, ...e.fields })
        screen.tell(t('rd.markNewer'))
      }
      if (m && has(m, e.fields)) done(id, m, e.fields)
      else {
        if (m) e.known = [pick(m, e.fields)]
        send(id, e, !theirs.length)
      }
    }
    store()
  }
  /** 저장됐다. 이 창이 고치지 않은 칸은 화면에 보이던 값 그대로 기억한다 */
  const done = (id: number, m: Mark, fields: Partial<Mark>) => {
    edits.delete(id)
    saved.set(id, m)
    shown.set(id, { ...m, ...shown.get(id), ...fields })
  }

  function edit(id: number, fields: Partial<Mark>) {
    const e: Edit = edits.get(id) ?? { fields: {}, sent: null, known: [] }
    e.known[0] = { ...pick(shown.get(id), fields), ...e.known[0] }
    Object.assign(e.fields, fields)
    edits.set(id, e)
    store()
    clearTimeout(e.timer)
    if (e.failed) again()
    else e.timer = setTimeout(() => flush(id), 'note' in fields ? wait : 0)
  }

  /** closing: 창을 닫는 중이라 앞 요청의 답을 기다리지 않는다. 한 번 못 보낸 것은 여기서 보내지 않는다(견준 뒤에만: resend) */
  function flush(id: number, closing = false) {
    const e = edits.get(id)
    if (!e) return
    clearTimeout(e.timer)
    e.timer = undefined
    if (e.gone || e.failed || !some(e.fields) || (e.sent && !closing)) return
    send(id, e)
    store()
  }
  /** tell: 다시 보낸 것이 저장되면 알린다(버린 칸이 있다는 알림을 바로 덮지 않게 끈다) */
  function send(id: number, e: Edit, tell = true) {
    if (e.sent) e.known.push(e.sent)
    const sent = (e.sent = { ...e.sent, ...e.fields })
    e.fields = {}
    const mine = () => edits.get(id) === e && e.sent === sent // 그새 지웠거나 겹쳐 보냈으면 낡은 답이다
    io.put(id, sent).then(
      (m) => {
        if (!mine()) return
        done(id, m, sent)
        if (e.failed && tell) screen?.tell(t('rd.markSaved'))
        e.sent = null
        e.failed = false
        if (e.gone || some(e.fields)) {
          e.known = [pick({ ...m, ...e.known[0], ...sent }, e.fields)]
          edits.set(id, e)
          if (!e.timer) flush(id)
        }
        store()
      },
      (err) => {
        if (!mine()) return
        const more = some(e.fields) && !e.timer
        e.sent = null
        e.fields = { ...sent, ...e.fields }
        if (refused(err)) {
          // 다시 보내도 안 될 것: 다음에 고칠 때나 창을 닫을 때만 함께 보낸다(404는 없는 표시)
          e.failed = false
          if (!e.gone) screen?.tell(t('rd.memoSaveFailed')(err.message))
          if (err.status === 404 && !e.gone) edits.delete(id)
          else if (more) flush(id)
        } else {
          if (!e.failed) screen?.tell(t('rd.markRetry'))
          e.failed = true
          e.known.push(sent)
          again()
        }
        store()
      },
    )
  }
  const flushAll = (closing = false) => [...edits.keys()].forEach((id) => flush(id, closing))

  /** 이미 없으면(404) 지운 것이다. 실패하면 못 보낸 고침을 이어 저장하고 오류를 던진다(부른 곳이 표시를 되돌린다) */
  async function remove(id: number): Promise<void> {
    const e: Edit = edits.get(id) ?? { fields: {}, sent: null, known: [] }
    e.gone = true
    clearTimeout(e.timer)
    edits.set(id, e)
    store()
    try {
      await io.del(id)
    } catch (err: any) {
      if (err?.status !== 404) {
        e.gone = false
        if (!e.sent && !some(e.fields)) edits.delete(id)
        store()
        if (e.failed) again()
        else flush(id)
        throw err
      }
    }
    edits.delete(id)
  }

  /** 서버의 표시들을 읽는다. 처음에는 닫힌 창이 남긴 고침을 되살려 보낸다. 화면에는 overlay를 거쳐 넣는다 */
  async function load(): Promise<Mark[]> {
    const list = await io.list()
    await (recovered ??= (async () => {
      try {
        for (const [id, { fields, known }] of Object.entries<Edit>(JSON.parse(await io.keep.left()))) if (!edits.has(+id)) edits.set(+id, { fields: { ...fields }, known: [...(known ?? [])], sent: null, failed: true })
      } catch {
        /* 남은 것 없음 */
      }
      resend(list)
    })())
    return list
  }
  /** 읽었거나 새로 만든 표시들에 아직 저장 안 된 고침을 얹는다(지우는 중인 것은 뺀다). 고치기 전 값도 여기서 기억한다 */
  const overlay = (list: Mark[]) =>
    list.flatMap((m) => {
      const e = edits.get(m.id)
      const s = saved.get(m.id)
      const last = s && s.updatedAt > m.updatedAt ? s : m
      shown.set(m.id, last)
      return e?.gone ? [] : [{ ...last, ...e?.sent, ...e?.fields }]
    })
  const watch = (to: typeof screen) => {
    screen = to
    if (to && [...edits.values()].some((e) => e.failed)) again()
  }
  return { load, overlay, edit, flush, flushAll, remove, watch }
}
