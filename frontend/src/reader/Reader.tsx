// 읽기 화면: 논문의 자료·상태와 저장, 위 띠·원문·번역·AI 패널·아래 막대를 한데 놓는다
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { ApiError, cropUrl, downloadBlob, get, send, sendForBlob, stream } from '../shared/api'
import { AiPanel } from './AiPanel'
import { BackBar } from './BackBar'
import { targetBox, textSpot, textView, type BackTo } from './backspot'
import { gone, mountBar, type Bar } from './bar/bottombar'
import { FindBox } from './bar/FindBox'
import { OverlayOptions } from './bar/OverlayOptions'
import { useBarMenu } from './bar/useBarMenu'
import { AskBox } from './float/AskBox'
import { FigBar } from './float/FigBar'
import { MarkBar } from './float/MarkBar'
import { QuoteBar } from './float/QuoteBar'
import { RegionBar } from './float/RegionBar'
import { SelBar } from './float/SelBar'
import { TocNav } from './TocNav'
import { TransStatus } from './TransStatus'
import { visionBand } from './vision'
import { VisionNotice } from './VisionNotice'
import { AI_MIN_W, useAiWidth } from './useAiWidth'
import { setKept } from '../library/kept'
import { askDraft, type AiTab } from './ai/props'
import { currentAnswerQuote, setCardQuote, type AnswerQuote } from './answerquote'
import { drawnFigure, figureRequest, figureTarget, type FigureHit } from './pdf/figmenu'
import {
  IconCheck,
  IconFeedback,
  IconGitHub,
  IconHelp,
  IconMinus,
  IconMore,
  IconNote,
  IconPin,
  IconPlus,
  IconRegion,
  IconSearch,
  IconSettings,
  IconSpark,
  IconSticky,
  IconToc,
  IconZoomFit,
  Mark as LogoMark,
} from '../shared/icons'
import { PostAhaBanner, showDemoLocked } from '../welcome/DemoCta'
import { hasCompletedTour, ReaderTour, type GuideTab } from '../welcome/Onboarding'
import { tourCandidates } from './tourtarget'
import { GITHUB_RELEASES_URL, IS_WEB } from '../release'
import { isSamplePaper, SAMPLE_PDF_URL } from '../welcome/samplePaper'
import { OutputLanguageSelector } from '../shared/LanguageSelector'
import { askPoint, askSpot, explainCard, forOutLang, freeSpot, isPaint, segAt, segPoint, segsUnder, setKoMarks, type PaintKind } from './marks/marks'
import { ChatRoom } from '../chats/ChatRoom'
import { chatModel, paperHash } from '../chats/common'
import { addFig, readNote, sameFig, type NoteSpot, type SaveState } from './marks/note'
import { NoteTab, type NoteReveal } from './marks/Notes'
import { linkJump, type PdfLink } from './linkpreview'
import { markSaverOf, noteSaverOf } from './marks/notesavers'
import type { PdfHandle } from './pdf/panetypes'
import { PdfPane } from './pdf/PdfPane'
import { flashRects, quoteBlock, translatedRects } from './citeflash'
import { cutAnswer, hidePartialMarker } from '../shared/markdown'
import { fixTrLang, outLang, syncOutput, t, trLang, useLang, useOutSetting } from '../i18n'
import { isTyping, keyOf, scAction, scHint, scKey, type ScGroup } from '../shared/shortcuts'
import { pref, setPref } from '../shared/theme'
import { setTitle } from '../shared/title'
import { tocLabel } from './toc'
import { isTouch, onTouchSelect } from '../shared/touch'
import { TranslationPane } from './TranslationPane'
import type { Citation, FeedbackPrefill, Job, Mark, MarkColor, Message, NoteFig, Paper, PaperNote, Region, Report, Selection,SettingsView, Structure, Summary, Translation, ViewMode, VisionStatus } from '../shared/types'
import { buildXrefIndex, restoreAll, type XrefTarget, type XrefType } from './xref'

/** jump: 처음 열 때 읽던 자리 대신 옮겨 갈 문단(여러 논문 대화의 근거를 눌러 열었을 때).
 *  chat: 오른쪽 AI 패널의 '여러 논문' 탭에 둘 여러 논문 대화(근거나 논문 이름을 눌러 대화에서 왔을 때) */
type Props = {
  pid: string
  jump?: string
  chat?: number
  settings: SettingsView | null
  onBack: () => void
  onOpenSettings: (tab?: string) => void
  /** 위 띠의 언어 칩으로 AI 출력 언어를 바꿨을 때(앱이 설정을 갖고, 이 화면을 새 언어로 다시 연다) */
  onSettings?: (v: SettingsView) => void
  onOpenFeedback: (prefill?: FeedbackPrefill) => void
  onOpenGuide?: (tab?: GuideTab) => void
  tourNonce?: number
}

type TransState = { items: Record<string, Translation>; total: number; translated: number; job: Job | null }

/** 이 창이 보이는 출력 언어로 묻는다. 안 실으면 서버는 설정의 언어로 답하는데, 다른 창·휴대폰이 설정을 바꿔도 이 창은 모른다
 *  (제 작업이 목록에서 사라져 '번역 중…'이 안 끝나고, 지우기는 다른 언어의 번역을 지운다). 샘플 논문은 화면이 주소 글을 보고 답하므로 싣지 않는다 */
const inLang = (pid: string) => (isSamplePaper(pid) ? '' : `?lang=${outLang()}`)

/** 그 종류의 가장 새 작업(서버는 최근 10분의 끝난 작업까지 오래된 것부터 준다) */
const newest = (jobs: Job[], kind: string) => jobs.findLast((j) => j.kind === kind)

/** 답을 받는 중인 요청(논문마다). 서재나 다른 논문으로 가도 이어지고 서버가 답을 끝까지 저장하므로, 다시 연 화면이 기다리고 멈출 수 있게 화면 밖에 둔다 */
const asks = new Map<string, AbortController>()
/** 이 창이 답을 받는 중이거나, 마지막 말이 답 없는 질문이고 15분이 안 됐다(다른 창·기기에서 물음, 방금 새로 고침. ChatRoom과 같은 규칙) */
const answerPending = (pid: string, ms: Message[]) => {
  const last = ms.at(-1)
  return asks.has(pid) || (last?.role === 'user' && Date.now() / 1000 - last.createdAt < 900)
}
/** 기다리는 답의 자리(대화 끝에 붙여 '살펴보는 중'·'답을 쓰는 중'으로 보인다) */
const WAITING: Message = { id: -1, role: 'assistant', action: 'ask', content: '', payload: { citations: [] }, createdAt: 0, streaming: true, status: 'thinking' }

