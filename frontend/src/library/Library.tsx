// 서재 화면: 논문·폴더의 상태와 바꾸기, 메뉴에 들어갈 항목, 화면의 짜임. 사이드바·논문 줄·메뉴 등의 모양은 같은 폴더의 다른 파일
import { useEffect, useLayoutEffect, useRef, useState, type DragEvent, type ReactNode } from 'react'
import { downloadBlob, get, send, sendForBlob, upload } from '../shared/api'
import { DemoQuotaBadge, LimitModal, useDemoStatus, type LimitReason } from '../welcome/DemoCta'
import { folderCounts, folderTree, inView, moveTargets, needsAi, pickRows, placeFolder, SORT_FN, SORTS, subtree, withFolder, withoutFolder, type Place, type Sort, type View } from './folders'
import { t } from '../i18n'
import {
  IconChat,
  IconCheck,
  IconClose,
  IconDown,
  IconExport,
  IconFile,
  IconFolder,
  IconMore,
  IconNote,
  IconPlus,
  IconSearch,
  IconSidebar,
  IconSort,
  IconStar,
  IconStarFilled,
  IconUp,
  Mark,
} from '../shared/icons'
import { LanguageSelector } from '../shared/LanguageSelector'
import { SponsorLink, sponsorUrl } from '../shared/SponsorLink'
import { chatModel, LIB_TAB_KEY } from '../chats/common'
import { MultiChat } from '../chats/MultiChat'
import { PDF_CACHE } from '../reader/pdf/PdfPane'
import { DEMO_PAPER_LIMIT, GITHUB_URL, IS_WEB } from '../release'
import { demoUploadDecision, parseSettingsTab } from '../routes'
import { matchPaper, searchWords } from './search'
import { pref, setPref } from '../shared/theme'
import { isTouch } from '../shared/touch'
import type { Chat, FeedbackPrefill, Folder, Job, Paper, ReadState, SettingsView } from '../shared/types'
import { BulkBar } from './BulkBar'
import { useKept } from './kept'
import { EXPORTS, READ_ICON, readName, type ExportType } from './labels'
import { LibrarySidebar, SideBottom, SideTop } from './LibrarySidebar'
import { LibraryWelcome } from './LibraryWelcome'
import { LibraryMenu, under, type At, type Menu, type MenuItem } from './menu'
import { PaperRow } from './PaperRow'
import { FILTER_KEY, FOLD_KEY, savedFilter, savedSort, savedTab, SIDE_KEY, SORT_KEY, type Tab } from './prefs'
import { DemoStrip, ResumeStrip, ShelfStatus, SponsorStrip, UpdateStrip } from './ShelfNotices'
import { SuggestBar, type Suggestion } from './SuggestBar'

type Props = {
  settings: SettingsView | null
  autoUpload?: boolean
  onOpen: (id: string) => void
  onOpenSample?: () => void
  onOpenGuide?: () => void
  onOpenLanding?: () => void
  onOpenSettings: (tab?: string) => void
  onOpenFeedback: (prefill?: FeedbackPrefill) => void
}

// 서재: 왼쪽 사이드바(전체·꼭 읽을 논문·폴더 없음·폴더들, 여러 논문 대화·설정)와 오른쪽 흰 종이(검색·정렬·PDF 추가, 논문 목록).
// 휴대폰(700px 이하)은 사이드바가 왼쪽에서 밀려 나오는 서랍이다.

const PHONE = '(max-width: 700px)'
/** 논문 줄을 사이드바로 끌어다 놓을 때의 자료 종류(PDF 파일 끌어다 놓기와 구별). 값은 논문 번호들(쉼표로) */
const DRAG_TYPE = 'application/x-paperlens-paper'
let batchSeen = '' // 끝났다고 알린 '요약 한꺼번에 만들기' 작업(서재로 돌아올 때마다 또 알리지 않도록)
const methodsAsked = new Set<string>() // 이 창에서 핵심 방법 이름을 물은 논문(실패해도 서재로 돌아올 때마다 또 묻지 않도록)
let lastQuery = '' // 서재 검색어(논문을 열었다 돌아와도 남게)
let lastTop = -Infinity // 논문 목록을 굴린 자리(논문이나 대화를 열었다 돌아와도 그 자리로). 목록 머리부터 잰다: 위의 알림 띠는 늦게 나타난다. 맨 위면 -Infinity
const listTop = (main: HTMLElement) => main.querySelector<HTMLElement>('.a-list')?.offsetTop ?? 0
let here = false // 서재 화면이 떠 있음
let tabNow: Tab = 'shelf' // 이 창의 탭(savedTab은 창끼리 함께 써서 다른 창의 탭일 수 있다)
/** 지금 논문 목록을 보고 있나(읽기 화면·설정·여러 논문 대화가 아니라) */
const onShelf = () => here && parseSettingsTab(location.hash) === null && tabNow === 'shelf'

