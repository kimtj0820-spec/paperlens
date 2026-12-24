// 노트 한 장의 글과 저장(AI를 쓰지 않는다). 화면 요소는 다루지 않는다(node --test로 시험).
// - 노트는 여전히 글 하나다. 넣은 그림·표는 글 사이의 표시 한 줄 '[[Fig. 3 | p.5 | x0,y0,x1,y1]]'(쪽과 쪽 비율 영역).
//   문단 번호로 가리키지 않으므로 다시 분석해도 같은 자리를 가리키고, 표시가 없는 예전 노트는 글 그대로다.
//   손으로 그린 영역은 끝에 ' | exact'가 붙는다.
// - 표시로 나눈 것을 이어 붙이면 언제나 원래 글과 같다: [글, 표시, 글, 표시, …, 글]
import { everyLang, t } from '../../i18n'
import type { NoteFig, PaperNote } from '../../shared/types'

const MARK = /\[\[[^[\]|\n]+ \| p\.\d+ \| (?:[01](?:\.\d+)?,){3}[01](?:\.\d+)?(?: \| exact)?\]\]/.source
// 앞뒤 줄 바꿈까지 표시에 넣는다: 그림 앞뒤 글 칸에는 빈 줄이 생기지 않는다
const FIG_LINE = new RegExp(`(\\n${MARK}\\n)`)
const MARK_ONLY = new RegExp(`^${MARK}$`)
const FIG_PARTS = /^\n\[\[([^|]+) \| p\.(\d+) \| ([\d.,]+)( \| exact)?\]\]\n$/

const figLine = (f: NoteFig) => `\n[[${f.label.replace(/[[\]|\s]+/g, ' ').trim()} | p.${f.page} | ${f.bbox.join(',')}${f.exact ? ' | exact' : ''}]]\n`
const readFig = (line: string): NoteFig => {
  const [, label, page, box, exact] = FIG_PARTS.exec(line)!
  return { label, page: Number(page), bbox: box.split(',').map(Number) as NoteFig['bbox'], ...(exact ? { exact: true as const } : {}) }
}

/** texts[k]는 k번째 그림 앞의 글이자 k-1번째 그림 밑의 글(그림보다 하나 많다) */
export function readNote(content: string): { texts: string[]; figs: NoteFig[] } {
  const parts = content.split(FIG_LINE)
  return { texts: parts.filter((_, i) => !(i % 2)), figs: parts.filter((_, i) => i % 2).map(readFig) }
}

export function setText(content: string, k: number, text: string): string {
  const parts = content.split(FIG_LINE)
  parts[2 * k] = text
  return parts.join('')
}

// 캡션이 없어 고른 이름('그림'·'Figure', '그린 영역'·'Drawn region')은 넣을 때의 화면 언어로 노트에 저장된다
const GENERIC = ['fig.word.fig', 'fig.word.table', 'fig.word.eq', 'fig.drawn'] as const
const genericKey = (label: string) => GENERIC.find((k) => everyLang(k).includes(label))
const sameName = (a: string, b: string) => a === b || (!!genericKey(a) && genericKey(a) === genericKey(b))

/** 보일 이름: 캡션이 없어 고른 이름은 지금 화면 언어로 */
export function figName(label: string): string {
  const k = genericKey(label)
  return k ? t(k) : label
}

/** 이름이 같고 같은 쪽의 거의 같은 영역이면 같은 그림·표(다시 분석하면 영역이 조금 달라질 수 있다. 나란한 그림은 영역이 같을 수 있어 이름도 본다).
 *  그린 영역은 조금 고쳐 다시 그린 것도 넣어져야 하므로 사실상 같은 네모일 때만 */
export const sameFig = (a: NoteFig, b: NoteFig) =>
  sameName(a.label, b.label) && a.page === b.page && !a.exact === !b.exact && a.bbox.every((v, i) => Math.abs(v - b.bbox[i]) < (a.exact ? 0.002 : 0.02))

/** 글 칸의 커서 자리 */
export type NoteSpot = { text: number; pos: number }

/** 그림·표 넣기: at이 있으면 커서가 있는 줄 아래(글 가운데를 자르지 않는다), 없으면 맨 끝. index는 넣은 것이 몇 번째인지 */
export function addFig(content: string, f: NoteFig, at?: NoteSpot): { content: string; index: number } {
  const parts = content.split(FIG_LINE)
  if (!at) return { content: content + figLine(f), index: (parts.length - 1) / 2 }
  const t = parts[2 * at.text]
  const nl = t.indexOf('\n', at.pos)
  // 그 줄 끝의 줄 바꿈은 자리표가 대신한다. 글 맨 앞·맨 끝의 줄 바꿈은 남겨야 뺐을 때 원래 글이 된다
  const end = nl < 0 || nl === t.length - 1 ? t.length : nl
  parts[2 * at.text] = t.slice(0, end) + figLine(f) + t.slice(end && end + 1)
  return { content: parts.join(''), index: at.text }
}

