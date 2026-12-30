// 대화창 하나: 질문과 답, 묻기·다시 보내기, 대화의 논문 더하기·빼기. 서재와 읽기 화면이 함께 쓴다
import { useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent, type ReactNode } from 'react'
import { ApiError, get, send, stream } from '../shared/api'
import { NameInput } from '../shared/NameInput'
import { t } from '../i18n'
import { IconAlert, IconClose, IconDown, IconMore, IconPencil, IconPlus, IconRetry, IconSearch, IconSettings, IconTrash } from '../shared/icons'
import { useKept } from '../library/kept'
import { cutAnswer, hidePartialMarker, splitCut } from '../shared/markdown'
import type { Chat, ChatMessage, ChatPaper, Folder, FoundPaper, Job, Paper, RelatedPaper } from '../shared/types'
import { Answer, ContextNote } from './Answer'
import { batchText, citeNames, draftKey, openChatInLibrary, paperHash, type Filter } from './common'
import { Composer } from './Composer'
import { PaperPicker } from './PaperPicker'
import { PopMenu } from './PopMenu'
import { RelatedPanel } from './RelatedPanel'

const NO_PAGES: Record<string, Record<string, number>> = {}
// 근거를 눌러 다른 화면으로 갈 때 보던 답과 그 안의 위치. 돌아오거나 읽기 화면 오른쪽에서 다시 열면 그 자리로(30분 동안)
const scrollMemo = new Map<number, { msg: number; ratio: number; at: number }>()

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
  const [text, setText] = useKept(draftKey(id), '') // 쓰던 질문(다른 대화·논문·서재에 갔다 와도 남게)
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
        if (e instanceof ApiError && e.status === 404) {
          setText('')
          p.onGone?.()
        } else setError(e.message)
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
   *  서버가 질문을 받지 못했으면 글을 질문 칸에 되돌린다. 받기 전에 거절하면(HTTP 오류, 저장된 것 없음) 그 까닭을 돌려준다 */
  const ask = async (question: string, fromBox: boolean, retry = false): Promise<string | undefined> => {
    const q = question.trim()
    if (!q || !chat || busy || !p.ready) return
    // 되돌린 글을 칸에서 그대로 다시 보내도 '다시 보내기'다(같은 질문이 두 번 쌓이지 않게)
    if (messages.at(-1)?.payload?.error && messages.at(-2)?.content === q) retry = true
    const tmpU = -Date.now()
    const tmpA = tmpU - 1
    const now = Date.now() / 1000
    setMessages((m) => [...(retry ? m.slice(0, -2) : m), { id: tmpU, role: 'user', content: q, payload: {}, createdAt: now }, { id: tmpA, role: 'assistant', content: '', payload: {}, createdAt: now, streaming: true, status: 'reading' }])
    if (fromBox || text.trim() === q) setText('')
    setError(null)
    follow.current = true
    let acc = ''
    let userId: number | null = null
    let refused: string | undefined
    let over = false // 답이 끝났거나(done) 오류로 끝났다고(error) 서버가 알렸다
    const patch = (fn: (m: ChatMessage) => ChatMessage) => setMessages((ms) => ms.map((m) => (m.id === tmpA ? fn(m) : m)))
    const fail = (msg: string) => patch((m) => ({ ...m, content: cutAnswer(acc, msg), payload: { ...m.payload, error: true }, streaming: false }))
    /** 답을 끝까지 받지 못했다. 서버가 질문을 받지 않았으면 글을 칸에 되돌린다(그사이 새로 쓴 것은 덮지 않는다). 첫 질문의 거절은 시작 화면이 되돌린다 */
    const lost = (msg: string) => {
      fail(msg)
      if (!userId && (fromBox || retry || !refused)) setText((d) => d || question)
    }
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
            patch((m) => ({ ...m, status: 'thinking', payload: { ...m.payload, context: ev.context, pages: ev.pages } }))
          } else if (ev.type === 'status') patch((m) => ({ ...m, status: ev.status }))
          else if (ev.type === 'text') {
            acc += ev.text
            patch((m) => ({ ...m, content: acc }))
          } else if (ev.type === 'done') {
            over = true
            const msg = ev.message as ChatMessage
            setMessages((ms) => ms.map((m) => (m.id === tmpA ? { ...msg, payload: { ...m.payload, ...msg.payload }, streaming: false } : m.id === tmpU && userId ? { ...m, id: userId } : m)))
          } else if (ev.type === 'error') {
            over = true
            fail(ev.message)
          }
        },
        ctrl.signal,
      )
      if (!over) lost(t('rd.answerCut'))
    } catch (e: any) {
      if (e?.name === 'AbortError') patch((m) => ({ ...m, content: hidePartialMarker(acc) + t('mc.aborted'), streaming: false }))
      else {
        if (e instanceof ApiError) refused = e.message
        if (!over) lost(refused ?? (userId ? t('rd.answerCut') : t('mc.error')(String(e?.message || e))))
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
    <RelatedPanel
      setRelOpen={setRelOpen}
      related={related}
      openPaper={openPaper}
      changePapers={changePapers}
      busy={busy}
      query={query}
      setQuery={setQuery}
      search={search}
      searching={searching}
      searchError={searchError}
      found={found}
      imported={imported}
      inChat={inChat}
      importPdf={importPdf}
    />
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
          <NameInput className="mc-name" max={80} label={t('mc.nameAria')} placeholder={t('mc.namePh')} spellCheck={false} initial={chat.titleAuto ? '' : chat.title} onDone={rename} />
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
              const [got, why] = splitCut(m.content)
              const card = (
                <div key={m.id} className="mc-a-err" role="alert" data-msg={got ? undefined : m.id}>
                  <IconAlert className="mc-a-err-ic" />
                  <div>
                    <b>{t('mc.err.title')}</b> {why}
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
              return got ? (
                <article key={m.id} className="mc-a" data-msg={m.id}>
                  <Answer md={got} payload={m.payload} chat={chat} pages={m.payload?.pages || NO_PAGES} names={names} />
                  {card}
                </article>
              ) : (
                card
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
                <Answer md={m.streaming ? hidePartialMarker(m.content) : m.content} payload={m.payload} chat={chat} pages={m.payload?.pages || NO_PAGES} names={names} />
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