export function Reader({ pid, jump, chat, settings, onBack, onOpenSettings, onSettings, onOpenFeedback, onOpenGuide, tourNonce = 0 }: Props) {
  const isSample = isSamplePaper(pid)
  fixTrLang(IS_WEB && isSample ? 'ko' : null) // 샘플의 번역은 화면 언어와 상관없이 한국어다
  const outSetting = useOutSetting()
  const lang = useLang() // 언어가 바뀌면 아래 막대 접기를 다시 잰다(글자 폭이 달라짐)
  const [paper, setPaper] = useState<Paper | null>(null)
  const [structure, setStructure] = useState<Structure | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [trans, setTrans] = useState<TransState>({ items: {}, total: 0, translated: 0, job: null })
  const [summary, setSummary] = useState<Summary | null>(null)
  const [summaryJob, setSummaryJob] = useState<Job | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [usage, setUsage] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [staleNotice, setStaleNotice] = useState(0) // 다시 분석 뒤 '이전 번역'이 된 문단 수
  // 형광펜·포스트잇 메모·노트(AI를 쓰지 않는다)
  const [marks, setMarks] = useState<Mark[]>([])
  const marksRef = useRef(marks)
  marksRef.current = marks
  const [note, setNote] = useState<PaperNote | null>(null) // null이면 아직 읽지 못했다
  const [noteLost, setNoteLost] = useState(false)
  const [noteSave, setNoteSave] = useState<SaveState>({ state: null })
  const [noteReveal, setNoteReveal] = useState<NoteReveal | null>(null)
  const [markTool, setMarkTool] = useState<{ id: number; anchor: DOMRect } | null>(null)
  const [memoMode, setMemoMode] = useState(false)
  const [editMemo, setEditMemo] = useState<number | null>(null) // 번역 칸에서 고치는 메모
  const [pdfEditMemo, setPdfEditMemo] = useState<number | null>(null) // 원문 칸에서 열 새 메모(그려진 뒤에 연다)
  const [hlColor, setHlColor] = useState<MarkColor>(() => pref('pl.hlColor', 'yellow') as MarkColor)

  const [view, setViewRaw] = useState<ViewMode>('split')
  // 원문이 AI 출력 언어로 쓰인 논문(paper.translatable 거짓)은 번역 기능을 숨긴다: 보기는 늘 원문
  const canTranslate = useRef(true)
  const savedView = useRef<ViewMode>(undefined) // 번역을 숨기기 전에 고른 보기(체험판: 결과 언어를 되돌리면 그 보기로)
  const setView = useCallback((v: ViewMode) => setViewRaw(canTranslate.current ? v : 'pdf'), [])
  // 좁은 화면(휴대폰)에서는 AI 패널이 화면을 덮으므로 진입 시 항상 닫아 둔다
  const [aiOpen, setAiOpen] = useState(() => (window.innerWidth < 700 ? false : pref('pl.aiOpen', window.innerWidth < 900 ? '0' : '1') === '1'))
  const [aiAway, setAiAway] = useState(false) // 닫혔지만 숨겨 두기만 한 AI 패널(다시 열면 보던 스크롤·쓰던 글 그대로)
  useEffect(() => {
    if (aiOpen) setAiAway(false)
  }, [aiOpen])
  /** AI 패널이 논문을 덮는 폭(reader-responsive.css)이면 숨겨 옮겨 간 자리가 보이게 */
  const uncover = useCallback(() => {
    if (window.innerWidth > 900) return
    setAiAway(true)
    setAiOpen(false)
  }, [])
  const [tourOpen, setTourOpen] = useState(false)
  const [ahaMsg, setAhaMsg] = useState<string | null>(null)
  const [compactSplitToc, setCompactSplitToc] = useState(() => window.innerWidth < 1500)
  useEffect(() => {
    const onResize = () => setCompactSplitToc(window.innerWidth < 1500)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  const [tab, setTab] = useState<AiTab>('summary')
  const [split, setSplit] = useState(() => Number(pref('pl.split', '0.5')) || 0.5)
  const [tocOpen, setTocOpen] = useState(() => pref('pl.toc', '0') === '1')
  // 번역 글꼴(고딕/명조)과 아래 막대 늘 보이기: 설정 > 화면에서도 바꾼다(바꾸면 'pl-prefs'로 알려 와 바로 맞춘다)
  const [font, setFont] = useState(() => (pref('pl.font', 'sans') === 'serif' ? 'serif' : 'sans'))
  const [pinned, setPinned] = useState(() => pref('pl.barPin', '0') === '1')
  useEffect(() => {
    const on = () => {
      setFont(pref('pl.font', 'sans') === 'serif' ? 'serif' : 'sans')
      setPinned(pref('pl.barPin', '0') === '1')
    }
    window.addEventListener('pl-prefs', on)
    return () => window.removeEventListener('pl-prefs', on)
  }, [])
  const [peek, setPeek] = useState(false)
  // 겹쳐 보기에서 왼쪽에 원문을 나란히 보여 줄지
  const [dual, setDual] = useState(() => pref('pl.dual', '0') === '1')
  // 겹쳐 보기에서 '원문'으로 바꿔 둔 문단(읽던 위치와 함께 논문마다 저장, PDF로 내보낼 때도 원문으로 둔다)
  const [revealed, setRevealed] = useState<string[]>([])
  const revealedRef = useRef(revealed)
  revealedRef.current = revealed
  const [exporting, setExporting] = useState<string | null>(null)
  const [pdfReady, setPdfReady] = useState<File | null>(null) // 아이폰·아이패드: 다 만든 PDF(한 번 더 눌러 공유 창으로)

  const [hoverSeg, setHoverSeg] = useState<string | null>(null)
  const [hoverSent, setHoverSent] = useState<{ seg: string; src: string } | null>(null)
  const [activeSeg, setActiveSeg] = useState<string | null>(null)
  const [syncSeg, setSyncSeg] = useState<string | null>(null)
  const [scrollToSeg, setScrollToSeg] = useState<{ seg: string; nonce: number; at?: number } | null>(null)

  const [selTool, setSelTool] = useState<{ sel: Selection; anchor: DOMRect } | null>(null)
  /** 고른 글의 '질문하기': AI 패널 대신 그 자리에 뜨는 질문 상자 */
  // region: 그림·표를 눌러 연 상자(그 영역 이미지와 캡션으로 묻는다)
  const [askBox, setAskBox] = useState<{ sel: Selection; anchor: DOMRect; region?: Region; label?: string; what?: string } | null>(null)
  // 원문의 그림·표·식을 눌렀을 때 뜨는 막대(메모 / 노트에 넣기(그림·표) / 쉽게 설명 / 질문)
  const [figTool, setFigTool] = useState<{ hit: FigureHit; anchor: DOMRect; box: DOMRect } | null>(null)
  const [regionMode, setRegionMode] = useState(false)
  // 노트의 '직접 그려 넣기'로 켠 영역 그리기: 넣을 자리와 그때의 노트(그 뒤로 노트가 바뀌었으면 맨 끝에)
  const [noteDraw, setNoteDraw] = useState<{ content: string; at?: NoteSpot } | null>(null)
  const [regionTool, setRegionTool] = useState<{ region: Region; anchor: DOMRect } | null>(null)
  // 영역 막대에서 '이상해요'를 누른 뒤 적는 한 줄 메모(null = 막대가 보통 단추들)
  const [reportNote, setReportNote] = useState<string | null>(null)
  const [reports, setReports] = useState<Report[]>([])
  const [pending, setPending] = useState<{ sel: Selection | null; region: Region | null; quote?: AnswerQuote | null }>({ sel: null, region: null })
  /** AI 답(질문 탭·질문 카드)에서 글을 고르면 뜨는 '질문하기' 막대: 고른 글을 인용해 다시 묻는다 */
  const [quoteTool, setQuoteTool] = useState<{ quote: AnswerQuote; el: HTMLElement; anchor: DOMRect } | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [waiting, setWaiting] = useState(false) // 이 화면이 받고 있지 않은 답을 기다리는 중(저장되면 읽어 온다)
  const shownMessages = useMemo(() => (waiting ? [...messages, WAITING] : messages), [waiting, messages])

  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(0)
  const [pageDraft, setPageDraft] = useState<string | null>(null) // 쪽 번호 칸에 치는 중인 글(null = 지금 쪽)
  const [scale, setScale] = useState(1)
  const [findQ, setFindQ] = useState('')
  const [findOpen, setFindOpen] = useState(false)
  const [findStatus, setFindStatus] = useState<{ current: number; total: number; state: string } | null>(null)
  const pdfRef = useRef<PdfHandle>(null)
  const origRef = useRef<PdfHandle>(null) // 원문 나란히 보기의 왼쪽(원문) 칸
  const findRef = useRef<HTMLInputElement>(null)
  const chatInputRef = useRef<HTMLTextAreaElement>(null)
  const posRef = useRef<any>(null)
  const viewRef = useRef(view)
  viewRef.current = view
  const dualOn = view === 'overlay' && dual
  const dualRef = useRef(dualOn)
  dualRef.current = dualOn

  // 체험판: AI 연결은 서버의 일(설정 탭도 없다), 문제는 서버 오류로 알린다. 샘플 논문은 AI를 부르지 않는다
  const keyConfigured = IS_WEB || isSample || !!settings?.engineStatus?.ready
  const engine = settings?.settings.engine || 'claude_code'
  const models = settings?.settings.models || {}

  // 처음 들어온 사용자에게 4스텝 스포트라이트 투어를 1회 자동 안내(가이드에서 다시 보기 요청 시에도 실행)
  useEffect(() => {
    if (!structure) return
    if (tourNonce > 0) {
      setTourOpen(true)
      return
    }
    if (!hasCompletedTour()) {
      const t = setTimeout(() => setTourOpen(true), 850)
      return () => clearTimeout(t)
    }
  }, [structure, tourNonce])

  // 웹 체험판 샘플 논문에서 잠시 체험한 뒤 자연스럽게 무료 로컬 설치·후원 제안(1회)
  useEffect(() => {
    if (!IS_WEB || !isSample || !structure) return
    const timer = setTimeout(() => {
      setAhaMsg(t('gd.ahaSample'))
    }, 18000)
    return () => clearTimeout(timer)
  }, [isSample, structure])

  const flash = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast((t) => (t === msg ? null : t)), 4500)
  }

  // 브라우저 탭·앱 창의 제목. 다른 화면으로 나가면 'PaperLens'
  useEffect(() => {
    if (!paper?.title) return
    setTitle(`${paper.title} - PaperLens`)
    return () => setTitle('PaperLens')
  }, [paper?.title])

  // ----- 불러오기 -----
  const markSaves = useMemo(() => markSaverOf(pid), [pid])
  const loadStructureEtc = useCallback(async () => {
    const [s, t, sm, ms, mk] = await Promise.all([
      get<Structure>(`/api/papers/${pid}/structure`),
      get<TransState>(`/api/papers/${pid}/translations${inLang(pid)}`),
      get<{ summary: Summary | null; job: Job | null }>(`/api/papers/${pid}/summary${inLang(pid)}`),
      get<{ messages: Message[] }>(`/api/papers/${pid}/messages`),
      // 형광펜·메모(다시 분석하면 문단 번호가 바뀌므로 함께 다시 읽는다)
      markSaves.load(),
    ])
    setStructure(s)
    setTrans(t)
    setSummary(sm.summary)
    setSummaryJob(sm.job)
    setMessages(ms.messages)
    setWaiting(answerPending(pid, ms.messages))
    setMarks(forOutLang(markSaves.overlay(mk)))
  }, [pid, markSaves])

  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const r = await get<{ paper: Paper; jobs: Job[] }>(`/api/papers/${pid}${inLang(pid)}`)
        if (!alive) return
        setPaper(r.paper)
        setJobs(r.jobs)
        const vj = newest(r.jobs, 'vision')
        if (vj?.status === 'running') visionSeen.current = vj.id
        canTranslate.current = r.paper.translatable !== false
        savedView.current = r.paper.position?.view
        if (!canTranslate.current) setViewRaw('pdf')
        // 처음 온 사람은 번역이 왜 없는지 모른다(언어 고르기의 말풍선은 올려야 보인다)
        if (IS_WEB && !canTranslate.current) flash(t('out.noTranslateWeb'))
        if (r.jobs.some((j) => j.kind === 'layout' && j.status === 'running')) layoutRunning.current = true
        if (r.paper.position?.view) setView(r.paper.position.view)
        setRevealed(r.paper.position?.orig || [])
        send('POST', `/api/papers/${pid}/opened`).catch(() => {})
        // 분석이 끝나기 전에도 보이는 형광펜·메모
        markSaves.load().then((x) => {
          if (!alive) return
          setMarks((ms) => (ms.length ? ms : forOutLang(markSaves.overlay(x))))
        }, () => {})
        if (r.paper.status === 'ready') await loadStructureEtc()
      } catch (e: any) {
        setError(e.message)
      }
    })()
    return () => {
      alive = false
    }
  }, [pid, loadStructureEtc, markSaves])

  useEffect(() => {
    if (!waiting) return
    let alive = true
    const timer = setInterval(async () => {
      let ms = messages
      try {
        ms = (await get<{ messages: Message[] }>(`/api/papers/${pid}/messages`)).messages
      } catch {
        /* 다음 주기에 다시(15분이 지나면 그만둔다) */
      }
      if (!alive) return
      if (ms.length !== messages.length) setMessages(ms)
      setWaiting(answerPending(pid, ms))
    }, 2000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [waiting, messages, pid])

  // ----- 진행 중 작업 따라가기 -----
  const anyRunning = jobs.some((j) => j.status === 'running') || trans.job?.status === 'running' || summaryJob?.status === 'running' || paper?.status === 'analyzing'
  const layoutRunning = useRef(false)
  const trSeen = useRef('') // 마지막으로 읽은 번역 진행('작업 ID:끝난 문단 수')
  const analyzeRunning = useRef<string | null>(null) // 지켜보는 분석 작업 ID
  // ----- Vision LLM 모드(글을 읽을 수 없는 PDF) -----
  const [visionInfo, setVisionInfo] = useState<VisionStatus | null>(null)
  const [visionOpen, setVisionOpen] = useState(false) // 분석 정보 탭에서 물음 띠를 열었다
  const [visionDismissed, setVisionDismissed] = useState('') // '나중에'로 닫은 실패한 작업
  const visionSeen = useRef('') // 도는 것을 이 화면에서 본 vision 작업(끝을 한 번만 알린다)
  const visionAnalyze = useRef('') // vision이 돌린 분석 작업: 버려질 번역은 vision 결과로 한 번만 묻는다
  const translateAfter = useRef<string | undefined>('') // 버려질 번역을 확인하고 켠 분석 작업: 끝나면 번역을 잇는다(vision에서 번역까지 골랐을 때)
  const visionJob = newest(jobs, 'vision')
  const visionRun = visionJob?.status === 'running' ? visionJob : undefined
  useEffect(() => {
    if (!paper?.vision || paper.vision === 'done') return
    let alive = true
    get<VisionStatus>(`/api/papers/${pid}/vision`).then((r) => alive && setVisionInfo(r), () => {})
    return () => {
      alive = false
    }
  }, [pid, paper?.vision, visionJob?.id, visionJob?.status])
  /** Vision 모드가 도는 동안은 번역·요약·질문·다시 분석을 서버가 막는다(409): 누르면 까닭을 알리고 true */
  const visionBlocked = () => {
    if (visionRun) flash(t('vn.busy'))
    return !!visionRun
  }
  const startVision = async (translate: boolean) => {
    try {
      const r = await send<{ job: Job }>('POST', `/api/papers/${pid}/vision`, { translate, lang: outLang() })
      visionSeen.current = r.job.id
      setVisionOpen(false)
      setJobs((j) => [...j.filter((x) => x.id !== r.job.id), r.job])
    } catch (e: any) {
      flash(e.message)
      if (e instanceof ApiError && e.code === 'ai_setup') onOpenSettings('ai')
    }
  }
  const laterVision = async () => {
    setVisionOpen(false)
    if (visionJob?.status === 'error') setVisionDismissed(visionJob.id)
    if (paper?.vision !== 'ask' && paper?.vision !== 'partial') return
    try {
      await send('POST', `/api/papers/${pid}/vision/decline`, { on: true })
      setPaper((p) => (p ? { ...p, vision: 'declined' } : p))
    } catch (e: any) {
      flash(t('rd.saveFailed')(e.message))
    }
  }
  /** 그만두면 도는 작업이 없어 폴링이 멈출 수 있다: 상태를 한 번 더 읽는다 */
  const stopVision = async (id: string) => {
    await cancelJob(id)
    try {
      const r = await get<{ paper: Paper; jobs: Job[] }>(`/api/papers/${pid}${inLang(pid)}`)
      setPaper(r.paper)
      setJobs(r.jobs)
    } catch {
      /* 다음에 열 때 읽는다 */
    }
  }
  const reanalyze = async (force = false, latest = false) => {
    setStaleNotice(0)
    const q = new URLSearchParams({ ...(force ? { force: '1' } : {}), ...(latest ? { latest: '1' } : {}) }).toString()
    try {
      const r = await send<{ job: Job }>('POST', `/api/papers/${pid}/reanalyze${q ? '?' + q : ''}`)
      analyzeRunning.current = r.job.id
      setJobs((j) => [...j, r.job])
      setPaper((p) => (p ? { ...p, status: 'analyzing' } : p))
      return r.job.id
    } catch (e: any) {
      flash(t('rd.reanalyzeFailed')(e.message))
    }
  }
  const watched = useRef(new Set<string>()) // 도는 것을 이 화면에서 본 번역·요약 작업
  // 지켜보던 번역·요약이 실패로 끝나면 한 번만 알린다. 오류 줄이 보이는 자리(대조·번역 보기, 요약이 없는 요약 탭)는 그 줄로 충분하다
  useEffect(() => {
    const told = [view === 'split' || view === 'text', aiOpen && tab === 'summary' && !summary]
    ;[trans.job, summaryJob].forEach((j, i) => {
      if (j?.status === 'running') watched.current.add(j.id)
      else if (j && watched.current.delete(j.id) && !told[i]) {
        if (j.status === 'error') flash(`${j.title}: ${j.error}`)
        else if (j.result?.failed) flash(j.message) // 번역하지 못한 문단이 있음
      }
    })
  }, [trans.job, summaryJob])
  useEffect(() => {
    if (!anyRunning) return
    let busy = false // 느린 연결에서 앞 응답이 뒤 응답을 덮지 않게 하나씩
    const timer = setInterval(async () => {
      if (busy) return
      busy = true
      const known = [...watched.current] // 묻기 전에 담는다: 묻는 사이에 시작한 작업은 이 답에 없다
      try {
        const r = await get<{ paper: Paper; jobs: Job[] }>(`/api/papers/${pid}${inLang(pid)}`)
        setJobs(r.jobs)
        // 지켜보던 작업이 목록에 없다(서버가 다시 켜졌거나, 잠든 사이 끝난 지 10분이 지남): 번역·요약을 새로 읽는다
        const gone = known.filter((id) => !r.jobs.some((j) => j.id === id))
        const wasAnalyzing = paper?.status !== 'ready'
        setPaper(r.paper)
        // 다시 분석한 결과로 바꾸면 버려지는 번역이 있으면 서버는 바꾸지 않고 끝낸다: 개수를 알려 주고 고르게 한다
        const aj = newest(r.jobs, 'analyze')
        const vj = newest(r.jobs, 'vision')
        if (vj?.status === 'running') visionSeen.current = vj.id
        if (aj?.status === 'running') {
          analyzeRunning.current = aj.id
          if (vj?.status === 'running') visionAnalyze.current = aj.id
        } else if (aj && aj.id === analyzeRunning.current) {
          analyzeRunning.current = null
          const lost = aj.status === 'done' ? aj.result?.lost : 0
          if (aj.id === visionAnalyze.current && lost) {
            /* 새 결과를 쓰지 않았다: 아래 vision 작업이 끝날 때 묻는다 */
          } else if (aj.status === 'done' && aj.result?.latest) {
            const { stale, lost: gone } = aj.result
            if (confirm(t('rd.latestConfirm')(stale, gone))) await reanalyze(true, true)
          } else if (lost && confirm(t('rd.lostConfirm')(lost))) await reanalyze(true)
          else if (aj.status === 'done' && aj.id === translateAfter.current && !aj.result?.skipped) await startTranslate() // '이전 번역' 안내 대신 번역을 잇는다
          else if (aj.status === 'done' && aj.result?.stale) setStaleNotice(aj.result.stale)
          else if (aj.result?.skipped) flash(t('rd.reanalyzeSkipped'))
          else if (aj.status === 'error' && r.paper.status !== 'error') flash(aj.error || t('rd.analyzeFailed')) // 논문이 '오류'가 되면 안내 띠가 알린다
        }
        // Vision 모드가 끝났다: 되살린 문단으로 다시 읽는다. 이어서 켠 번역은 아래 번역 진행이 이어받는다
        if (vj && vj.status !== 'running' && vj.id === visionSeen.current) {
          const res = vj.status === 'done' ? vj.result : null
          if (res?.translate) {
            watched.current.add(res.translate)
            setStaleNotice(0) // 번역이 이어지고 있으니 '남은 문단 번역'을 누르라는 안내는 띄우지 않는다
          }
          if (res && !res.lost && r.paper.status === 'ready') await loadStructureEtc()
          visionSeen.current = ''
          if (res?.failed) flash(t('vn.failed')(res.failed))
          if (res?.lost && confirm(t('rd.lostConfirm')(res.lost))) {
            const id = await reanalyze(true)
            if (res.wanted && canTranslate.current) translateAfter.current = id
          }
        }
        // 도는 것을 못 본 실패는 이 화면을 열기 전의 일이라 새 것처럼 보이지 않게 뺀다
        const fresh = (j?: Job) => (j?.status === 'error' && !watched.current.has(j.id) ? undefined : j)
        const tj = fresh(newest(r.jobs, 'translate'))
        const sj = fresh(newest(r.jobs, 'summary'))
        // 분석 결과 갱신(새 분석 결과로 바꾸거나 예전 분석에 겹쳐 보기 정보 보충)이 끝나면 다시 읽는다.
        // 새 분석 결과로 바뀌면 문단 번호가 달라질 수 있으므로 번역·요약·대화도 함께 읽는다.
        const lj = newest(r.jobs, 'layout')
        if (lj?.status === 'running') layoutRunning.current = true
        else if (lj && layoutRunning.current) {
          layoutRunning.current = false
          if (lj.status === 'done') await loadStructureEtc()
        }
        if (r.paper.status === 'ready' && (gone.length || wasAnalyzing || r.jobs.some((j) => j.kind === 'analyze' && j.status === 'done' && !structure))) {
          await loadStructureEtc()
          gone.forEach((id) => watched.current.delete(id)) // 읽지 못했으면 다음 주기에 다시
        }
        // 번역은 서버가 한 문단씩 저장한다: 끝난 문단 수가 바뀔 때마다 읽어 바로 보인다
        if (tj && (tj.status !== 'running' || trSeen.current !== `${tj.id}:${tj.done}`)) {
          const t2 = await get<TransState>(`/api/papers/${pid}/translations${inLang(pid)}`)
          trSeen.current = `${tj.id}:${tj.done}`
          setTrans({ ...t2, job: tj })
        } else if (tj) setTrans((x) => ({ ...x, job: tj }))
        if (sj) {
          setSummaryJob(sj)
          if (sj.status !== 'running') {
            const sm = await get<{ summary: Summary | null; job: Job | null }>(`/api/papers/${pid}/summary${inLang(pid)}`)
            setSummary(sm.summary)
          }
        }
      } catch {
        /* 다음 주기에 다시 */
      } finally {
        busy = false
      }
    }, 1000)
    return () => clearInterval(timer)
  }, [anyRunning, pid, paper?.status, structure, loadStructureEtc])

  const analyzeJob = jobs.find((j) => j.kind === 'analyze' && j.status === 'running')

  // 근거 표시([[s12]])를 쪽 번호로 바꾸는 데 쓰는 색인
  const segLookup = useMemo(() => {
    const m = new Map<string, { page: number; text: string }>()
    for (const sg of structure?.segments || []) m.set(sg.id, { page: sg.page, text: sg.plain })
    return (id: string) => m.get(id) || null
  }, [structure])

  // 본문 속 상호 참조(Fig. 3, Table 1, Eq. (5), Section 2 …)
  // - 번호 → 위치 색인(누르면 그 그림·표·식·절로 옮겨 감)
  // - 예전에 '그림 3', '식 (5)'처럼 옮겨 둔 번역은 화면에 보일 때 원문 표기로 되돌린다(다시 번역할 필요 없음)
  const xrefIndex = useMemo(() => (structure ? buildXrefIndex(structure) : null), [structure])
  const trView = useMemo(() => restoreAll(trans.items, structure, trLang()), [trans.items, structure])
  // 위 띠의 번역 상태: 번역된 문단 / 번역할 문단, 겹쳐 보기에서 '원문'으로 둔 문단
  const trCount = useMemo(() => {
    const segs = structure?.segments.filter((s) => s.translatable) || []
    const kept = new Set(revealed)
    return { total: segs.length, done: segs.filter((s) => trView[s.id] && !trView[s.id].stale).length, kept: segs.filter((s) => kept.has(s.id)).length }
  }, [structure, trView, revealed])
  // 참조를 누르기 전 읽던 자리(여러 번 누르면 차례로 쌓인다)
  // to: 옮겨 간 곳('읽던 곳으로'가 그 옆에 뜬다), tr: 번역 칸의 자리
  const [backStack, setBackStack] = useState<{ page: number; offset: number; x?: number; seg: string | null; label: number; tr?: { seg: string; at: number }; covered?: number[]; to: BackTo }[]>([])
  const backTimer = useRef<any>(null)
  const viewXRef = useRef<number | undefined>(undefined) // 원문 칸의 가로 스크롤 비율
  const lastCol = useRef<'pdf' | 'text'>('pdf') // 대조에서 마지막으로 움직인 칸
  /** 옮겨 가기 전 자리를 쌓는다(3분 뒤 '읽던 곳으로'를 거둔다) */
  const pushBack = useCallback((e: (typeof backStack)[number]) => {
    setBackStack((st) => [...st.slice(-9), e])
    clearTimeout(backTimer.current)
    backTimer.current = setTimeout(() => setBackStack([]), 180000)
  }, [])
  /** 지금 읽는 자리(돌아올 곳): 보이는 칸마다 그 칸의 자리. label은 읽던 쪽(누른 문단, 없으면 마지막으로 움직인 칸) */
  const readingAt = useCallback(
    (fromSeg: string | null) => {
      const v = viewRef.current
      const pos = posRef.current
      // 원문 칸이 보이면 그 칸의 지금 자리를 그대로 기억한다(저장된 위치는 조금 늦을 수 있음)
      const cur = v !== 'text' ? pdfRef.current?.getView() : null
      const col = v === 'split' || v === 'text' ? bodyRef.current?.querySelector<HTMLElement>('.tp-scroll') : null
      const tr = (col && textView(col)) || undefined
      const seg = fromSeg || (tr && (!cur || lastCol.current === 'text') ? tr.seg : null)
      const pages = (seg && structure?.blocks.filter((b) => b.seg === seg).map((b) => b.page)) || []
      // 여러 쪽에 걸친 문단이면 그중 지금 보는 쪽
      const label = pages.length && !(cur && cur.page >= Math.min(...pages) && cur.page <= Math.max(...pages)) ? pages[0] : cur?.page || pos?.page || 1
      const top = !cur && structure && seg ? segPoint(structure, seg) : null // 번역만 보다가 보기를 바꾼 뒤 돌아가면 원문 칸은 이 문단으로
      return { page: cur?.page || top?.page || label, offset: cur?.offset ?? top?.y ?? 0, x: cur ? cur.x : viewXRef.current, seg: seg || pos?.seg || null, label, tr }
    },
    [structure],
  )
  /** 그 자리로 옮겨 가고 그 옆에 '읽던 곳으로'를 띄운다(참조·요약 근거). quote가 있으면 그 문장을, 없으면 문단을 잠깐 칠한다.
   *  from: 누른 칸(대조에서 단추가 뜰 칸. 패널·노트에서 누른 것은 원문 칸) */
  const jumpTo = useCallback(
    (t: XrefTarget & { fig?: boolean }, fromSeg: string | null, from?: 'pdf' | 'text', quote?: string, covered?: number[]) => {
      const v = viewRef.current
      pushBack({ ...readingAt(fromSeg), covered, to: { seg: t.seg, view: t.view, page: t.page, box: targetBox(structure, t), pane: from || 'pdf', quote } })
      setActiveSeg(t.seg)
      if (v !== 'text') {
        pdfRef.current?.goToPoint(t.page, t.y, quote ? undefined : t.seg, t.x)
        if (quote) pdfRef.current?.flashQuote(t.seg, quote)
      }
      // 번역 칸에서는 그림이면 캡션 위의 그림부터 보이게
      if (v === 'split' || v === 'text') {
        setScrollToSeg({ seg: t.view || t.seg, nonce: Date.now() })
        // 번역 칸의 그 문단에서 근거 문장을 칠한다(스크롤이 끝난 뒤)
        if (quote)
          setTimeout(() => {
            const el = bodyRef.current?.querySelector(`.col-text .tp-seg[data-seg="${t.seg}"]`) as HTMLElement | null
            const ko = el?.querySelector('.tp-ko')
            if (el && ko) flashRects(el, translatedRects([ko], segLookup(t.seg)?.text || '', quote)?.[0] || null)
          }, 700)
      }
    },
    [structure, segLookup, pushBack, readingAt],
  )
  /** 빠른 안내 2단계: 가리킬 초록(없으면 서론) 문장이 화면 밖이면 그리로 옮기고 '읽던 곳으로'를 띄운다 */
  const revealForTour = useCallback(
    (id: string) => {
      if (id !== 'select' || !structure || viewRef.current === 'text') return
      const c = tourCandidates(structure.segments)[0]
      const pdf = pdfRef.current
      const from = readingAt(null)
      const b = c && structure.blocks.find((x) => x.seg === c.seg)
      if (!b || !pdf?.tourReveal(c)) return
      pushBack({ ...from, to: { seg: c.seg, page: b.page, box: b.bbox, pane: 'pdf' } })
    },
    [structure, pushBack, readingAt],
  )
  const onXref = useCallback(
    (type: XrefType, key: string, fromSeg: string | null, from?: 'pdf' | 'text') => {
      const t = xrefIndex?.get(type, key)
      if (t) jumpTo({ ...t, fig: type === 'fig' || type === 'table' }, fromSeg, from)
    },
    [xrefIndex, jumpTo],
  )
  const onLink = (link: PdfLink, fromSeg: string | null) => structure && jumpTo(linkJump(structure, xrefIndex, link), fromSeg, 'pdf')
  const goBack = () => {
    const e = backStack[backStack.length - 1]
    if (!e) return
    const v = viewRef.current
    if (v !== 'text') pdfRef.current?.goToView(e.page, e.offset, e.x)
    if (e.covered) pdfRef.current?.showCards(e.covered)
    const text = e.tr || (e.seg ? { seg: e.seg } : null)
    if ((v === 'split' || v === 'text') && text) setScrollToSeg({ ...text, nonce: Date.now() })
    if (e.seg) setActiveSeg(e.seg)
    setBackStack(backStack.slice(0, -1))
    clearTimeout(backTimer.current)
    if (backStack.length > 1) backTimer.current = setTimeout(() => setBackStack([]), 180000)
  }
  useEffect(() => () => clearTimeout(backTimer.current), [])
  /** '읽던 곳으로'가 뜰 칸(번역만 보는 화면은 번역 칸, 대조는 누른 칸, 나머지는 원문 칸)에서 옮겨 간 곳을 잰다 */
  const locateBack = () => {
    const { to } = backStack[backStack.length - 1]
    if (view !== 'text' && !(view === 'split' && to.pane === 'text')) return pdfRef.current?.backSpot(to) || null
    const col = bodyRef.current?.querySelector<HTMLElement>('.tp-scroll')
    return col ? textSpot(col, to, segLookup(to.seg)?.text || '') : null
  }

  // ----- 위치 저장 -----
  const savePos = useMemo(() => {
    let timer: any
    return (pos: any) => {
      posRef.current = pos
      clearTimeout(timer)
      timer = setTimeout(() => {
        send('PUT', `/api/papers/${pid}/position`, { ...posRef.current, view: IS_WEB && !canTranslate.current ? savedView.current : viewRef.current, orig: revealedRef.current }).catch(() => {})
      }, 1200)
    }
  }, [pid])
  useEffect(() => {
    if (posRef.current) savePos(posRef.current)
  }, [view, revealed, savePos])

  // ----- 번역본 PDF(겹쳐 보기 모양) -----
  const exportPdf = async () => {
    if (isSample) {
      flash(t('gd.samplePdfFlash'))
      if (IS_WEB) setAhaMsg(t('gd.samplePdfAha'))
      return
    }
    const pane = pdfRef.current
    if (!pane || exporting) return
    try {
      setExporting(t('rd.pdfMaking'))
      const pages = await pane.collectPdf((d, n) => setExporting(t('rd.pdfMakingN')(d, n)))
      setExporting(t('rd.pdfMaking'))
      const blob = await sendForBlob(`/api/papers/${pid}/export-pdf`, { pages })
      const name = t('rd.pdfFileName')((paper?.title || 'paper').replace(/[\\/:*?"<>|\r\n]+/g, ' ').trim().slice(0, 120))
      const file = new File([blob], name, { type: 'application/pdf' })
      // 아이폰·아이패드: 공유 창('파일에 저장' 등)은 사용자가 누른 직후에만 열 수 있어, 다 만든 뒤 한 번 더 누르게 한다
      if (isTouch() && navigator.canShare?.({ files: [file] })) {
        setPdfReady(file)
        flash(t('rd.pdfReadyShare'))
        return
      }
      downloadBlob(blob, name)
      flash(t('rd.pdfDownloaded'))
    } catch (e: any) {
      flash(t('rd.pdfFailed')(e.message))
    } finally {
      setExporting(null)
    }
  }
  const sharePdf = async () => {
    const file = pdfReady
    if (!file) return
    setPdfReady(null)
    try {
      await navigator.share({ files: [file], title: file.name })
    } catch (e: any) {
      if (e?.name !== 'AbortError') flash(t('rd.pdfShareFailed')(e.message))
    }
  }
  useEffect(() => setPdfReady(null), [pid, revealed, font])

  // ----- 선택/영역 -----
  const onSelectText = useCallback((sel: Selection | null, anchor: DOMRect | null) => {
    if (!sel || !anchor) {
      setSelTool(null)
      return
    }
    setRegionTool(null)
    setMarkTool(null)
    setSelTool({ sel, anchor })
  }, [])

  useEffect(() => {
    const onSelChange = () => {
      const s = window.getSelection()
      if (!s || s.isCollapsed) {
        setSelTool(null)
        setQuoteTool(null)
      }
    }
    document.addEventListener('selectionchange', onSelChange)
    return () => document.removeEventListener('selectionchange', onSelChange)
  }, [])

  // AI 답의 글을 고르면(마우스를 떼거나 손가락 선택이 멈추면) 그 끝에 '질문하기' 막대를 띄운다
  useEffect(() => {
    const check = () => {
      const q = currentAnswerQuote()
      setQuoteTool(q)
      if (q) {
        setSelTool(null)
        setRegionTool(null)
      }
    }
    const onUp = () => setTimeout(check, 0)
    document.addEventListener('mouseup', onUp)
    const stopTouch = onTouchSelect(document.documentElement, check)
    return () => {
      document.removeEventListener('mouseup', onUp)
      stopTouch()
    }
  }, [])

  /** '질문하기': 질문 카드의 답이면 그 카드의 이어 묻는 칸 위에, 질문 탭의 답이면 질문 탭 입력창 위에 인용을 붙인다 */
  const quoteAnswer = (t: { quote: AnswerQuote; el: HTMLElement }) => {
    setQuoteTool(null)
    window.getSelection()?.removeAllRanges()
    const card = t.el.closest('.pl-memo.pl-ask') as HTMLElement | null
    if (card) {
      setCardQuote(card, t.quote)
      return
    }
    setPending((p) => ({ ...p, quote: t.quote }))
    setAiOpen(true)
    setTab('chat')
    setTimeout(() => chatInputRef.current?.focus(), 50)
  }

  const goToSeg = useCallback(
    (seg: string, opts: { pdf?: boolean; text?: boolean } = { pdf: true, text: true }) => {
      setActiveSeg(seg)
      if (opts.pdf !== false) {
        if (viewRef.current === 'text') setView('split')
        setTimeout(() => pdfRef.current?.goToSeg(seg), viewRef.current === 'text' ? 120 : 0)
      }
      if (opts.text !== false) setScrollToSeg({ seg, nonce: Date.now() })
    },
    [],
  )
  /** 요약·답의 근거 칩: 그 문단 첫 줄로(여러 쪽에 걸친 문단이면 근거 문장이 든 쪽으로) 옮겨 가고 근거 문장(quote)을 잠깐 칠한다. covered: 그 근거를 가려 잠깐 줄인 질문 카드 */
  const onCite = useCallback(
    (seg: string, quote?: string, covered?: number[]) => {
      const own = structure?.blocks.filter((x) => x.seg === seg)
      const b = own?.length && quoteBlock(own, segLookup(seg)?.text || '', quote || '')
      if (b) jumpTo({ seg, page: b.page, y: b.bbox[1], x: b.bbox[0] }, null, undefined, quote, covered)
      else goToSeg(seg)
    },
    [structure, segLookup, jumpTo, goToSeg],
  )

  // 여러 논문 대화의 근거를 눌러 열었으면 PDF가 준비된 뒤 그 문단으로 옮겨 가 잠깐 표시한다(읽던 자리 복원보다 나중에).
  // 주소의 문단 표시는 지워 둔다(새로 고치면 읽던 자리로 열리도록)
  const jumped = useRef<string | null>(null)
  useEffect(() => {
    if (!jump || jumped.current === jump || !structure || !pages) return
    jumped.current = jump
    history.replaceState(null, '', paperHash(pid, undefined, chat))
    const b = structure.blocks.find((x) => x.seg === jump)
    setTimeout(() => {
      setActiveSeg(jump)
      if (b && viewRef.current !== 'text') pdfRef.current?.goToPoint(b.page, b.bbox[1], jump, b.bbox[0])
      if (viewRef.current === 'split' || viewRef.current === 'text') setScrollToSeg({ seg: jump, nonce: Date.now() })
    }, 250)
  }, [jump, structure, pages, pid])

  // 여러 논문 대화에서 왔으면 오른쪽 AI 패널에 그 대화('여러 논문' 탭)를 연다.
  // 패널이 논문을 덮는 좁은 화면(휴대폰)은 탭만 골라 두고, 근거를 눌러 왔으면 그 자리가 보이게 패널을 닫는다
  useEffect(() => {
    if (chat) {
      setTab('multi')
      if (window.innerWidth >= 900) setAiOpen(true)
      else if (jump) setAiOpen(false)
    } else setTab((t) => (t === 'multi' ? 'summary' : t))
  }, [chat])
  /** 대화 속 이 논문의 근거: 화면을 바꾸지 않고 그 문단으로(패널이 논문을 덮는 좁은 화면은 패널을 닫는다. 다시 열면 보던 답으로) */
  const citeHere = useCallback(
    (seg: string) => {
      uncover()
      goToSeg(seg)
    },
    [goToSeg, uncover],
  )
  /** AI 패널(요약·질문)의 근거. 질문 카드 안의 근거는 패널을 건드리지 않는다 */
  const citeFromPanel = useCallback(
    (seg: string, quote?: string) => {
      uncover()
      onCite(seg, quote)
    },
    [onCite, uncover],
  )

  // ----- 형광펜·포스트잇 메모·노트 -----
  useEffect(() => setKoMarks(marks), [marks])
  useEffect(() => () => setKoMarks([]), [])
  useEffect(() => setPref('pl.hlColor', hlColor), [hlColor])

  // 노트는 쓰는 대로(잠깐 멈추면) 저장한다(note.ts의 noteSaver). 창으로 돌아오면 다른 기기에서 쓴 글을 다시 읽는다
  const saver = useMemo(() => noteSaverOf(pid), [pid])
  const loadNote = useCallback(() => {
    saver.load().catch(() => setNoteLost(true))
  }, [saver])
  useEffect(() => {
    // 바로 그린다: 바뀐 글이 그려지기 전에 친 글자가 옛 글에 붙어 새 글을 덮으면 안 된다
    saver.watch({ save: setNoteSave, note: (n) => flushSync(() => setNote(n)) })
    loadNote()
    const seen = () => (document.visibilityState === 'hidden' ? saver.flush() : loadNote())
    const closing = () => saver.flush(true)
    window.addEventListener('focus', loadNote)
    window.addEventListener('pagehide', closing)
    document.addEventListener('visibilitychange', seen)
    return () => {
      window.removeEventListener('focus', loadNote)
      window.removeEventListener('pagehide', closing)
      document.removeEventListener('visibilitychange', seen)
      saver.watch(null)
      saver.flush(true) // 나간 뒤 바로 창을 닫을 수 있다
    }
  }, [saver, loadNote])
  const onNote = (content: string) => {
    setNote((n) => n && { ...n, content })
    saver.edit(content)
  }
  /** 노트에 그림·표 넣기: 노트 탭을 열고 그 밑 글 칸에서 바로 쓴다. at(노트 안 커서 자리)이 없으면 맨 끝에 */
  const addToNote = (fig: NoteFig, at?: NoteSpot) => {
    setAiOpen(true)
    setTab('note')
    if (!note) return flash(t('rd.noteNotLoaded'))
    const had = readNote(note.content).figs.findIndex((f) => sameFig(f, fig))
    if (had >= 0) {
      flash(t('rd.noteAlready'))
      setNoteReveal({ index: had, caret: 'end' })
      return
    }
    const added = addFig(note.content, fig, at)
    onNote(added.content)
    setNoteReveal({ index: added.index, caret: 'start' })
  }
  /** 노트의 '직접 그려 넣기': 영역 질문과 같은 네모 그리기를 켠다 */
  const startNoteDraw = (at?: NoteSpot) => {
    if (viewRef.current === 'text') setView('split')
    setNoteDraw({ content: note?.content ?? '', at: at && { text: at.text, pos: at.pos } })
    setSelTool(null)
    setRegionTool(null)
    setMemoMode(false)
    setRegionMode(true)
    uncover()
  }
  useEffect(() => {
    if (!regionMode) setNoteDraw(null)
  }, [regionMode])
  /** 노트의 그림·표에서 논문의 그 자리로('읽던 곳으로'가 뜬다) */
  const jumpToFigure = (f: NoteFig) => {
    uncover()
    if (!structure) return pdfRef.current?.goToPage(f.page)
    const t = figureTarget(structure, f)
    if (t.seg || viewRef.current !== 'text') return jumpTo(t, null)
    // 문단이 없는 그림은 번역 칸에 갈 자리가 없다
    setView('split')
    setTimeout(() => pdfRef.current?.goToPoint(t.page, t.y, undefined, t.x), 120)
  }

  // 형광펜·메모 고치기: 화면은 바로 바꾸고 저장은 marksave.ts가 맡는다(못 보내면 다시 보내고, 화면을 떠나도 이어서)
  useEffect(() => {
    markSaves.watch({
      tell: flash,
      mark: (m) => {
        setMarks((ms) => ms.map((x) => (x.id === m.id ? forOutLang([m])[0] : x)))
        pdfRef.current?.setMemoText(m.id, m.note) // 쓰는 칸에 내 글이 남아 있으면 이어 쓸 때 다른 창의 글을 덮는다
      },
    })
    const closing = () => markSaves.flushAll(true)
    window.addEventListener('pagehide', closing)
    return () => {
      window.removeEventListener('pagehide', closing)
      markSaves.watch(null)
      markSaves.flushAll()
    }
  }, [markSaves])
  const updateMark = useCallback(
    (id: number, fields: Partial<Mark>) => {
      if (!marksRef.current.some((m) => m.id === id)) return
      setMarks((ms) => ms.map((m) => (m.id === id ? { ...m, ...fields } : m)))
      markSaves.edit(id, fields)
    },
    [markSaves],
  )
  // ----- 레이아웃 신고 -----
  useEffect(() => {
    get<{ reports: Report[] }>(`/api/papers/${pid}/reports`).then((r) => setReports(r.reports), () => {})
  }, [pid])
  useEffect(() => setReportNote(null), [regionTool])
  const byPage = (a: Report, b: Report) => a.page - b.page || a.id - b.id
  const addReport = async (region: Region, note: string) => {
    try {
      const r = await send<{ report: Report }>('POST', `/api/papers/${pid}/reports`, { page: region.page, bbox: region.bbox, note })
      setReports((rs) => [...rs, r.report].sort(byPage))
      flash(t('rd.reported')(region.page))
    } catch (e: any) {
      flash(t('rd.reportFailed')(e.message))
    }
  }
  const saveReport = () => {
    if (!regionTool || reportNote === null) return
    addReport(regionTool.region, reportNote.trim())
    setRegionTool(null)
    setRegionMode(false)
  }
  const deleteReport = (id: number) => {
    const gone = reports.filter((r) => r.id === id)
    setReports((rs) => rs.filter((r) => r.id !== id))
    send('DELETE', `/api/papers/${pid}/reports/${id}`, undefined, true).catch((e) => {
      if (e instanceof ApiError && e.status === 404) return
      setReports((rs) => [...rs, ...gone].sort(byPage))
      flash(t('rd.deleteFailed')(e.message))
    })
  }

  const deleteMark = useCallback(
    (id: number) => {
      const gone = marksRef.current.filter((m) => m.id === id)
      setMarks((ms) => ms.filter((m) => m.id !== id))
      setMarkTool((t) => (t?.id === id ? null : t))
      setEditMemo((e) => (e === id ? null : e))
      markSaves.remove(id).catch((e) => {
        setMarks((ms) => [...ms.filter((m) => m.id !== id), ...markSaves.overlay(gone)])
        flash(t('rd.deleteFailed')(e.message))
      })
    },
    [markSaves],
  )
  // 짝 찾기를 이미 물은 것(한 화면 세션에 한 번): 짝인 번역 글은 '표시|그 문단들의 번역 글'(다시 번역하면 다시), 짝인 원문 자리는 표시마다(원문은 바뀌지 않는다)
  const pairAsked = useRef(new Set<string>())
  const trRef = useRef(trView)
  trRef.current = trView
  /** 원문에서 고른 글의 표시(형광펜·밑줄·메모·질문)의 번역이 보이는데(겹쳐 보기로 덮음, 번역 칸) 짝인 번역 글을 모르면 AI(가장 빠른 모델)로 찾아 둔다
   *  (칠한 것·밑줄을 그 한글로 옮긴다). 찾은 것만 합친다(고치는 중인 메모 글·자리를 덮지 않게). 못 찾거나 실패하면 화면은 그 문단까지 점선만 잇는다 */
  const findKoPair = useCallback(
    (id: number) => {
      const m = marksRef.current.find((x) => x.id === id)
      if (IS_WEB || !m?.rects || !structure) return // 체험판: 짝 찾기(AI)는 설치판에서. 화면은 점선만 잇는다
      const key = `ko|${id}|${segsUnder(structure, m.rects).map((s) => trRef.current[s]?.ko || '').join('\n')}`
      if (pairAsked.current.has(key)) return
      pairAsked.current.add(key)
      send<{ mark: Mark }>('POST', `/api/papers/${pid}/marks/${id}/ko-pair${inLang(pid)}`)
        .then((r) => setMarks((ms) => ms.map((x) => (x.id === id ? { ...x, koPair: r.mark.koPair || [] } : x))))
        .catch(() => {})
    },
    [pid, structure],
  )
  /** 번역 글에서 고른 표시가 원문으로 보이는데('원문'으로 둠, 원문 보기) 짝인 원문 자리를 모르면 AI로 찾아 둔다(그 영어에 칠한다). 찾은 것만 합친다 */
  const findEnPair = useCallback(
    (id: number) => {
      if (IS_WEB || pairAsked.current.has(`en|${id}`)) return
      pairAsked.current.add(`en|${id}`)
      send<{ mark: Mark }>('POST', `/api/papers/${pid}/marks/${id}/en-pair`)
        .then((r) => setMarks((ms) => ms.map((x) => (x.id === id ? { ...x, enPair: r.mark.enPair || [] } : x))))
        .catch(() => {})
    },
    [pid],
  )
  /** 원문 위의 메모: 끌어 옮기면 번역 칸에서 보일 문단도 새 자리에서 가장 가까운 문단으로 */
  const pdfMemoChange = useCallback(
    (id: number, f: Partial<Mark>) => {
      const m = marksRef.current.find((x) => x.id === id)
      // 질문 표시(ask)의 seg는 물은 문단이라 옮겨도 그대로 둔다
      updateMark(id, m?.kind === 'memo' && f.x !== undefined && f.y !== undefined ? { ...f, seg: segAt(structure, m.page, f.x, f.y) || m.seg } : f)
    },
    [updateMark, structure],
  )
  /** 글을 쓴 메모는 물어보고 지운다 */
  const removeMark = useCallback(
    (id: number) => {
      const m = marksRef.current.find((x) => x.id === id)
      if (m?.kind === 'memo' && m.note.trim() && !confirm(t('rd.memoDeleteConfirm'))) return
      deleteMark(id)
    },
    [deleteMark],
  )
  /** 메모 고치기를 마치면: 비었으면 지우고, 아니면 바로 저장한다 */
  const memoDone = useCallback(
    (id: number) => {
      const m = marksRef.current.find((x) => x.id === id)
      if (m?.kind === 'memo' && !m.note.trim()) deleteMark(id)
      else markSaves.flush(id)
    },
    [deleteMark, markSaves],
  )

  // 원문 나란히 보기의 왼쪽(원문) 칸에는 형광펜·밑줄만: 메모·질문 카드는 대화·저장 함수가 있는 본 칸에만 둔다
  // (왼쪽 칸 카드는 답이 비고, 메모를 고쳐도 저장되지 않았다)
  const paintedMarks = useMemo(() => marks.filter(isPaint), [marks])
  const addMark = async (body: Record<string, unknown>) => {
    try {
      const r = await send<{ mark: Mark }>('POST', `/api/papers/${pid}/marks`, { ...body, lang: outLang() })
      const made = markSaves.overlay([r.mark])
      setMarks((ms) => [...ms, ...made])
      return r.mark
    } catch (e: any) {
      flash(t('rd.saveFailed')(e.message))
      return null
    }
  }
  /** 새 메모를 바로 고치게 연다(번역 칸에서 붙였거나 번역만 보는 중이면 번역 칸의 카드, 아니면 원문 위의 메모) */
  const openMemo = (m: Mark, inText: boolean) => {
    if (inText || viewRef.current === 'text') setEditMemo(m.id)
    else setPdfEditMemo(m.id)
  }
  useEffect(() => {
    if (pdfEditMemo === null || !marks.some((m) => m.id === pdfEditMemo)) return
    pdfRef.current?.editMemo(pdfEditMemo)
    setPdfEditMemo(null)
  }, [marks, pdfEditMemo])

  const clearSel = () => {
    setSelTool(null)
    window.getSelection()?.removeAllRanges()
  }
  /** 고른 글에 형광펜·밑줄(원문에서 고르면 원문 위에, 번역 글에서 고르면 번역 글에) */
  const highlight = (sel: Selection, color: MarkColor, kind: PaintKind) => {
    const at = sel.at
    if (!at || (!at.rects?.length && !at.ko?.length)) return
    if (kind === 'hl') setHlColor(color)
    else setPref('pl.ulColor', color) // 단축키 '밑줄 (마지막에 쓴 색)'
    clearSel()
    const r0 = at.rects?.[0]
    addMark({
      kind,
      color,
      page: r0 ? r0[0] : at.page,
      x: r0 ? r0[1] : at.x,
      y: r0 ? r0[2] : at.y,
      seg: at.ko?.[0]?.seg || sel.segIds[0] || null,
      ...(r0 ? { rects: at.rects } : { ko: at.ko }),
      quote: sel.text,
    })
  }
  /** 고른 글 끝에 메모를 붙이고 바로 쓰게 연다 */
  const memoFromSel = async (sel: Selection) => {
    const at = sel.at
    if (!at) return
    clearSel()
    const seg = sel.segIds[sel.segIds.length - 1] || segAt(structure, at.page, at.x, at.y)
    const where = at.rects?.length ? { rects: at.rects } : at.ko?.length ? { ko: at.ko } : {}
    const m = await addMark({ kind: 'memo', color: 'yellow', page: at.page, x: at.x, y: at.y, seg, ...where, quote: sel.text, note: '' })
    if (m) openMemo(m, sel.source === 'translation')
  }
  /** 칠한 형광펜·밑줄 옆에 메모 */
  const memoForMark = async (h: Mark) => {
    setMarkTool(null)
    const r = h.rects?.[h.rects.length - 1]
    const seg = h.ko?.[h.ko.length - 1]?.seg || h.seg
    const pt = r ? { page: r[0], x: Math.min(1, r[3] + 0.006), y: r[2] } : seg ? segPoint(structure, seg) : null
    if (!pt) return
    const where = h.rects ? { rects: h.rects } : h.ko ? { ko: h.ko } : {}
    const m = await addMark({ kind: 'memo', color: h.color, ...pt, seg: seg || segAt(structure, pt.page, pt.x, pt.y), ...where, quote: h.quote, note: '' })
    if (m) openMemo(m, !r && viewRef.current !== 'overlay' && viewRef.current !== 'pdf')
  }
  /** 메모 붙이기: 원문 쪽의 누른 자리에, 또는 번역 칸에서 누른 문단에 */
  const placeMemo = async (page: number, x: number, y: number) => {
    setMemoMode(false)
    const m = await addMark({ kind: 'memo', color: 'yellow', page, x, y, seg: segAt(structure, page, x, y), note: '' })
    if (m) openMemo(m, false)
  }
  const placeMemoSeg = async (seg: string) => {
    setMemoMode(false)
    const pt = segPoint(structure, seg)
    if (!pt) return
    const m = await addMark({ kind: 'memo', color: 'yellow', ...pt, seg, note: '' })
    if (m) openMemo(m, true)
  }
  const startMemoMode = () => {
    setRegionMode(false)
    setRegionTool(null)
    setMarkTool(null)
    setMemoMode(true)
    uncover()
  }
  // 형광펜을 눌러 띄운 막대는 다른 곳을 누르거나 스크롤하면 닫는다
  useEffect(() => {
    if (!markTool) return
    const close = (e: Event) => {
      if (!(e.target as Element)?.closest?.('.floatbar')) setMarkTool(null)
    }
    window.addEventListener('pointerdown', close, true)
    window.addEventListener('wheel', close, true)
    return () => {
      window.removeEventListener('pointerdown', close, true)
      window.removeEventListener('wheel', close, true)
    }
  }, [markTool])
  const onMarkClick = useCallback((id: number, anchor: DOMRect) => {
    setSelTool(null)
    setMarkTool({ id, anchor })
  }, [])

  /** 화면에 그린 쪽에서 n px이 쪽 너비(w)·높이(h)의 얼마인지. 쪽을 아직 안 그렸으면 undefined라 askPoint·freeSpot의 기본값을 쓴다 */
  const pagePx = (page: number) => {
    const r = document.querySelector(`.col-pdf .page[data-page-number="${page}"]`)?.getBoundingClientRect()
    return { w: (n: number) => (r?.width ? n / r.width : undefined), h: (n: number) => (r?.height ? n / r.height : undefined) }
  }

  // ----- AI 질문 -----
  /** 지금 물을 수 없으면 알림을 띄우고 true(AI 준비 전이면 설정으로, 답을 쓰는 중이면 기다리라고) */
  const askBlocked = () => {
    if (visionBlocked()) return true
    if (!keyConfigured) {
      flash(engine === 'api' ? t('rd.needApiKey') : t('rd.needClaudeCode'))
      onOpenSettings('ai')
      return true
    }
    if (streaming || waiting) {
      flash(t('rd.waitAnswer'))
      return true
    }
    return false
  }
  const runAction = useCallback(
    async (
      action: 'translate' | 'explain' | 'ask' | 'region',
      opts: { sel?: Selection | null; region?: Region | null; question?: string; historyIds?: number[]; stay?: boolean; quote?: AnswerQuote | null },
    ) => {
      if (askBlocked()) return
      if (!opts.stay) {
        setAiOpen(true)
        setTab('chat')
      }
      setSelTool(null)
      setRegionTool(null)
      window.getSelection()?.removeAllRanges()
      const sel = opts.sel || null
      const region = opts.region || null
      const tmpU = -Date.now()
      const tmpA = tmpU - 1
      const userMsg: Message = {
        id: tmpU,
        role: 'user',
        action,
        content: opts.question || sel?.text || '',
        payload: {
          selection: sel ? { text: sel.text, page: sel.page, segIds: sel.segIds } : null,
          question: opts.question || '',
          cropUrl: region ? cropUrl(pid, region.page, region.bbox, 200) : null,
          region: region ? { page: region.page, bbox: region.bbox } : null,
          answerQuote: opts.quote || null,
        },
        createdAt: Date.now() / 1000,
      }
      const asstMsg: Message = { id: tmpA, role: 'assistant', action, content: '', payload: { citations: [] }, createdAt: Date.now() / 1000, streaming: true, status: 'thinking' }
      setMessages((m) => [...m, userMsg, asstMsg])
      const blocks: { text: string; cites: number[] }[] = []
      const cites: Citation[] = []
      const build = () =>
        blocks
          .map((b) => {
            if (!b.cites.length) return b.text
            const s = b.text.replace(/\s+$/, '')
            return s + b.cites.map((n) => `[[c:${n}]]`).join('') + b.text.slice(s.length)
          })
          .join('')
      const patch = (fn: (m: Message) => Message) => setMessages((ms) => ms.map((m) => (m.id === tmpA ? fn(m) : m)))
      const fail = (why: string) => patch((m) => ({ ...m, content: cutAnswer(build(), why), streaming: false }))
      const ctrl = new AbortController()
      asks.set(pid, ctrl)
      setStreaming(true)
      let userId: number | null = null
      let over = false // 답이 끝났거나(done) 오류로 끝났다고(error) 서버가 알렸다
      try {
        await stream(
          `/api/papers/${pid}/ask`,
          { lang: outLang(), action, selection: sel ? { text: sel.text, page: sel.page, segIds: sel.segIds } : undefined, region: region || undefined, question: opts.question || '', historyIds: opts.historyIds, answerQuote: opts.quote || undefined },
          (ev) => {
            if (ev.type === 'start') {
              const uid: number = ev.userMessageId
              userId = uid
              setMessages((ms) => ms.map((m) => (m.id === tmpU ? { ...m, id: uid } : m)))
              // 글을 골라 한 질문은 그 글 옆에 질문 표시를 붙인다(질문이 쌓여도 어디서 물었는지 보이게).
              // 쉽게 설명은 전구(note가 빈 같은 표시). 그림·표를 눌러 한 쉽게 설명·질문(영역 질문 + 캡션, sel.at이 있음)도 그 그림 옆에
              const at = sel?.at
              if (action !== 'translate' && sel && at) {
                const where = at.rects?.length ? { rects: at.rects } : at.ko?.length ? { ko: at.ko } : {}
                // 물음표는 문단 바깥 여백에(크기 36px, 틈 4px). 다른 질문 표시에 가리면 한 칸 아래로
                const { w, h } = pagePx(at.page)
                const spot = freeSpot(marks, at.page, askPoint(structure, at.page, at.x, at.y, w(36), w(4)), w(36), h(40))
                addMark({ kind: 'ask', color: 'blue', page: at.page, ...spot, seg: sel.segIds[sel.segIds.length - 1] || null, ...where, quote: sel.text, note: opts.question || '', msg: uid }).then((m) => {
                  if (m || !opts.stay) return
                  // 카드가 저장되지 않으면 답을 볼 곳이 없으므로 AI 패널로
                  setAiOpen(true)
                  setTab('chat')
                })
              }
            } else if (ev.type === 'status') patch((m) => ({ ...m, status: ev.status }))
            else if (ev.type === 'text') {
              const bi = typeof ev.block === 'number' ? ev.block : Math.max(0, blocks.length - 1)
              while (blocks.length <= bi) blocks.push({ text: '', cites: [] })
              blocks[bi].text += ev.text
              patch((m) => ({ ...m, content: build() }))
            } else if (ev.type === 'cite') {
              const c = ev.citation as Citation
              if (!cites.find((x) => x.n === c.n)) cites.push(c)
              const bi = typeof ev.block === 'number' ? ev.block : Math.max(0, blocks.length - 1)
              while (blocks.length <= bi) blocks.push({ text: '', cites: [] })
              if (!blocks[bi].cites.includes(c.n)) blocks[bi].cites.push(c.n)
              patch((m) => ({ ...m, content: build(), payload: { ...m.payload, citations: [...cites] } }))
            } else if (ev.type === 'done') {
              over = true
              const msg = ev.message as Message
              // 오류로 끝난 답의 글은 서버가 받은 글까지 넣어 준다(또 붙이지 않는다)
              if (msg.payload?.error) msg.payload = { citations: [...cites], ...msg.payload }
              setMessages((ms) => ms.map((m) => (m.id === tmpA ? { ...msg, streaming: false } : m.id === tmpU && userId ? { ...m, id: userId } : m)))
            } else if (ev.type === 'error') {
              over = true
              fail(ev.message)
            }
          },
          ctrl.signal,
        )
        if (!over) fail(t('rd.answerCut'))
      } catch (e: any) {
        if (e?.name === 'AbortError') {
          patch((m) => ({ ...m, content: hidePartialMarker(build()) + t('mc.aborted'), streaming: false }))
        } else {
          const msg = e instanceof ApiError ? e.message : userId ? t('rd.answerCut') : t('rd.error')(String(e?.message || e))
          if (!over) fail(msg)
          if (opts.stay && !userId) flash(msg) // 카드가 붙기 전에 실패하면 닫힌 AI 패널에만 남아 안 보인다
          // 서버가 질문을 받지 않았으면 쓴 글과 붙인 것을 질문 탭 입력 칸에 되돌린다(그사이 새로 쓴 것은 덮지 않는다)
          if (!userId && opts.question) {
            setKept(askDraft(pid), (d: string) => d || opts.question!)
            setPending((p) => (p.sel || p.region || p.quote ? p : { sel, region, quote: opts.quote }))
          }
        }
      } finally {
        patch((m) => ({ ...m, streaming: false }))
        setStreaming(false)
        asks.delete(pid)
      }
    },
    [pid, keyConfigured, streaming, waiting, onOpenSettings, structure, marks, visionRun],
  )

  /** 원문 위의 질문 표시를 누르면 AI 패널의 그 질문으로 */
  const [focusMsg, setFocusMsg] = useState<{ id: number; nonce: number } | null>(null)
  const openAsk = useCallback((msg: number) => {
    setAiOpen(true)
    setTab('chat')
    setFocusMsg({ id: msg, nonce: Date.now() })
  }, [])

  /** 원문 위 질문 카드에서 이어 묻기: 그 글을 다시 고른 것처럼 보내되(표시는 새로 붙이지 않음) AI 패널은 열지 않고,
   *  앞 대화로는 그 카드의 질문들만 넘긴다. 보냈으면 true(답을 쓰는 중이면 false, 쓰던 질문은 카드에 남는다) */
  const askMore = useCallback(
    (m: Mark, question: string, historyIds: number[], quote?: AnswerQuote | null) => {
      if (askBlocked()) return false
      const sel: Selection = { ...askSpot(m, messages), source: 'pdf' }
      // 그림·표 카드(첫 질문이 영역 질문)는 이어 물을 때도 그 영역 이미지를 함께 보낸다
      const r: Region | undefined = messages.find((x) => x.id === m.msg)?.payload?.region
      const region = r?.bbox ? r : null
      runAction(region ? 'region' : 'ask', { sel, region, question, historyIds: historyIds.filter((i) => i > 0), stay: true, quote })
      return true
    },
    [streaming, waiting, keyConfigured, runAction, messages, visionRun],
  )

  /** 그 자리 질문 상자에서 보내기: AI 패널은 열지 않는다. 답은 고른 글 옆에 붙는 질문 카드(펼친 채)에 이어진다.
   *  보냈으면 true(답을 쓰는 중이거나 AI 준비 전이면 알림만 띄우고 상자와 쓰던 질문은 남긴다) */
  const sendAskBox = (question: string) => {
    if (!askBox || askBlocked()) return false
    runAction(askBox.region ? 'region' : 'ask', { sel: askBox.sel, region: askBox.region, question, stay: true })
    setAskBox(null)
    return true
  }

  /** 이미 있는 카드를 펼친다(저장된 접힘을 풀고, 근거를 보느라 잠깐 줄인 것도 다시 펼친다) */
  const openCard = (card: Mark) => {
    if (card.folded) updateMark(card.id, { folded: false })
    pdfRef.current?.showCards([card.id])
  }

  /** 고른 글의 쉽게 설명: 질문하기처럼 원문이 보이면 AI 패널 없이 전구 카드에. 그 글에 전구가 있으면 새로 붙이지 않고(sel.at을 뺌) 펼친다 */
  const explainSel = (sel: Selection) => {
    const card = explainCard(marks, messages, sel)
    if (card) openCard(card)
    runAction('explain', { sel: card ? { ...sel, at: undefined } : sel, stay: !!sel.at && view !== 'text' })
  }

  // ----- 그림·표·식을 눌러 메모·쉽게 설명·질문 -----
  const onFigure = useCallback((hit: FigureHit, anchor: DOMRect, box: DOMRect) => {
    setSelTool(null)
    setMarkTool(null)
    setRegionTool(null)
    setFigTool({ hit, anchor, box })
  }, [])
  // 막대는 다른 곳을 누르거나 스크롤하거나 Esc, 글을 고르거나 영역 질문·메모 붙이기를 시작하면 닫는다(그림 테두리가 화면 좌표라 스크롤하면 어긋난다)
  useEffect(() => {
    if (!figTool) return
    const close = (e: Event) => {
      if (e.type === 'keydown' ? (e as KeyboardEvent).key === 'Escape' : !(e.target as Element)?.closest?.('.floatbar')) setFigTool(null)
    }
    window.addEventListener('pointerdown', close, true)
    window.addEventListener('wheel', close, true)
    window.addEventListener('keydown', close)
    return () => {
      window.removeEventListener('pointerdown', close, true)
      window.removeEventListener('wheel', close, true)
      window.removeEventListener('keydown', close)
    }
  }, [figTool])
  useEffect(() => {
    if (selTool || regionMode || memoMode) setFigTool(null)
  }, [selTool, regionMode, memoMode])
  /** 그 그림·표로 물을 것. 이미 그 영역에 질문 카드가 있으면 새 표시를 붙이지 않고(sel.at을 뺌) 그 카드를 펼친다 */
  const figureAsk = (hit: FigureHit) => {
    if (!structure) return null
    const f = figureRequest(structure, hit)
    const same = (r?: Region) => !!r?.bbox && r.page === f.region.page && String(r.bbox) === String(f.region.bbox)
    const card = marks.find((m) => m.kind === 'ask' && same(messages.find((x) => x.id === m.msg)?.payload?.region))
    if (card) {
      openCard(card)
      return { ...f, sel: { ...f.sel, at: undefined } }
    }
    return f
  }
  const figureExplain = (hit: FigureHit) => {
    setFigTool(null)
    const f = figureAsk(hit)
    if (f) runAction('region', { region: f.region, sel: f.sel, stay: true })
  }
  const figureQuestion = (hit: FigureHit, anchor: DOMRect) => {
    setFigTool(null)
    const f = figureAsk(hit)
    if (f) setAskBox({ sel: f.sel, anchor, region: f.region, label: f.label, what: hit.type })
  }
  /** 그림·표 메모: 질문 표시처럼 그 그림 바깥 여백(위쪽 높이)에 붙이고, 가까운 문단은 캡션(번역 칸 메모 카드에는 캡션 글이 보인다) */
  const figureMemo = async (hit: FigureHit) => {
    setFigTool(null)
    if (!structure) return
    const { memo, label } = figureRequest(structure, hit)
    const { w } = pagePx(memo.page) // 접은 메모 26px, 틈 4px
    const spot = askPoint(structure, memo.page, memo.x, memo.y, w(26), w(4))
    const m = await addMark({ kind: 'memo', color: 'yellow', page: memo.page, ...spot, seg: memo.seg || segAt(structure, memo.page, memo.x, memo.y), quote: label, note: '' })
    if (m) openMemo(m, false)
  }

  const onSend = (question: string) => {
    const { sel, region, quote } = pending
    if (askBlocked()) return false // 쓰던 질문·인용은 남긴다
    setPending({ sel: null, region: null })
    runAction(region ? 'region' : 'ask', { sel: region ? null : sel, region, question, quote })
    return true
  }

  // ----- 원문 검색 -----
  const openFind = useCallback(() => {
    setFindOpen(true)
    // 검색 칸이 펼쳐진 뒤에 고른다
    setTimeout(() => {
      findRef.current?.focus()
      findRef.current?.select()
    }, 0)
  }, [])
  const clearFind = () => {
    pdfRef.current?.clearFind()
    origRef.current?.clearFind()
    setFindStatus(null)
  }
  const runFind = (previous = false) => {
    const q = findQ.trim()
    if (!q) return
    if (viewRef.current === 'text') setView('split')
    // 원문 검색 결과는 번역 상자에 가려지므로 원문 보기로 바꾼다(원문을 나란히 보고 있으면 왼쪽 원문 칸에서 찾는다)
    if (dualRef.current) origRef.current?.find(q, { again: true, previous })
    else {
      if (viewRef.current === 'overlay') setView('pdf')
      pdfRef.current?.find(q, { again: true, previous })
    }
  }
  const closeFind = () => {
    setFindQ('')
    clearFind()
    setFindOpen(false)
  }

  // ----- 키보드 -----
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
        e.preventDefault()
        openFind()
      } else if (e.key === 'Escape') {
        setSelTool(null)
        setQuoteTool(null)
        setAskBox(null)
        setRegionTool(null)
        setRegionMode(false)
        setMemoMode(false)
        setMarkTool(null)
        // '읽던 곳으로'도 닫는다. 글을 쓰던 칸의 Esc나 링크 미리보기 창을 닫는 Esc는 그것만
        // (미리보기 쪽 처리가 먼저 돌면 defaultPrevented, 나중에 돌면 창이 아직 떠 있다)
        const el = e.target as HTMLElement | null
        const typing = el?.closest?.('input, textarea, [contenteditable]:not([contenteditable="false"])')
        if (!e.defaultPrevented && !typing && !document.querySelector('.pl-link-pop')) setBackStack([])
      } else if (e.key === '?' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.isComposing && !isTyping(e.target) && onOpenGuide) {
        e.preventDefault()
        onOpenGuide('shortcuts')
      } else if (!e.repeat && !e.isComposing && !e.defaultPrevented && !isTyping(e.target) && shortcutRef.current(e)) e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  // 단축키(shortcuts.ts): 떠 있는 막대의 키를 먼저, 없으면 '어디서나' 키. 단추가 있는 작업은 그 단추를 눌러
  // 누른 것과 똑같이 하고, 단추가 안 보이는 때(겹쳐 보기가 아닐 때의 '원문 보기' 등)는 아무것도 하지 않는다
  const shortcutRef = useRef<(e: KeyboardEvent) => boolean>(() => false)
  shortcutRef.current = (e) => {
    const group: ScGroup = markTool ? 'mark' : selTool ? 'sel' : regionTool || figTool ? 'tool' : 'reader'
    const k = keyOf(e)
    const id = ((group !== 'reader' && scAction(group, k)) || scAction('reader', k))?.id
    if (!id) return false
    const paint = /^sel-(hl|ul)(?:-(\w+))?$/.exec(id)
    if (paint) {
      if (!selTool) return false
      const kind = paint[1] as PaintKind
      highlight(selTool.sel, (paint[2] || (kind === 'hl' ? hlColor : pref('pl.ulColor', hlColor))) as MarkColor, kind)
      return true
    }
    const tab = /^tab-(\w+)$/.exec(id)?.[1] as AiTab | undefined
    if (tab) {
      setAiOpen(true)
      setTab(tab)
      if (tab === 'chat') setTimeout(() => chatInputRef.current?.focus(), 50)
      return true
    }
    if (id === 'mark-copy' && window.getSelection()?.toString()) return false // 고른 글이 있으면 원래 복사
    const btn = document.querySelector<HTMLButtonElement>(`[data-sc="${id}"]`)
    if (!btn || btn.disabled) return false
    btn.click()
    return true
  }

  // ----- 번역·요약 작업 -----
  const startTranslate = async (opts: { force?: boolean } = {}) => {
    if (visionBlocked()) return
    try {
      const r = await send<{ job: Job }>('POST', `/api/papers/${pid}/translate`, { force: !!opts.force, lang: outLang() })
      setTrans((t) => ({ ...t, job: r.job }))
      setJobs((j) => [...j.filter((x) => x.id !== r.job.id), r.job])
    } catch (e: any) {
      flash(e.message)
      if (e instanceof ApiError && e.code === 'ai_setup') onOpenSettings('ai')
    }
  }
  const cancelJob = async (id: string) => {
    try {
      const r = await send<{ job: Job }>('POST', `/api/jobs/${id}/cancel`)
      setJobs((j) => j.map((x) => (x.id === id ? r.job : x)))
    } catch (e: any) {
      flash(e.message)
    }
  }
  const makeSummary = async (force: boolean) => {
    if (visionBlocked()) return
    try {
      const r = await send<{ job?: Job; summary?: Summary }>('POST', `/api/papers/${pid}/summary`, { force, lang: outLang() })
      if (r.summary) setSummary(r.summary)
      if (r.job) {
        setSummaryJob(r.job)
        setJobs((j) => [...j.filter((x) => x.id !== r.job!.id), r.job!])
      }
    } catch (e: any) {
      flash(e.message)
    }
  }

  useEffect(() => {
    if (tab === 'info' && aiOpen) get(`/api/papers/${pid}/usage`).then(setUsage).catch(() => {})
  }, [tab, aiOpen, pid, trans.translated, summary, messages.length])

  useEffect(() => setPref('pl.aiOpen', aiOpen ? '1' : '0'), [aiOpen])
  useEffect(() => setPref('pl.toc', tocOpen ? '1' : '0'), [tocOpen])
  useEffect(() => setPref('pl.dual', dual ? '1' : '0'), [dual])
  useEffect(() => {
    if (view !== 'overlay') setPeek(false)
  }, [view])

  // ----- 분할 막대 -----
  const bodyRef = useRef<HTMLDivElement>(null)
  const startDrag = (e: React.MouseEvent) => {
    e.preventDefault()
    const body = bodyRef.current
    if (!body) return
    const pdfEl = body.querySelector('.col-pdf') as HTMLElement
    const left = pdfEl.getBoundingClientRect().left
    const total = pdfEl.getBoundingClientRect().width + (body.querySelector('.col-text') as HTMLElement).getBoundingClientRect().width
    const move = (ev: MouseEvent) => {
      const r = Math.min(0.8, Math.max(0.2, (ev.clientX - left) / total))
      setSplit(r)
    }
    const up = () => {
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', up)
    }
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', up)
  }
  useEffect(() => setPref('pl.split', String(split)), [split])

  const { aiWidth, aiMax, curAiWidth, startAiDrag, setAiW } = useAiWidth(bodyRef, tocOpen)

  // ----- 아래 막대(디자인 R3 '숨는 막대': 한 줄로 떠 있고, 읽는 동안 아래로 숨는다) -----
  // 숨기기·보이기, 한 줄에 맞추기, '겹쳐 보기' 옵션 막대는 시안(app.js)처럼 DOM을 직접 다룬다(bar/bottombar.ts). 그래서 React는
  // 막대(.r3-pill)·옵션 막대(.r3-ob)의 class·hidden·자리, '겹쳐 보기' 칸의 aria-expanded, 읽기 화면의 data-bar를 건드리지 않는다
  const readerRef = useRef<HTMLDivElement>(null)
  const headRef = useRef<HTMLElement>(null)
  const dockRef = useRef<HTMLDivElement>(null)
  const pillRef = useRef<HTMLDivElement>(null)
  const obRef = useRef<HTMLDivElement>(null)
  const hintRef = useRef<HTMLDivElement>(null)
  const { menuRef, barMenu, setBarMenu, openBarMenu, menuKeys } = useBarMenu()
  // 막대 코드가 읽는 지금 상태(이벤트가 올 때마다 새로 읽는다)
  const barLive = useRef({ pinned, tourOpen, findOpen, menu: false, memo: memoMode, region: regionMode, pages: 0, closeMenu: () => {} })
  barLive.current = { pinned, tourOpen, findOpen, menu: !!barMenu, memo: memoMode, region: regionMode, pages: structure?.pages.length || pages, closeMenu: () => setBarMenu(null) }
  const bar = useRef<Bar | null>(null)
  const ready = !!paper && !error
  useLayoutEffect(() => mountBar({ readerRef, bodyRef, headRef, dockRef, pillRef, obRef, hintRef, viewRef, barLive, bar }), [ready])
  useLayoutEffect(() => bar.current?.fit(), [view, pages, lang])
  useLayoutEffect(() => bar.current?.find(findOpen), [findOpen])
  useLayoutEffect(() => bar.current?.avoid(), [selTool, quoteTool, regionTool, figTool, markTool, reportNote])
  useEffect(() => {
    setPref('pl.barPin', pinned ? '1' : '0')
    if (pinned) bar.current?.reveal('pin')
    else bar.current?.armIdle()
  }, [pinned])
  useEffect(() => {
    if (!barMenu) bar.current?.armIdle()
  }, [barMenu])

  if (error)
    return (
      <div className="page-error">
        <p>{error}</p>
        {/* 홈 화면에서 연 앱에는 새로 고침 단추가 없어, 받다가 끊긴 경우 여기서 다시 받는다 */}
        <button className="btn" onClick={() => location.reload()}>
          {t('rd.reload')}
        </button>
        <button className="btn" onClick={onBack}>
          {t('rd.toLibrary')}
        </button>
      </div>
    )
  if (!paper) return <div className="loading">{t('c.loading')}</div>

  const tj = trans.job && trans.job.status === 'running' ? trans.job : jobs.find((j) => j.kind === 'translate' && j.status === 'running') || trans.job
  const pdfUrl = isSample ? SAMPLE_PDF_URL : `/api/papers/${pid}/pdf`
  const toc = (structure?.toc || []).map((t) => ({ ...t, title: tocLabel(t.title, t.seg ? segLookup(t.seg)?.text : undefined) }))
  const scalePct = Math.round(scale * 100)

  const trRun = tj && tj.status === 'running' ? tj : null
  const trPct = trRun ? (trRun.total ? Math.round((100 * trRun.done) / trRun.total) : 0) : trCount.total ? (100 * trCount.done) / trCount.total : 0
  const ov = view === 'overlay'
  const peekOn = ov && peek
  const pdfLabel = pdfReady ? t('rd.pdfGet') : exporting || t('rd.pdfSave')
  // 칸을 떠날 때(Enter도): 범위 밖이면 가장 가까운 쪽으로, 빈칸·글자면 지금 쪽 번호로 되돌린다
  const goDraft = () => {
    if (pageDraft === null) return
    setPageDraft(null)
    if (!/^\d+$/.test(pageDraft.trim())) return
    const n = Math.min(Math.max(Number(pageDraft), 1), pages || paper.pages || 1)
    setPage(n)
    pdfRef.current?.goToPage(n)
  }
  const pager = (cls: string) => (
    <div className={'dock-pager ' + cls}>
      <input
        className="page-input"
        aria-label={t('rd.pageNumber')}
        inputMode="numeric"
        value={pageDraft ?? page}
        onChange={(e) => setPageDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Enter' && e.key !== 'Escape') return
          if (e.key === 'Escape') {
            e.stopPropagation() // 메모 넣기·떠 있는 막대 등을 닫는 Esc가 함께 돌지 않게
            flushSync(() => setPageDraft(null)) // 칸을 떠날 때(onBlur) 옮기지 않게 먼저 지운다
          }
          e.currentTarget.blur() // Enter는 떠나면서 옮긴다. 칸에 남으면 다음에 눌러도 글이 골라지지 않아 뒤에 이어 써진다
        }}
        onBlur={goDraft}
        onFocus={(e) => e.target.select()}
      />
      <span className="of">/ {pages || paper.pages || '–'}</span>
    </div>
  )
  // ⋯ 메뉴의 줄(막대에서 접힌 단추만). 칸을 여닫는 줄은 누르면 메뉴도 닫는다
  const menuItem = (label: string, icon: React.ReactNode, run: () => void, opts: { checked?: boolean; hint?: string; keep?: boolean; end?: string } = {}) => (
    <button
      type="button"
      role={opts.checked === undefined ? 'menuitem' : 'menuitemcheckbox'}
      aria-checked={opts.checked}
      onClick={() => {
        if (!opts.keep) setBarMenu(null)
        run()
      }}
    >
      <span className="mi-ic">{icon}</span>
      <span className="mi-label">{label}</span>
      {opts.end ? <span className="mi-hint">{opts.end}</span> : null}
      {opts.checked !== undefined ? <span className="mi-check">{opts.checked ? <IconCheck /> : null}</span> : null}
      {opts.hint ? <kbd className="mi-key">{opts.hint}</kbd> : null}
    </button>
  )
  // 다시 분석하는 동안(Vision 모드가 돌리는 것은 빼고)과 분석 실패에는 띠를 숨긴다
  const vBand =
    paper.status === 'ready' || visionRun ? visionBand(paper.vision, visionJob?.id === visionDismissed ? undefined : visionJob, visionOpen) : null
  const tier = Number(pillRef.current?.dataset.tier || 0)
  const toggleRegion = () => {
    if (viewRef.current === 'text') setView('split')
    setRegionMode((v) => !v)
    setRegionTool(null)
    setMemoMode(false)
  }
  const toggleMemo = () => (memoMode ? setMemoMode(false) : startMemoMode())

  return (
    <div className={'reader r3' + (pinned ? ' bar-pinned' : '')} ref={readerRef}>
      <header className="r3-head" ref={headRef}>
        <button className="r3-logo" onClick={onBack} title={t('rd.backToLibrary')}>
          <LogoMark className="logo" />
          <span>{t('c.library')}</span>
        </button>
        <span className="r3-hsep" aria-hidden="true" />
        <div className="r3-title" title={paper.title}>
          {isSample ? (
            <span className="sample-chip" title={t('gd.sampleChipTitle')}>
              <IconSpark /> {t('gd.sampleChip')}
            </span>
          ) : null}
          <span>{paper.title}</span>
        </div>
        <span className="r3-grow" />
        {/* PDF로 저장을 누른 뒤의 진행·받기(옵션 막대를 닫아도 보이게) */}
        {pdfReady ? (
          <button className="ob-btn on r3-pdfhead" onClick={sharePdf} title={t('rd.pdfShareTitle')}>
            {t('rd.pdfGet')}
          </button>
        ) : exporting ? (
          <button className="ob-btn r3-pdfhead" disabled title={exporting}>
            <span className="r3-ell r3-ph-hide">{exporting}</span>
            {/* 폰: 'PDF 3/32'(쪽을 다 모은 뒤에는 'PDF 만드는 중') */}
            <span className="r3-ell r3-ph-only">PDF {exporting.split('… ')[1] || t('rd.pdfMakingShort')}</span>
          </button>
        ) : null}
        {summaryJob?.status === 'running' ? (
          <span className="strip-job" role="status" title={t('rd.summaryMaking')}>
            <span className="spinner" /> <span className="r3-ph-hide">{t('rd.summaryMaking')}</span>
          </span>
        ) : null}
        {paper ? (
          <OutputLanguageSelector
            className="r3-out"
            short
            value={IS_WEB ? outSetting : settings?.settings.outputLanguage || 'auto'}
            note={paper.translatable === false ? t(IS_WEB ? 'out.noTranslateWeb' : 'out.noTranslate') : undefined}
            onPick={(v) => {
              if (IS_WEB) return syncOutput(v) // 체험판: 이 브라우저에만(서버 설정은 방문자 모두의 것이라 막혀 있다)
              send<SettingsView>('PUT', '/api/settings', { outputLanguage: v })
                .then((r) => onSettings?.(r))
                .catch(() => {}) // 못 바꾸면 칩은 그대로
            }}
          />
        ) : null}
        {trCount.total && paper?.translatable !== false ? (
          <TransStatus
            trCount={trCount}
            trRun={trRun}
            trPct={trPct}
            view={view}
            keyConfigured={keyConfigured}
            cancelJob={cancelJob}
            onOpenSettings={onOpenSettings}
            startTranslate={startTranslate}
          />
        ) : null}
        {IS_WEB ? (
          <a className="r3-hbtn r3-install" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer" title={t('rd.installTitle')}>
            <IconGitHub />
            <span className="r3-ph-hide">{t('rd.install')}</span>
          </a>
        ) : null}
        <button className="r3-hbtn" onClick={() => onOpenFeedback({ viewMode: view, paperId: pid })} aria-label={t('rd.feedbackLabel')} title={t('rd.feedbackTitle')}>
          <IconFeedback />
          <span className={IS_WEB ? 'r3-ph-hide' : undefined}>{t('rd.feedback')}</span>
        </button>
        {onOpenGuide ? (
          <button className="r3-hbtn r3-guide" onClick={() => onOpenGuide('features')} aria-label={t('rd.guideLabel')} title={t('rd.guideTitle')}>
            <IconHelp />
            <span className="r3-ph-hide">{t('rd.guide')}</span>
          </button>
        ) : null}
        <button className="r3-hbtn r3-set" onClick={() => onOpenSettings()} aria-label={t('c.settings')} title={t('c.settings')}>
          <IconSettings />
          <span>{t('c.settings')}</span>
        </button>
      </header>

      {paper.status === 'analyzing' || analyzeJob || paper.status === 'error' || staleNotice || regionMode || memoMode || vBand ? (
        <div className="notices">
          {(paper.status === 'analyzing' || analyzeJob) && !visionRun ? (
            <div className="notice" role="status">
              <span className="spinner" /> {analyzeJob?.message || t('rd.analyzing')} {t('rd.analyzingNote')}
            </div>
          ) : null}
          {paper.status === 'error' ? (
            <div className="notice error" role="alert">
              {paper.error || t('rd.analyzeFailed')}
              {/* 다시 분석은 체험판 서버가 막는다(paperlens/demo.py ALLOW) */}
              {IS_WEB ? null : (
                <button className="btn small" onClick={() => visionBlocked() || reanalyze()}>
                  {t('rd.reanalyze')}
                </button>
              )}
            </div>
          ) : null}
          {vBand ? (
            <VisionNotice
              band={vBand}
              job={visionJob}
              info={visionInfo}
              canTranslate={paper.translatable !== false}
              onStart={startVision}
              onLater={laterVision}
              onStop={stopVision}
            />
          ) : null}
          {staleNotice && paper.status === 'ready' ? (
            <div className="notice" role="status">
              {t('rd.staleNotice')(staleNotice)}
              <button className="btn small ghost" onClick={() => setStaleNotice(0)}>
                {t('c.close')}
              </button>
            </div>
          ) : null}
          {/* 막대가 뜨면 비킨다: 그린 네모가 가려지지 않게 */}
          {regionMode && !regionTool ? (
            <div className="notice region">
              {noteDraw ? t('rd.noteDrawHint') : t('rd.regionHint')}
              {isTouch() ? t('rd.twoFingers') : ''}
              <button className="btn small ghost" onClick={() => setRegionMode(false)}>
                {t('rd.stopEsc')}
              </button>
            </div>
          ) : null}
          {memoMode ? (
            <div className="notice region">
              {view === 'text' ? t('rd.memoHintText') : t('rd.memoHint')}
              <button className="btn small ghost" onClick={() => setMemoMode(false)}>
                {t('rd.stopEsc')}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      <div
        className={`reader-body view-${view}${aiOpen ? ' ai-open' : ''}${tocOpen ? ' toc-open' : ''}${tocOpen && view === 'split' && aiOpen && compactSplitToc ? ' toc-overlay' : ''}`}
        ref={bodyRef}
        style={aiWidth ? ({ '--ai-w': `${aiWidth}px` } as React.CSSProperties) : undefined}
      >
        {tocOpen ? <TocNav toc={toc} structure={structure} goToSeg={goToSeg} pdfRef={pdfRef} setTocOpen={setTocOpen} /> : null}
        <section className={'col-pdf' + (dualOn ? ' dual' : '')} style={view === 'split' ? { flexBasis: `${split * 100}%` } : undefined}>
          {dualOn ? (
            <div className="pane-orig">
              <PdfPane
                ref={origRef}
                follower
                pdfUrl={pdfUrl}
                structure={structure}
                initial={
                  posRef.current
                    ? { page: posRef.current.page, offset: posRef.current.offset, scale: posRef.current.scale }
                    : paper.position
                      ? { page: paper.position.page, offset: paper.position.offset, scale: paper.position.scale }
                      : null
                }
                hoverSeg={hoverSeg}
                hoverSent={hoverSent}
                activeSeg={activeSeg}
                regionMode={regionMode}
                overlay={false}
                translations={trView}
                overlayFont={font as 'sans' | 'serif'}
                marks={paintedMarks}
                onEnPair={findEnPair}
                memoMode={memoMode}
                onPlaceMemo={placeMemo}
                onMarkClick={onMarkClick}
                onSelectText={onSelectText}
                onRegion={(region, anchor) => {
                  setSelTool(null)
                  setRegionTool({ region, anchor })
                }}
                onLink={onLink}
                onFigure={onFigure}
                onClickSeg={(seg) => setActiveSeg(seg)}
                onView={(v) => {
                  // 왼쪽(원문)을 직접 움직이면 오른쪽(번역)이 따라온다
                  pdfRef.current?.syncTo(v.page, v.offset, v.x)
                  setPage(v.page)
                  if (v.topSeg) setSyncSeg(v.topSeg)
                  savePos({ page: v.page, offset: v.offset, scale: v.scale, seg: v.topSeg })
                }}
                onPages={() => {}}
                onScale={() => {}}
                onFindStatus={setFindStatus}
                onError={(m) => flash(m)}
              />
              <span className="pane-label">{t('rd.paneOrig')}</span>
            </div>
          ) : null}
          <div className="pane-main">
            <PdfPane
              ref={pdfRef}
              pdfUrl={pdfUrl}
              structure={structure}
              initial={paper.position ? { page: paper.position.page, offset: paper.position.offset, scale: paper.position.scale } : null}
              hoverSeg={hoverSeg}
              hoverSent={view === 'split' ? hoverSent : null}
              activeSeg={activeSeg}
              regionMode={regionMode}
              overlay={view === 'overlay'}
              translations={trView}
              xrefs={xrefIndex}
              onXref={onXref}
              onLink={onLink}
              overlayFont={font as 'sans' | 'serif'}
              peek={peek}
              revealed={revealed}
              onRevealed={setRevealed}
              marks={marks}
              memoMode={memoMode}
              onPlaceMemo={placeMemo}
              onMarkClick={onMarkClick}
              onMemoChange={pdfMemoChange}
              onMemoDone={memoDone}
              onMemoDelete={removeMark}
              onAskOpen={openAsk}
              onAskMore={askMore}
              onKoPair={findKoPair}
              onEnPair={findEnPair}
              onCite={onCite}
              segLookup={segLookup}
              messages={shownMessages}
              onSelectText={onSelectText}
              onRegion={(region, anchor) => {
                setSelTool(null)
                setRegionTool({ region, anchor })
              }}
              onFigure={onFigure}
              onClickSeg={(seg) => {
                setActiveSeg(seg)
                if (seg) setScrollToSeg({ seg, nonce: Date.now() })
              }}
              onView={(v) => {
                setPage(v.page)
                viewXRef.current = v.x
                if (v.topSeg !== posRef.current?.seg) lastCol.current = 'pdf'
                if (v.topSeg) setSyncSeg(v.topSeg)
                savePos({ page: v.page, offset: v.offset, scale: v.scale, seg: v.topSeg })
                if (dualRef.current) origRef.current?.syncTo(v.page, v.offset, v.x)
              }}
              onPages={setPages}
              onScale={(s, preset) => {
                setScale(s)
                // 확대·축소는 왼쪽 원문 칸에도 똑같이
                if (dualRef.current) origRef.current?.setScale(['page-width', 'page-fit', 'auto'].includes(preset) ? preset : String(s))
              }}
              onFindStatus={setFindStatus}
              onError={(m) => setError(m)}
            />
            {dualOn ? <span className="pane-label">{t('rd.paneTrans')}</span> : null}
          </div>
        </section>
        {view === 'split' ? <div className="splitter" onMouseDown={startDrag} role="separator" aria-orientation="vertical" /> : null}
        <section className="col-text" onScrollCapture={() => (lastCol.current = 'text')}>
          {structure ? (
            <TranslationPane
              pid={pid}
              structure={structure}
              translations={trView}
              job={tj || null}
              keyConfigured={keyConfigured}
              model={models.translate || ''}
              hoverSeg={hoverSeg}
              activeSeg={activeSeg}
              syncSeg={view === 'split' ? syncSeg : null}
              scrollToSeg={scrollToSeg}
              onHover={setHoverSeg}
              onHoverSentence={view === 'split' ? setHoverSent : undefined}
              onClickSeg={(seg) => goToSeg(seg, { pdf: true, text: false })}
              onSelectText={onSelectText}
              onStart={startTranslate}
              visionBand={vBand}
              onCancel={() => tj && cancelJob(tj.id)}
              onOpenSettings={onOpenSettings}
              onFeedbackSeg={
                IS_WEB
                  ? undefined
                  : (seg, tr) =>
                      onOpenFeedback({
                        viewMode: view,
                        paperId: pid,
                        segId: seg.id,
                        segmentKind: seg.kind,
                        page: seg.page,
                        sourceText: seg.text,
                        modelOutput: tr.ko,
                        llmModel: tr.model,
                      })
              }
              font={font}
              xrefs={xrefIndex}
              onXref={onXref}
              preview={(t, signal) => pdfRef.current?.preview(t, signal) ?? Promise.resolve(null)}
              marks={marks}
              onKoPair={view === 'split' || view === 'text' ? findKoPair : undefined}
              memoMode={memoMode}
              onPlaceMemo={placeMemoSeg}
              onMarkClick={onMarkClick}
              editMemo={editMemo}
              onEditMemo={setEditMemo}
              onMemoChange={updateMark}
              onMemoDone={memoDone}
              onMemoDelete={removeMark}
            />
          ) : (
            <div className="empty pad">{paper.status === 'error' ? t('rd.textViewFailed') : t('rd.textViewWaiting')}</div>
          )}
        </section>
        {aiOpen || aiAway ? (
          <aside className={'col-ai' + (aiOpen ? '' : ' away')}>
            <div
              className="ai-resizer"
              role="separator"
              aria-orientation="vertical"
              aria-label={t('rd.aiResizeAria')}
              tabIndex={0}
              title={t('rd.aiResizeTitle')}
              onPointerDown={startAiDrag}
              onDoubleClick={() => setAiW(null)}
              onKeyDown={(e) => {
                const step = e.key === 'ArrowLeft' ? 24 : e.key === 'ArrowRight' ? -24 : 0
                if (!step) return
                e.preventDefault()
                setAiW(Math.min(aiMax(window.innerWidth), Math.max(AI_MIN_W, curAiWidth() + step)))
              }}
            />
            <AiPanel
              pid={pid}
              tab={tab}
              setTab={setTab}
              structure={structure}
              keyConfigured={keyConfigured}
              models={models}
              summary={summary}
              summaryJob={summaryJob}
              onMakeSummary={makeSummary}
              onCancelJob={cancelJob}
              messages={shownMessages}
              streaming={streaming || waiting}
              pending={pending}
              clearPending={() => setPending((p) => ({ ...p, sel: null, region: null }))}
              clearQuote={() => setPending((p) => ({ ...p, quote: null }))}
              onSend={onSend}
              onStop={() => {
                const req = asks.get(pid)
                if (req) req.abort()
                // 받을 요청이 없다: 답이 방금 저장됐거나 다른 창·기기에서 물은 것(멈추지 못한다). 한 번 더 읽고 기다리기를 그만둔다
                else
                  get<{ messages: Message[] }>(`/api/papers/${pid}/messages`)
                    .then((r) => setMessages(r.messages), () => {})
                    .finally(() => setWaiting(false))
              }}
              onClearChat={async () => {
                try {
                  await send('DELETE', `/api/papers/${pid}/messages`)
                  setMessages([])
                  setMarks((ms) => ms.filter((m) => m.kind !== 'ask')) // 서버도 질문 표시를 함께 지운다
                } catch (e: any) {
                  flash(t('rd.deleteFailed')(e.message))
                }
              }}
              focusMsg={focusMsg}
              usage={usage}
              onReanalyze={(latest) => visionBlocked() || reanalyze(false, latest)}
              vision={visionRun ? undefined : paper.vision}
              onVision={() => {
                uncover()
                setVisionDismissed('')
                // 일부만 읽은 논문은 띠가 이미 떠 있다
                if (paper.vision === 'partial') startVision(paper.translatable !== false)
                else setVisionOpen(true)
              }}
              latestLayout={settings?.layout}
              onClearTranslations={
                isSample
                  ? undefined
                  : async () => {
                      try {
                        await send('DELETE', `/api/papers/${pid}/translations${inLang(pid)}`)
                        const t2 = await get<TransState>(`/api/papers/${pid}/translations${inLang(pid)}`)
                        setTrans(t2)
                      } catch (e: any) {
                        flash(t('rd.deleteFailed')(e.message))
                      }
                    }
              }
              reports={reports}
              onGoPage={(n) => {
                uncover()
                pdfRef.current?.goToPage(n)
              }}
              onDeleteReport={deleteReport}
              onReportPage={(n, note) => addReport({ page: n, bbox: [0, 0, 1, 1] }, note)}
              onCite={citeFromPanel}
              onOpenSettings={onOpenSettings}
              inputRef={chatInputRef}
              segLookup={segLookup}
              engine={engine}
              onClose={() => setAiOpen(false)}
              notes={
                <NoteTab
                  pid={pid}
                  title={paper.title}
                  structure={structure}
                  note={note}
                  failed={noteLost}
                  onRetry={() => {
                    setNoteLost(false)
                    loadNote()
                  }}
                  save={noteSave}
                  onNote={onNote}
                  onAdd={addToNote}
                  onDraw={startNoteDraw}
                  onJoin={() => saver.join().catch(() => flash(t('rd.noteJoinFailed')))}
                  reveal={noteReveal}
                  onReveal={setNoteReveal}
                  onJump={jumpToFigure}
                  onCopyFail={() => flash(t('rd.copyFailed'))}
                />
              }
              multi={
                chat ? (
                  <ChatRoom
                    key={chat}
                    compact
                    chatId={chat}
                    papers={null}
                    folders={[]}
                    ready={keyConfigured}
                    engine={engine}
                    model={chatModel(settings)}
                    currentPid={pid}
                    onCiteHere={citeHere}
                    onOpenSettings={onOpenSettings}
                    onGone={() => {
                      location.hash = paperHash(pid)
                    }}
                  />
                ) : null
              }
            />
          </aside>
        ) : null}

        {backStack.length ? <BackBar backStack={backStack} goBack={goBack} setBackStack={setBackStack} locate={locateBack} /> : null}

        {/* 아래 막대: 목차 | 쪽 확대 | 보기 방식 | 검색 영역 메모 | AI 패널 · 늘 보이기 · ⋯ (좁으면 BAR_STEPS 차례로 접는다) */}
        <div className="r3-dock" ref={dockRef}>
          <div className="r3-hint" ref={hintRef} role="status" hidden />
          <div className="r3-pill" ref={pillRef} role="toolbar" aria-label={t('rd.toolbar')}>
            <div className="r3-row r3-main">
              <button className={'dock-btn s-toc' + (tocOpen ? ' on' : '')} data-sc="toc" aria-pressed={tocOpen} aria-label={t('rd.toc')} onClick={() => setTocOpen((v) => !v)} title={t('rd.toc') + scHint('toc')}>
                <IconToc />
                <span>{t('rd.toc')}</span>
              </button>
              <span className="r3-sep s-sep1" aria-hidden="true" />
              {pager('s-page')}
              <div className="dock-zoom s-zoom">
                <button className="dock-icon" data-sc="zoom-out" onClick={() => pdfRef.current?.zoomOut()} aria-label={t('rd.zoomOut')} title={t('rd.zoomOut') + scHint('zoom-out')}>
                  <IconMinus />
                </button>
                <button className="dock-pct" data-sc="zoom-fit" onClick={() => pdfRef.current?.setScale('page-width')} title={t('rd.fitWidth') + scHint('zoom-fit')}>
                  {scalePct}%
                </button>
                <button className="dock-icon" data-sc="zoom-in" onClick={() => pdfRef.current?.zoomIn()} aria-label={t('rd.zoomIn')} title={t('rd.zoomIn') + scHint('zoom-in')}>
                  <IconPlus />
                </button>
              </div>
              <button className="dock-btn r3-zoomc s-zoomc" aria-haspopup="menu" aria-expanded={barMenu?.kind === 'zoom'} onClick={(e) => openBarMenu('zoom', e)} title={t('rd.zoom')}>
                {scalePct}%
              </button>
              <span className="r3-sep s-sep2" aria-hidden="true" />
              {/* '겹쳐 보기' 칸에 마우스를 올리면(키는 ↑) 막대 위에 옵션 막대(#r3-ob)가 뜬다. 칸 너비는 굵은 글자 폭(data-l)으로 미리 잡는다 */}
              <div className={'seg-control s-view' + (paper?.translatable === false ? ' r3-notr' : '')} role="group" aria-label={t('rd.viewMode')}>
                <span className="seg-ink" aria-hidden="true" />
                {(
                  [
                    ['pdf', t('rd.viewPdf')],
                    ['overlay', t('rd.viewOverlay')],
                    ['split', t('rd.viewSplit')],
                    ['text', t('rd.viewText')],
                  ] as [ViewMode, string][]
                ).map(([v, label]) => (
                  <button
                    key={v}
                    className={(view === v ? 'on' : '') + (v === 'overlay' && pdfReady ? ' r3-ready' : '')}
                    aria-pressed={view === v}
                    data-sc={`view-${v}`}
                    data-l={label}
                    onClick={() => setView(v)}
                    title={
                      (v === 'pdf'
                        ? t('rd.viewPdfTitle')
                        : v === 'overlay'
                          ? t('rd.viewOverlayTitle')
                          : v === 'split'
                            ? t('rd.viewSplitTitle')
                            : t('rd.viewTextTitle')) + scHint(`view-${v}`)
                    }
                    {...(v === 'overlay' ? { 'aria-haspopup': true, 'aria-controls': 'r3-ob' } : {})}
                  >
                    {label}
                    {v === 'overlay' ? (
                      <>
                        <i className="r3-caret" aria-hidden="true">
                          <svg width="8" height="5" viewBox="0 0 8 5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">
                            <path d="M1 4l3-3 3 3" />
                          </svg>
                        </i>
                        <i className="r3-segdot" aria-hidden="true" />
                      </>
                    ) : null}
                  </button>
                ))}
              </div>
              <span className="r3-sep s-sep3" aria-hidden="true" />
              <button className="dock-btn sq s-find" onClick={openFind} aria-label={t('rd.find')} title={t('rd.findCtrlF')}>
                <IconSearch />
              </button>
              <button
                className={'dock-btn sq s-region' + (regionMode ? ' on' : '')}
                data-sc="region"
                aria-pressed={regionMode}
                aria-label={t('rd.region')}
                onClick={toggleRegion}
                title={t('rd.regionTitle') + scHint('region')}
              >
                <IconRegion />
              </button>
              <button
                className={'dock-btn sq s-memo' + (memoMode ? ' on' : '')}
                data-sc="memo"
                aria-pressed={memoMode}
                aria-label={t('rd.memo')}
                onClick={toggleMemo}
                title={t('rd.memoTitle') + scHint('memo')}
              >
                <IconSticky />
              </button>
              <span className="r3-sep s-sep4" aria-hidden="true" />
              <button className={'dock-btn s-ai' + (aiOpen ? ' on' : '')} data-sc="ai" aria-pressed={aiOpen} aria-label={t('rd.aiPanel')} onClick={() => setAiOpen((v) => !v)} title={t('rd.aiPanelTitle') + scHint('ai')}>
                <IconNote />
                <span>{t('rd.aiPanel')}</span>
              </button>
              <button
                className={'dock-btn sq r3-pin s-pin' + (pinned ? ' on' : '')}
                aria-pressed={pinned}
                aria-label={t('rd.pin')}
                onClick={() => setPinned((v) => !v)}
                title={pinned ? t('rd.pinOnTitle') : t('rd.pinOffTitle')}
              >
                <IconPin />
              </button>
              <button className="dock-btn sq s-more" aria-haspopup="menu" aria-expanded={barMenu?.kind === 'more'} aria-label={t('c.more')} title={t('c.more')} onClick={(e) => openBarMenu('more', e)}>
                <IconMore />
              </button>
            </div>
            {/* 검색을 열면 막대가 검색 줄로 바뀐다(단추를 밀어내지 않음). 닫기(×)·Esc로 돌아온다 */}
            <div className="r3-row r3-find">
              {pager('s-fpage')}
              <span className="r3-sep s-fsep" aria-hidden="true" />
              <FindBox findRef={findRef} findQ={findQ} setFindQ={setFindQ} findStatus={findStatus} clearFind={clearFind} runFind={runFind} closeFind={closeFind} />
            </div>
          </div>
          {/* 겹쳐 보기 옵션 막대: 늘 DOM에 있다(숨어 있어도 단축키 D·O가 단추를 누른다) */}
          <OverlayOptions
            obRef={obRef}
            dualOn={dualOn}
            onDual={() => {
              // 어느 보기에서든: 다른 보기에서 누르면 겹쳐 보기로 바꾸고 켠다
              if (viewRef.current === 'overlay') setDual(!dual)
              else {
                setView('overlay')
                setDual(true)
              }
            }}
            ov={ov}
            peekOn={peekOn}
            onPeek={() => viewRef.current === 'overlay' && setPeek((p) => !p)}
            pdfReady={pdfReady}
            pdfLabel={pdfLabel}
            pdfDisabled={!pdfReady && (!!exporting || !trCount.done)}
            onPdf={IS_WEB && !isSample ? () => showDemoLocked(t('gd.pdfFeature')) : pdfReady ? sharePdf : exportPdf}
          />
          {barMenu ? (
            <div className="ctx-menu r3-menu" role="menu" aria-label={barMenu.kind === 'more' ? t('c.more') : t('rd.zoom')} ref={menuRef} style={barMenu.style} onKeyDown={menuKeys}>
              {barMenu.kind === 'zoom' ? (
                <>
                  {menuItem(t('rd.zoomOut'), <IconMinus />, () => pdfRef.current?.zoomOut(), { hint: scKey('zoom-out'), keep: true })}
                  {menuItem(t('rd.fitWidth'), <IconZoomFit />, () => pdfRef.current?.setScale('page-width'), { hint: scKey('zoom-fit'), keep: true, end: `${scalePct}%` })}
                  {menuItem(t('rd.zoomIn'), <IconPlus />, () => pdfRef.current?.zoomIn(), { hint: scKey('zoom-in'), keep: true })}
                </>
              ) : (
                <>
                  {gone(tier, 'c-more') ? menuItem(t('rd.toc'), <IconToc />, () => setTocOpen((v) => !v), { checked: tocOpen, hint: scKey('toc') }) : null}
                  {gone(tier, 'c-more') ? menuItem(t('rd.find'), <IconSearch />, openFind, { hint: 'Ctrl+F' }) : null}
                  {gone(tier, 'c-more') ? (
                    <div className="r3-mi-row" role="group" aria-label={t('rd.zoomRow')}>
                      <span className="mi-ic">
                        <IconZoomFit />
                      </span>
                      <span className="mi-label">{t('rd.zoomRow')}</span>
                      <button type="button" className="dock-icon" onClick={() => pdfRef.current?.zoomOut()} aria-label={t('rd.zoomOut')} title={t('rd.zoomOut') + scHint('zoom-out')}>
                        <IconMinus />
                      </button>
                      <button type="button" className="dock-pct" onClick={() => pdfRef.current?.setScale('page-width')} title={t('rd.fitWidth') + scHint('zoom-fit')}>
                        {scalePct}%
                      </button>
                      <button type="button" className="dock-icon" onClick={() => pdfRef.current?.zoomIn()} aria-label={t('rd.zoomIn')} title={t('rd.zoomIn') + scHint('zoom-in')}>
                        <IconPlus />
                      </button>
                    </div>
                  ) : null}
                  {gone(tier, 'c-tools') ? menuItem(t('rd.region'), <IconRegion />, toggleRegion, { checked: regionMode, hint: scKey('region') }) : null}
                  {gone(tier, 'c-tools') ? menuItem(t('rd.memo'), <IconSticky />, toggleMemo, { checked: memoMode, hint: scKey('memo') }) : null}
                  {gone(tier, 'c-ai') ? menuItem(t('rd.aiPanel'), <IconNote />, () => setAiOpen((v) => !v), { checked: aiOpen, hint: scKey('ai') }) : null}
                  {gone(tier, 'c-tools') ? (
                    <>
                      <div className="sep" role="separator" />
                      {menuItem(t('rd.pin'), <IconPin />, () => setPinned((v) => !v), { checked: pinned })}
                    </>
                  ) : null}
                </>
              )}
            </div>
          ) : null}
          {/* 숨었을 때 남는 작은 손잡이(누름은 받지 않는다: 밑의 글을 가리지도, 누름을 막지도 않는다) */}
          <span className="r3-handle" aria-hidden="true" />
        </div>
      </div>

      {selTool ? (
        <SelBar
          selTool={selTool}
          hlColor={hlColor}
          paper={paper}
          highlight={highlight}
          memoFromSel={memoFromSel}
          onTranslate={() => runAction('translate', { sel: selTool.sel })}
          explainSel={explainSel}
          onAsk={() => {
            setSelTool(null)
            // 원문 쪽이 보이면 그 자리에서 묻는다(답 카드가 원문 위에 붙으므로). 번역만 보는 화면이나 자리를 모르는 글은 예전처럼 AI 패널로
            if (selTool.sel.at && view !== 'text') {
              setAskBox({ sel: selTool.sel, anchor: selTool.anchor })
              return
            }
            setPending((p) => ({ ...p, sel: selTool.sel, region: null }))
            setAiOpen(true)
            setTab('chat')
            setTimeout(() => chatInputRef.current?.focus(), 50)
          }}
          flash={flash}
          setSelTool={setSelTool}
        />
      ) : null}

      {quoteTool ? <QuoteBar quoteTool={quoteTool} quoteAnswer={quoteAnswer} flash={flash} setQuoteTool={setQuoteTool} /> : null}

      {askBox ? <AskBox key={askBox.sel.text + askBox.anchor.top} anchor={askBox.anchor} quote={askBox.label ?? askBox.sel.text} what={askBox.what} onSend={sendAskBox} onClose={() => setAskBox(null)} /> : null}

      {regionTool ? (
        <RegionBar
          regionTool={regionTool}
          reportNote={reportNote}
          setReportNote={setReportNote}
          saveReport={saveReport}
          onNote={() => {
            setRegionTool(null)
            setRegionMode(false)
            addToNote(drawnFigure(structure, regionTool.region), noteDraw && noteDraw.content === note?.content ? noteDraw.at : undefined)
          }}
          onExplain={() => {
            setRegionMode(false)
            runAction('region', { region: regionTool.region })
          }}
          onAsk={() => {
            setPending((p) => ({ ...p, sel: null, region: regionTool.region }))
            setRegionTool(null)
            setRegionMode(false)
            setAiOpen(true)
            setTab('chat')
            setTimeout(() => chatInputRef.current?.focus(), 50)
          }}
          setRegionTool={setRegionTool}
        />
      ) : null}

      {figTool ? (
        <FigBar
          figTool={figTool}
          structure={structure}
          figureMemo={figureMemo}
          addToNote={addToNote}
          figureExplain={figureExplain}
          figureQuestion={figureQuestion}
          setFigTool={setFigTool}
        />
      ) : null}

      {markTool ? (
        <MarkBar
          markTool={markTool}
          marks={marks}
          updateMark={updateMark}
          setHlColor={setHlColor}
          memoForMark={memoForMark}
          flash={flash}
          deleteMark={deleteMark}
          setMarkTool={setMarkTool}
        />
      ) : null}

      <ReaderTour
        open={tourOpen}
        onDone={() => setTourOpen(false)}
        onStepChange={(id) => {
          if (id) bar.current?.reveal('tour')
          if (id === 'ai' && window.innerWidth >= 700) setAiOpen(true)
        }}
        locate={(id) => (id === 'select' && structure ? pdfRef.current?.tourTarget(tourCandidates(structure.segments)) || null : null)}
        reveal={revealForTour}
      />
      {ahaMsg ? <PostAhaBanner message={ahaMsg} onClose={() => setAhaMsg(null)} /> : null}
      {toast ? <div className="toast">{toast}</div> : null}
    </div>
  )
}
