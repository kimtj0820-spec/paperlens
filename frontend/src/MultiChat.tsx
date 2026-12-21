import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent as ReactMouseEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ApiError, get, send, stream } from './api'
import { folderCounts, folderTree, inView, visibleRows } from './folders'
import { locale, t } from './i18n'
import { IconAlert, IconBack, IconBulb, IconCheck, IconClose, IconDown, IconFolder, IconList, IconMore, IconPencil, IconPlus, IconRetry, IconSearch, IconSend, IconSettings, IconStop, IconTrash } from './icons'
import { hidePartialMarker, renderAnswer, type MultiLookup } from './markdown'
import { matchPaper, searchWords } from './search'
import { pref, setPref } from './theme'
import type { Chat, ChatContext, ChatMessage, ChatPaper, Folder, FoundPaper, Job, Paper, RelatedPaper, SettingsView } from './types'

// 서재의 '여러 논문 대화': 들어오면 사이드바가 대화 목록이 되고('‹ 서재'를 누르면 서재 사이드바로), 오른쪽은 대화 하나 또는 새 대화(시작 화면).
// 폴더 하나나 고른 논문들을 근거로 묻고 답한다(서버 SQLite에 저장). 새 대화는 첫 질문을 보낼 때 만든다. 휴대폰은 목록과 대화를 번갈아 보인다.
// 근거나 논문을 누르면 읽기 화면으로 가고, 그 오른쪽 AI 패널의 '여러 논문' 탭에 같은 대화(ChatRoom compact)가 남는다.

type Props = {
  papers: Paper[] | null
  folders: Folder[]
  /** 서재에서 보고 있던 범위(새 대화에서 논문을 고를 때 처음 보여 줄 폴더) */
  view: 'all' | 'none' | number
  ready: boolean
  engine: string
  model: string
  /** 서재에서 '이 폴더로 대화'로 만든 대화: 열고 나면 onOpened */
  openId: number | null
  onOpened: () => void
  onOpenSettings: (tab?: string) => void
  /** 논문을 가져왔거나 요약 만들기를 시작해 서재를 다시 읽어야 할 때 */
  onLibraryChanged: () => void
  batch: Job | null
  onBatch: (job: Job) => void
  onStopBatch: () => void
  /** 사이드바 맨 위(로고·접기)와 맨 아래(여러 논문 대화·설정): 서재 사이드바와 같은 것 */
  sideTop: ReactNode
  sideBottom: ReactNode
  /** 대화 머리 맨 앞: 접은 사이드바 열기(서재 위 막대와 같은 것) */
  topStart: ReactNode
  /** '‹ 서재': 사이드바를 서재 것으로 되돌린다 */
  onLibrary: () => void
}

const CHAT_KEY = 'pl-chat'
/** 서재 화면에서 보던 탭(Library가 읽고 쓴다) */
export const LIB_TAB_KEY = 'pl-lib-tab'
const NO_PAGES: Record<string, Record<string, number>> = {}
type Filter = 'all' | 'none' | number
/** 한 대화에 넣을 수 있는 논문 수. shortcut: 서버 chats.MAX_PAPERS를 옮겨 적음(바꾸면 함께) */
const MAX_PAPERS = 30
// 요약 없는 논문: 요약 대신 본문을 보낸다(chats.build_context: 다 들어가면 전부, 길이 한도를 넘으면 초록·결론 같은 중요한 절부터). 알림 글은 사전의 'mc.noSumTip'
// 대화 목록의 날짜 묶음 이름은 사전의 'mc.groups'(groupOf가 돌려주는 차례)

/** 사전의 배열 글: 홀수 번째 조각을 굵게 */
const rich = (parts: string[]) => parts.map((s, i) => (i % 2 ? <b key={i}>{s}</b> : s))

function savedChat(): number | null {
  const v = pref(CHAT_KEY, '')
  return /^\d+$/.test(v) ? Number(v) : null
}
function remember(id: number | null) {
  try {
    if (id == null) localStorage.removeItem(CHAT_KEY)
    else localStorage.setItem(CHAT_KEY, String(id))
  } catch {
    /* empty */
  }
}

/** 논문 화면 주소. chat이 있으면 읽기 화면 오른쪽 AI 패널에 그 대화를 붙여 연다(#/paper/<논문>/<문단>?chat=<대화>) */
export function paperHash(pid: string, seg?: string, chat?: number | null) {
  return `#/paper/${pid}${seg ? `/${seg}` : ''}${chat ? `?chat=${chat}` : ''}`
}

/** 읽기 화면의 '크게 보기': 서재의 '여러 논문 대화' 탭에서 이 대화를 연다(Library·MultiChat이 켜질 때 읽는 값) */
/** '요약 한꺼번에 만들기'가 도는 동안 보이는 한 줄(서재와 여러 논문 대화가 같이 쓴다) */
export function batchText(b: Job) {
  // 여러 편이 함께 돌아 '몇 번째'가 아니라 끝난 수
  return t('mc.batch')(b.kind === 'summary-translate-batch', b.done, b.total) + (b.message ? `: ${b.message}` : '')
}

export function openChatInLibrary(id: number) {
  setPref(LIB_TAB_KEY, 'chats')
  setPref(CHAT_KEY, String(id))
  location.hash = '#/'
}

/** 여러 논문 대화의 모델: 질문(qa) 모델. API 키 방식으로 설정해 두었으면 Claude Code 기본값(서버 ai.multi_model과 같음) */
export function chatModel(settings: SettingsView | null) {
  if (!settings) return 'sonnet'
  return settings.settings.engine === 'api' ? settings.engineDefaults?.claude_code?.models.qa || 'sonnet' : settings.settings.models.qa || 'sonnet'
}

// 근거를 눌러 다른 화면으로 갈 때 보던 답과 그 안의 위치. 돌아오거나 읽기 화면 오른쪽에서 다시 열면 그 자리로(30분 동안)
const scrollMemo = new Map<number, { msg: number; ratio: number; at: number }>()

/** 논문 이름을 짧게(대화 위 논문 목록용): 'BERT: Pre-training …' → 'BERT' */
function shortName(title: string) {
  const t = (title || '').replace(/\s+/g, ' ').trim()
  const head = t.split(/: | - | — /)[0]
  if (head !== t && head.length >= 2 && head.length <= 30) return head
  return t.length > 34 ? t.slice(0, 32).trimEnd() + '…' : t
}

/** 이름 칸: Enter나 다른 곳을 누르면 저장, Esc는 그만두기(한글 조합 중 Enter는 무시) */
function NameInput({ initial, onDone }: { initial: string; onDone: (name: string | null) => void }) {
  const [v, setV] = useState(initial)
  const ended = useRef(false)
  const end = (name: string | null) => {
    if (ended.current) return
    ended.current = true
    onDone(name)
  }
  return (
    <input
      className="mc-name"
      autoFocus
      value={v}
      maxLength={80}
      placeholder={t('mc.namePh')}
      spellCheck={false}
      aria-label={t('mc.nameAria')}
      onChange={(e) => setV(e.target.value)}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing || e.keyCode === 229) return
        if (e.key === 'Enter') end(v.trim())
        else if (e.key === 'Escape') end(null)
      }}
      onBlur={() => end(v.trim())}
    />
  )
}

/** 근거 칩과 논문 목록의 짧은 이름: 첫 저자 성 + 연도('Cram 2023'). 같은 이름이 둘 넘으면 논문 번호 차례로 a, b('Cram 2023b').
 *  저자를 모르면(서재 줄이 아직 없음) 짧은 제목. 뺀 논문도 넣어 지어 이름이 바뀌지 않게 한다 */
function citeNames(list: ChatPaper[], byId: Map<string, Paper>): Record<number, string> {
  const base = list.map((x): [number, string] => {
    const p = byId.get(x.id)
    const first = (p?.authors || '').split(/,|;| and | & /)[0].replace(/\s+et al\.?$/i, '').replace(/[\d*†‡]+$/, '').trim()
    const sur = first.split(/\s+/).pop() || ''
    return [x.n, sur ? `${sur} ${p?.year || ''}`.trim() : shortName(x.title)]
  })
  const out: Record<number, string> = {}
  for (const [n, b] of base) {
    const same = base.filter(([, v]) => v === b).map(([k]) => k)
    out[n] = same.length > 1 ? b + 'abcdefghijklmnopqrstuvwxyz'[same.indexOf(n) % 26] : b
  }
  return out
}