/** 그림만 뺀다. 그 앞뒤 글은 남아 이어진다 */
export function removeFig(content: string, k: number): string {
  const parts = content.split(FIG_LINE)
  const [before, after] = [parts[2 * k], parts[2 * k + 2]]
  parts.splice(2 * k, 3, before && after ? `${before}\n${after}` : before + after)
  return parts.join('')
}

/** 그림을 밑에 쓴 글과 함께 한 칸 위(-1)·아래(1)로 */
export function moveFig(content: string, k: number, by: -1 | 1): string {
  const parts = content.split(FIG_LINE)
  const a = 2 * k + 1
  const b = a + 2 * by
  if (b < 1 || b >= parts.length) return content
  for (const d of [0, 1]) [parts[a + d], parts[b + d]] = [parts[b + d], parts[a + d]]
  return parts.join('')
}

/** '모두 복사'로 나가는 글: 그림·표는 '[Fig. 3, p.5]'로 */
export function noteAsText(content: string): string {
  return content
    .split(FIG_LINE)
    .map((s, i) => {
      if (!(i % 2)) return s.trim()
      const f = readFig(s)
      return `[${figName(f.label)}, p.${f.page}]`
    })
    .filter(Boolean)
    .join('\n\n')
}

/** '두 글 모두 남기기': 저장된 글(theirs) 뒤에 이 창에서 새로 쓴 줄을 붙인다. 안 바뀐 줄은 겹치지 않고, 어느 쪽 줄도 버리지 않는다 */
export function bothNotes(base: string, mine: string, theirs: string): string {
  const minus = (lines: string[], gone: string[]) => {
    const left = [...gone]
    return lines.filter((l) => {
      const i = left.indexOf(l)
      if (i < 0) return true
      left.splice(i, 1)
      return false
    })
  }
  const b = base.split('\n')
  const added = minus(minus(mine.split('\n'), b), minus(theirs.split('\n'), b)).filter((l) => l.trim())
  return added.reduce((all, l) => (MARK_ONLY.test(l) ? `${all}\n${l}\n` : !all || all.endsWith('\n') ? all + l : `${all}\n${l}`), theirs)
}

// ----- 저장 -----

/** 저장되기 전까지 남기는 글. id: 서버가 마지막에 쓴 이로 적어 두는 이름(답을 못 받았어도 내 글인 줄 안다),
 *  from: 이 글이 바탕으로 삼은 저장본, sent: 마지막으로 보낸 글(답을 받기 전까지. 거절돼도 안 지운다: 같은 글을 두 번 보냈으면 다른 하나가 저장됐을 수 있다) */
type Draft = { id: string; content: string; from: PaperNote; sent: string | null }

/** clash: 다른 창·기기의 글과 갈려 저장을 멈춤 */
export type SaveState = { state: 'saving' | 'saved' | 'error' | 'clash' | null; why?: string }
export type NoteSaver = ReturnType<typeof noteSaver>

/** 쓰는 대로(잠깐 멈추면) 저장한다. 저장 안 된 글이 있는 동안은 글 칸을 밖의 글로 바꾸지 않는다(쓰는 손·한글 조합을 방해하지 않게).
 *  서버는 바탕이 낡은 저장을 거절한다(409): 내 글이 저장된 것이면 이어 저장하고, 다른 창·기기의 글이면 멈추고 알린다(join으로 둘 다 남김).
 *  논문마다 하나이고 읽기 화면보다 오래 산다(논문을 바꾼 뒤에도 저장을 마친다) */
