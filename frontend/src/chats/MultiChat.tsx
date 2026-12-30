// 서재의 '여러 논문 대화' 화면: 새 대화(시작 화면), 어떤 대화를 열지, 대화 지우기·이름 바꾸기
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { get, send } from '../shared/api'
import { folderCounts, folderTree, inView, visibleRows } from '../library/folders'
import { setKept, useKept } from '../library/kept'
import { t } from '../i18n'
import { IconBack, IconDown, IconFolder, IconList, IconPencil, IconTrash } from '../shared/icons'
import type { Chat, ChatMessage, Folder, Job, Paper } from '../shared/types'
import { ChatList } from './ChatList'
import { ChatRoom } from './ChatRoom'
import { draftKey, remember, savedChat, type Filter } from './common'
import { Composer } from './Composer'
import { DeleteDialog } from './DeleteDialog'
import { PaperPicker } from './PaperPicker'
import { PopMenu } from './PopMenu'

// 서재의 '여러 논문 대화': 들어오면 사이드바가 대화 목록이 되고('‹ 서재'를 누르면 서재 사이드바로), 오른쪽은 대화 하나 또는 새 대화(시작 화면).
// 폴더 하나나 고른 논문들을 근거로 묻고 답한다(서버 SQLite에 저장). 새 대화는 첫 질문을 보낼 때 만든다. 휴대폰은 목록과 대화를 번갈아 보인다.
// 근거나 논문을 누르면 읽기 화면으로 가고, 그 오른쪽 AI 패널의 '여러 논문' 탭에 같은 대화(ChatRoom compact)가 남는다.

type Props = {
  papers: Paper[] | null
  /** 서재를 읽지 못했다(까닭과 '다시 읽기'는 status 줄에 있다) */
  readFailed: boolean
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
  /** 휴대폰 너비 */
  narrow: boolean
  /** 서재의 진행·오류·알림 줄(PDF는 이 화면에 놓아도 올라간다). showBatch: 요약 묶음의 진행도 */
  status: (showBatch: boolean) => ReactNode
  /** '‹ 서재': 사이드바를 서재 것으로 되돌린다 */
  onLibrary: () => void
}

/** 한 대화에 넣을 수 있는 논문 수. shortcut: 서버 chats.MAX_PAPERS를 옮겨 적음(바꾸면 함께) */
const MAX_PAPERS = 30

/** 사전의 배열 글: 홀수 번째 조각을 굵게 */
const rich = (parts: string[]) => parts.map((s, i) => (i % 2 ? <b key={i}>{s}</b> : s))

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
  // 시작 화면: 폴더 하나, 또는 고른 논문들. 첫 질문을 보내면 대화를 만든다. 고른 것과 쓰던 글은 다른 화면에 갔다 와도 남고, 그사이 지운 폴더·논문은 뺀다
  const [mode, setMode] = useKept<'folder' | 'papers'>('chat-new-mode', 'folder')
  const [keptFolder, setFolder] = useKept<number | null>('chat-new-folder', null)
  const folder = p.folders.some((f) => f.id === keptFolder) ? keptFolder : null
  const [keptPicked, setPicked] = useKept<string[]>('chat-new-picked', [])
  const picked = keptPicked.filter((id) => p.papers?.some((x) => x.id === id))
  const [filter, setFilter] = useState<Filter>(p.view)
  const [folded, setFolded] = useState<Set<number>>(() => new Set())
  const [text, setText] = useKept('chat-new-text', '')
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useKept<string | null>('chat-new-error', null) // 첫 질문이 거절되는 사이 다른 화면에 있었어도 글과 함께 까닭이 보이게
  const made = useRef<{ id: number; mode: 'folder' | 'papers'; folder: number | null; picked: string[]; text: string } | null>(null) // 마지막으로 시작 화면에서 만든 대화와 그때 고른 것

  const loadChats = () =>
    get<{ chats: Chat[] }>('/api/chats')
      .then((r) => {
        setChats(r.chats)
        setError(null)
      })
      .catch((e) => setError(t('mc.readFailed')(e.message)))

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
      setKept(draftKey(c.id), '')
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
              p.readFailed ? null : <p className="muted small mc-st-note">{t('c.loading')}</p>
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

  // 휴대폰은 목록과 대화를 번갈아 보이므로 보이는 쪽에 하나만
  const onList = p.narrow && phone === 'list'
  const status = <div className="mc-status">{p.status(onList || cid == null)}</div>

  // -- 사이드바: 대화 목록(날짜로 묶음) --
  const side = (
    <ChatList
      sideTop={p.sideTop}
      sideBottom={p.sideBottom}
      status={onList ? status : null}
      onLibrary={p.onLibrary}
      phone={phone}
      chats={chats}
      cid={cid}
      open={open}
      busy={busy}
      error={error}
      reread={loadChats}
      rowMenu={rowMenu}
      setRowMenu={setRowMenu}
    />
  )

  return (
    <>
      {side}
      <main className={'lib-main chatting' + (phone === 'list' ? ' ph-off' : '')}>
        {onList ? null : status}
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