/** 마지막으로 바뀐 때로 묶음: 오늘 / 어제 / 지난 7일 / 지난 30일 / 더 이전(사전 'mc.groups'의 차례) */
function groupOf(t: number) {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  const day = d.getTime() / 1000
  return t >= day ? 0 : t >= day - 86400 ? 1 : t >= day - 6 * 86400 ? 2 : t >= day - 29 * 86400 ? 3 : 4
}
/** 목록 줄의 날짜: 오늘은 시각, 올해는 '11월 23일', 그 앞은 해까지(화면 언어의 꼴로) */
function dateLabel(t: number) {
  const d = new Date(t * 1000)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
  return d.toLocaleDateString(locale(), { year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric', month: 'short', day: 'numeric' })
}

/** 메뉴 한 줄(null은 구분선). on이 있으면 고른 것에 체크, depth는 폴더 나무 들여쓰기 */
type MenuItem = { label: string; run: () => void; icon?: ReactNode; hint?: string; on?: boolean; danger?: boolean; disabled?: boolean; depth?: number } | null

/** 단추에 붙어 뜨는 작은 메뉴(서재 메뉴와 같은 모양). 바깥을 누르거나 Esc·굴리기·창 크기 바꾸기로 닫는다. 위아래 화살표로 옮겨 다닌다 */
function PopMenu({ anchor, label, items, onClose, left }: { anchor: HTMLElement; label: string; items: MenuItem[]; onClose: () => void; left?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    const r = anchor.getBoundingClientRect()
    const w = el.offsetWidth
    const h = el.offsetHeight
    const y = r.bottom + 4 + h > innerHeight - 8 ? r.top - 4 - h : r.bottom + 4
    el.style.left = `${Math.max(8, Math.min(left ? r.left : r.right - w, innerWidth - w - 8))}px`
    el.style.top = `${Math.max(8, y)}px`
    el.querySelector<HTMLElement>('[aria-checked="true"], button:not(:disabled)')?.focus({ preventScroll: true })
  }, [])
  useEffect(() => {
    const out = (e: Event) => !ref.current?.contains(e.target as Node) && !anchor.contains(e.target as Node) && onClose()
    const close = () => onClose()
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
        anchor.focus({ preventScroll: true })
      } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        const bs = [...(ref.current?.querySelectorAll<HTMLElement>('button:not(:disabled)') || [])]
        const i = bs.indexOf(document.activeElement as HTMLElement)
        bs[(i + (e.key === 'ArrowDown' ? 1 : bs.length - 1) + bs.length) % bs.length]?.focus()
      }
    }
    document.addEventListener('pointerdown', out)
    document.addEventListener('keydown', key, true)
    window.addEventListener('scroll', out, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', out)
      document.removeEventListener('keydown', key, true)
      window.removeEventListener('scroll', out, true)
      window.removeEventListener('resize', close)
    }
  }, [])
  return createPortal(
    <div className="ctx-menu" role="menu" aria-label={label} ref={ref}>
      {items.map((it, i) =>
        it ? (
          <button
            key={i}
            type="button"
            role={it.on !== undefined ? 'menuitemradio' : 'menuitem'}
            aria-checked={it.on}
            disabled={it.disabled}
            className={it.danger ? 'danger' : undefined}
            style={it.depth ? { paddingLeft: 12 + it.depth * 16 } : undefined}
            onClick={() => {
              onClose()
              anchor.focus({ preventScroll: true })
              it.run()
            }}
          >
            {it.icon ? <span className="mi-ic">{it.icon}</span> : null}
            <span className="mi-label">{it.label}</span>
            {it.hint ? <span className="mi-hint">{it.hint}</span> : null}
            {it.on !== undefined ? <span className="mi-check">{it.on ? <IconCheck /> : null}</span> : null}
          </button>
        ) : (
          <div key={i} className="sep" role="separator" />
        ),
      )}
    </div>,
    document.body,
  )
}

/** 대화 지우기 확인(되돌릴 수 없음). 열리면 '그대로 두기'에 초점, Esc나 바깥을 누르면 그대로 둔다 */
function DeleteDialog({ chat, onDone }: { chat: Chat; onDone: (yes: boolean) => void }) {
  const no = useRef<HTMLButtonElement>(null)
  useEffect(() => no.current?.focus(), [])
  return createPortal(
    <div
      className="mc-dlg-back"
      onPointerDown={(e) => e.target === e.currentTarget && onDone(false)}
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return
        e.stopPropagation()
        onDone(false)
      }}
    >
      <div className="mc-dlg" role="alertdialog" aria-modal="true" aria-labelledby="mc-dlg-h" aria-describedby="mc-dlg-p">
        <h3 id="mc-dlg-h">{t('mc.del.title')}</h3>
        <p id="mc-dlg-p">{t('mc.del.body')(chat.title, chat.questions)}</p>
        <div className="mc-dlg-acts">
          <button ref={no} type="button" className="btn small" onClick={() => onDone(false)}>
            {t('mc.del.keep')}
          </button>
          <button type="button" className="btn small fill-danger" onClick={() => onDone(true)}>
            <IconTrash /> {t('c.delete')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}

/** 논문 고르기(새 대화의 '논문 골라서', 대화의 '논문 더하기'): 서재 줄처럼 두 줄. 제목·저자·학술지·방법·키워드로 찾고(서재 검색과 같음) 폴더로 거른다.
 *  고른 차례를 지킨다(대화의 논문 번호가 그 차례) */
function PaperPicker({
  papers,
  folders,
  picked,
  onPick,
  filter,
  onFilter,
  exclude,
}: {
  papers: Paper[]
  folders: Folder[]
  picked: string[]
  onPick: (ids: string[]) => void
  filter: Filter
  onFilter: (f: Filter) => void
  exclude?: Set<string>
}) {
  const [q, setQ] = useState('')
  const [menu, setMenu] = useState<HTMLElement | null>(null)
  const words = searchWords(q)
  const pool = papers.filter((p) => !exclude?.has(p.id) && p.status !== 'error')
  const shown = pool.filter((p) => inView(p, filter, folders) && (!words.length || matchPaper(p, words)))
  const all = shown.length > 0 && shown.every((p) => picked.includes(p.id))
  const toggle = (id: string) => onPick(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id])
  const fname = new Map(folders.map((f) => [f.id, f.name]))
  const counts = folderCounts(pool, folders)
  const unfiled = pool.filter((p) => !p.folderIds.length).length
  const label = filter === 'all' ? t('mc.allFolders') : filter === 'none' ? t('lib.noFolder') : fname.get(filter) || t('mc.allFolders')
  return (
    <>
      <div className="mc-pk-tools">
        <label className="mc-pk-search">
          <IconSearch className="mc-pk-search-ic" />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('mc.pk.ph')} aria-label={t('mc.pk.aria')} autoComplete="off" spellCheck={false} />
        </label>
        <button
          type="button"
          className={'btn small mc-pk-filter' + (filter === 'all' ? '' : ' on')}
          aria-haspopup="menu"
          aria-expanded={!!menu}
          title={t('mc.pk.filter')}
          onClick={(e) => setMenu(menu ? null : e.currentTarget)}
        >
          <IconFolder />
          <span>{label}</span>
          <IconDown className="chev" />
        </button>
        <button
          type="button"
          className="btn small ghost"
          disabled={!shown.length}
          onClick={() => onPick(all ? picked.filter((id) => !shown.some((p) => p.id === id)) : [...picked, ...shown.map((p) => p.id).filter((id) => !picked.includes(id))])}
        >
          {all ? t('mc.pk.none') : t('mc.pk.all')}
        </button>
      </div>
      <ul className="mc-pk-list" aria-label={t('mc.pk.list')}>
        {shown.map((p) => {
          const on = picked.includes(p.id)
          const fn = p.folderIds.map((id) => fname.get(id)).filter(Boolean)
          return (
            <li key={p.id}>
              <label className={'mc-pk-row' + (on ? ' on' : '')}>
                <input type="checkbox" checked={on} onChange={() => toggle(p.id)} />
                <span className="mc-pk-txt">
                  <span className="mc-pk-title" title={p.title}>
                    {p.title}
                  </span>
                  <span className="mc-pk-sub">
                    {p.authors ? <span className="mc-pk-who">{p.authors}</span> : null}
                    {p.year ? <span>{p.year}</span> : null}
                    {fn.length ? (
                      <span className="mc-pk-folder">
                        <IconFolder />
                        <span className="mc-pk-fn">{fn.join(', ')}</span>
                      </span>
                    ) : null}
                    {p.status === 'analyzing' ? (
                      <span className="mc-warn">{t('lib.analyzing')}</span>
                    ) : !p.hasSummary ? (
                      <span className="mc-warn" title={t('mc.noSumTip')}>
                        {t('mc.noSum')}
                      </span>
                    ) : null}
                  </span>
                </span>
              </label>
            </li>
          )
        })}
        {!shown.length ? <li className="mc-pk-none">{t('mc.pk.empty')}</li> : null}
      </ul>
      {menu ? (
        <PopMenu
          anchor={menu}
          left
          label={t('mc.pk.filter')}
          onClose={() => setMenu(null)}
          items={[
            { label: t('mc.allFolders'), hint: t('c.papers')(pool.length), on: filter === 'all', run: () => onFilter('all') },
            ...folderTree(folders).map((r) => ({ label: r.f.name, icon: <IconFolder />, depth: r.depth, hint: t('c.papers')(counts.get(r.f.id) || 0), on: filter === r.f.id, run: () => onFilter(r.f.id) })),
            ...(unfiled ? [{ label: t('lib.noFolder'), hint: t('c.papers')(unfiled), on: filter === 'none', run: () => onFilter('none') }] : []),
          ]}
        />
      ) : null}
    </>
  )
}