export function noteSaver(
  io: {
    get: () => Promise<PaperNote>
    /** base: 바탕으로 삼은 저장본의 시각, over: 답을 기다리는 내 앞 요청의 글(떠나느라 겹쳐 보낼 때), by: 쓴 이(draft.id) */
    put: (content: string, base: number | null, over: string | undefined, by: string) => Promise<PaperNote>
    /** 브라우저 보관. left: 닫힌 창이 저장하지 못하고 남긴 글 */
    keep: { set: (v: string) => void; left: () => Promise<string> }
  },
  wait = 800,
) {
  let known: PaperNote = { content: '', updatedAt: null } // 저장 안 된 글이 없을 때 보이는 저장본
  let draft: Draft | null = null
  let clash: PaperNote | null = null
  let recovered: Promise<void> | null = null
  let sending = 0
  let saves = 0
  let loads = 0
  let timer: ReturnType<typeof setTimeout> | null = null
  let now: SaveState = { state: null }
  let screen: { save: (s: SaveState) => void; note: (n: PaperNote) => void } | null = null

  const show = (s: SaveState) => {
    now = s
    screen?.save(s)
  }
  const time = (n: PaperNote) => n.updatedAt ?? 0
  const store = () => io.keep.set(draft ? JSON.stringify(draft) : '')
  const push = () => screen?.note(draft ? { content: draft.content, updatedAt: draft.from.updatedAt } : known)
  const stop = () => {
    if (timer) clearTimeout(timer)
    timer = null
  }
  const later = (ms: number) => {
    stop()
    timer = setTimeout(() => {
      timer = null
      flush()
    }, ms)
  }
  const done = (saved: PaperNote) => {
    known = saved
    draft = null
    clash = null
    stop()
    store()
    show({ state: 'saved' })
    push()
  }

  const edit = (content: string) => {
    if (draft) draft.content = content
    else draft = { id: Math.random().toString(36).slice(2), content, from: known, sent: null }
    store()
    if (clash) return // 갈린 동안은 이 브라우저에만 남긴다
    show({ state: 'saving' })
    later(wait)
  }
  /** closing: 떠나는 중이라 앞 요청의 답을 기다리지 않는다 */
  function flush(closing = false) {
    stop()
    if (!draft || clash || (sending && !closing)) return
    const { content, from, id } = draft
    const over = sending ? (draft.sent ?? undefined) : undefined
    draft.sent = content
    store()
    sending++
    show({ state: 'saving' })
    io.put(content, from.updatedAt, over, id).then(
      (r) => {
        sending--
        saves++
        if (!draft) return
        const mine = { content, updatedAt: r.updatedAt }
        const newest = time(mine) >= time(draft.from)
        if (newest) {
          draft.from = mine
          if (clash && time(clash) <= time(mine)) clash = null
          // 마지막에 보낸 글의 답일 때만 끝낸다: 겹쳐 보낸 뒤의 것이 저장됐는데 답만 잃었을 수 있다
          if (!sending && content === draft.sent) {
            // 갈린 글(clash)이 이 저장보다 새것이면 그것이 이 글 위에 쓴 글이다
            if (draft.content === content) return done(clash ?? mine)
            draft.sent = null
          }
        }
        store()
        if (!sending && !timer) flush()
      },
      (e) => {
        sending--
        if (!draft) return
        const refused = e?.status >= 400 && e?.status < 500
        if (clash) return
        if (e?.status === 409) {
          load().catch(() => {}) // 실패하면 load가 다시 보내기를 맡는다
          return
        }
        show({ state: 'error', why: refused ? e.message : undefined })
        // 거절된 글은 되풀이해 보내지 않는다(그 뒤에 고쳤으면 보낸다)
        if (!timer && (!refused || draft.content !== content)) later(refused ? wait : wait * 6)
      },
    )
  }

  const settle = (got: PaperNote) => {
    clash = null
    const d = draft
    if (!d) {
      known = got
      if (now.state) show({ state: 'saved' })
    } else if (!d.sent && (d.content === got.content || d.content === d.from.content)) {
      return done(got) // 남은 내 것이 없다
    } else if (got.updatedAt === d.from.updatedAt || got.content === d.content || (got.by && got.by === d.id) || (!d.sent && got.content === d.from.content)) {
      // 글이 같은 것만으로는 내 글로 치지 않는다: 저장된 내 줄을 다른 기기가 지우면 글이 바탕이나 앞서 보낸 글과 같아진다
      d.from = got // 그 뒤로 바뀐 것은 내 글뿐
      store()
      show({ state: 'saving' })
      if (!sending) later(wait)
    } else {
      clash = got
      stop()
      show({ state: 'clash' })
    }
    push()
  }
  const recover = async () => {
    try {
      const d = JSON.parse(await io.keep.left())
      if (Array.isArray(d?.sent)) d.sent = d.sent.at(-1) ?? null // 예전 꼴: 보낸 글 목록
      if (typeof d?.content === 'string' && typeof d.from?.content === 'string' && (typeof d.sent === 'string' || d.sent === null)) draft = d
    } catch {
      /* 남은 글 없음 */
    }
  }
  /** 서버의 노트를 읽는다. 저장 안 된 글이 있으면 글 칸에는 그 글 그대로 */
  async function load(): Promise<void> {
    const turn = ++loads
    try {
      await (recovered ??= recover()) // 남은 글은 처음 읽을 때, 글 칸을 열기 전에만 되살린다
      let got: PaperNote
      let before: number
      do {
        before = saves
        got = await io.get()
        if (turn !== loads) return // 더 나중에 읽기 시작한 것이 있다
      } while (before !== saves) // 읽는 사이 저장이 끝났으면 읽은 것이 옛 글일 수 있다
      settle(got)
    } catch (e) {
      if (turn !== loads) return
      if (draft && !clash && !timer) later(wait * 6)
      throw e
    }
  }
  /** 갈렸을 때 '두 글 모두 남기기' */
  async function join(): Promise<void> {
    const got = await io.get()
    loads++ // 앞서 시작한 읽기는 낡았다
    if (!draft || !clash) return settle(got)
    draft = { id: draft.id, content: bothNotes(draft.from.content, draft.content, got.content), from: got, sent: null }
    clash = null
    store()
    push()
    flush()
  }
  const watch = (to: typeof screen) => {
    screen = to
    to?.save(now)
  }
  return { load, edit, flush, join, watch }
}