export function Library({ settings, autoUpload, onOpen, onOpenSample, onOpenGuide, onOpenLanding, onOpenSettings, onOpenFeedback }: Props) {
  const [papers, setPapers] = useState<Paper[] | null>(null)
  const demo = useDemoStatus() // 웹 체험판의 한도와 쓴 양(내 컴퓨터 앱은 null)
  // 웹 체험판에서 올릴 수 있는 논문 수는 서버 한도가 기준(받기 전에는 빌드 값). 올린 수는 서재 목록으로 센다(샘플은 브라우저 안에 있어 목록에 없다)
  const upLimit = demo?.limits.upload ?? DEMO_PAPER_LIMIT
  const upUsed = papers?.length || 0
  const [limitModal, setLimitModal] = useState<{ reason: LimitReason; pendingFile?: File } | null>(null)
  const [demoTipHidden, setDemoTipHidden] = useState(() => pref('pl.demoStrip', '') === '0')
  const [busy, setBusy] = useKept<string | null>('busy', null)
  const [error, setError] = useKept<string | null>('error', null)
  const [readErr, setReadErr] = useState<string | null>(null) // 목록을 읽지 못한 까닭: 다음에 읽으면 지운다. 올리기 실패 같은 error와 섞지 않는다
  const [drag, setDrag] = useState(false)
  const [query, setQueryState] = useState(lastQuery)
  const setQuery = (q: string) => {
    setQueryState((lastQuery = q))
    toTop()
  }
  const [folders, setFolders] = useState<Folder[]>([])
  const [filter, setFilterState] = useState<View>(savedFilter)
  const [sort, setSort] = useState<Sort>(savedSort)
  const [naming, setNaming] = useState<'new' | number | null>(null) // 새 폴더, 또는 이름을 바꾸는 폴더
  const [newIn, setNewIn] = useState<number | null>(null) // 새 폴더를 만들 부모 폴더('하위 폴더 만들기', null은 맨 위)
  const namingFor = useRef<Paper[]>([]) // '새 폴더 만들어 넣기'를 누른 논문들(만든 폴더에 넣는다)
  const [folded, setFolded] = useState<Set<number>>(() => {
    try {
      return new Set(JSON.parse(pref(FOLD_KEY, '[]')))
    } catch {
      return new Set()
    }
  }) // 사이드바에서 접어 둔 폴더
  const [retitle, setRetitle] = useState<string | null>(null) // 제목을 고치는 논문
  const [lifted, setLifted] = useState<string[]>([]) // 끌고 있는 논문들
  const [asked, setSuggest] = useKept<Record<string, Suggestion>>('suggest', {}) // 논문별 폴더 제안
  const [suggestingAll, setSuggestingAll] = useKept('suggestingAll', false) // '폴더 없음' 논문들의 폴더를 한꺼번에 묻는 중
  const [dropOn, setDropOn] = useState<View | null>(null)
  const [notice, setNotice] = useKept<string | null>('notice', null)
  const [picked, setPicked] = useState<Set<string>>(() => new Set()) // 고른 논문(여러 편 고르기)
  const [selMode, setSelMode] = useState(false) // '여러 편 고르기'로 고르는 중(아직 하나도 안 골라도 체크칸이 보인다)
  const pickFrom = useRef<string | null>(null) // Shift로 이어 고를 때의 시작 논문
  const [exportAs, setExportAs] = useKept<ExportType>('exportAs', 'xlsx') // 내보내기 메뉴에서 고른 형식
  const [fileReady, setFileReady] = useKept<File | null>('fileReady', null) // 터치 기기에서 다 만든 내보내기 파일
  const [batch, setBatch] = useState<Job | null>(null) // 요약 한꺼번에 만들기(서버에서 돈다)
  const [added, setAutoAsk] = useKept<string[] | null>('autoAsk', null) // 여러 편을 막 올림: 요약·번역도 할지 묻는 중
  const [tab, setTabState] = useState<Tab>(savedTab)
  tabNow = tab
  const [chatOpen, setChatOpen] = useState<number | null>(null) // '이 폴더로 대화'로 만든 대화(여러 논문 대화에서 연다)
  const [readFilter, setReadFilter] = useState<'all' | ReadState>('all')
  const [menu, setMenu] = useState<Menu | null>(null) // 열린 메뉴(단추 메뉴, 오른쪽 클릭 메뉴)
  const [sideOff, setSideOff] = useState(() => pref(SIDE_KEY, '') === 'off') // 넓은 화면에서 사이드바를 접음
  const [drawer, setDrawer] = useState(false) // 휴대폰에서 사이드바 서랍을 연 상태
  const [swapIn, setSwapIn] = useState(false) // 대화 목록에서 '‹ 서재'로 돌아옴: 서재 사이드바가 밀려 들어온다
  const [narrow, setNarrow] = useState(() => matchMedia(PHONE).matches)
  const menuRef = useRef<HTMLDivElement>(null)
  const press = useRef<{ t: ReturnType<typeof setTimeout>; x: number; y: number; fired: boolean } | null>(null) // 손가락으로 길게 누르는 중
  const fileRef = useRef<HTMLInputElement>(null)
  const searchRef = useRef<HTMLInputElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const dragDepth = useRef(0)
  const queue = useRef<Promise<unknown>>(Promise.resolve()) // 논문을 바꾸는 요청은 누른 차례대로(빠르게 두 번 눌러도 서버에 마지막 것이 남게)
  const edits = useRef({ n: 0, pending: 0 }) // 화면에서 먼저 바꾼 횟수, 아직 다 안 보낸 바꾸기 묶음 수

  const waiting = useRef(false) // 서재를 떠나도 알림을 남길 까닭(올리는 중, 제안을 기다리는 중, 아직 답하지 않은 물음)
  waiting.current = !!busy || suggestingAll || !!added
  /** 이미 본 알림을 지운다(다른 화면으로 갈 때, 거기서 또 보이지 않게) */
  const clearSeen = () => {
    if (waiting.current) return
    setError(null)
    setNotice(null)
    setFileReady(null)
  }
  const toTop = () => mainRef.current?.scrollTo(0, 0)

  const load = () => {
    const at = edits.current.n
    return get<{ papers: Paper[]; folders?: Folder[]; batch?: Job | null }>('/api/papers')
      .then((r) => {
        setReadErr(null)
        // 바꾸기 전에 보낸 읽기나 요청이 아직 남았을 때의 답은 버린다(먼저 바꾼 화면이 되돌아가지 않게). 요청이 다 끝나면 다시 읽는다
        if (at !== edits.current.n || edits.current.pending) return
        setPapers(r.papers)
        setFolders(r.folders || [])
        setBatch(r.batch || null)
      })
      .catch((e) => setReadErr(e.message))
  }
  // 끊긴 채 별·폴더를 바꾸면 저장도 다시 읽기도 같은 까닭으로 실패한다: 다음에 읽히면 지워지는 목록 줄에 맡긴다
  useEffect(() => {
    if (error && error === readErr) setError(null)
  }, [error, readErr])
  const reread = () => {
    setReadErr(null)
    load()
  }

  /** 사이드바에서 보기를 고른다(휴대폰은 서랍을 닫는다) */
  const setFilter = (f: View) => {
    setFilterState(f)
    setNotice(null)
    setFileReady(null)
    setPref(FILTER_KEY, String(f))
    setTab('shelf')
    clearPicks() // 고른 논문이 다른 보기에 숨은 채 지워지거나 옮겨지지 않게
    setDrawer(false)
    toTop()
  }
  const setTab = (t: Tab) => {
    if (t !== tab) clearSeen()
    setTabState(t)
    setPref(LIB_TAB_KEY, t)
  }
  const openChats = () => {
    if (IS_WEB) {
      setLimitModal({ reason: 'multichat' })
      setDrawer(false)
      return
    }
    setTab('chats')
    clearPicks()
    setDrawer(false)
  }
  /** 대화 목록의 '‹ 서재': 사이드바를 서재 것으로(보던 보기·검색은 그대로). 휴대폰은 서재 사이드바 서랍을 연다 */
  const backToLibrary = () => {
    setTab('shelf')
    setSwapIn(true)
    if (narrow) openDrawer(true)
  }
  /** 넓은 화면의 사이드바 접기·펴기 */
  const showSide = (on: boolean) => {
    setSideOff(!on)
    setPref(SIDE_KEY, on ? '' : 'off')
  }
  /** 사이드바 폴더의 하위 폴더 접기(on)·펴기 */
  const fold = (id: number, on: boolean) =>
    setFolded((s) => {
      if (s.has(id) === on) return s
      const n = new Set(s)
      if (on) n.add(id)
      else n.delete(id)
      setPref(FOLD_KEY, JSON.stringify([...n]))
      return n
    })
  /** 휴대폰 서랍: 열면 고른 보기에 초점, 닫으면 여는 단추로 */
  const openDrawer = (on: boolean) => {
    setDrawer(on)
    setTimeout(() => (on ? document.querySelector<HTMLElement>('.lib-side .nav-item.on') || document.querySelector<HTMLElement>('.lib-side .nav-item') : document.querySelector<HTMLElement>('.lib-top .side-open'))?.focus(), 30)
  }
  /** 폴더의 논문들로 여러 논문 대화를 시작한다 */
  const startFolderChat = async (f: Folder) => {
    setError(null)
    try {
      const r = await send<{ chat: Chat }>('POST', '/api/chats', { folder: f.id })
      setChatOpen(r.chat.id)
      openChats()
    } catch (e: any) {
      setError(e.message)
    }
  }
  // '폴더 없음'은 폴더에 안 든 논문이 있을 때만 보인다
  const unfiled = !IS_WEB && (papers?.some((p) => !p.folderIds.length) ?? true) // 체험판은 폴더가 없다
  // 다른 기기에서 지운 폴더나, 다 폴더에 들어가 사라진 '폴더 없음'을 보고 있었으면 전체('꼭 읽을 논문'은 비어도 그대로). 처음 읽기 전에는 보던 곳 그대로
  const view: View = papers && ((typeof filter === 'number' && !folders.some((f) => f.id === filter)) || (filter === 'none' && !unfiled)) ? 'all' : filter
  const viewFolder = typeof view === 'number' ? folders.find((f) => f.id === view) : undefined
  const viewSub = viewFolder ? subtree(folders, viewFolder.id) : null // 보는 폴더와 그 하위 폴더
  const selecting = picked.size > 0 || selMode
  const clearPicks = () => {
    setPicked(new Set())
    setSelMode(false)
    pickFrom.current = null
  }

  // 서재를 열 때, 그리고 올리기가 한 편씩 끝날 때(다른 화면에 갔다 온 사이 끝나도 목록에 보이게)
  useEffect(() => {
    load()
  }, [busy])
  useEffect(() => {
    here = true
    return () => {
      here = false
      clearSeen()
    }
  }, [])
  // 논문 목록이 처음 그려지면 떠날 때 보던 자리로
  const listed = tab === 'shelf' && papers !== null
  useLayoutEffect(() => {
    if (listed && mainRef.current) mainRef.current.scrollTop = lastTop + listTop(mainRef.current)
  }, [listed])
  useEffect(() => {
    if (autoUpload) setNotice(t('dm.pickOne'))
  }, [autoUpload])
  // 메뉴: 단추 아래(아래가 모자라면 위)에 두고 화면 밖으로 넘치지 않게. 첫 항목(또는 방금 누른 항목)에 초점
  useLayoutEffect(() => {
    const el = menuRef.current
    if (!menu || !el) return
    const w = el.offsetWidth
    const h = el.offsetHeight
    const x = menu.end ? menu.x - w : menu.x
    const y = menu.y + h > innerHeight - 8 ? (menu.above ?? menu.y) - h : menu.y
    el.style.left = `${Math.max(8, Math.min(x, innerWidth - w - 8))}px`
    el.style.top = `${Math.max(8, Math.min(y, innerHeight - h - 8))}px`
    el.querySelector<HTMLElement>(menu.focus != null ? `[data-i="${menu.focus}"]` : 'button:not(:disabled)')?.focus({ preventScroll: true })
  }, [menu])
  // 메뉴 바깥을 누르거나 목록을 굴리거나 창 크기가 바뀌면 닫는다(메뉴를 연 단추는 다시 누르면 닫는다)
  useEffect(() => {
    if (!menu) return
    const close = () => setMenu(null)
    const outside = (e: Event) => !menuRef.current?.contains(e.target as Node) && !menu.anchor?.contains(e.target as Node) && close()
    document.addEventListener('pointerdown', outside)
    window.addEventListener('scroll', outside, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', outside)
      window.removeEventListener('scroll', outside, true)
      window.removeEventListener('resize', close)
    }
  }, [menu])
  // 키보드: Esc(메뉴 → 서랍 → 고르기 차례로 닫음), 메뉴 안 위아래 화살표, '/'로 검색 칸
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      // 고르기 체크 상자에 초점이 남아도 Esc·'/'가 먹게 체크 상자는 글 칸으로 보지 않는다
      const typing = (t instanceof HTMLInputElement && t.type !== 'checkbox') || t instanceof HTMLTextAreaElement || t instanceof HTMLSelectElement || t.isContentEditable
      if (e.key === 'Escape') {
        if (menu) {
          setMenu(null)
          menu.anchor?.focus()
        } else if (typing) return
        else if (drawer) openDrawer(false)
        else if (selecting) clearPicks()
      } else if (menu && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
        e.preventDefault()
        const bs = [...(menuRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled)') || [])]
        const i = bs.indexOf(document.activeElement as HTMLElement)
        bs[(i + (e.key === 'ArrowDown' ? 1 : bs.length - 1) + bs.length) % bs.length]?.focus()
      } else if (e.key === '/' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey && tab === 'shelf' && searchRef.current && !searchRef.current.disabled) {
        e.preventDefault()
        searchRef.current.focus()
        searchRef.current.select()
      } else if (e.key === '?' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey && onOpenGuide) {
        e.preventDefault()
        onOpenGuide()
      }
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [menu, drawer, selecting, tab])
  // 휴대폰 크기를 넘나들면 서랍은 닫는다
  useEffect(() => {
    const m = matchMedia(PHONE)
    const on = () => {
      setNarrow(m.matches)
      setDrawer(false)
    }
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  // 서재 줄(핵심 방법 이름 + 중요한 키워드 한두 개, 제목 아래 저자·연도)이 아직 없는 논문(새로 분석한 것 포함)은 서버가 가장 빠른 모델로 한꺼번에 만든다
  useEffect(() => {
    if (IS_WEB) return // 체험판: 서재 줄을 AI로 만들지 않는다(그 API도 막혀 있다). 논문에 적힌 키워드로 대신 보인다
    const ids = (papers || [])
      .filter((p) => p.status === 'ready' && (p.method === null || p.topKeywords === null || p.authors === null) && !methodsAsked.has(p.id))
      .map((p) => p.id)
    if (!ids.length) return
    ids.forEach((id) => methodsAsked.add(id))
    send<{ methods: Record<string, { method: string; keywords: string[]; authors: string; year: string }> }>('POST', '/api/method-names', { ids })
      .then((r) =>
        setPapers((ps) => {
          if (!ps) return ps
          return ps.map((p) => {
            const m = r.methods[p.id]
            return m ? { ...p, method: m.method, topKeywords: m.keywords, authors: m.authors, year: m.year } : p
          })
        }),
      )
      .catch(() => {}) // 로그인 전 등: 논문에 적힌 키워드 앞의 두 개로 대신 보인다
  }, [papers])
  const batchRunning = batch?.status === 'running'
  const batchTr = batch?.kind === 'summary-translate-batch'
  const analyzing = batchRunning || papers?.some((p) => p.status === 'analyzing' || p.jobs?.some((j) => j.status === 'running'))
  useEffect(() => {
    if (!analyzing) return
    const t = setInterval(load, 1500)
    return () => clearInterval(t)
  }, [analyzing])
  useEffect(() => {
    if (!batch || batch.status === 'running' || batch.id === batchSeen) return
    batchSeen = batch.id
    if (batch.status === 'error') setError(batch.error)
    else if (batch.status === 'cancelled') setNotice(t('lib.batch.cancelled')(batchTr))
    else {
      const { made, translated, skipped = [] } = batch.result
      const failed = [...batch.result.failed, ...skipped] // skipped: 글을 읽을 수 없어 건너뛴 논문
      const did = translated === undefined ? t('lib.batch.made')(made) : t('lib.batch.madeTr')(made, translated)
      setNotice(did + (failed.length ? t('lib.batch.failed')(failed.length, failed[0].title, failed[0].error) : ''))
    }
  }, [batch])

  /** PDF 파일들을 차례로 올린다. 한 편이면 바로 열고(그 사이 다른 화면으로 갔으면 열지 않고 알림만), 여러 편이면 서재에 남아 결과를 알린다(분석은 서버가 한 편씩 차례로).
   *  replaceId: 웹 체험판의 '논문 교체'. 서버가 새 파일을 받아들인 뒤에만 이 논문을 지운다(실패하면 그대로 남는다) */
  const addPapers = async (items: File[], replaceId?: string) => {
    if (!replaceId) {
      const dec = demoUploadDecision(upUsed, items.length, IS_WEB, upLimit)
      if (dec === 'limit') {
        setLimitModal({ reason: 'upload', pendingFile: items[0] })
        return
      }
      if (dec === 'trim') {
        const room = Math.max(1, upLimit - upUsed)
        items = items.slice(0, room)
        setNotice(t('dm.trimmed')(upLimit))
      }
    }
    setError(null)
    setNotice(null)
    setAutoAsk(null)
    const done: { paper: Paper; created: boolean }[] = []
    const why: string[] = []
    let filed = 0
    for (const [i, it] of items.entries()) {
      const n = items.length > 1 ? `(${i + 1}/${items.length}) ` : ''
      setBusy(t('lib.uploading')(n, it.name))
      try {
        if (!/\.pdf$/i.test(it.name) && it.type !== 'application/pdf') throw new Error(t('lib.pdfOnly'))
        const fd = new FormData()
        fd.append('file', it)
        if (replaceId) fd.append('replace', replaceId)
        const r = await upload<{ paper: Paper; created: boolean }>('/api/papers', fd)
        if (await fileIntoView(r)) filed++
        done.push(r)
      } catch (e: any) {
        why.push(items.length > 1 ? `${it.name}: ${e.message}` : e.message)
      }
    }
    setBusy(null)
    if (why.length) setError(t('lib.uploadFailed')(why.length, why.join(' · ')))
    if (items.length === 1 && done.length && onShelf()) return onOpen(done[0].paper.id)
    const fresh = done.filter((r) => r.created).length
    if (fresh && items.length > 1) setAutoAsk(done.filter((r) => r.created).map((r) => r.paper.id))
    if (done.length)
      setNotice(
        [fresh ? t('lib.uploaded')(fresh, filed === fresh ? viewFolder?.name || (view === 'star' ? t('lib.mustRead') : '') : '') : '', done.length > fresh ? t('lib.alreadyIn')(done.length - fresh) : '']
          .filter(Boolean)
          .join(' '),
      )
  }

  /** 논문 삭제(여러 편이면 한 번만 묻는다) */
  const remove = async (ps: Paper[]) => {
    if (!ps.length || !confirm(t('lib.confirmDelete')(ps.length, ps[0].title))) return
    setError(null)
    try {
      for (const p of ps) {
        await send('DELETE', `/api/papers/${p.id}`)
        globalThis.caches?.open(PDF_CACHE).then((c) => c.delete(`/api/papers/${p.id}/pdf`)).catch(() => {}) // 휴대폰에 보관한 PDF도
      }
    } catch (e: any) {
      setError(e.message)
    }
    setPicked((s) => new Set([...s].filter((id) => !ps.some((p) => p.id === id))))
    load()
  }

  // -- 폴더·별·읽음 --
  /** 보면서 새로 올린 논문은 그 폴더에(그 폴더 하나에만), '꼭 읽을 논문'을 보고 있었으면 별을 단다(서재로 돌아왔을 때 보이도록). 그렇게 했으면 true */
  const fileIntoView = async (r: { paper: Paper; created: boolean }) => {
    if (!r.created || (typeof view !== 'number' && view !== 'star')) return false
    const req = view === 'star' ? send('PUT', `/api/papers/${r.paper.id}/must-read`, { on: true }) : send('PUT', `/api/papers/${r.paper.id}/folder`, { folder: view })
    return req.then(() => true, () => false)
  }

  /** 논문들을 바꾼다: 화면을 먼저 바꾸고(서버 규칙과 같게) 요청은 차례대로 보낸다. 실패하면 서버에서 다시 읽는다 */
  const update = (changes: [Paper, Partial<Paper>][], req: (p: Paper, x: Partial<Paper>) => [string, unknown]) => {
    if (!changes.length) return
    setError(null)
    const next = new Map(changes.map(([p, x]) => [p.id, x]))
    setPapers((ps) => ps && ps.map((p) => (next.has(p.id) ? { ...p, ...next.get(p.id) } : p)))
    edits.current.n++
    edits.current.pending++
    queue.current = queue.current.then(async () => {
      try {
        for (const [p, x] of changes) await send('PUT', ...req(p, x))
      } catch (e: any) {
        setError(e.message)
      }
      if (!--edits.current.pending) load() // 실패했으면 서버 것으로 되돌리고, 됐으면 맞춰 본다
    })
  }
  /** 논문들의 폴더를 바꾼다(f: 지금 폴더들 → 새 폴더들, 바뀌지 않으면 같은 배열) */
  const refile = (ps: Paper[], f: (ids: number[]) => number[]) =>
    update(
      ps.flatMap((p): [Paper, Partial<Paper>][] => {
        const ids = f(p.folderIds)
        return ids === p.folderIds ? [] : [[p, { folderIds: ids }]]
      }),
      (p, x) => [`/api/papers/${p.id}/folders`, { folders: x.folderIds }],
    )
  /** 꼭 읽을 논문(별). 다 읽은 논문에 달면 '안 읽음'으로 돌아간다(서버 규칙) */
  const star = (ps: Paper[], on: boolean) =>
    update(
      ps.filter((p) => p.mustRead !== on).map((p): [Paper, Partial<Paper>] => [p, on && p.readState === 'read' ? { mustRead: true, readState: 'unread' } : { mustRead: on }]),
      (p) => [`/api/papers/${p.id}/must-read`, { on }],
    )
  /** 읽음 상태. '읽음'이 되면 별을 뗀다(서버 규칙) */
  const setRead = (ps: Paper[], state: ReadState) =>
    update(
      ps.map((p): [Paper, Partial<Paper>] => [p, state === 'read' ? { readState: state, mustRead: false } : { readState: state }]),
      (p) => [`/api/papers/${p.id}/read`, { state }],
    )

  const suggestFolder = async (p: Paper) => {
    setSuggest((s) => ({ ...s, [p.id]: { loading: true } }))
    try {
      const r = await send<{ folder: number | null; reason: string }>('POST', `/api/papers/${p.id}/folder-suggestion`)
      setSuggest((s) => ({ ...s, [p.id]: { loading: false, folder: r.folder, reason: r.reason } }))
    } catch (e: any) {
      setSuggest((s) => ({ ...s, [p.id]: { loading: false, error: e.message } }))
    }
  }

  const closeSuggest = (pid: string) =>
    setSuggest((s) => {
      const { [pid]: _gone, ...rest } = s
      return rest
    })

  /** '폴더 없음'의 논문들을 한꺼번에: AI에 한 번(30편씩) 묻고, 결과는 줄마다 보인다 */
  const suggestAll = async (targets: Paper[]) => {
    setSuggestingAll(true)
    setError(null)
    setNotice(null)
    try {
      const r = await send<{ suggestions: Record<string, { folder: number | null; reason: string }>; error?: string }>('POST', '/api/folder-suggestions', {
        ids: targets.map((p) => p.id),
      })
      const missed = t('lib.sg.missed')
      setSuggest((s) => ({
        ...s,
        ...Object.fromEntries(targets.map((p) => [p.id, r.suggestions[p.id] ? { loading: false, ...r.suggestions[p.id] } : { loading: false, error: missed }])),
      }))
      const found = targets.filter((p) => r.suggestions[p.id]?.folder != null).length
      if (r.error) setError(r.error)
      setNotice(t('lib.sg.foundN')(targets.length, found))
    } catch (e: any) {
      setError(e.message)
    } finally {
      setSuggestingAll(false)
    }
  }

  const addAllSuggested = (list: Paper[]) => {
    setNotice(null)
    for (const p of list) {
      const fid = suggest[p.id]?.folder
      if (fid == null) continue
      closeSuggest(p.id)
      refile([p], (ids) => withFolder(ids, fid))
    }
  }

  const closeAllSuggest = (list: Paper[]) => {
    setNotice(null)
    setSuggest((s) => Object.fromEntries(Object.entries(s).filter(([pid, x]) => x.loading || !list.some((p) => p.id === pid))))
  }

  /** 폴더 이름 칸을 연다(휴대폰은 서랍을, 넓은 화면은 접힌 사이드바를 연다). into: 새 폴더를 만들면 넣을 논문들, parent: 새 폴더를 만들 폴더(펼친다) */
  const startNaming = (target: 'new' | number, into: Paper[] = [], parent: number | null = null) => {
    namingFor.current = into
    setNaming(target)
    setNewIn(parent)
    if (parent != null) fold(parent, false)
    if (narrow) setDrawer(true)
    else showSide(true)
  }
  const saveName = async (name: string | null) => {
    const target = naming
    const into = namingFor.current
    namingFor.current = []
    setNaming(null)
    if (!name || target === null) return
    if (target !== 'new' && folders.find((f) => f.id === target)?.name === name) return
    setError(null)
    try {
      if (target === 'new') {
        const r = await send<{ folder: Folder; folders: Folder[] }>('POST', '/api/folders', { name, parent: newIn })
        setFolders(r.folders)
        refile(into, (ids) => withFolder(ids, r.folder.id))
      } else setFolders((await send<{ folders: Folder[] }>('PUT', `/api/folders/${target}`, { name })).folders)
    } catch (e: any) {
      setError(e.message)
    }
  }
  /** 폴더를 target의 앞·뒤(같은 부모 안)나 안(맨 뒤)으로 옮긴다. target이 null이면 맨 위의 맨 뒤로.
   *  화면을 먼저 바꾸고(부모가 바뀌면 옮긴 뒤 차례를 보냄), 실패하면 서버에서 다시 읽는다 */
  const placeAt = async (id: number, target: number | null, place: Place) => {
    const to = placeFolder(folders, id, target, place)
    const f = folders.find((x) => x.id === id)
    if (!to || !f) return
    const moved = f.parentId !== to.parent
    if (!moved && to.ids.every((x, i) => x === folders[i].id)) return
    const byId = new Map(folders.map((x) => [x.id, x]))
    setFolders(to.ids.map((x) => (x === id ? { ...f, parentId: to.parent } : byId.get(x)!)))
    if (to.parent != null) fold(to.parent, false)
    setError(null)
    try {
      if (moved) await send('PUT', `/api/folders/${id}/parent`, { parent: to.parent })
      setFolders((await send<{ folders: Folder[] }>('PUT', '/api/folders/order', { ids: to.ids })).folders)
    } catch (e: any) {
      setError(e.message)
      load()
    }
  }

  const saveTitle = async (p: Paper, title: string | null) => {
    setRetitle(null)
    if (!title || title === p.title) return
    setError(null)
    try {
      await send('PUT', `/api/papers/${p.id}/title`, { title })
      load()
    } catch (e: any) {
      setError(e.message)
    }
  }

  const removeFolder = async (f: Folder) => {
    const sub = subtree(folders, f.id)
    const n = papers?.filter((p) => p.folderIds.some((id) => sub.has(id))).length || 0
    const kids = sub.size - 1
    const why = kids ? t('lib.delFolder.kids')(kids, n) : n ? t('lib.delFolder.papers')(n) : ''
    if (!confirm(t('lib.delFolder.ask')(f.name) + why)) return
    setError(null)
    try {
      const r = await send<{ folders: Folder[] }>('DELETE', `/api/folders/${f.id}`)
      setFolders(r.folders)
      if (typeof view === 'number' && sub.has(view)) setFilter('all')
      load()
    } catch (e: any) {
      setError(e.message)
    }
  }

  // -- 요약 한꺼번에 만들기 --
  const makeSummaries = async () => {
    const n = noSummary.length
    if (!confirm(t('lib.sumConfirm')(n))) return
    setError(null)
    setNotice(null)
    try {
      const r = await send<{ job: Job }>('POST', '/api/summaries/batch', { folder: view })
      setBatch(r.job)
    } catch (e: any) {
      setError(e.message)
    }
  }
  /** 요약과 전체 번역: 분석 중인 논문은 끝나기를 기다린다(서버가 동시에 10편까지 차례로 한다) */
  const processPapers = async (ids: string[]) => {
    setError(null)
    setNotice(null)
    try {
      const r = await send<{ job: Job }>('POST', '/api/summaries/batch', { ids, translate: true })
      setBatch(r.job)
      return true
    } catch (e: any) {
      setError(e.message)
      return false
    }
  }
  /** 막 올린 논문들 */
  const autoProcess = () => {
    setAutoAsk(null)
    if (autoAsk) processPapers(autoAsk)
  }
  /** 고른 논문들: 둘 다 된 논문과 분석하지 못한 논문은 뺀다 */
  const processChosen = async (ps: Paper[]) => {
    const todo = ps.filter(needsAi).sort((a, b) => a.addedAt - b.addedAt) // 분석하는 차례대로: 기다리는 논문이 뒤 논문을 막지 않게
    if (!todo.length) return setNotice(t('lib.bulk.aiNone'))
    if (!confirm(t('lib.bulk.aiConfirm')(todo.length, ps.length - todo.length))) return
    if (!(await processPapers(todo.map((p) => p.id)))) return
    clearPicks()
    setAutoAsk((old) => old && old.filter((id) => !todo.some((p) => p.id === id))) // 이미 시작한 것을 또 묻지 않게
  }
  const stopSummaries = async () => {
    if (!batch) return
    try {
      await send('POST', `/api/jobs/${batch.id}/cancel`)
      load()
    } catch (e: any) {
      setError(e.message)
    }
  }

  // -- 여러 편 고르기 --
  const pick = (id: string, range: boolean) => {
    const from = pickFrom.current
    pickFrom.current = id
    setPicked((s) => pickRows(s, rest.map((p) => p.id), from, id, range))
  }
  /** 지금 보이는 목록을 모두 고르거나, 다 골라져 있으면 모두 뺀다(검색·읽음 거르기로 숨은 논문은 고른 채 남지만 셈과 동작에는 안 든다) */
  const pickAllShown = () =>
    setPicked((s) => {
      const next = new Set(s)
      const all = rest.every((p) => next.has(p.id))
      for (const p of rest) {
        if (all) next.delete(p.id)
        else next.add(p.id)
      }
      return next
    })

  // -- 내보내기(엑셀·Markdown) --
  /** 논문들의 저장된 요약을 고른 형식의 파일 하나로(AI는 쓰지 않는다). 만들었으면 true */
  const exportPapers = async (chosen: Paper[], as: ExportType) => {
    if (!chosen.length) return false
    const kind = t(EXPORTS[as].name)
    setExportAs(as)
    setError(null)
    setNotice(null)
    setFileReady(null)
    setBusy(t('lib.exp.making')(kind))
    try {
      const blob = await sendForBlob('/api/export/summaries', { ids: chosen.map((p) => p.id), format: as })
      const label = viewFolder && chosen.every((p) => inView(p, viewFolder.id, folders)) ? viewFolder.name : t('lib.exp.label')(chosen.length)
      const day = new Date().toLocaleDateString('sv-SE') // 2026-10-30 꼴
      const name = t('lib.exp.fileName')(label, day, as).replace(/[\\/:*?"<>|\r\n]+/g, ' ')
      const missing = chosen.filter((p) => !p.hasSummary).length
      const note = missing ? t('lib.exp.partial')(chosen.length, missing) : t('lib.exp.saved')(chosen.length)
      const file = new File([blob], name, { type: blob.type })
      // 아이폰·아이패드: 공유 창은 사용자가 누른 직후에만 열 수 있어, 다 만든 뒤 한 번 더 누르게 한다(Reader의 PDF 받기와 같다)
      if (isTouch() && navigator.canShare?.({ files: [file] })) {
        setFileReady(file)
        setNotice(t('lib.exp.ready')(kind, missing))
        return true
      }
      downloadBlob(blob, name)
      setNotice(note)
      return true
    } catch (e: any) {
      setError(t('lib.exp.failed')(kind, e.message))
      return false
    } finally {
      setBusy(null)
    }
  }
  const shareFile = async () => {
    const file = fileReady
    if (!file) return
    setFileReady(null)
    setNotice(null)
    try {
      await navigator.share({ files: [file], title: file.name })
    } catch (e: any) {
      if (e?.name !== 'AbortError') setError(t('lib.exp.shareFailed')(t(EXPORTS[exportAs].name), e.message))
    }
  }

  /** 논문 줄(고른 논문 줄이면 고른 것 모두)을 사이드바에 놓기: 폴더는 그 폴더에 더하고, 꼭 읽을 논문은 별, 폴더 없음은 모든 폴더에서 뺀다 */
  const dropInto = (v: View) => ({
    onDragOver: (e: DragEvent) => {
      if (!Array.from(e.dataTransfer.types || []).includes(DRAG_TYPE)) return
      e.preventDefault()
      e.dataTransfer.dropEffect = v === 'none' ? 'move' : 'copy'
      setDropOn(v)
    },
    onDragLeave: () => setDropOn((d) => (d === v ? null : d)),
    onDrop: (e: DragEvent) => {
      const ids = e.dataTransfer.getData(DRAG_TYPE).split(',')
      if (!ids[0]) return
      e.preventDefault()
      setDropOn(null)
      const ps = (papers || []).filter((p) => ids.includes(p.id))
      if (v === 'star') star(ps, true)
      else if (v === 'none') refile(ps, (x) => (x.length ? [] : x))
      else if (typeof v === 'number') refile(ps, (x) => withFolder(x, v))
    },
  })

  // 물음과 제안은 서재를 떠난 사이에도 남는다: 그동안 지운 논문·폴더의 것은 뺀다
  const autoAsk = added && papers ? added.filter((id) => papers.some((p) => p.id === id)) : null
  const suggest = Object.fromEntries(Object.entries(asked).filter(([, s]) => s.folder == null || folders.some((f) => f.id === s.folder)))

  // 가장 최근에 읽던 논문(목록은 마지막으로 연 순서)
  const resume = papers?.find((p) => p.status === 'ready' && p.position?.page) || null
  const viewPapers = (papers || []).filter((p) => inView(p, view, folders))
  // 서재 검색: 보고 있는 보기·읽음 거르기 안에서 거르고, 그 밖에서 맞은 논문 수는 따로 알린다
  const words = searchWords(query)
  const hitsOf = new Map<string, [string, string][]>()
  if (words.length)
    for (const p of papers || []) {
      const h = matchPaper(p, words)
      if (h) hitsOf.set(p.id, h)
    }
  const found = words.length ? viewPapers.filter((p) => hitsOf.has(p.id)) : viewPapers
  const readCounts: Record<ReadState, number> = { unread: 0, reading: 0, read: 0 }
  for (const p of found) readCounts[p.readState || 'unread']++
  const rest = (readFilter === 'all' ? found : found.filter((p) => (p.readState || 'unread') === readFilter)).slice().sort(SORT_FN[sort])
  const hiddenHits = hitsOf.size - rest.length
  const noSummary = viewPapers.filter((p) => p.status === 'ready' && !p.hasSummary) // 서버가 보기 전체를 만든다
  // '폴더 없음'에서 한꺼번에 폴더 제안: 물을 논문, 받은 제안 중 아직 넣지 않은 것
  const toSuggest = view === 'none' && folders.length ? rest.filter((p) => p.status === 'ready') : []
  const suggested = toSuggest.filter((p) => {
    const s = suggest[p.id]
    return !!s && !s.loading && s.folder != null && !p.folderIds.includes(s.folder)
  })
  const answered = toSuggest.filter((p) => suggest[p.id] && !suggest[p.id].loading)
  const empty = papers !== null && papers.length === 0
  const chosen = rest.filter((p) => picked.has(p.id)) // 보이는 것만: 숨은 논문을 지우거나 옮기지 않게
  const counts = folderCounts(papers || [], folders) // 폴더마다 하위 폴더의 논문까지
  const tree = folderTree(folders)
  const viewName = view === 'all' ? t('lib.all') : view === 'star' ? t('lib.mustRead') : view === 'none' ? t('lib.noFolder') : viewFolder?.name || ''

  /** 메뉴를 연다(focus: 다시 열 때 초점을 둘 항목) */
  const openMenu = (at: At, label: string, items: MenuItem[], head?: string, focus?: number) => setMenu({ ...at, label, items, head, focus })
  /** 단추 메뉴: 같은 단추를 다시 누르면 닫는다 */
  const toggleMenu = (key: string, open: () => void) => (menu?.key === key ? setMenu(null) : open())
  /** 사이드바 폴더 메뉴(오른쪽 클릭, 고른 폴더를 한 번 더 누르기, 손가락은 길게 누르기) */
  const openFolderMenu = (f: Folder, at: At) => {
    const sibs = folders.filter((x) => x.parentId === f.parentId) // 위로·아래로는 같은 부모 안에서
    const i = sibs.findIndex((x) => x.id === f.id)
    const n = counts.get(f.id) || 0
    const targets = moveTargets(folders, f.id)
    openMenu(
      at,
      t('lib.fm.label')(f.name),
      [
        { name: t('lib.chatFolder'), icon: <IconChat />, disabled: !n, run: () => startFolderChat(f) },
        { name: t('lib.rename'), icon: <IconFolder />, run: () => startNaming(f.id) },
        { name: t('lib.fm.newSub'), icon: <IconPlus />, run: () => startNaming('new', [], f.id) },
        {
          name: t('lib.fm.moveInto'),
          icon: <IconFolder />,
          hint: '▸',
          keep: true,
          disabled: !targets.some((r) => r.f.id !== f.parentId),
          // 갈 수 있는 폴더 나무(지금 든 폴더는 흐리게)
          run: () =>
            openMenu(
              at,
              t('lib.fm.moveLabel')(f.name),
              targets.map((r) => ({
                name: r.f.name,
                depth: r.depth,
                icon: <IconFolder />,
                disabled: r.f.id === f.parentId,
                hint: r.f.id === f.parentId ? t('lib.fm.here') : undefined,
                run: () => placeAt(f.id, r.f.id, 'into'),
              })),
              t('lib.fm.moveHead')(f.name),
            ),
        },
        ...(f.parentId != null ? [{ name: t('lib.fm.toTop'), icon: <IconUp />, run: () => placeAt(f.id, null, 'into') }] : []),
        { name: t('lib.fm.up'), icon: <IconUp />, disabled: i <= 0, run: () => placeAt(f.id, sibs[i - 1].id, 'before') },
        { name: t('lib.fm.down'), icon: <IconDown />, disabled: i >= sibs.length - 1, run: () => placeAt(f.id, sibs[i + 1].id, 'after') },
        null,
        { name: t('lib.delFolderItem'), icon: <IconClose />, danger: true, run: () => removeFolder(f) },
      ],
      `${f.path} · ${t('c.papers')(n)}`,
    )
  }
  /** 논문 줄 오른쪽 클릭(손가락은 길게 누르기) 메뉴 */
  const openPaperMenu = (p: Paper, x: number, y: number) => {
    // 보는 폴더(하위 폴더 포함) 안에서 이 논문이 실제로 든 폴더들: 모두에서 빼야 이 보기에서 빠진다
    const here = viewSub ? folders.filter((f) => viewSub.has(f.id) && p.folderIds.includes(f.id)) : []
    openMenu(
      { x, y },
      p.title,
      [
        ...(p.status === 'analyzing' ? [] : [{ name: t('lib.pm.retitle'), icon: <IconNote />, run: () => setRetitle(p.id) }]),
        { name: p.mustRead ? t('lib.unstar') : t('lib.pm.star'), icon: p.mustRead ? <IconStar /> : <IconStarFilled />, tone: 'star', run: () => star([p], !p.mustRead) },
        ...(viewSub && here.length
          ? [
              {
                name: here.length === 1 ? t('lib.pm.removeFrom')(here[0].name) : t('lib.pm.removeFromN')(viewFolder!.name, here.length),
                icon: <IconFolder />,
                run: () => refile([p], (ids) => ids.filter((id) => !viewSub.has(id))),
              },
            ]
          : []),
        null,
        { name: t('lib.pm.delete'), icon: <IconClose />, danger: true, run: () => remove([p]) },
      ],
      p.title,
    )
  }
  /** 논문 줄의 폴더 단추: 폴더마다 켜고 끈다(한 논문이 여러 폴더에, 폴더 나무 차례). 누를 때마다 바뀐 목록으로 메뉴를 다시 연다 */
  const openFolderPick = (p: Paper, el: HTMLElement, focus?: number) =>
    openMenu(
      under(el, 'fold-' + p.id),
      t('lib.folders'),
      [
        ...tree.map(({ f, depth }, i): MenuItem => {
          const on = p.folderIds.includes(f.id)
          const ids = on ? withoutFolder(p.folderIds, f.id) : withFolder(p.folderIds, f.id)
          return {
            name: f.name,
            depth,
            icon: <IconFolder />,
            tone: on ? 'on' : undefined,
            checked: on,
            keep: true,
            run: () => {
              refile([p], () => ids)
              openFolderPick({ ...p, folderIds: ids }, el, i)
            },
          }
        }),
        ...(folders.length ? [null] : []),
        { name: t('lib.newFolderInto'), icon: <IconPlus />, run: () => startNaming('new', [p]) },
        ...(folders.length ? [{ name: t('lib.fp.suggest'), disabled: !!suggest[p.id]?.loading, run: () => suggestFolder(p) }] : []),
      ],
      t('lib.fp.head'),
      focus,
    )
  /** 읽음 상태 메뉴(한 편이면 지금 상태에 체크) */
  const openReadPick = (ps: Paper[], el: HTMLElement, key: string) =>
    openMenu(
      under(el, key),
      t('lib.readState'),
      (['unread', 'reading', 'read'] as const).map((k) => {
        const Icon = READ_ICON[k]
        return { name: readName(k), icon: <Icon />, tone: k, checked: ps.length === 1 ? (ps[0].readState || 'unread') === k : undefined, run: () => setRead(ps, k) }
      }),
      ps.length > 1 ? t('lib.readStateN')(ps.length) : undefined,
    )
  const exportItems = (ps: Paper[], done?: () => void): MenuItem[] =>
    (Object.keys(EXPORTS) as ExportType[]).map((as) => ({
      name: t(EXPORTS[as].menu),
      icon: <IconExport />,
      hint: t('c.papers')(ps.length),
      disabled: !ps.length || !!busy,
      run: () => exportPapers(ps, as).then((ok) => ok && done?.()),
    }))
  /** 보기 머리의 '⋯': 이 폴더로 대화, 여러 편 고르기, 보이는 논문 내보내기, 요약 만들기, 폴더 이름 바꾸기·지우기 */
  const openMoreMenu = (el: HTMLElement) =>
    openMenu(under(el, 'more', true), t('c.more'), [
      ...(viewFolder ? [{ name: t('lib.chatFolder'), icon: <IconChat />, hint: t('c.papers')(viewPapers.length), disabled: !viewPapers.length, run: () => startFolderChat(viewFolder) }] : []),
      { name: t('lib.selectMany'), icon: <IconCheck />, run: () => setSelMode(true) },
      null,
      ...exportItems(rest),
      null,
      noSummary.length
        ? { name: t('lib.more.makeSum')(noSummary.length), icon: <IconNote />, disabled: batchRunning, run: makeSummaries }
        : { name: t('lib.more.noneMissing'), icon: <IconNote />, disabled: true, run: () => {} },
      ...(viewFolder
        ? [
            null,
            { name: t('lib.more.renameFolder'), icon: <IconFolder />, run: () => startNaming(viewFolder.id) },
            { name: t('lib.delFolderItem'), icon: <IconClose />, danger: true, run: () => removeFolder(viewFolder) },
          ]
        : []),
    ])
  const openSortMenu = (el: HTMLElement) =>
    openMenu(
      under(el, 'sort', true),
      t('lib.sort'),
      (Object.keys(SORTS) as Sort[]).map((k) => ({
        name: SORTS[k],
        checked: sort === k,
        run: () => {
          setSort(k)
          toTop()
          setPref(SORT_KEY, k)
        },
      })),
    )
  /** 아래 막대의 '폴더에 넣기': 고른 논문들을 그 폴더에 더한다 */
  const openBulkFolders = (el: HTMLElement) =>
    openMenu(
      under(el, 'bulk-folder'),
      t('lib.addToFolder'),
      [
        ...tree.map(({ f, depth }) => ({
          name: f.name,
          depth,
          icon: <IconFolder />,
          hint: chosen.every((p) => p.folderIds.includes(f.id)) ? t('lib.bulk.already') : undefined,
          run: () => refile(chosen, (ids) => withFolder(ids, f.id)),
        })),
        ...(folders.length ? [null] : []),
        { name: t('lib.newFolderInto'), icon: <IconPlus />, run: () => startNaming('new', chosen) },
      ],
      t('lib.bulk.head')(chosen.length),
    )
  /** 오른쪽 클릭이 없는 아이폰: 손가락으로 길게 누르면 같은 메뉴(그 뒤의 누름은 논문을 열지 않는다) */
  const stopPress = () => {
    const p = press.current
    if (p && !p.fired) {
      clearTimeout(p.t)
      press.current = null
    }
  }
  const longPress = (open: (x: number, y: number) => void) => ({
    onPointerDown: (e: React.PointerEvent) => {
      if (press.current) clearTimeout(press.current.t) // 두 손가락(확대)일 때 앞 손가락의 타이머가 남지 않게
      press.current = null
      if (e.pointerType !== 'touch') return
      const { clientX: x, clientY: y } = e
      const t = setTimeout(() => {
        if (press.current) press.current.fired = true
        open(x, y)
      }, 550)
      press.current = { t, x, y, fired: false }
    },
    onPointerMove: (e: React.PointerEvent) => {
      const p = press.current
      if (p && Math.hypot(e.clientX - p.x, e.clientY - p.y) > 10) stopPress()
    },
    onPointerUp: stopPress,
    onPointerCancel: stopPress,
    onClickCapture: (e: React.MouseEvent) => {
      if (!press.current?.fired) return
      e.preventDefault()
      e.stopPropagation()
      press.current = null
    },
  })

  /** 웹 체험판에서 기존 체험 논문을 교체하고 새 PDF를 올린다. */
  const replaceDemoPaper = (nextFile: File) => {
    setLimitModal(null)
    addPapers([nextFile], papers?.[0]?.id)
  }

  // 사이드바 맨 위(로고·접기)와 맨 아래(여러 논문 대화·사용 가이드·설정). 여러 논문 대화에서는 사이드바 가운데가 대화 목록이 된다(MultiChat)
  const sideTop = <SideTop onOpenLanding={onOpenLanding} narrow={narrow} openDrawer={openDrawer} showSide={showSide} />
  const sideBottom = (
    <SideBottom
      tab={tab}
      openChats={openChats}
      onOpenFeedback={onOpenFeedback}
      onOpenGuide={onOpenGuide}
      setDrawer={setDrawer}
      upUsed={upUsed}
      upLimit={upLimit}
      setLimitModal={setLimitModal}
      onOpenSettings={onOpenSettings}
    />
  )
  const sidebar = (
    <LibrarySidebar
      swapIn={swapIn}
      sideTop={sideTop}
      sideBottom={sideBottom}
      papers={papers}
      unfiled={unfiled}
      folders={folders}
      tree={tree}
      counts={counts}
      folded={folded}
      fold={fold}
      tab={tab}
      view={view}
      setFilter={setFilter}
      dropOn={dropOn}
      dropInto={dropInto}
      openFolderMenu={openFolderMenu}
      longPress={longPress}
      naming={naming}
      newIn={newIn}
      startNaming={startNaming}
      saveName={saveName}
      placeAt={placeAt}
    />
  )

  /** 본문 위 막대의 앞: 사이드바 열기(접었을 때·휴대폰)와 작은 로고 */
  const topStart = (
    <>
      <button type="button" className="icon-btn side-open" onClick={() => (narrow ? openDrawer(true) : showSide(true))} aria-label={t('lib.side.show')} title={t('lib.side.show')}>
        <IconSidebar />
      </button>
      <Mark className="topbar-mark" />
    </>
  )
  const banner =
    settings && !IS_WEB && !settings.engineStatus?.ready ? (
      <div className="banner warn">
        <span>
          {settings.settings.engine === 'api' ? t('lib.banner.api') : t('lib.banner.cc')} {t('lib.banner.still')}
        </span>
        <button className="btn small primary" onClick={() => onOpenSettings('ai')}>
          {t('lib.banner.setup')}
        </button>
      </div>
    ) : null
  const searchAll = () => {
    setFilter('all')
    setReadFilter('all')
  }
  /** chats: 여러 논문 대화의 것(알림을 닫는 단추가 붙는다). showBatch: 요약 묶음의 진행(대화방은 질문 칸 위에 따로 보인다) */
  const statusFor = (chats: boolean, showBatch: boolean) => (
    <ShelfStatus
      busy={busy}
      error={error}
      readErr={readErr}
      reread={reread}
      batchRunning={batchRunning}
      batch={showBatch ? batch : null}
      stopSummaries={stopSummaries}
      autoAsk={autoAsk?.length ? autoAsk : null}
      autoProcess={autoProcess}
      setAutoAsk={setAutoAsk}
      notice={notice}
      fileReady={fileReady}
      shareFile={shareFile}
      exportAs={exportAs}
      onCloseError={chats ? () => setError(null) : undefined}
      onCloseNotice={
        chats
          ? () => {
              setNotice(null)
              setFileReady(null)
            }
          : undefined
      }
    />
  )
  const status = statusFor(false, true)

  const sortBtn = (
    <button
      type="button"
      className="btn ghost sort-btn"
      aria-haspopup="menu"
      aria-expanded={menu?.key === 'sort'}
      title={t('lib.sortTitle')(SORTS[sort])}
      onClick={(e) => {
        const el = e.currentTarget
        toggleMenu('sort', () => openSortMenu(el))
      }}
    >
      <IconSort />
      <span className="lbl">{SORTS[sort]}</span>
      <span className="chev">
        <IconDown />
      </span>
    </button>
  )
  // 이어 읽기: 마지막으로 연 논문 중 읽던 쪽이 있는 것(전체 보기에서 검색하지 않을 때만)
  const strip = resume && view === 'all' && !words.length ? <ResumeStrip resume={resume} onOpen={onOpen} /> : null

  const viewHead = (
    <div className="view-head">
      <div className="view-title">
        {view === 'star' ? (
          <span className="vt-ic star">
            <IconStarFilled />
          </span>
        ) : viewFolder ? (
          <span className="vt-ic">
            <IconFolder />
          </span>
        ) : null}
        <h1 title={viewFolder?.path || viewName}>{viewName}</h1>
        <span className="count">{papers ? (words.length ? t('lib.foundN')(rest.length) : t('c.papers')(rest.length)) : ''}</span>
      </div>
      <div className="view-tools">
        {suggested.length && !suggestingAll ? (
          <button className="btn small primary" onClick={() => addAllSuggested(suggested)} title={t('lib.sg.allTitle')}>
            {t('lib.sg.addAll')(suggested.length)}
          </button>
        ) : null}
        {answered.length && !suggestingAll ? (
          <button className="btn small ghost" onClick={() => closeAllSuggest(answered)}>
            {t('lib.sg.closeAll')}
          </button>
        ) : null}
        {toSuggest.length && !suggested.length ? (
          <button
            className="btn small"
            onClick={() => suggestAll(toSuggest)}
            disabled={suggestingAll}
            title={t('lib.sg.askTitle')}
          >
            {suggestingAll ? (
              <>
                <span className="spinner" /> {t('lib.sg.asking')(toSuggest.length)}
              </>
            ) : (
              t('lib.sg.ask')(toSuggest.length)
            )}
          </button>
        ) : null}
        {found.length || readFilter !== 'all' ? (
          <span className="nt-filter read-filter" role="group" aria-label={t('lib.rf.aria')}>
            {(['unread', 'reading', 'read'] as const).map((k) => {
              const Icon = READ_ICON[k]
              const on = readFilter === k
              return (
                // 누른 것을 한 번 더 누르면 모두 보기
                <button
                  key={k}
                  type="button"
                  className={k + (on ? ' on' : '')}
                  aria-pressed={on}
                  aria-label={t('lib.rf.count')(readName(k), readCounts[k])}
                  title={on ? t('lib.rf.onTitle')(readName(k)) : t('lib.rf.offTitle')(readName(k), readCounts[k])}
                  onClick={() => setReadFilter(on ? 'all' : k)}
                >
                  <Icon />
                  {readCounts[k]}
                </button>
              )
            })}
          </span>
        ) : null}
        <button
          type="button"
          className="btn small icon more-btn"
          aria-haspopup="menu"
          aria-expanded={menu?.key === 'more'}
          aria-label={t('c.more')}
          title={t('lib.moreTitle')(!!viewFolder)}
          onClick={(e) => {
            const el = e.currentTarget
            toggleMenu('more', () => openMoreMenu(el))
          }}
        >
          <IconMore />
        </button>
      </div>
    </div>
  )

  /** 논문 한 줄(넓은 화면): 고르기 칸 | 제목 / 저자 · 연도와 방법·키워드 | 폴더 | 읽음 | 별 */
  const row = (p: Paper) => {
    const sel = picked.has(p.id)
    return (
      <li
        key={p.id}
        className={'a-row' + (sel ? ' sel' : '') + (lifted.includes(p.id) ? ' lifted' : '')}
        // 손가락 기기는 끌기 대신 길게 눌러 메뉴(폴더는 줄의 폴더 단추로)
        draggable={!isTouch() && retitle !== p.id}
        onContextMenu={
          retitle === p.id // 제목 칸에서는 브라우저 메뉴(붙여 넣기 등)
            ? undefined
            : (e) => {
                e.preventDefault()
                const r = e.currentTarget.getBoundingClientRect()
                openPaperMenu(p, e.clientX || r.left + 36, e.clientY || r.bottom) // 키보드 메뉴 키는 (0, 0)
              }
        }
        {...(retitle === p.id ? {} : longPress((x, y) => openPaperMenu(p, x, y)))}
        onDragStart={(e) => {
          // 고른 줄을 끌면 고른 논문 모두
          const ids = sel ? chosen.map((x) => x.id) : [p.id]
          e.dataTransfer.setData(DRAG_TYPE, ids.join(','))
          e.dataTransfer.effectAllowed = 'copyMove'
          setLifted(ids)
        }}
        onDragEnd={() => {
          setLifted([])
          setDropOn(null)
        }}
      >
        <PaperRow
          p={p}
          folders={folders}
          viewFolder={viewFolder}
          viewSub={viewSub}
          words={words}
          hitsOf={hitsOf}
          sel={sel}
          selecting={selecting}
          pick={pick}
          onOpen={onOpen}
          retitle={retitle}
          saveTitle={saveTitle}
          menu={menu}
          toggleMenu={toggleMenu}
          openFolderPick={openFolderPick}
          openReadPick={openReadPick}
          star={star}
        />
        {suggest[p.id] ? (
          <SuggestBar
            s={suggest[p.id]}
            have={p.folderIds}
            folders={folders}
            onMove={(fid) => {
              closeSuggest(p.id)
              refile([p], (ids) => withFolder(ids, fid))
            }}
            onRetry={() => suggestFolder(p)}
            onClose={() => closeSuggest(p.id)}
          />
        ) : null}
      </li>
    )
  }

  // 목록이 비었을 때: 검색, 읽음 거르기, 꼭 읽을 논문, 빈 폴더
  let emptyIcon: ReactNode = <IconFolder />
  let emptyMain = t('lib.empty.folder')
  let emptySub: ReactNode = t('lib.empty.folderSub')
  if (words.length) {
    emptyIcon = <IconSearch />
    emptyMain = t('lib.empty.search')(query.trim(), view === 'all')
    emptySub =
      hiddenHits > 0 ? (
        <>
          {t('lib.empty.elsewhere')(hiddenHits)}{' '}
          <button type="button" className="link-btn" onClick={searchAll}>
            {t('lib.empty.searchAll')}
          </button>
        </>
      ) : (
        t('lib.empty.searchSub')
      )
  } else if (found.length && readFilter !== 'all') {
    const Icon = READ_ICON[readFilter]
    emptyIcon = <Icon />
    emptyMain = t('lib.empty.read')(readName(readFilter))
    emptySub = (
      <button type="button" className="link-btn" onClick={() => setReadFilter('all')}>
        {t('lib.showAll')}
      </button>
    )
  } else if (view === 'star') {
    emptyIcon = <IconStar />
    emptyMain = t('lib.empty.star')
    emptySub = t('lib.empty.starSub')
  }
  const list =
    papers === null ? (
      readErr ? null : <div className="list-empty muted">{t('c.loading')}</div>
    ) : !rest.length ? (
      <div className="list-empty">
        <span className="le-ic">{emptyIcon}</span>
        <p>{emptyMain}</p>
        <p className="muted">{emptySub}</p>
      </div>
    ) : (
      <>
        <ul className={'a-list' + (selecting ? ' selecting' : '')} aria-label={t('lib.listAria')(viewName)}>
          {rest.map(row)}
        </ul>
        {words.length && hiddenHits > 0 ? (
          <p className="list-more">
            {t('lib.moreHits')(hiddenHits)}{' '}
            <button type="button" className="link-btn" onClick={searchAll}>
              {t('lib.empty.searchAll')}
            </button>
          </p>
        ) : null}
      </>
    )

  // 빈 서재(처음 쓰는 사람): 끌어다 놓는 자리, 1클릭 샘플 논문 체험, PaperLens 핵심 기능 세 가지
  const welcome = <LibraryWelcome upLimit={upLimit} drag={drag} fileRef={fileRef} busy={busy} onOpenSample={onOpenSample} demo={demo} status={status} />

  return (
    <div
      className={'library' + (tab === 'chats' ? ' chats' : '') + (sideOff ? ' side-off' : '') + (drawer ? ' drawer' : '') + (lifted.length ? ' lifting' : '') + (drag ? ' dragging' : '')}
      onDragEnter={(e) => {
        if (!Array.from(e.dataTransfer.types || []).includes('Files')) return
        dragDepth.current++
        setDrag(true)
      }}
      onDragOver={(e) => {
        if (Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault()
      }}
      onDragLeave={() => {
        dragDepth.current = Math.max(0, dragDepth.current - 1)
        if (!dragDepth.current) setDrag(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        dragDepth.current = 0
        setDrag(false)
        const fs = Array.from(e.dataTransfer.files || [])
        if (fs.length && !busy) addPapers(fs)
      }}
    >
      {tab === 'chats' ? null : sidebar}
      {tab === 'chats' ? (
        // 사이드바 자리에 대화 목록, 본문 자리에 대화(AI가 연결되지 않았다는 알림은 질문 칸이 한다)
        <MultiChat
          papers={papers}
          readFailed={!!readErr}
          folders={folders}
          view={view === 'star' ? 'all' : view}
          ready={!!settings?.engineStatus?.ready}
          engine={settings?.settings.engine || 'claude_code'}
          model={chatModel(settings)}
          openId={chatOpen}
          onOpened={() => setChatOpen(null)}
          onOpenSettings={onOpenSettings}
          onLibraryChanged={load}
          batch={batch}
          onBatch={setBatch}
          onStopBatch={stopSummaries}
          sideTop={sideTop}
          sideBottom={sideBottom}
          topStart={topStart}
          narrow={narrow}
          status={(showBatch) => statusFor(true, showBatch)}
          onLibrary={backToLibrary}
        />
      ) : (
        <main className="lib-main" ref={mainRef} onScroll={(e) => (lastTop = e.currentTarget.scrollTop ? e.currentTarget.scrollTop - listTop(e.currentTarget) : -Infinity)}>
          <header className="lib-top">
            {topStart}
            <label className="lib-search">
              <span className="search-icon">
                <IconSearch />
              </span>
              <input
                ref={searchRef}
                type="search"
                value={query}
                disabled={empty}
                autoComplete="off"
                spellCheck={false}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === 'Escape' && setQuery('')}
                placeholder={narrow ? t('lib.search.narrow') : empty ? t('lib.search.empty') : t('lib.search.ph')}
                aria-label={t('lib.search.aria')}
                title={t('lib.search.title')}
              />
              <kbd className="search-key" aria-hidden="true">
                /
              </kbd>
            </label>
            <div className="topbar-end">
              <DemoQuotaBadge used={upUsed} limit={upLimit} onClick={() => setLimitModal({ reason: 'info' })} />
              {narrow ? null : <LanguageSelector />}{/* 폰은 찾기 칸이 좁아 설정 '화면' 탭에서만 */}
              {empty ? null : sortBtn}
              <button
                type="button"
                className="btn primary add-btn"
                onClick={() => fileRef.current?.click()}
                disabled={!!busy}
                title={t('lib.addTitle')(viewFolder?.name ?? null, view === 'star')}
              >
                <IconFile />
                <span className="lbl">{t('lib.addPdf')}</span>
              </button>
            </div>
          </header>
          <div className="lib-content">
            {IS_WEB && !demoTipHidden ? <DemoStrip demo={demo} upLimit={upLimit} onOpenSample={onOpenSample} setDemoTipHidden={setDemoTipHidden} /> : null}
            <UpdateStrip>{papers && settings ? <SponsorStrip papers={papers} blocked={!!banner} /> : null}</UpdateStrip>
            {banner}
            {empty ? (
              welcome
            ) : (
              <>
                {strip}
                {viewHead}
                {status}
                {list}
              </>
            )}
            <footer className="lib-foot">
              {IS_WEB ? (
                <span className="lib-foot-web">
                  {t('lib.foot.web')}{' '}
                  <a href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
                    {t('lib.foot.install')}
                  </a>
                  {sponsorUrl() && ' · '}
                  <SponsorLink>{t('c.sponsor')}</SponsorLink>
                </span>
              ) : (
                <>
                  {t('lib.foot')[0]}
                  <code>{settings?.dataDir || t('lib.foot.dataDir')}</code>
                  {t('lib.foot')[1]}
                </>
              )}
            </footer>
          </div>
        </main>
      )}
      {limitModal ? (
        <LimitModal
          reason={limitModal.reason}
          limit={upLimit}
          existingTitle={papers?.[0]?.title}
          pendingFileName={limitModal.pendingFile?.name}
          onReplace={limitModal.pendingFile ? () => replaceDemoPaper(limitModal.pendingFile!) : undefined}
          onOpenSample={
            onOpenSample
              ? () => {
                  setLimitModal(null)
                  onOpenSample()
                }
              : undefined
          }
          onClose={() => setLimitModal(null)}
        />
      ) : null}
      <div className="lib-scrim" aria-hidden="true" onClick={() => openDrawer(false)} />
      {selecting && tab === 'shelf' ? (
        <BulkBar
          rest={rest}
          picked={picked}
          chosen={chosen}
          pickAllShown={pickAllShown}
          clearPicks={clearPicks}
          summarizeTranslate={IS_WEB ? undefined : processChosen}
          batchRunning={batchRunning}
          menu={menu}
          toggleMenu={toggleMenu}
          openMenu={openMenu}
          openBulkFolders={openBulkFolders}
          openReadPick={openReadPick}
          exportItems={exportItems}
          remove={remove}
        />
      ) : null}
      {menu ? <LibraryMenu menu={menu} setMenu={setMenu} menuRef={menuRef} /> : null}
      {drag ? (
        <div className="drop-veil" aria-hidden="true">
          <div>{t(tab === 'chats' ? 'lib.dropVeilChats' : 'lib.dropVeil')}</div>
        </div>
      ) : null}
      <input
        ref={fileRef}
        type="file"
        accept="application/pdf,.pdf"
        multiple={!IS_WEB}
        hidden
        onChange={(e) => {
          const fs = Array.from(e.target.files || [])
          if (fs.length) addPapers(fs)
          e.target.value = ''
        }}
      />
    </div>
  )
}