/** 아래에 붙은 질문 칸(글 길이만큼 늘어남). AI가 연결되지 않았으면 칸 대신 그 까닭과 '설정 열기'. 모델 이름은 마우스를 올릴 때만 */
function Composer(p: {
  ready: boolean
  text: string
  onText: (t: string) => void
  onSend: () => void
  canSend: boolean
  /** 보낼 수 없는 까닭(빨간 글 대신 옅은 한 줄) */
  why?: string
  placeholder: string
  streaming?: boolean
  onStop?: () => void
  model: string
  engine: string
  onOpenSettings: (tab?: string) => void
  compact?: boolean
}) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const ta = ref.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight + 2, 200) + 'px'
  }, [p.text, p.ready])
  if (!p.ready)
    return (
      <div className="mc-cmp-off">
        <IconBulb className="mc-cmp-off-ic" />
        <span>{t('mc.off')}</span>
        <button type="button" className="btn small" onClick={() => p.onOpenSettings('ai')}>
          {t('mc.openSettings')}
        </button>
      </div>
    )
  return (
    <>
      <div className="mc-cmp">
        <textarea
          ref={ref}
          rows={1}
          value={p.text}
          placeholder={p.placeholder}
          aria-label={t('mc.q')}
          onChange={(e) => p.onText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return
            e.preventDefault()
            if (p.canSend) p.onSend()
          }}
        />
        {p.streaming ? (
          <button type="button" className="mc-cmp-send stop" onClick={p.onStop} aria-label={t('c.stop')} title={t('c.stop')}>
            <IconStop />
          </button>
        ) : (
          <button type="button" className="mc-cmp-send" onClick={p.onSend} disabled={!p.canSend} aria-label={t('c.send')} title={t('mc.sendEnter')}>
            <IconSend />
          </button>
        )}
      </div>
      <div className="mc-cmp-hint">
        {p.why ? <span className="mc-cmp-why">{p.why}</span> : null}
        {p.compact ? null : <span className="mc-cmp-keys">{t('mc.keys')}</span>}
        <span className="mc-cmp-privacy" title={t('mc.privacyTitle')(p.model, p.engine === 'api')}>
          {t('mc.privacy')}
        </span>
      </div>
    </>
  )
}

/** 근거 표시 → 쪽, 글, 논문, 열 주소, 짧은 이름. 저장된 답은 payload.cites, 쓰는 중인 답은 start 때 받은 쪽 번호(pages) */
function lookupFor(chat: Chat, payload: any, pages: Record<string, Record<string, number>>, names: Record<number, string>): MultiLookup {
  return (n, seg) => {
    const paper = chat.papers.find((x) => x.n === n)
    if (!paper) return null
    const saved = payload?.cites?.[`${n}:${seg}`] as [number, string] | undefined
    const page = saved?.[0] ?? pages[String(n)]?.[seg]
    if (!page) return null
    return { page, text: saved?.[1] || '', title: paper.title, href: paper.missing ? null : paperHash(paper.id, seg, chat.id), who: names[n] || `P${n}` }
  }
}

function Answer({ md, payload, chat, pages, names }: { md: string; payload: any; chat: Chat; pages: Record<string, Record<string, number>>; names: Record<number, string> }) {
  const html = useMemo(() => renderAnswer(md, [], undefined, lookupFor(chat, payload, pages, names)), [md, payload, chat, pages, names])
  return <div className="answer" dangerouslySetInnerHTML={{ __html: html }} />
}

/** 답을 만들 때 본문을 다 넣지 못한 논문 알림 */
function ContextNote({ ctx, names }: { ctx: ChatContext[] | undefined; names: Record<number, string> }) {
  const all = ctx || []
  const part = all.filter((c) => c.text === 'partial').map((c) => c.n)
  const none = all.filter((c) => c.text === 'none').map((c) => c.n)
  if (!part.length && !none.length) return null
  const list = (ns: number[]) => (ns.length > 1 && ns.length === all.length ? t('mc.ctx.all')(ns.length) : ns.map((n) => names[n] || `P${n}`).join(', '))
  return (
    <span className="mc-a-ctx" title={t('mc.ctx.title')}>
      {[part.length ? t('mc.ctx.part')(list(part)) : '', none.length ? t('mc.ctx.none')(list(none)) : ''].filter(Boolean).join(' · ')}
    </span>
  )
}

/** 대화창 하나(질문과 답). 서재의 '여러 논문 대화'와 읽기 화면 오른쪽 AI 패널의 '여러 논문' 탭(compact)에서 함께 쓴다 */
type RoomProps = {
  chatId: number
  /** 읽기 화면 오른쪽의 좁은 칸: 이름 바꾸기·지우기·논문 더하기·빼기·관련 논문은 서재에서만('크게 보기') */
  compact?: boolean
  /** 서재 논문(분석 상태·요약 여부·저자). 읽기 화면에서는 null(그때는 짧은 이름을 지으려고 한 번 따로 읽는다) */
  papers: Paper[] | null
  folders: Folder[]
  ready: boolean
  engine: string
  model: string
  /** 읽기 화면에서 보고 있는 논문: 이 논문의 근거는 화면을 바꾸지 않고 그 자리로 옮겨 간다(onCiteHere) */
  currentPid?: string
  onCiteHere?: (seg: string) => void
  onOpenSettings: (tab?: string) => void
  onLibraryChanged?: () => void
  batch?: Job | null
  onBatch?: (job: Job) => void
  onStopBatch?: () => void
  /** 대화 목록을 다시 읽을 때(이름·논문·질문 수가 바뀜) */
  onChanged?: () => void
  /** 대화가 지워졌거나 없을 때 */
  onGone?: () => void
  /** 답을 쓰는 동안(또는 다른 화면에서 보낸 질문의 답을 기다리는 동안) true */
  onBusy?: (busy: boolean) => void
  /** 머리 맨 앞(휴대폰의 '대화 목록으로', 접은 사이드바 열기) */
  head?: ReactNode
  /** ⋯의 '대화 지우기'(확인 창은 여러 논문 대화가 띄운다) */
  onAskDelete?: (chat: Chat) => void
  /** 목록 줄의 ⋯에서 '이름 바꾸기'로 열었음: 이름 칸을 바로 연다 */
  startRename?: boolean
  onRenameStarted?: () => void
  /** 새 대화의 첫 질문: 대화를 읽으면 바로 보낸다 */
  firstQuestion?: string
  onFirstAsked?: () => void
  /** 첫 질문을 서버가 받기 전에 거절함(읽을 논문이 없음, AI 연결 안 됨 등). 대화에는 아무것도 저장되지 않았다 */
  onFirstRefused?: (why: string) => void
}

export function ChatRoom(p: RoomProps) {
  const id = p.chatId
  const [chat, setChat] = useState<Chat | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [text, setText] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [elsewhere, setElsewhere] = useState(false) // 다른 화면에서 보낸 질문의 답을 기다리는 중
  const [error, setError] = useState<string | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [panel, setPanel] = useState(false) // '논문 N편 ▾'를 펼침
  const [adding, setAdding] = useState(false) // 그 안의 '논문 더하기'
  const [addPick, setAddPick] = useState<string[]>([])
  const [addFilter, setAddFilter] = useState<Filter>('all')
  const [menu, setMenu] = useState<HTMLElement | null>(null) // 머리의 ⋯
  const [qOpen, setQOpen] = useState<Set<number>>(() => new Set()) // '모두 보기'로 펼친 긴 질문
  const [lib, setLib] = useState<Paper[] | null>(null) // 읽기 화면에서 읽은 서재(짧은 이름의 저자·연도)
  const [relOpen, setRelOpen] = useState(false)
  const [related, setRelated] = useState<{ library: RelatedPaper[]; query: string } | null>(null)
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<FoundPaper[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [imported, setImported] = useState<Record<string, { busy?: boolean; pid?: string; error?: string }>>({}) // 바깥 논문 가져오기(주소별)
  const abortRef = useRef<AbortController | null>(null)
  const livePages = useRef<Record<string, Record<string, number>>>({}) // 쓰는 중인 답의 근거 쪽 번호(start 때 받음)
  const listRef = useRef<HTMLDivElement>(null)
  const popRef = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const restoreRef = useRef<{ msg: number; ratio: number } | null>(null)
  const firstSent = useRef(false)

  const papers = p.papers || lib
  const byId = useMemo(() => new Map((papers || []).map((x) => [x.id, x])), [papers])
  const busy = streaming || elsewhere
  useEffect(() => p.onBusy?.(busy), [busy])
  useEffect(() => {
    if (!p.papers) get<{ papers: Paper[] }>('/api/papers').then((r) => setLib(r.papers), () => {}) // 못 읽으면 짧은 제목으로
  }, [])
  useEffect(() => {
    if (!p.startRename) return
    setRenaming(true)
    p.onRenameStarted?.()
  }, [p.startRename])

  /** 마지막 말이 답 없는 질문이고 15분이 안 됐으면, 다른 화면(서재나 다른 논문)에서 쓰는 중인 답을 기다린다 */
  const answerPending = (ms: ChatMessage[]) => {
    const last = ms[ms.length - 1]
    return !!last && last.role === 'user' && Date.now() / 1000 - last.createdAt < 900
  }
  useEffect(() => {
    let alive = true
    get<{ chat: Chat; messages: ChatMessage[] }>(`/api/chats/${id}`)
      .then((r) => {
        if (!alive) return
        const memo = scrollMemo.get(id)
        restoreRef.current = memo && Date.now() - memo.at < 30 * 60_000 ? memo : null
        setChat(r.chat)
        setMessages(r.messages)
        setElsewhere(answerPending(r.messages))
        follow.current = true
      })
      .catch((e) => {
        if (!alive) return
        if (e instanceof ApiError && e.status === 404) p.onGone?.()
        else setError(e.message)
      })
    return () => {
      alive = false
    }
  }, [id])
  useEffect(() => {
    if (!elsewhere) return
    const t = setInterval(async () => {
      try {
        const r = await get<{ chat: Chat; messages: ChatMessage[] }>(`/api/chats/${id}`)
        if (answerPending(r.messages)) return
        setChat(r.chat)
        setMessages(r.messages)
        setElsewhere(false)
        p.onChanged?.()
      } catch {
        /* 다음 주기에 다시 */
      }
    }, 2000)
    return () => clearInterval(t)
  }, [elsewhere, id])
  // 새 대화: 시작 화면에서 쓴 첫 질문을 보낸다
  useEffect(() => {
    if (!chat || !p.firstQuestion || firstSent.current) return
    firstSent.current = true
    p.onFirstAsked?.()
    ask(p.firstQuestion, false).then((why) => why && p.onFirstRefused?.(why))
  }, [chat?.id])

  // 맨 아래를 보고 있을 때만 새로 쓰이는 답을 따라 내려간다(질문 탭과 같다).
  // 근거를 눌러 다른 화면에 갔다 오면(또는 읽기 화면 오른쪽에서 다시 열면) 그때 보던 답의 그 자리로
  const count = messages.length
  const lastLen = count ? messages[count - 1].content.length : 0
  useEffect(() => {
    follow.current = true
  }, [count])
  useEffect(() => {
    const el = listRef.current
    if (!el) return
    const memo = restoreRef.current
    if (memo) {
      restoreRef.current = null
      const box = el.querySelector(`[data-msg="${memo.msg}"]`) as HTMLElement | null
      if (box) {
        el.scrollTop = Math.max(0, box.offsetTop + memo.ratio * box.offsetHeight - el.clientHeight * 0.35)
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        return
      }
    }
    if (follow.current) el.scrollTop = el.scrollHeight
  }, [count, lastLen, chat?.id, elsewhere])
  // 창 크기가 바뀌거나(휴대폰을 돌리거나 입력 칸이 늘어남) 글 칸이 커져도(답을 다 쓰면 실패 카드에 단추가 생김) 맨 아래를 보고 있었으면 맨 아래에 둔다
  useEffect(() => {
    const el = listRef.current
    if (!el) return
    const ro = new ResizeObserver(() => {
      if (follow.current) el.scrollTop = el.scrollHeight
    })
    ro.observe(el)
    if (el.firstElementChild) ro.observe(el.firstElementChild)
    return () => ro.disconnect()
  }, [chat?.id])
  // '논문 N편 ▾': 바깥을 누르거나 Esc로 닫는다(그 안에서 연 폴더 메뉴는 바깥이 아니다)
  useEffect(() => {
    if (!panel) return
    const close = () => {
      setPanel(false)
      setAdding(false)
    }
    const out = (e: Event) => {
      const t = e.target as Element
      if (!popRef.current?.contains(t) && !t.closest?.('.mc-papers-btn, .ctx-menu')) close()
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && close()
    document.addEventListener('pointerdown', out)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', out)
      document.removeEventListener('keydown', key)
    }
  }, [panel])

  const live = chat ? chat.papers.filter((x) => !x.removed) : []
  const inChat = new Set(live.map((x) => x.id))
  // 서재를 다시 읽을 때마다(분석 중에는 1.5초마다) 답을 새로 그리지 않게, 이름이 실제로 바뀔 때만 새 객체
  const namesKey = chat ? JSON.stringify(citeNames(chat.papers, byId)) : '{}'
  const names = useMemo(() => JSON.parse(namesKey) as Record<number, string>, [namesKey])
  const statusOf = (x: ChatPaper) => (x.missing ? null : byId.get(x.id)?.status ?? x.status)
  const noSummary = !p.compact && p.papers ? live.filter((x) => !x.missing && statusOf(x) === 'ready' && byId.get(x.id) && !byId.get(x.id)!.hasSummary) : []
  const waiting = live.filter((x) => !x.missing && statusOf(x) === 'analyzing')
  const batchRunning = p.batch?.status === 'running'
  /** 논문을 연다. 오른쪽 AI 패널에 이 대화를 붙인 채로 */
  const openPaper = (pid: string, seg?: string) => {
    location.hash = paperHash(pid, seg, id)
  }

  // -- 고치기 --
  const rename = async (title: string | null) => {
    setRenaming(false)
    if (title === null || !chat || title === chat.title) return
    try {
      const r = await send<{ chat: Chat }>('PUT', `/api/chats/${id}`, { title })
      setChat(r.chat)
      p.onChanged?.()
    } catch (e: any) {
      setError(e.message)
    }
  }
  const changePapers = async (body: { add?: string[]; remove?: string[] }) => {
    setError(null)
    try {
      const r = await send<{ chat: Chat }>('PUT', `/api/chats/${id}/papers`, body)
      setChat(r.chat)
      setAdding(false)
      setAddPick([])
      p.onChanged?.()
      if (related) setRelated({ ...related, library: related.library.filter((x) => !(body.add || []).includes(x.id)) })
    } catch (e: any) {
      setError(e.message)
    }
  }
  const makeSummaries = async () => {
    const ids = noSummary.map((x) => x.id)
    if (!ids.length || !confirm(t('mc.sumConfirm')(ids.length))) return
    try {
      const r = await send<{ job: Job }>('POST', '/api/summaries/batch', { ids })
      p.onBatch?.(r.job)
    } catch (e: any) {
      setError(e.message)
    }
  }

  // -- 묻기 --
  /** fromBox: 질문 칸의 글(보내면 칸을 비운다). 다시 보내기·첫 질문은 false.
   *  retry: 다시 보내기. 실패한 질문과 그 오류 칸(마지막 둘)을 빼고 다시 쓴다(서버도 저장된 같은 짝이면 지운다).
   *  서버가 질문을 받기 전에 거절하면(HTTP 오류, 저장된 것 없음) 그 까닭을 돌려준다 */
  const ask = async (question: string, fromBox: boolean, retry = false): Promise<string | undefined> => {
    const q = question.trim()
    if (!q || !chat || busy || !p.ready) return
    const tmpU = -Date.now()
    const tmpA = tmpU - 1
    const now = Date.now() / 1000
    setMessages((m) => [...(retry ? m.slice(0, -2) : m), { id: tmpU, role: 'user', content: q, payload: {}, createdAt: now }, { id: tmpA, role: 'assistant', content: '', payload: {}, createdAt: now, streaming: true, status: 'reading' }])
    if (fromBox) setText('')
    setError(null)
    livePages.current = {}
    follow.current = true
    let acc = ''
    let userId: number | null = null
    let refused: string | undefined
    const patch = (fn: (m: ChatMessage) => ChatMessage) => setMessages((ms) => ms.map((m) => (m.id === tmpA ? fn(m) : m)))
    const fail = (msg: string) => patch((m) => ({ ...m, content: `⚠️ ${msg}`, payload: { ...m.payload, error: true }, streaming: false }))
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setStreaming(true)
    try {
      await stream(
        `/api/chats/${id}/ask`,
        retry ? { question: q, retry } : { question: q },
        (ev) => {
          if (ev.type === 'start') {
            userId = ev.userMessageId
            livePages.current = ev.pages || {}
            patch((m) => ({ ...m, status: 'thinking', payload: { ...m.payload, context: ev.context } }))
          } else if (ev.type === 'status') patch((m) => ({ ...m, status: ev.status }))
          else if (ev.type === 'text') {
            acc += ev.text
            patch((m) => ({ ...m, content: acc }))
          } else if (ev.type === 'done') {
            const msg = ev.message as ChatMessage
            setMessages((ms) => ms.map((m) => (m.id === tmpA ? { ...msg, streaming: false } : m.id === tmpU && userId ? { ...m, id: userId } : m)))
          } else if (ev.type === 'error') fail(ev.message)
        },
        ctrl.signal,
      )
    } catch (e: any) {
      if (e?.name === 'AbortError') patch((m) => ({ ...m, content: (acc || '') + t('mc.aborted'), streaming: false }))
      else {
        if (e instanceof ApiError) refused = e.message
        fail(refused ?? t('mc.error')(String(e?.message || e)))
      }
    } finally {
      patch((m) => ({ ...m, streaming: false }))
      setStreaming(false)
      abortRef.current = null
      p.onChanged?.()
    }
    return refused
  }

  /** 근거 칩의 쪽을 누름: 보던 자리를 기억하고, 지금 읽기 화면에 열린 논문이면 화면을 바꾸지 않고 그 문단으로 */
  const onCite = (e: ReactMouseEvent) => {
    const a = (e.target as HTMLElement).closest('a.mc-ct-p') as HTMLAnchorElement | null
    if (!a) return
    const box = a.closest('[data-msg]') as HTMLElement | null
    if (box) {
      const ratio = (a.getBoundingClientRect().top - box.getBoundingClientRect().top) / Math.max(1, box.offsetHeight)
      scrollMemo.set(id, { msg: Number(box.dataset.msg), ratio, at: Date.now() })
    }
    const m = (a.getAttribute('href') || '').match(/^#\/paper\/([0-9a-f]+)\/(s\d+)/)
    if (m && m[1] === p.currentPid && p.onCiteHere && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      e.preventDefault()
      p.onCiteHere(m[2])
    }
  }

  // -- 관련 논문 --
  const openRelated = async () => {
    setRelOpen(true)
    if (related) return
    try {
      const r = await get<{ library: RelatedPaper[]; query: string }>(`/api/chats/${id}/related`)
      setRelated(r)
      setQuery((q) => q || r.query)
    } catch (e: any) {
      setRelated({ library: [], query: '' })
      setSearchError(e.message)
    }
  }
  const search = async () => {
    const q = query.trim()
    if (!q || searching) return
    setSearching(true)
    setSearchError(null)
    try {
      const r = await send<{ results: FoundPaper[] }>('POST', '/api/related/search', { query: q })
      setFound(r.results)
    } catch (e: any) {
      setSearchError(e.message)
    } finally {
      setSearching(false)
    }
  }
  const importPdf = async (f: FoundPaper) => {
    setImported((s) => ({ ...s, [f.pdf]: { busy: true } }))
    try {
      const r = await send<{ paper: Paper }>('POST', '/api/papers/import-url', { url: f.pdf })
      setImported((s) => ({ ...s, [f.pdf]: { pid: r.paper.id } }))
      p.onLibraryChanged?.()
    } catch (e: any) {
      setImported((s) => ({ ...s, [f.pdf]: { error: e.message } }))
    }
  }

  if (!chat)
    return (
      <div className={'mc-conv' + (p.compact ? ' compact' : '')}>
        <header className="mc-head">{p.head}</header>
        <div className="mc-scroll">
          <div className="mc-col">
            <p className={error ? 'error-text' : 'muted'}>{error || t('c.loading')}</p>
          </div>
        </div>
      </div>
    )

  const relatedPanel = relOpen ? (
    <aside className="mc-related" aria-label={t('mc.rel.title')}>
      <div className="mc-related-head">
        <b>{t('mc.rel.title')}</b>
        <button className="btn icon small ghost" onClick={() => setRelOpen(false)} aria-label={t('c.close')} title={t('c.close')}>
          <IconClose />
        </button>
      </div>
      <h4>{t('mc.rel.lib')}</h4>
      {!related ? (
        <div className="job-line">
          <span className="spinner" /> {t('mc.rel.loading')}
        </div>
      ) : !related.library.length ? (
        <p className="muted small">{t('mc.rel.none')}</p>
      ) : (
        <ul className="mc-found">
          {related.library.map((r) => (
            <li key={r.id}>
              <button className="mc-found-title" onClick={() => openPaper(r.id)} title={t('mc.rel.openTitle')}>
                {r.title}
              </button>
              {r.shared.length ? <div className="muted small">{t('mc.rel.shared')(r.shared.join(', '))}</div> : null}
              <div className="mc-found-act">
                <button className="btn small" onClick={() => changePapers({ add: [r.id] })} disabled={busy}>
                  <IconPlus /> {t('mc.rel.add')}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <h4>{t('mc.rel.web')}</h4>
      <div className="mc-search">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && search()}
          placeholder={t('mc.rel.ph')}
          aria-label={t('mc.rel.aria')}
        />
        <button className="btn small primary" onClick={search} disabled={!query.trim() || searching}>
          {searching ? <span className="spinner" /> : <IconSearch />} {t('c.search')}
        </button>
      </div>
      <p className="muted tiny">{t('mc.rel.note')}</p>
      {searchError ? <p className="error-text">{searchError}</p> : null}
      {found && !found.length ? <p className="muted small">{t('mc.rel.noneFound')}</p> : null}
      {found?.length ? (
        <ul className="mc-found">
          {found.map((f, i) => {
            const st = f.pdf ? imported[f.pdf] : undefined
            const pid = f.inLibrary || st?.pid
            return (
              <li key={i}>
                {f.url ? (
                  <a className="mc-found-title" href={f.url} target="_blank" rel="noopener noreferrer">
                    {f.title}
                  </a>
                ) : (
                  <span className="mc-found-title">{f.title}</span>
                )}
                <div className="muted small">{[f.authors, f.year, f.venue, f.cited ? t('mc.rel.cited')(f.cited.toLocaleString(locale())) : ''].filter(Boolean).join(' · ')}</div>
                {f.abstract ? <div className="mc-found-abs">{f.abstract}</div> : null}
                <div className="mc-found-act">
                  {pid ? (
                    <>
                      <span className="chip">{f.inLibrary ? t('mc.rel.inLib') : t('mc.rel.added')}</span>
                      {inChat.has(pid) ? (
                        <span className="chip">{t('mc.rel.inChat')}</span>
                      ) : (
                        <button className="btn small" onClick={() => changePapers({ add: [pid] })} disabled={busy}>
                          <IconPlus /> {t('mc.rel.add')}
                        </button>
                      )}
                    </>
                  ) : f.pdf ? (
                    <button className="btn small" onClick={() => importPdf(f)} disabled={!!st?.busy} title={f.pdf}>
                      {st?.busy ? (
                        <>
                          <span className="spinner" /> {t('mc.rel.importing')}
                        </>
                      ) : (
                        t('mc.rel.import')
                      )}
                    </button>
                  ) : (
                    <span className="muted tiny">{t('mc.rel.noPdf')}</span>
                  )}
                </div>
                {st?.error ? <p className="error-text">{st.error}</p> : null}
              </li>
            )
          })}
        </ul>
      ) : null}
    </aside>
  ) : null

  /** '논문 N편 ▾'를 펼친 칸: P 번호·짧은 이름·제목·쪽 수, 빼기, 논문 더하기(그 자리에서 고르기), 관련 논문 찾기 */
  const pop = panel ? (
    <div className="mc-pop" id={`mc-pop-${id}`} ref={popRef}>
      {adding && papers ? (
        <>
          <div className="mc-pop-pick">
            <PaperPicker papers={papers} folders={p.folders} picked={addPick} onPick={setAddPick} filter={addFilter} onFilter={setAddFilter} exclude={inChat} />
          </div>
          <div className="mc-pp-foot">
            <span className="muted small">{t('mc.pp.picked')(addPick.length)}</span>
            <span className="grow" />
            <button
              type="button"
              className="btn small"
              onClick={() => {
                setAdding(false)
                setAddPick([])
              }}
            >
              {t('c.cancel')}
            </button>
            <button type="button" className="btn small primary" disabled={!addPick.length || busy} onClick={() => changePapers({ add: addPick })}>
              {addPick.length ? t('mc.pp.add')(addPick.length) : t('mc.pp.pick')}
            </button>
          </div>
        </>
      ) : (
        <>
          <ul className="mc-pp-list" aria-label={t('mc.pp.aria')}>
            {live.map((x) => {
              const lp = byId.get(x.id)
              const here = x.id === p.currentPid
              const st = statusOf(x)
              const body = (
                <>
                  <span className="mc-pp-n">P{x.n}</span>
                  <span className="mc-pp-txt">
                    <span className="mc-pp-title">{x.title}</span>
                    <span className="mc-pp-sub">
                      <b>{names[x.n]}</b>
                      {lp?.pages ? ` · ${t('c.pages')(lp.pages)}` : ''}
                      {x.missing ? (
                        <>
                          {' · '}
                          <span className="mc-warn">{t('mc.pp.missing')}</span>
                        </>
                      ) : st === 'analyzing' ? (
                        <>
                          {' · '}
                          <span className="mc-warn">{t('lib.analyzing')}</span>
                        </>
                      ) : lp && st === 'ready' && !lp.hasSummary ? (
                        <>
                          {' · '}
                          <span className="mc-warn" title={t('mc.noSumTip')}>
                            {t('mc.noSum')}
                          </span>
                        </>
                      ) : null}
                      {here ? ` · ${t('mc.pp.here')}` : ''}
                    </span>
                  </span>
                </>
              )
              return (
                <li key={x.n} className={'mc-pp-row' + (x.missing ? ' gone' : '') + (here ? ' here' : '')}>
                  {x.missing || here ? (
                    <div className="mc-pp-open">{body}</div>
                  ) : (
                    <button type="button" className="mc-pp-open" onClick={() => openPaper(x.id)} title={t('mc.pp.openTitle')(x.title)}>
                      {body}
                    </button>
                  )}
                  {!p.compact && live.length > 1 ? (
                    <button type="button" className="mc-pp-x" onClick={() => changePapers({ remove: [x.id] })} disabled={busy} aria-label={t('mc.pp.removeAria')(x.title)} title={t('mc.pp.remove')}>
                      <IconClose />
                    </button>
                  ) : null}
                </li>
              )
            })}
          </ul>
          <div className="mc-pp-foot">
            {!p.compact ? (
              <>
                <button type="button" className="btn small ghost" onClick={() => setAdding(true)} disabled={busy || !papers}>
                  <IconPlus /> {t('mc.pp.addPapers')}
                </button>
                <button
                  type="button"
                  className="btn small ghost"
                  onClick={() => {
                    setPanel(false)
                    openRelated()
                  }}
                >
                  <IconSearch /> {t('mc.rel.title')}
                </button>
              </>
            ) : null}
            <span className="grow" />
            <span className="muted tiny mc-pp-hint">{t('mc.pp.hint')}</span>
          </div>
        </>
      )}
    </div>
  ) : null

  const lastIdx = messages.length - 1
  const waitText = (s?: string) => (s === 'reading' ? t('mc.wait.reading')(live.length) : s === 'thinking' ? t('mc.wait.thinking') : t('mc.wait.writing'))

  return (
    <div className={'mc-conv' + (p.compact ? ' compact' : '')}>
      <header className="mc-head">
        {p.head}
        {renaming && !p.compact ? (
          <NameInput initial={chat.titleAuto ? '' : chat.title} onDone={rename} />
        ) : p.compact ? (
          <h2 className="mc-h1">
            <span className="mc-title static" title={chat.title}>
              {chat.title}
            </span>
          </h2>
        ) : (
          <h1 className="mc-h1">
            <button type="button" className="mc-title" onClick={() => setRenaming(true)} title={t('mc.renameTitle')(chat.title, chat.titleAuto)}>
              {chat.title}
            </button>
          </h1>
        )}
        <button
          type="button"
          className={'mc-papers-btn' + (panel ? ' on' : '')}
          aria-expanded={panel}
          aria-controls={`mc-pop-${id}`}
          onClick={() => {
            setPanel(!panel)
            setAdding(false)
          }}
        >
          {t('mc.papersBtn')(live.length)}
          {waiting.length ? <span className="spinner" title={t('mc.analyzingSome')} /> : null}
          <IconDown className="chev" />
        </button>
        <span className="grow" />
        {p.compact ? (
          <button type="button" className="btn small ghost" onClick={() => openChatInLibrary(id)} title={t('mc.bigTitle')}>
            {t('mc.big')}
          </button>
        ) : (
          <button type="button" className="icon-btn" aria-haspopup="menu" aria-expanded={!!menu} aria-label={t('mc.menu')} title={t('mc.menu')} onClick={(e) => setMenu(menu ? null : e.currentTarget)}>
            <IconMore />
          </button>
        )}
      </header>
      {pop}
      <div
        className="mc-scroll"
        ref={listRef}
        onClick={onCite}
        onScroll={(e) => {
          const el = e.currentTarget
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        }}
      >
        <div className="mc-col">
          {!messages.length && !elsewhere ? (
            <div className="mc-th-empty">
              <p>{t('mc.th.intro')(live.length, p.ready)}</p>
              {p.ready ? (
                <div className="mc-ex" aria-label={t('mc.th.exAria')}>
                  {(live.length > 1 ? t('mc.examples') : [t('mc.example1')]).map((ex) => (
                    <button key={ex} type="button" className="mc-ex-b" onClick={() => setText(ex)}>
                      {ex}
                    </button>
                  ))}
                </div>
              ) : null}
              <p className="muted tiny">{t('mc.th.note')}</p>
            </div>
          ) : null}
          {messages.map((m, i) => {
            if (m.role === 'user') {
              const long = m.content.length > 260 || m.content.split('\n').length > 6
              const open = qOpen.has(m.id)
              return (
                <div key={m.id} className="mc-q" data-msg={m.id}>
                  <div className="mc-q-b">
                    <div className={'mc-q-t' + (long && !open ? ' clamp' : '')}>{m.content.trim()}</div>
                  </div>
                  {long ? (
                    <button
                      type="button"
                      className="mc-q-more"
                      aria-expanded={open}
                      onClick={() =>
                        setQOpen((s) => {
                          const n = new Set(s)
                          if (open) n.delete(m.id)
                          else n.add(m.id)
                          return n
                        })
                      }
                    >
                      {open ? t('mc.q.less') : t('lib.showAll')}
                    </button>
                  ) : null}
                </div>
              )
            }
            if (!m.streaming && (m.payload?.error || m.content.startsWith('⚠️'))) {
              const q = messages
                .slice(0, i)
                .reverse()
                .find((x) => x.role === 'user')?.content
              return (
                <div key={m.id} className="mc-a-err" role="alert" data-msg={m.id}>
                  <IconAlert className="mc-a-err-ic" />
                  <div>
                    <b>{t('mc.err.title')}</b> {m.content.replace(/^⚠️\s*/, '')}
                    {i === lastIdx && q && !busy ? (
                      <div className="mc-a-err-acts">
                        <button type="button" className="btn small" onClick={() => ask(q, false, true)} disabled={!p.ready}>
                          <IconRetry /> {t('mc.err.retry')}
                        </button>
                        <button type="button" className="btn small ghost" onClick={() => p.onOpenSettings('ai')}>
                          <IconSettings /> {t('mc.openSettings')}
                        </button>
                      </div>
                    ) : null}
                  </div>
                </div>
              )
            }
            return (
              <article key={m.id} className="mc-a" data-msg={m.id}>
                {m.streaming && !m.content ? (
                  <div className="mc-a-wait" role="status">
                    <span className="spinner" />
                    {waitText(m.status)}
                    <span className="muted tiny">{t('mc.wait.long')}</span>
                  </div>
                ) : null}
                <Answer md={m.streaming ? hidePartialMarker(m.content) : m.content} payload={m.payload} chat={chat} pages={m.streaming ? livePages.current : NO_PAGES} names={names} />
                {!m.streaming ? (
                  <div className="mc-a-meta">
                    {m.payload?.model ? <span>{m.payload.model}</span> : null}
                    <ContextNote ctx={m.payload?.context} names={names} />
                  </div>
                ) : null}
              </article>
            )
          })}
          {elsewhere ? (
            <div className="mc-a-wait" role="status">
              <span className="spinner" /> {t('mc.wait.elsewhere')}
            </div>
          ) : null}
        </div>
      </div>
      <div className="mc-dock">
        {batchRunning && !p.compact ? (
          <div className="mc-dock-note" role="status">
            <span className="spinner" />
            <span className="batch-title">{batchText(p.batch!)}</span>
            <button type="button" className="mc-linkish" onClick={p.onStopBatch}>
              {t('lib.stop')}
            </button>
          </div>
        ) : noSummary.length ? (
          <div className="mc-dock-note">
            <span title={t('mc.noSumTip')}>{t('mc.dock.noSum')(noSummary.length)}</span>
            <button type="button" className="mc-linkish" onClick={makeSummaries} disabled={!p.ready}>
              {t('mc.dock.make')}
            </button>
          </div>
        ) : null}
        {waiting.length ? <div className="mc-dock-note">{t('mc.dock.waiting')(waiting.length)}</div> : null}
        {error ? (
          <p className="error-text mc-dock-err" role="alert">
            {error}
          </p>
        ) : null}
        <Composer
          ready={p.ready}
          text={text}
          onText={setText}
          onSend={() => ask(text, true)}
          canSend={!!text.trim() && !busy}
          why={elsewhere ? t('mc.why.elsewhere') : ''}
          placeholder={busy ? t('mc.ph.busy') : live.length > 1 ? t('mc.ph.many') : t('mc.ph.one')}
          streaming={streaming}
          onStop={() => abortRef.current?.abort()}
          model={p.model}
          engine={p.engine}
          onOpenSettings={p.onOpenSettings}
          compact={p.compact}
        />
      </div>
      {relatedPanel}
      {menu ? (
        <PopMenu
          anchor={menu}
          label={t('mc.menu')}
          onClose={() => setMenu(null)}
          items={[
            { label: t('lib.rename'), icon: <IconPencil />, run: () => setRenaming(true) },
            null,
            { label: t('mc.delChat'), icon: <IconTrash />, danger: true, disabled: busy, run: () => p.onAskDelete?.(chat) },
          ]}
        />
      ) : null}
    </div>
  )
}

export function MultiChat(p: Props) {
  const [chats, setChats] = useState<Chat[] | null>(null)
  const [cid, setCid] = useState<number | null>(() => p.openId ?? savedChat())
  const [busy, setBusy] = useState(false) // 대화창에서 답을 쓰는 중이면 다른 대화로 옮기지 않는다
  const [error, setError] = useState<string | null>(null) // 목록 읽기·지우기
  const [phone, setPhone] = useState<'list' | 'chat'>(() => ((p.openId ?? savedChat()) != null ? 'chat' : 'list')) // 휴대폰에서 보이는 쪽
  const [rowMenu, setRowMenu] = useState<{ chat: Chat; el: HTMLElement } | null>(null)
  const [delAsk, setDelAsk] = useState<Chat | null>(null)
  const [renameId, setRenameId] = useState<number | null>(null)
  const [firstQ, setFirstQ] = useState<{ id: number; q: string } | null>(null)
  // 시작 화면: 폴더 하나, 또는 고른 논문들. 첫 질문을 보내면 대화를 만든다
  const [mode, setMode] = useState<'folder' | 'papers'>('folder')
  const [folder, setFolder] = useState<number | null>(null)
  const [picked, setPicked] = useState<string[]>([])
  const [filter, setFilter] = useState<Filter>(p.view)
  const [folded, setFolded] = useState<Set<number>>(() => new Set())
  const [text, setText] = useState('')
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const made = useRef<{ id: number; mode: 'folder' | 'papers'; folder: number | null; picked: string[]; text: string } | null>(null) // 마지막으로 시작 화면에서 만든 대화와 그때 고른 것

  const loadChats = () =>
    get<{ chats: Chat[] }>('/api/chats')
      .then((r) => {
        setChats(r.chats)
        setError(null)
      })
      .catch((e) => setError(e.message))

  useEffect(() => {
    loadChats()
  }, [])
  // 서재에서 '이 폴더로 대화'로 만든 대화
  useEffect(() => {
    if (p.openId == null) return
    setCid(p.openId)
    setPhone('chat')
    loadChats()
    p.onOpened()
  }, [p.openId])
  useEffect(() => {
    remember(cid)
    setBusy(false)
  }, [cid])

  /** 대화를 연다(null은 새 대화). 답을 쓰는 동안은 다른 대화로 옮기지 않는다 */
  const open = (id: number | null) => {
    if (busy && id !== cid) return
    setStartError(null)
    setCid(id)
    setPhone('chat')
  }
  const renameChat = (c: Chat) => {
    if (busy && c.id !== cid) return
    setRenameId(c.id)
    open(c.id)
  }
  const removeChat = async (c: Chat) => {
    try {
      await send('DELETE', `/api/chats/${c.id}`)
      if (c.id === cid) {
        setCid(null)
        setPhone('list')
      }
      loadChats()
    } catch (e: any) {
      setError(e.message)
    }
  }

  // -- 시작 화면 --
  const all = p.papers || []
  const inFolder = (id: number) => all.filter((x) => inView(x, id, p.folders))
  const chosen = mode === 'folder' ? (folder != null ? inFolder(folder) : []) : all.filter((x) => picked.includes(x.id))
  const n = chosen.length
  const over = n > MAX_PAPERS
  const noSum = chosen.filter((x) => x.status === 'ready' && !x.hasSummary).length
  const canStart = !!text.trim() && n > 0 && !over && !starting && p.ready
  const start = async () => {
    const q = text.trim()
    if (!canStart) return
    setStarting(true)
    setStartError(null)
    try {
      const r = await send<{ chat: Chat }>('POST', '/api/chats', mode === 'folder' ? { folder } : { papers: picked })
      made.current = { id: r.chat.id, mode, folder, picked, text }
      setFirstQ({ id: r.chat.id, q })
      setText('')
      setPicked([])
      setFolder(null)
      setCid(r.chat.id)
      loadChats()
    } catch (e: any) {
      setStartError(e.message)
    } finally {
      setStarting(false)
    }
  }
  /** 방금 이 시작 화면에서 만든 대화의 첫 질문이 저장되기 전에 거절되면, 빈 대화를 지우고 고른 것·질문을 그대로 둔 채 시작 화면으로.
   *  서버에서 다시 보아 질문이 하나도 없을 때만 지운다 */
  const firstRefused = async (id: number, why: string) => {
    const m = made.current
    made.current = null
    if (m?.id !== id) return
    try {
      const r = await get<{ messages: ChatMessage[] }>(`/api/chats/${id}`)
      if (r.messages.length) return
      await send('DELETE', `/api/chats/${id}`)
    } catch {
      return
    }
    setMode(m.mode)
    setFolder(m.folder)
    setPicked(m.picked)
    setText(m.text)
    setStartError(why)
    setCid((c) => (c === id ? null : c))
    loadChats()
  }
  /** '몇 편만 고르기': 그 폴더의 논문을 모두 고른 채로 '논문 골라서'로 */
  const narrow = () => {
    if (folder == null) return
    setPicked(inFolder(folder).filter((x) => x.status !== 'error').map((x) => x.id))
    setFilter(folder)
    setMode('papers')
  }
  const fold = (id: number) =>
    setFolded((s) => {
      const next = new Set(s)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  const counts = folderCounts(all, p.folders)
  const folderPath = p.folders.find((f) => f.id === folder)?.path || ''

  const head = (
    <>
      <button type="button" className="icon-btn mc-ph-back" onClick={() => setPhone('list')} aria-label={t('mc.toList')} title={t('mc.list')}>
        <IconBack />
      </button>
      {p.topStart}
    </>
  )

  const startView = (
    <div className="mc-conv">
      <header className="mc-head">
        {head}
        <h1 className="mc-title static">{t('mc.new')}</h1>
      </header>
      <div className="mc-scroll is-start">
        <div className="mc-col">
          <section className="mc-st" aria-labelledby="mc-st-h">
            <h2 className="mc-st-h" id="mc-st-h">
              {t('mc.st.h')}
            </h2>
            <p className="mc-st-lead">{t('mc.st.lead')}</p>
            <div className="mc-seg" role="tablist" aria-label={t('mc.st.how')}>
              <button type="button" role="tab" aria-selected={mode === 'folder'} onClick={() => setMode('folder')}>
                <IconFolder />
                {t('mc.st.byFolder')}
              </button>
              <button type="button" role="tab" aria-selected={mode === 'papers'} onClick={() => setMode('papers')}>
                <IconList />
                {t('mc.st.byPapers')}
              </button>
            </div>
            {!p.papers ? (
              <p className="muted small mc-st-note">{t('c.loading')}</p>
            ) : mode === 'folder' ? (
              p.folders.length ? (
                <>
                  <ul className="mc-ft" role="radiogroup" aria-label={t('lib.folders')}>
                    {visibleRows(folderTree(p.folders), folded).map((r) => {
                      const k = counts.get(r.f.id) || 0
                      const on = folder === r.f.id
                      const shut = folded.has(r.f.id)
                      return (
                        <li key={r.f.id} className="mc-ft-item" style={{ '--depth': r.depth } as CSSProperties}>
                          <button type="button" className={'mc-ft-row' + (on ? ' on' : '')} role="radio" aria-checked={on} disabled={!k} title={r.f.path} onClick={() => setFolder(on ? null : r.f.id)}>
                            <span className="mc-ft-dot" aria-hidden="true" />
                            <IconFolder className="mc-ft-ic" />
                            <span className="nm">{r.f.name}</span>
                            <span className="n">{t('c.papers')(k)}</span>
                          </button>
                          {r.kids ? (
                            <button type="button" className={'mc-ft-twist' + (shut ? ' shut' : '')} aria-expanded={!shut} aria-label={t('lib.twistAria')(r.f.name, shut)} onClick={() => fold(r.f.id)}>
                              <IconDown />
                            </button>
                          ) : null}
                        </li>
                      )
                    })}
                  </ul>
                  <p className="mc-st-note">{t('mc.st.folderNote')}</p>
                </>
              ) : (
                <p className="mc-st-note">{t('mc.st.noFolders')}</p>
              )
            ) : (
              <PaperPicker papers={all} folders={p.folders} picked={picked} onPick={setPicked} filter={filter} onFilter={setFilter} />
            )}
          </section>
        </div>
      </div>
      <div className="mc-dock">
        <div className="mc-dock-sum">
          {!n ? (
            <span className="muted">{mode === 'folder' ? t('mc.st.pickFolder') : t('mc.st.pickPapers')}</span>
          ) : (
            <>
              <span>{rich(mode === 'folder' ? t('mc.st.sumFolder')(folderPath, n) : t('lib.pickedN')(n))}</span>
              {over ? (
                <span className="mc-sum-over">{t('mc.st.over')(MAX_PAPERS)}</span>
              ) : noSum ? (
                <span className="mc-sum-no" title={t('mc.noSumTip')}>
                  {t('mc.st.noSum')(noSum)}
                </span>
              ) : null}
            </>
          )}
          {mode === 'folder' ? (
            folder != null ? (
              <button type="button" className="mc-linkish" onClick={narrow}>
                {t('mc.st.narrow')}
              </button>
            ) : null
          ) : picked.length ? (
            <button type="button" className="mc-linkish" onClick={() => setPicked([])}>
              {t('mc.st.clear')}
            </button>
          ) : null}
        </div>
        {startError ? (
          <p className="error-text mc-dock-err" role="alert">
            {startError}
          </p>
        ) : null}
        <Composer
          ready={p.ready}
          text={text}
          onText={setText}
          onSend={start}
          canSend={canStart}
          why={starting ? t('mc.st.creating') : ''}
          placeholder={n ? t('mc.st.ph') : t('mc.st.phPick')}
          model={p.model}
          engine={p.engine}
          onOpenSettings={p.onOpenSettings}
        />
      </div>
    </div>
  )

  // -- 사이드바: 대화 목록(날짜로 묶음) --
  const groupNames = t('mc.groups')
  const groups = groupNames.map(() => [] as Chat[])
  for (const c of [...(chats || [])].sort((a, b) => b.updatedAt - a.updatedAt)) groups[groupOf(c.updatedAt)].push(c)
  const side = (
    <aside className={'lib-side mc-side' + (phone === 'chat' ? ' ph-off' : '')} aria-label={t('mc.list')}>
      {p.sideTop}
      <div className="mc-side-head">
        <button type="button" className="nav-item mc-lib-back" onClick={p.onLibrary} title={t('mc.backTitle')}>
          <IconBack />
          <span className="nm">{t('c.library')}</span>
        </button>
        <button type="button" className={'nav-item mc-new' + (cid == null ? ' on' : '')} aria-current={cid == null ? 'page' : undefined} onClick={() => open(null)} disabled={busy}>
          <IconPlus />
          <span className="nm">{t('mc.new')}</span>
        </button>
      </div>
      <nav className="side-scroll mc-side-scroll" aria-label={t('mc.past')}>
        {error ? (
          <p className="side-hint error-text" role="alert">
            {error}
          </p>
        ) : null}
        {chats === null ? <p className="side-hint">{t('c.loading')}</p> : !chats.length ? <p className="side-hint">{t('mc.noChats')}</p> : null}
        {groups.map((g, gi) =>
          g.length ? (
            <div className="side-group" key={gi}>
              <div className="side-label">
                <span>{groupNames[gi]}</span>
              </div>
              <ul className="folder-list">
                {g.map((c) => {
                  const on = c.id === cid
                  const off = busy && !on
                  return (
                    <li key={c.id} className="mc-ci">
                      <button
                        type="button"
                        className={'nav-item mc-ci-open' + (on ? ' on' : '')}
                        aria-current={on ? 'page' : undefined}
                        onClick={() => open(c.id)}
                        disabled={off}
                        title={off ? t('mc.busyTitle') : c.title}
                      >
                        <span className="mc-ci-txt">
                          <span className="nm">{c.title}</span>
                          <span className="mc-ci-sub">
                            {t('mc.ciSub')(c.papers.filter((x) => !x.removed).length, c.questions, dateLabel(c.updatedAt))}
                          </span>
                        </span>
                        {on && busy ? <span className="spinner mc-ci-spin" title={t('mc.writing')} /> : null}
                      </button>
                      <button
                        type="button"
                        className="icon-btn tiny mc-ci-more"
                        aria-haspopup="menu"
                        aria-expanded={rowMenu?.chat.id === c.id}
                        aria-label={t('mc.rowMenuAria')(c.title)}
                        title={t('mc.rowMenuTitle')}
                        disabled={off}
                        onClick={(e) => setRowMenu(rowMenu?.chat.id === c.id ? null : { chat: c, el: e.currentTarget })}
                      >
                        <IconMore />
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          ) : null,
        )}
      </nav>
      {p.sideBottom}
    </aside>
  )

  return (
    <>
      {side}
      <main className={'lib-main chatting' + (phone === 'list' ? ' ph-off' : '')}>
        {cid == null ? (
          startView
        ) : (
          <ChatRoom
            key={cid}
            chatId={cid}
            papers={p.papers}
            folders={p.folders}
            ready={p.ready}
            engine={p.engine}
            model={p.model}
            onOpenSettings={p.onOpenSettings}
            onLibraryChanged={p.onLibraryChanged}
            batch={p.batch}
            onBatch={p.onBatch}
            onStopBatch={p.onStopBatch}
            onChanged={loadChats}
            onGone={() => {
              setCid(null)
              setPhone('list')
              loadChats()
            }}
            onBusy={setBusy}
            head={head}
            onAskDelete={setDelAsk}
            startRename={renameId === cid}
            onRenameStarted={() => setRenameId(null)}
            firstQuestion={firstQ?.id === cid ? firstQ.q : undefined}
            onFirstAsked={() => setFirstQ(null)}
            onFirstRefused={(why) => firstRefused(cid, why)}
          />
        )}
      </main>
      {rowMenu ? (
        <PopMenu
          anchor={rowMenu.el}
          label={t('mc.menu')}
          onClose={() => setRowMenu(null)}
          items={[
            { label: t('lib.rename'), icon: <IconPencil />, run: () => renameChat(rowMenu.chat) },
            null,
            { label: t('mc.delChat'), icon: <IconTrash />, danger: true, disabled: busy && rowMenu.chat.id === cid, run: () => setDelAsk(rowMenu.chat) },
          ]}
        />
      ) : null}
      {delAsk ? (
        <DeleteDialog
          chat={delAsk}
          onDone={(yes) => {
            const c = delAsk
            setDelAsk(null)
            if (yes) removeChat(c)
          }}
        />
      ) : null}
    </>
  )
}
