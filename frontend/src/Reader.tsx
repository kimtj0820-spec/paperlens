import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { ApiError, cropUrl, downloadBlob, get, send, sendForBlob, stream } from './api'
import { AiPanel, type AiTab } from './AiPanel'
import { currentAnswerQuote, setCardQuote, type AnswerQuote } from './answerquote'
import { drawnFigure, figureRequest, figureTarget, noteFigure, type FigureHit } from './figmenu'
import {
  IconBack,
  IconCheck,
  IconClose,
  IconDown,
  IconExport,
  IconFeedback,
  IconGitHub,
  IconHelp,
  IconMinus,
  IconMore,
  IconNote,
  IconPeekCover,
  IconPeekShow,
  IconPin,
  IconPlus,
  IconRegion,
  IconSearch,
  IconSettings,
  IconSide,
  IconSpark,
  IconSticky,
  IconToc,
  IconUp,
  IconZoomFit,
  Mark as LogoMark,
  QUESTION_SVG,
} from './icons'
import { PostAhaBanner, showDemoLocked } from './DemoCta'
import { hasCompletedTour, ReaderTour, type GuideTab } from './Onboarding'
import { tourCandidates } from './tourtarget'
import { GITHUB_RELEASES_URL, IS_WEB, REPORTS } from './release'
import { isSamplePaper, SAMPLE_PDF_URL } from './samplePaper'
import { OutputLanguageSelector } from './LanguageSelector'
import { askPoint, askSpot, explainCard, forOutLang, freeSpot, isPaint, MARK_COLORS, segAt, segPoint, segsUnder, setKoMarks, type PaintKind } from './marks'
import { ChatRoom, chatModel, paperHash } from './MultiChat'
import { addFig, noteSaver, readNote, sameFig, type NoteSaver, type NoteSpot, type SaveState } from './note'
import { NoteTab, type NoteReveal } from './Notes'
import { PdfPane, type PdfHandle } from './PdfPane'
import { flashTranslatedSentence } from './citeflash'
import { outLang, t, useLang } from './i18n'
import { isTyping, keyOf, scAction, scHint, scKey, type ScGroup } from './shortcuts'
import { dropPref, pref, setPref } from './theme'
import { tocLabel } from './toc'
import { isTouch, onTouchSelect } from './touch'
import { TranslationPane } from './TranslationPane'
import type { Citation, FeedbackPrefill, Job, Mark, MarkColor, Message, NoteFig, Paper, PaperNote, Region, Report, Selection,SettingsView, Structure, Summary, Translation, ViewMode } from './types'
import { buildXrefIndex, restoreAll, type XrefType } from './xref'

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

const AI_MIN_W = 300 // AI 패널을 이보다 좁게는 줄이지 않는다

// 아래 막대(디자인 R3 '숨는 막대'): 읽는 동안 아래로 숨기고, 필요할 때 다시 보인다. 시간·거리는 여기 한곳에
const BAR = {
  hideAfterDownPx: 32, // 아래로 이만큼 굴리면 숨김
  showAfterUpPx: 64, // 위로 이만큼 굴리면 다시 보임(조금 되읽는 정도로는 안 나옴)
  idleMs: 2500, // 마우스가 논문 위에서 이만큼 가만히 있으면 숨김
  nearPx: 72, // 아래 끝에서 이만큼 안쪽, 막대 자리 위로 마우스가 오면 보임
  nearSidePx: 48, // 막대 양옆으로 이만큼까지 '막대 자리'로 친다
  holdAfterClickMs: 1200, // 막대를 누른 뒤 이 동안은 숨기지 않음
  intentMs: 400, // 휠·손가락·키·스크롤바 끌기 뒤 이 안에 생긴 스크롤만 사람이 굴린 것으로 친다
  hintMs: 3600, // 처음 숨을 때 한 번 보이는 안내
  obOpenMs: 120, // '겹쳐 보기' 칸 위에 이만큼 머물면 옵션 막대를 연다
  obCloseMs: 300, // 칸과 옵션 막대를 둘 다 떠나고 이만큼 지나면 닫는다
}
// 막대가 한 줄에 안 들어가면 접는 차례(앞의 것부터 차례로 더해 간다). 접힌 단추는 ⋯ 메뉴로(단추는 DOM에 남아 단축키가 그대로 누른다)
const BAR_STEPS = ['c-lab', 'c-zoom', 'c-tools', 'c-more', 'c-tight', 'c-nosep', 'c-of', 'c-ai']
const gone = (tier: number, step: string) => tier > BAR_STEPS.indexOf(step)
// 옵션 막대가 좁은 자리에 안 들어가면 이름을 빼는 차례(PDF → 원문 보기 → 원문 나란히). 뺀 이름은 말풍선·화면 읽기용 이름으로
const OB_STEPS = ['o-pdflab', 'o-peeklab', 'o-sidelab']
// 가장 긴 PDF 단추 글자(n = 쪽 수): 이 폭으로 자리를 잡아 두면 상태가 바뀌어도 옵션 막대가 안 움직인다
const pdfLong = (n: number) => t('rd.pdfMakingN')(n, n)

// 저장 전 노트 글은 창마다 따로 남기고, 닫힌 창의 것만 되살린다(열린 창이 쓰는 중인 글을 가로채거나 덮지 않게).
// 열린 창은 잠금을 쥐고 있고, 닫히면 브라우저가 놓는다
const PAGE = Math.random().toString(36).slice(2)
navigator.locks?.request(`pl.page.${PAGE}`, () => new Promise(() => {})).catch(() => {})
function noteKeep(pid: string) {
  const head = `pl.note.${pid}.`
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
function noteSaverOf(pid: string) {
  let s = noteSavers.get(pid)
  if (s) return s
  s = noteSaver({
    get: async () => (await get<{ note: PaperNote }>(`/api/papers/${pid}/marks`)).note,
    // 작으면 늘 keepalive: 저장을 보낸 뒤 창을 닫아도 끝까지 간다
    put: async (content, base, over, by) => (await send<{ note: PaperNote }>('PUT', `/api/papers/${pid}/note`, { content, base, over, by }, content.length + (over?.length ?? 0) < 20000)).note,
    keep: noteKeep(pid),
  })
  noteSavers.set(pid, s)
  return s
}

export function Reader({ pid, jump, chat, settings, onBack, onOpenSettings, onSettings, onOpenFeedback, onOpenGuide, tourNonce = 0 }: Props) {
  const isSample = isSamplePaper(pid)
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
  const setView = useCallback((v: ViewMode) => setViewRaw(canTranslate.current ? v : 'pdf'), [])
  // 좁은 화면(휴대폰)에서는 AI 패널이 화면을 덮으므로 진입 시 항상 닫아 둔다
  const [aiOpen, setAiOpen] = useState(() => (window.innerWidth < 700 ? false : pref('pl.aiOpen', window.innerWidth < 900 ? '0' : '1') === '1'))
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
  const [scrollToSeg, setScrollToSeg] = useState<{ seg: string; nonce: number } | null>(null)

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
  const abortRef = useRef<AbortController | null>(null)

  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(0)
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

  // ----- 불러오기 -----
  const loadStructureEtc = useCallback(async () => {
    const [s, t, sm, ms, mk] = await Promise.all([
      get<Structure>(`/api/papers/${pid}/structure`),
      get<TransState>(`/api/papers/${pid}/translations`),
      get<{ summary: Summary | null; job: Job | null }>(`/api/papers/${pid}/summary`),
      get<{ messages: Message[] }>(`/api/papers/${pid}/messages`),
      // 형광펜·메모(다시 분석하면 문단 번호가 바뀌므로 함께 다시 읽는다)
      get<{ marks: Mark[] }>(`/api/papers/${pid}/marks`),
    ])
    setStructure(s)
    setTrans(t)
    setSummary(sm.summary)
    setSummaryJob(sm.job)
    setMessages(ms.messages)
    setMarks(forOutLang(mk.marks))
  }, [pid])

  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const r = await get<{ paper: Paper; jobs: Job[] }>(`/api/papers/${pid}`)
        if (!alive) return
        setPaper(r.paper)
        setJobs(r.jobs)
        canTranslate.current = r.paper.translatable !== false
        if (!canTranslate.current) setViewRaw('pdf')
        if (r.jobs.some((j) => j.kind === 'layout' && j.status === 'running')) layoutRunning.current = true
        if (r.paper.position?.view) setView(r.paper.position.view)
        setRevealed(r.paper.position?.orig || [])
        send('POST', `/api/papers/${pid}/opened`).catch(() => {})
        // 분석이 끝나기 전에도 보이는 형광펜·메모
        get<{ marks: Mark[] }>(`/api/papers/${pid}/marks`).then((x) => {
          if (!alive) return
          setMarks((ms) => (ms.length ? ms : forOutLang(x.marks)))
        }, () => {})
        if (r.paper.status === 'ready') await loadStructureEtc()
      } catch (e: any) {
        setError(e.message)
      }
    })()
    return () => {
      alive = false
    }
  }, [pid, loadStructureEtc])

  // ----- 진행 중 작업 따라가기 -----
  const anyRunning = jobs.some((j) => j.status === 'running') || trans.job?.status === 'running' || summaryJob?.status === 'running' || paper?.status === 'analyzing'
  const layoutRunning = useRef(false)
  const analyzeRunning = useRef<string | null>(null) // 지켜보는 분석 작업 ID
  const reanalyze = async (force = false, latest = false) => {
    setStaleNotice(0)
    const q = new URLSearchParams({ ...(force ? { force: '1' } : {}), ...(latest ? { latest: '1' } : {}) }).toString()
    const r = await send<{ job: Job }>('POST', `/api/papers/${pid}/reanalyze${q ? '?' + q : ''}`)
    analyzeRunning.current = r.job.id
    setJobs((j) => [...j, r.job])
    setPaper((p) => (p ? { ...p, status: 'analyzing' } : p))
  }
  useEffect(() => {
    if (!anyRunning) return
    let n = 0
    const timer = setInterval(async () => {
      n++
      try {
        const r = await get<{ paper: Paper; jobs: Job[] }>(`/api/papers/${pid}`)
        setJobs(r.jobs)
        const wasAnalyzing = paper?.status !== 'ready'
        setPaper(r.paper)
        // 다시 분석한 결과로 바꾸면 버려지는 번역이 있으면 서버는 바꾸지 않고 끝낸다: 개수를 알려 주고 고르게 한다
        const aj = r.jobs.find((j) => j.kind === 'analyze' && (j.id === analyzeRunning.current || j.status === 'running'))
        if (aj?.status === 'running') analyzeRunning.current = aj.id
        else if (aj) {
          analyzeRunning.current = null
          const lost = aj.status === 'done' ? aj.result?.lost : 0
          if (aj.status === 'done' && aj.result?.latest) {
            const { stale, lost: gone } = aj.result
            if (confirm(t('rd.latestConfirm')(stale, gone))) await reanalyze(true, true)
          } else if (lost && confirm(t('rd.lostConfirm')(lost))) await reanalyze(true)
          else if (aj.status === 'done' && aj.result?.stale) setStaleNotice(aj.result.stale)
        }
        const tj = r.jobs.find((j) => j.kind === 'translate')
        const sj = r.jobs.find((j) => j.kind === 'summary')
        // 분석 결과 갱신(새 분석 결과로 바꾸거나 예전 분석에 겹쳐 보기 정보 보충)이 끝나면 다시 읽는다.
        // 새 분석 결과로 바뀌면 문단 번호가 달라질 수 있으므로 번역·요약·대화도 함께 읽는다.
        const lj = r.jobs.find((j) => j.kind === 'layout')
        if (lj?.status === 'running') layoutRunning.current = true
        else if (lj && layoutRunning.current) {
          layoutRunning.current = false
          if (lj.status === 'done') await loadStructureEtc()
        }
        if (r.paper.status === 'ready' && (wasAnalyzing || r.jobs.some((j) => j.kind === 'analyze' && j.status === 'done' && !structure))) {
          await loadStructureEtc()
        }
        if (tj && (tj.status === 'running' ? n % 2 === 0 : true)) {
          const t2 = await get<TransState>(`/api/papers/${pid}/translations`)
          setTrans({ ...t2, job: tj })
        }
        if (sj) {
          setSummaryJob(sj)
          if (sj.status !== 'running') {
            const sm = await get<{ summary: Summary | null; job: Job | null }>(`/api/papers/${pid}/summary`)
            setSummary(sm.summary)
          }
        }
      } catch {
        /* 다음 주기에 다시 */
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
  const trView = useMemo(() => restoreAll(trans.items, structure, outLang()), [trans.items, structure])
  // 위 띠의 번역 상태: 번역된 문단 / 번역할 문단, 겹쳐 보기에서 '원문'으로 둔 문단
  const trCount = useMemo(() => {
    const segs = structure?.segments.filter((s) => s.translatable) || []
    const kept = new Set(revealed)
    return { total: segs.length, done: segs.filter((s) => trView[s.id] && !trView[s.id].stale).length, kept: segs.filter((s) => kept.has(s.id)).length }
  }, [structure, trView, revealed])
  // 참조를 누르기 전 읽던 자리(여러 번 누르면 차례로 쌓인다)
  const [backStack, setBackStack] = useState<{ page: number; offset: number; x?: number; seg: string | null; label: number; covered?: number[] }[]>([])
  const backTimer = useRef<any>(null)
  const viewXRef = useRef<number | undefined>(undefined) // 원문 칸의 가로 스크롤 비율
  /** 옮겨 가기 전 자리를 쌓는다(3분 뒤 '읽던 곳으로'를 거둔다) */
  const pushBack = useCallback((e: (typeof backStack)[number]) => {
    setBackStack((st) => [...st.slice(-9), e])
    clearTimeout(backTimer.current)
    backTimer.current = setTimeout(() => setBackStack([]), 180000)
  }, [])
  /** 그 자리로 옮겨 가고 '읽던 곳으로'를 위 띠(제목 옆)에 띄운다(참조·요약 근거). quote가 있으면 그 문장을, 없으면 문단을 잠깐 칠한다 */
  const jumpTo = useCallback(
    (t: { seg: string; page: number; y: number; x?: number; view?: string }, fromSeg: string | null, from?: 'pdf' | 'text', quote?: string, covered?: number[]) => {
      const v = viewRef.current
      const pos = posRef.current
      // 원문 칸이 보이면 그 칸의 지금 자리를 그대로 기억한다(저장된 위치는 조금 늦을 수 있음)
      const cur = v !== 'text' ? pdfRef.current?.getView() : null
      const fromPage = (fromSeg && segLookup(fromSeg)?.page) || cur?.page || pos?.page || t.page
      pushBack({ page: cur?.page || pos?.page || fromPage, offset: cur ? cur.offset : (pos?.offset ?? 0), x: cur ? cur.x : viewXRef.current, seg: fromSeg || pos?.seg || null, label: fromPage, covered })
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
            if (el && ko) flashTranslatedSentence(ko, el, segLookup(t.seg)?.text || '', quote)
          }, 700)
      }
    },
    [segLookup, pushBack],
  )
  /** 빠른 안내 2단계: 가리킬 초록(없으면 서론) 문장이 화면 밖이면 그리로 옮기고 '읽던 곳으로'를 띄운다 */
  const revealForTour = useCallback(
    (id: string) => {
      if (id !== 'select' || !structure || viewRef.current === 'text') return
      const c = tourCandidates(structure.segments)[0]
      const pdf = pdfRef.current
      const cur = pdf?.getView()
      if (c && pdf && cur && pdf.tourReveal(c)) pushBack({ page: cur.page, offset: cur.offset, x: cur.x, seg: posRef.current?.seg || null, label: cur.page })
    },
    [structure, pushBack],
  )
  const onXref = useCallback(
    (type: XrefType, key: string, fromSeg: string | null, from?: 'pdf' | 'text') => {
      const t = xrefIndex?.get(type, key)
      if (t) jumpTo(t, fromSeg, from)
    },
    [xrefIndex, jumpTo],
  )
  const goBack = () => {
    const e = backStack[backStack.length - 1]
    if (!e) return
    const v = viewRef.current
    if (v !== 'text') pdfRef.current?.goToView(e.page, e.offset, e.x)
    if (e.covered) pdfRef.current?.showCards(e.covered)
    if ((v === 'split' || v === 'text') && e.seg) setScrollToSeg({ seg: e.seg, nonce: Date.now() })
    if (e.seg) setActiveSeg(e.seg)
    setBackStack(backStack.slice(0, -1))
    clearTimeout(backTimer.current)
    if (backStack.length > 1) backTimer.current = setTimeout(() => setBackStack([]), 180000)
  }
  useEffect(() => () => clearTimeout(backTimer.current), [])
  // 위 띠의 제목 옆에 보인다(읽는 자리를 덮지 않는다. 휴대폰은 제목 자리에)
  const backBar = backStack.length ? (
    <div className="xref-back" role="group" aria-label={t('rd.backGroup')}>
      <button
        className="btn small"
        data-sc="back"
        onClick={goBack}
        aria-label={t('rd.backAria')(backStack[backStack.length - 1].label)}
        title={t('rd.backTitle') + scHint('back')}
      >
        {/* 폰에서는 '← p.3'만(위 띠가 넘치지 않게) */}
        <IconBack /> <span className="r3-ph-hide">{t('rd.backTo')} (</span>p.{backStack[backStack.length - 1].label}
        <span className="r3-ph-hide">)</span>
      </button>
      <button className="btn icon small" onClick={() => setBackStack([])} aria-label={t('c.close')} title={t('c.close')}>
        <IconClose />
      </button>
    </div>
  ) : null

  // ----- 위치 저장 -----
  const savePos = useMemo(() => {
    let timer: any
    return (pos: any) => {
      posRef.current = pos
      clearTimeout(timer)
      timer = setTimeout(() => {
        send('PUT', `/api/papers/${pid}/position`, { ...posRef.current, view: viewRef.current, orig: revealedRef.current }).catch(() => {})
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
  /** 요약·답의 근거 칩: 그 문단 첫 줄로 옮겨 가고 근거 문장(quote)을 잠깐 칠한다. covered: 그 근거를 가려 잠깐 줄인 질문 카드 */
  const onCite = useCallback(
    (seg: string, quote?: string, covered?: number[]) => {
      const b = structure?.blocks.find((x) => x.seg === seg)
      if (b) jumpTo({ seg, page: b.page, y: b.bbox[1], x: b.bbox[0] }, null, undefined, quote, covered)
      else goToSeg(seg)
    },
    [structure, jumpTo, goToSeg],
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
      if (window.innerWidth < 900) setAiOpen(false)
      goToSeg(seg)
    },
    [goToSeg],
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
    if (window.innerWidth < 900) setAiOpen(false)
  }
  useEffect(() => {
    if (!regionMode) setNoteDraw(null)
  }, [regionMode])
  /** 노트의 그림·표에서 논문의 그 자리로('읽던 곳으로'가 뜬다) */
  const jumpToFigure = (f: NoteFig) => {
    if (window.innerWidth < 900) setAiOpen(false)
    if (!structure) return pdfRef.current?.goToPage(f.page)
    const t = figureTarget(structure, f)
    if (t.seg || viewRef.current !== 'text') return jumpTo(t, null)
    // 문단이 없는 그림은 번역 칸에 갈 자리가 없다
    setView('split')
    setTimeout(() => pdfRef.current?.goToPoint(t.page, t.y, undefined, t.x), 120)
  }

  // 형광펜·메모 고치기: 화면은 바로 바꾸고, 메모 글은 조금 모아서 저장한다(색·자리·접기는 바로)
  const markSaves = useRef(new Map<number, { timer: any; fields: Partial<Mark> }>())
  const flushMark = useCallback(
    (id: number, closing = false) => {
      const p = markSaves.current.get(id)
      if (!p) return
      markSaves.current.delete(id)
      clearTimeout(p.timer)
      send('PUT', `/api/papers/${pid}/marks/${id}`, p.fields, closing && (p.fields.note || '').length < 20000).catch((e) => {
        if (!(e instanceof ApiError && e.status === 404)) flash(t('rd.memoSaveFailed')(e.message))
      })
    },
    [pid],
  )
  const updateMark = useCallback(
    (id: number, fields: Partial<Mark>) => {
      if (!marksRef.current.some((m) => m.id === id)) return
      setMarks((ms) => ms.map((m) => (m.id === id ? { ...m, ...fields } : m)))
      const p = markSaves.current.get(id) || { timer: null, fields: {} }
      Object.assign(p.fields, fields)
      clearTimeout(p.timer)
      p.timer = setTimeout(() => flushMark(id), 'note' in fields ? 700 : 0)
      markSaves.current.set(id, p)
    },
    [flushMark],
  )
  // ----- 레이아웃 신고 -----
  useEffect(() => {
    get<{ reports: Report[] }>(`/api/papers/${pid}/reports`).then((r) => setReports(r.reports), () => {})
  }, [pid])
  useEffect(() => setReportNote(null), [regionTool])
  const addReport = async (region: Region, note: string) => {
    try {
      const r = await send<{ report: Report }>('POST', `/api/papers/${pid}/reports`, { page: region.page, bbox: region.bbox, note })
      setReports((rs) => [...rs, r.report].sort((a, b) => a.page - b.page || a.id - b.id))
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
    setReports((rs) => rs.filter((r) => r.id !== id))
    send('DELETE', `/api/papers/${pid}/reports/${id}`).catch((e) => {
      if (!(e instanceof ApiError && e.status === 404)) flash(t('rd.deleteFailed')(e.message))
    })
  }

  const deleteMark = useCallback(
    (id: number) => {
      const p = markSaves.current.get(id)
      if (p) {
        clearTimeout(p.timer)
        markSaves.current.delete(id)
      }
      setMarks((ms) => ms.filter((m) => m.id !== id))
      setMarkTool((t) => (t?.id === id ? null : t))
      setEditMemo((e) => (e === id ? null : e))
      send('DELETE', `/api/papers/${pid}/marks/${id}`).catch((e) => {
        if (!(e instanceof ApiError && e.status === 404)) flash(t('rd.deleteFailed')(e.message))
      })
    },
    [pid],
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
      send<{ mark: Mark }>('POST', `/api/papers/${pid}/marks/${id}/ko-pair`)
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
      else flushMark(id)
    },
    [deleteMark, flushMark],
  )
  // 다른 화면으로 가거나 창을 닫을 때 쓰던 메모를 마저 저장한다
  useEffect(() => {
    const flushAll = () => Array.from(markSaves.current.keys()).forEach((id) => flushMark(id, true))
    window.addEventListener('pagehide', flushAll)
    return () => {
      window.removeEventListener('pagehide', flushAll)
      flushAll()
    }
  }, [flushMark])

  // 원문 나란히 보기의 왼쪽(원문) 칸에는 형광펜·밑줄만: 메모·질문 카드는 대화·저장 함수가 있는 본 칸에만 둔다
  // (왼쪽 칸 카드는 답이 비고, 메모를 고쳐도 저장되지 않았다)
  const paintedMarks = useMemo(() => marks.filter(isPaint), [marks])
  const addMark = async (body: Record<string, unknown>) => {
    try {
      const r = await send<{ mark: Mark }>('POST', `/api/papers/${pid}/marks`, body)
      setMarks((ms) => [...ms, r.mark])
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
    if (window.innerWidth < 900) setAiOpen(false)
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
    if (!keyConfigured) {
      flash(engine === 'api' ? t('rd.needApiKey') : t('rd.needClaudeCode'))
      onOpenSettings('ai')
      return true
    }
    if (streaming) {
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
      const ctrl = new AbortController()
      abortRef.current = ctrl
      setStreaming(true)
      let userId: number | null = null
      try {
        await stream(
          `/api/papers/${pid}/ask`,
          { action, selection: sel ? { text: sel.text, page: sel.page, segIds: sel.segIds } : undefined, region: region || undefined, question: opts.question || '', historyIds: opts.historyIds, answerQuote: opts.quote || undefined },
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
              const msg = ev.message as Message
              setMessages((ms) => ms.map((m) => (m.id === tmpA ? { ...msg, streaming: false } : m.id === tmpU && userId ? { ...m, id: userId } : m)))
            } else if (ev.type === 'error') {
              patch((m) => ({ ...m, content: `⚠️ ${ev.message}`, streaming: false }))
            }
          },
          ctrl.signal,
        )
      } catch (e: any) {
        if (e?.name === 'AbortError') {
          patch((m) => ({ ...m, content: (build() || '') + '\n\n> (중단됨)', streaming: false }))
        } else {
          const msg = e instanceof ApiError ? e.message : t('rd.error')(String(e?.message || e))
          patch((m) => ({ ...m, content: `⚠️ ${msg}`, streaming: false }))
          if (opts.stay && !userId) flash(msg) // 카드가 붙기 전에 실패하면 닫힌 AI 패널에만 남아 안 보인다
        }
      } finally {
        patch((m) => ({ ...m, streaming: false }))
        setStreaming(false)
        abortRef.current = null
      }
    },
    [pid, keyConfigured, streaming, onOpenSettings, structure, marks],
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
    [streaming, keyConfigured, runAction, messages],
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
    if (askBlocked()) return // 쓰던 질문·인용은 남긴다
    setPending({ sel: null, region: null })
    runAction(region ? 'region' : 'ask', { sel: region ? null : sel, region, question, quote })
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
    try {
      const r = await send<{ job: Job }>('POST', `/api/papers/${pid}/translate`, { force: !!opts.force })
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
    try {
      const r = await send<{ job?: Job; summary?: Summary }>('POST', `/api/papers/${pid}/summary`, { force })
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

  // ----- AI 패널 너비: 패널 왼쪽 끝을 끌어 바꾼다(이 브라우저에 기억, 두 번 누르면 처음 너비) -----
  // null이면 CSS의 기본 너비(--ai-w: 400px, 좁은 창 360px). 논문 칸이 너무 좁아지지 않게 창 너비에 맞춰 줄인다
  const [aiW, setAiW] = useState<number | null>(() => Number(pref('pl.aiW', '')) || null)
  const [winW, setWinW] = useState(() => window.innerWidth)
  useEffect(() => {
    const on = () => setWinW(window.innerWidth)
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [])
  useEffect(() => setPref('pl.aiW', aiW ? String(aiW) : ''), [aiW])
  const aiMax = (w: number) => Math.max(AI_MIN_W, w - (tocOpen ? 660 : 380))
  const aiWidth = aiW ? Math.min(aiW, aiMax(winW)) : null
  const curAiWidth = () => aiWidth ?? ((bodyRef.current?.querySelector('.col-ai') as HTMLElement | null)?.offsetWidth || 400)
  const startAiDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    const body = bodyRef.current
    if (!body || e.button !== 0) return
    e.preventDefault()
    const handle = e.currentTarget
    handle.setPointerCapture(e.pointerId)
    const right = body.getBoundingClientRect().right
    let w = curAiWidth()
    // 끄는 동안은 화면을 다시 그리지 않고 CSS 값만 바꾼다(놓을 때 저장)
    const move = (ev: PointerEvent) => {
      w = Math.round(Math.min(aiMax(window.innerWidth), Math.max(AI_MIN_W, right - ev.clientX)))
      body.style.setProperty('--ai-w', `${w}px`)
    }
    const up = () => {
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', up)
      handle.removeEventListener('pointercancel', up)
      body.classList.remove('ai-resizing')
      setAiW(w)
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', up)
    handle.addEventListener('pointercancel', up)
    body.classList.add('ai-resizing')
  }

  // ----- 아래 막대(디자인 R3 '숨는 막대': 한 줄로 떠 있고, 읽는 동안 아래로 숨는다) -----
  // 숨기기·보이기, 한 줄에 맞추기, '겹쳐 보기' 옵션 막대는 시안(app.js)처럼 DOM을 직접 다룬다. 그래서 React는
  // 막대(.r3-pill)·옵션 막대(.r3-ob)의 class·hidden·자리, '겹쳐 보기' 칸의 aria-expanded, 읽기 화면의 data-bar를 건드리지 않는다
  const readerRef = useRef<HTMLDivElement>(null)
  const headRef = useRef<HTMLElement>(null)
  const dockRef = useRef<HTMLDivElement>(null)
  const pillRef = useRef<HTMLDivElement>(null)
  const obRef = useRef<HTMLDivElement>(null)
  const hintRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  // ⋯ 메뉴(막대에서 접힌 단추) · % 메뉴(좁을 때의 확대·축소). 막대 위로 연다
  const [barMenu, setBarMenu] = useState<{ kind: 'more' | 'zoom'; style: React.CSSProperties; opener: HTMLElement; kb: boolean } | null>(null)
  const openBarMenu = (kind: 'more' | 'zoom', e: React.MouseEvent<HTMLElement>) => {
    if (barMenu?.kind === kind) return setBarMenu(null)
    const r = e.currentTarget.getBoundingClientRect()
    const bottom = window.innerHeight - r.top + 8
    setBarMenu({ kind, opener: e.currentTarget, kb: e.detail === 0, style: kind === 'more' ? { right: window.innerWidth - r.right, bottom } : { left: r.left, bottom } })
  }
  useEffect(() => {
    if (!barMenu) return
    if (barMenu.kb) menuRef.current?.querySelector<HTMLElement>('button')?.focus()
    const away = (e: PointerEvent) => {
      if (!menuRef.current?.contains(e.target as Node) && !barMenu.opener.contains(e.target as Node)) setBarMenu(null)
    }
    // Esc는 메뉴만 닫는다(고른 글 막대·'읽던 곳으로'는 그대로)
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setBarMenu(null)
      barMenu.opener.focus()
    }
    const close = () => setBarMenu(null)
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', esc, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', esc, true)
      window.removeEventListener('resize', close)
    }
  }, [barMenu])
  const menuKeys = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const items = [...(menuRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled)') || [])]
    const i = items.indexOf(document.activeElement as HTMLElement)
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
  }
  // 막대 코드가 읽는 지금 상태(이벤트가 올 때마다 새로 읽는다)
  const barLive = useRef({ pinned, tourOpen, findOpen, menu: false, memo: memoMode, region: regionMode, pages: 0, closeMenu: () => {} })
  barLive.current = { pinned, tourOpen, findOpen, menu: !!barMenu, memo: memoMode, region: regionMode, pages: structure?.pages.length || pages, closeMenu: () => setBarMenu(null) }
  const bar = useRef<{ fit: () => void; find: (open: boolean) => void; reveal: (why: string) => void; armIdle: () => void; avoid: () => void } | null>(null)
  const ready = !!paper && !error
  useLayoutEffect(() => {
    const reader = readerRef.current
    const sheet = bodyRef.current
    const head = headRef.current
    const dock = dockRef.current
    const pill = pillRef.current
    const ob = obRef.current
    const hint = hintRef.current
    const segOv = pill?.querySelector<HTMLElement>('[data-sc="view-overlay"]')
    const obSide = ob?.querySelector<HTMLElement>('.o-side')
    const obPeek = ob?.querySelector<HTMLElement>('.o-peek')
    const obPdf = ob?.querySelector<HTMLButtonElement>('.o-pdf')
    if (!reader || !sheet || !head || !dock || !pill || !ob || !hint || !segOv || !obSide || !obPeek || !obPdf) return
    const live = () => barLive.current
    const coarse = isTouch()
    const offs: (() => void)[] = []
    const on = (t: EventTarget, type: string, fn: (e: any) => void, opt?: boolean | AddEventListenerOptions) => {
      t.addEventListener(type, fn, opt)
      offs.push(() => t.removeEventListener(type, fn, opt))
    }
    const room = () => {
      const cs = getComputedStyle(dock)
      return dock.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)
    }
    let shown = true
    let holdUntil = 0
    let downAt = 0
    let keyFocus = false
    let idleTimer: any = 0
    let hintTimer: any = 0
    let pointerOverPage = false
    // 옵션 막대
    let obOpen = false
    let obTimer: any = 0
    let obHideTimer: any = 0
    let overSeg = false
    let overOb = false
    let obKb = false
    let obLeft = 0
    let obWMax = 0
    let tapClosedOb = false
    let segDown: { type: string; ov: boolean } | null = null

    // ---- 한 줄에 맞추기: BAR_STEPS를 하나씩 더 접어 보고, 들어가는 첫 단계에서 멈춘다 ----
    const setTier = (t: number) => {
      BAR_STEPS.forEach((c, i) => pill.classList.toggle(c, t > i))
      pill.dataset.tier = String(t)
    }
    const fit = () => {
      const w = room()
      const finding = pill.classList.contains('finding')
      pill.classList.remove('finding')
      let t = 0
      for (; t < BAR_STEPS.length; t++) {
        setTier(t)
        if (pill.scrollWidth <= w + 0.5) break
      }
      setTier(t)
      pill.classList.toggle('finding', finding)
      // 보기 방식 칸은 너비가 글자만큼이라 남색 잉크의 자리·너비를 직접 맞춘다(미끄러지는 움직임은 CSS)
      const cur = pill.querySelector<HTMLElement>('.seg-control button.on')
      const ink = pill.querySelector<HTMLElement>('.seg-ink')
      if (cur && ink && cur.offsetParent) {
        ink.style.width = cur.offsetWidth + 'px'
        ink.style.transform = `translateX(${cur.offsetLeft}px)`
      }
    }

    // ---- 숨기기 · 보이기 ----
    const isHeld = () => {
      const s = live()
      if (s.pinned || s.tourOpen) return 'pin'
      if (Date.now() < holdUntil) return 'recent-click'
      if (s.findOpen) return 'search'
      if (s.menu) return 'menu'
      if (obOpen) return 'options'
      if (pill.matches(':hover') && !coarse) return 'hover'
      // 키(Tab)로 들어온 초점만: 마우스로 누른 단추에 남은 초점은 숨기기를 막지 않는다(그건 누른 뒤 BAR.holdAfterClickMs로 충분)
      if (keyFocus && pill.contains(document.activeElement)) return 'focus'
      return ''
    }
    const setShown = (v: boolean, why: string, force = false) => {
      if (!v && !force && isHeld()) return
      if (v === shown) return
      if (!v) closeOb(true) // 막대가 숨으면 옵션 막대도 같이
      shown = v
      reader.dataset.bar = v ? 'shown' : 'hidden'
      reader.dataset.barWhy = why
      if (v) hideHint()
      else maybeHint()
    }
    const reveal = (why: string) => setShown(true, why)
    const conceal = (why: string) => setShown(false, why)
    const armIdle = () => {
      clearTimeout(idleTimer)
      if (coarse || !pointerOverPage) return
      idleTimer = setTimeout(() => pointerOverPage && conceal('idle'), BAR.idleMs)
    }
    // 처음 숨을 때 한 번(이 브라우저에서 한 번 보면 다시 띄우지 않는다): 어디로 갔는지 알려 준다
    const maybeHint = () => {
      if (live().pinned || pref('pl.barHint', '') === '1') return
      setPref('pl.barHint', '1')
      hint.textContent = coarse ? t('rd.barHiddenTouch') : t('rd.barHiddenMouse')
      hint.hidden = false
      requestAnimationFrame(() => hint.classList.add('on'))
      hintTimer = setTimeout(hideHint, BAR.hintMs)
    }
    const hideHint = () => {
      clearTimeout(hintTimer)
      hint.classList.remove('on')
      setTimeout(() => {
        if (!hint.classList.contains('on')) hint.hidden = true
      }, 250)
    }

    // ---- 스크롤: 사람이 굴린 것만(휠·손가락·키·스크롤바 끌기 뒤 BAR.intentMs 안). 쪽 옮기기·따라가기 같은 프로그램 스크롤은 빼고 ----
    const SCROLLERS = '.pdf-container, .tp-scroll'
    let intentAt = 0
    let intentEl: Element | null = null
    let acc = 0
    const lastTop = new WeakMap<Element, number>()
    const intent = (e: Event) => {
      intentAt = Date.now()
      intentEl = (e.target as Element).closest?.(SCROLLERS) || null
      if (intentEl && !lastTop.has(intentEl)) lastTop.set(intentEl, intentEl.scrollTop)
    }
    sheet.querySelectorAll(SCROLLERS).forEach((el) => lastTop.set(el, el.scrollTop))
    on(sheet, 'wheel', intent, { passive: true, capture: true })
    on(sheet, 'touchmove', intent, { passive: true, capture: true })
    on(
      sheet,
      'pointerdown',
      (e: PointerEvent) => {
        // 스크롤바를 끌 때(누른 곳이 굴러가는 칸 자신)
        const t = e.target as Element
        if (!t.matches?.(SCROLLERS)) return
        intentAt = Date.now() + 60000
        intentEl = t
        // 손가락으로 끌면 pointerup 없이 pointercancel만 온다
        const up = () => {
          intentAt = Date.now()
          window.removeEventListener('pointerup', up)
          window.removeEventListener('pointercancel', up)
        }
        window.addEventListener('pointerup', up)
        window.addEventListener('pointercancel', up)
      },
      true,
    )
    on(
      sheet,
      'scroll',
      (e: Event) => {
        const el = e.target as Element
        if (!el.matches?.(SCROLLERS)) return
        const top = el.scrollTop
        const prev = lastTop.get(el)
        lastTop.set(el, top)
        if (prev === undefined) return
        const d = top - prev
        // 문서 끝도 다른 곳과 같다(끝에서 막대를 내보이지 않음): 막대는 숨어서 비킨다
        if (!d || Date.now() - intentAt > BAR.intentMs || (intentEl && intentEl !== el)) return
        if (d > 0 !== acc > 0) acc = 0
        acc += d
        if (acc > BAR.hideAfterDownPx) {
          // 논문을 굴리면 읽는 중: 마우스가 옵션 막대·칸을 떠났으면 닫는 시간을 기다리지 않는다(키로 연 것은 그대로)
          if (obOpen && !overSeg && !overOb && !(obKb && ob.contains(document.activeElement))) closeOb(false)
          conceal('scroll-down')
        } else if (acc < -BAR.showAfterUpPx) reveal('scroll-up')
      },
      true,
    )
    on(
      document,
      'keydown',
      (e: KeyboardEvent) => {
        if (/^(PageDown|PageUp|ArrowDown|ArrowUp|Home|End| )$/.test(e.key) && !isTyping(e.target)) {
          intentAt = Date.now()
          intentEl = null
        }
        // 읽기 화면 단축키(바꾼 키 포함)·Ctrl+F를 누르면 보인다(바뀐 상태를 막대에서 확인하도록)
        if ((e.ctrlKey || e.metaKey) && e.code === 'KeyF') return reveal('key')
        if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target) || !scAction('reader', keyOf(e))) return
        reveal('key')
        armIdle()
      },
      true,
    )

    // ---- 마우스: 논문 위에서 가만히 → 숨김, 아래 끝 막대 자리로 → 보임 ----
    on(sheet, 'pointermove', (e: PointerEvent) => {
      if (e.pointerType === 'touch') return
      const t = e.target as Element
      const r = sheet.getBoundingClientRect()
      const pr = pill.getBoundingClientRect()
      const inPill = pill.contains(t) || ob.contains(t)
      const near = e.clientY > r.bottom - BAR.nearPx && e.clientX > pr.left - BAR.nearSidePx && e.clientX < pr.right + BAR.nearSidePx
      // 목차·AI 패널·메뉴 위는 논문 위로 치지 않는다
      pointerOverPage = !inPill && !near && !t.closest('.ctx-menu, .toc, .col-ai')
      if (inPill || near) {
        clearTimeout(idleTimer)
        // 떠 있는 막대(고른 글 등)가 막대 자리를 실제로 덮을 때만 나오지 않는다
        if (!floatOverPill()) reveal(inPill ? 'pointer-pill' : 'pointer-near')
        return
      }
      armIdle()
    })
    on(sheet, 'pointerleave', () => {
      pointerOverPage = false
      clearTimeout(idleTimer)
    })

    // ---- 손가락: 논문을 한 번 톡 누르면 막대를 보였다 숨겼다 ----
    let tap: { x: number; y: number; t: number } | null = null
    on(sheet, 'pointerdown', (e: PointerEvent) => {
      tap = e.pointerType === 'touch' ? { x: e.clientX, y: e.clientY, t: Date.now() } : null
    })
    on(sheet, 'pointerup', (e: PointerEvent) => {
      const d = tap
      tap = null
      if (!d || e.pointerType !== 'touch' || tapClosedOb) return // 이 톡으로 옵션 막대를 닫았으면 막대는 그대로
      if (Math.abs(e.clientX - d.x) >= 10 || Math.abs(e.clientY - d.y) >= 10 || Date.now() - d.t >= 350) return
      if (live().memo || live().region) return
      if ((e.target as Element).closest('.r3-dock, .pl-memo, button, a, input, textarea, label, .xref, .toc, .col-ai, .floatbar')) return
      if (!window.getSelection()?.isCollapsed) return
      if (shown) conceal('tap')
      else reveal('tap')
    })
    // Tab으로 막대 안에 들어오면 보인다. 막대를 누르면 잠시 숨기지 않는다
    on(pill, 'focusin', () => {
      keyFocus = Date.now() - downAt > 300
      reveal('focus')
    })
    const hold = () => (holdUntil = Date.now() + BAR.holdAfterClickMs)
    on(pill, 'pointerdown', () => {
      downAt = Date.now()
      hold()
    })
    on(pill, 'keydown', hold)

    // ---- '겹쳐 보기' 옵션 막대 [원문 나란히] [원문 보기 ↔ 다시 덮기] | [PDF로 저장] ----
    // 마우스: 칸에 BAR.obOpenMs 머물면 연다 → 칸·옵션 막대(사이 틈은 보이지 않는 다리) 위에 있는 동안 그대로 → 둘 다 떠나고
    //   BAR.obCloseMs 뒤 닫는다. 옵션을 눌러도 닫히지 않고 자리도 그대로(누른 단추가 마우스 밑에 남음).
    // 손가락: 이미 겹쳐 보기일 때 그 칸을 톡 → 열기/닫기. 다른 보기에서 톡은 보기만 바꾼다. 바깥을 톡 → 닫기.
    // 키: 칸에서 ↑(겹쳐 보기일 때는 Enter·Space도) → 열고 첫 단추로. ← → Home End로 옮기고 ↓·Esc → 닫고 칸으로
    const obItems = () => [obSide, obPeek, obPdf].filter((b) => !(b as HTMLButtonElement).disabled && !b.classList.contains('is-off'))
    const setObTier = (t: number) => {
      OB_STEPS.forEach((c, i) => ob.classList.toggle(c, t > i))
      ob.dataset.tier = String(t)
    }
    const fitOb = () => {
      const w = room()
      // shortcut: 가장 긴 PDF 글자로 폭을 재려고 React의 글자 마디 값을 잠깐 바꿨다가 되돌린다(따로 재는 숨은 복제 막대를 두지 않음)
      const lab = obPdf.querySelector('span')?.firstChild
      const cur = lab?.nodeValue ?? null
      if (lab) lab.nodeValue = pdfLong(live().pages || 99)
      let t = 0
      for (; t < OB_STEPS.length; t++) {
        setObTier(t)
        if (ob.offsetWidth <= w + 0.5) break
      }
      setObTier(t)
      obWMax = ob.offsetWidth
      if (lab) lab.nodeValue = cur
    }
    // 자리: '겹쳐 보기' 칸 위 가운데, 읽는 자리 안으로. 열려 있는 동안은 왼쪽 끝을 그대로 둔다
    const placeOb = (fresh: boolean) => {
      const cs = getComputedStyle(dock)
      const lo = parseFloat(cs.paddingLeft)
      const hi = dock.clientWidth - parseFloat(cs.paddingRight) - obWMax
      let left = obLeft
      if (fresh) {
        const dr = dock.getBoundingClientRect()
        const sr = segOv.getBoundingClientRect()
        left = sr.left - dr.left + sr.width / 2 - ob.offsetWidth / 2
      }
      obLeft = Math.max(lo, Math.min(hi, left))
      ob.style.left = obLeft + 'px'
    }
    const openOb = (kb: boolean) => {
      clearTimeout(obTimer)
      if (!shown || pill.classList.contains('finding') || !segOv.offsetParent) return
      if (!obOpen) {
        live().closeMenu()
        clearTimeout(obHideTimer)
        obOpen = true
        obKb = kb
        ob.hidden = false
        fitOb()
        placeOb(true)
        void ob.offsetWidth
        ob.classList.add('open')
        segOv.setAttribute('aria-expanded', 'true')
        clearTimeout(idleTimer)
      }
      if (kb) {
        obKb = true
        obItems()[0]?.focus()
      }
    }
    const closeOb = (now: boolean) => {
      clearTimeout(obTimer)
      if (!obOpen) return
      obOpen = false
      overOb = false
      if (ob.contains(document.activeElement)) (document.activeElement as HTMLElement).blur()
      ob.classList.remove('open')
      segOv.setAttribute('aria-expanded', 'false')
      clearTimeout(obHideTimer)
      if (now) ob.hidden = true
      else obHideTimer = setTimeout(() => !obOpen && (ob.hidden = true), 160)
      armIdle()
    }
    const laterClose = () => {
      clearTimeout(obTimer)
      if (!obOpen || (obKb && ob.contains(document.activeElement))) return // 키로 연 것은 Esc·↓·바깥 누름까지
      obTimer = setTimeout(() => !overSeg && !overOb && closeOb(false), BAR.obCloseMs)
    }
    segOv.setAttribute('aria-expanded', 'false')
    on(segOv, 'pointerenter', (e: PointerEvent) => {
      if (e.pointerType === 'touch') return
      overSeg = true
      clearTimeout(obTimer)
      if (!obOpen) obTimer = setTimeout(() => overSeg && openOb(false), BAR.obOpenMs)
    })
    on(segOv, 'pointerleave', (e: PointerEvent) => {
      if (e.pointerType === 'touch') return
      overSeg = false
      laterClose()
    })
    on(ob, 'pointerenter', (e: PointerEvent) => {
      if (e.pointerType === 'touch') return
      overOb = true
      clearTimeout(obTimer)
    })
    on(ob, 'pointerleave', (e: PointerEvent) => {
      if (e.pointerType === 'touch') return
      overOb = false
      laterClose()
    })
    on(segOv, 'pointerdown', (e: PointerEvent) => (segDown = { type: e.pointerType, ov: viewRef.current === 'overlay' }))
    on(segOv, 'click', () => {
      const d = segDown
      segDown = null
      if (!d || d.type !== 'touch' || !d.ov) return
      if (obOpen) closeOb(false)
      else openOb(false)
    })
    on(
      document,
      'pointerdown',
      (e: PointerEvent) => {
        tapClosedOb = false
        if (!obOpen || ob.contains(e.target as Node) || segOv.contains(e.target as Node)) return
        closeOb(false)
        if (e.pointerType === 'touch') tapClosedOb = true // 이 톡은 옵션 막대만 닫는다(막대 숨기기로 치지 않음)
      },
      true,
    )
    on(segOv, 'keydown', (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
      if (e.key === 'ArrowUp' || (viewRef.current === 'overlay' && (e.key === 'Enter' || e.key === ' '))) {
        e.preventDefault()
        e.stopPropagation()
        openOb(true)
      } else if (e.key === 'ArrowDown' && obOpen) {
        e.preventDefault()
        e.stopPropagation()
        closeOb(false)
      }
    })
    on(segOv, 'focusout', (e: FocusEvent) => {
      const to = e.relatedTarget as Node | null
      if (obOpen && to && !ob.contains(to) && !overSeg && !overOb) closeOb(false)
    })
    on(ob, 'keydown', (e: KeyboardEvent) => {
      const k = e.key
      const items = obItems()
      const i = items.indexOf(document.activeElement as HTMLElement)
      if (k === 'ArrowRight' || k === 'ArrowLeft' || k === 'Home' || k === 'End') {
        e.preventDefault()
        items[k === 'Home' ? 0 : k === 'End' ? items.length - 1 : (i + (k === 'ArrowRight' ? 1 : -1) + items.length) % items.length]?.focus()
      } else if (k === 'ArrowDown' || k === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        closeOb(false)
        segOv.focus()
      }
    })
    on(ob, 'focusin', () => reveal('focus'))
    on(ob, 'focusout', (e: FocusEvent) => {
      const to = e.relatedTarget as Node | null
      if (obOpen && to && !ob.contains(to) && to !== segOv && !overSeg && !overOb) closeOb(false)
    })
    // Esc(초점이 옵션 막대 밖일 때): 옵션 막대만 닫는다(다른 것은 다음 Esc)
    on(
      document,
      'keydown',
      (e: KeyboardEvent) => {
        if (e.key !== 'Escape' || !obOpen || ob.contains(e.target as Node)) return
        e.stopPropagation()
        closeOb(false)
      },
      true,
    )

    // ---- 떠 있는 막대(고른 글·영역·그림·형광펜)가 아래 막대와 겹치지 않게: 기준(고른 글 등) 위로 올리고, 자리가 없으면 막대가 비킨다 ----
    const overlap = (a: DOMRect, b: DOMRect) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
    // 막대가 보일 때의 자리(숨어서 내려가 있어도 제자리로 계산) + 둘레 8px
    const pillHome = () => {
      const pr = pill.getBoundingClientRect()
      const t = getComputedStyle(pill).transform
      const dy = t && t !== 'none' ? new DOMMatrix(t).m42 : 0
      return new DOMRect(pr.left - 8, pr.top - dy - 8, pr.width + 16, pr.height + 16)
    }
    const floatOverPill = () => {
      const home = pillHome()
      return [...reader.querySelectorAll<HTMLElement>('.floatbar')].some((fb) => overlap(fb.getBoundingClientRect(), home))
    }
    const avoid = () => {
      const fbs = reader.querySelectorAll<HTMLElement>('.floatbar')
      // 떠 있는 막대 때문에 비켰던 막대는 그 막대가 닫히면 돌아온다
      if (!fbs.length && !shown && reader.dataset.barWhy === 'popup') return reveal('popup-gone')
      if (!shown) return
      fbs.forEach((fb) => {
        const br = fb.getBoundingClientRect()
        if (!overlap(br, pillHome())) return
        const pr = pill.getBoundingClientRect()
        const topLimit = head.getBoundingClientRect().bottom + 4
        const top = Number(fb.dataset.anchorTop) - br.height - (coarse ? 30 : 8)
        if (top > topLimit) {
          fb.style.top = top + 'px'
          fb.dataset.bar = 'flipped'
        } else if (!live().pinned && !live().findOpen) {
          setShown(false, 'popup', true)
          fb.dataset.bar = 'pill-hid'
        } else {
          // 늘 보이기·검색 중에는 막대(검색 줄)를 숨기지 않는다: 떠 있는 막대를 막대 위로 올린다
          fb.style.top = Math.max(topLimit, pr.top - br.height - 8) + 'px'
          fb.dataset.bar = 'above-pill'
        }
      })
    }

    let dead = false
    const ro = new ResizeObserver(() => {
      fit()
      if (obOpen) {
        fitOb()
        placeOb(true)
      }
    })
    ro.observe(dock)
    document.fonts?.ready.then(() => !dead && fit())
    reader.dataset.bar = 'shown'
    fit()
    bar.current = {
      fit,
      find: (open) => {
        pill.classList.toggle('finding', open)
        if (open) closeOb(true)
        fit()
        if (open) reveal('search')
        else armIdle()
      },
      reveal,
      armIdle,
      avoid,
    }
    return () => {
      dead = true
      offs.forEach((f) => f())
      ro.disconnect()
      clearTimeout(idleTimer)
      clearTimeout(hintTimer)
      clearTimeout(obTimer)
      clearTimeout(obHideTimer)
      bar.current = null
    }
  }, [ready])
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
  const pager = (cls: string) => (
    <div className={'dock-pager ' + cls}>
      <input
        className="page-input"
        aria-label={t('rd.pageNumber')}
        inputMode="numeric"
        value={page}
        onChange={(e) => setPage(Number(e.target.value.replace(/\D/g, '')) || 1)}
        onKeyDown={(e) => e.key === 'Enter' && pdfRef.current?.goToPage(page)}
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
        {backBar}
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
            value={settings?.settings.outputLanguage || 'auto'}
            note={paper.translatable === false ? t('out.noTranslate') : undefined}
            onPick={(v) => {
              send<SettingsView>('PUT', '/api/settings', { outputLanguage: v })
                .then((r) => onSettings?.(r))
                .catch(() => {}) // 못 바꾸면 칩은 그대로
            }}
          />
        ) : null}
        {trCount.total && paper?.translatable !== false ? (
          <div className="r3-status" title={(trRun ? trRun.message || t('rd.trPreparing') : t('rd.trStatusTitle')) + (trCount.kept ? t('rd.trKeptTitle')(trCount.kept) : '')}>
            {trRun ? (
              <>
                <span className="r3-st-long" role="status">
                  <span className="spinner" /> {t('rd.translating')} <b>{trPct}</b>%
                </span>
                <span className="r3-st-short">
                  <b>{trPct}</b>%
                </span>
              </>
            ) : (
              <>
                <span className="r3-st-long">
                  {t('rd.trDone')} <b>{trCount.done}</b>/{trCount.total} {t('rd.trParas')}
                  {trCount.kept ? <span className="r3-kept"> · {t('rd.keptShort')} {trCount.kept}</span> : null}
                </span>
                <span className="r3-st-short">
                  <b>{trCount.done}</b>/{trCount.total}
                </span>
              </>
            )}
            <span className="r3-meter" aria-hidden="true">
              <span style={{ width: `${trPct}%` }} />
            </span>
            {/* 번역 칸이 안 보이는 보기(원문·겹쳐 보기)에서는 번역 시작·취소를 여기서 */}
            {view === 'split' || view === 'text' ? null : trRun ? (
              <button className="btn small" onClick={() => cancelJob(trRun.id)}>
                {t('c.cancel')}
              </button>
            ) : !keyConfigured ? (
              <button className="btn small primary" onClick={() => onOpenSettings('ai')} aria-label={t('rd.aiSetup')}>
                <span className="r3-ph-hide">{t('rd.aiSetup')}</span>
                <span className="r3-ph-only">{t('rd.aiSetupShort')}</span>
              </button>
            ) : trCount.done < trCount.total ? (
              <button className="btn small primary" onClick={() => startTranslate()} aria-label={trCount.done ? t('rd.trRemaining') : t('rd.trStart')}>
                <span className="r3-ph-hide">{trCount.done ? t('rd.trRemaining') : t('rd.trStart')}</span>
                <span className="r3-ph-only">{t('rd.trShort')}</span>
              </button>
            ) : null}
          </div>
        ) : null}
        {IS_WEB ? (
          <a className="r3-hbtn r3-install" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer" title={t('rd.installTitle')}>
            <IconGitHub />
            <span className="r3-ph-hide">{t('rd.install')}</span>
          </a>
        ) : (
          <button
            className="r3-hbtn"
            onClick={() =>
              onOpenFeedback({
                mode: 'compose',
                category: view === 'overlay' || view === 'split' || view === 'text' ? 'translation_ai' : 'layout',
                featureType: view === 'overlay' ? 'translate_overlay' : view === 'pdf' ? 'layout_parse' : 'translate_full',
                viewMode: view,
                paperId: pid,
                page,
              })
            }
            aria-label={t('rd.feedbackLabel')}
            title={t('rd.feedbackTitle')}
          >
            <IconFeedback />
            <span>{t('rd.feedback')}</span>
          </button>
        )}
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

      {paper.status === 'analyzing' || analyzeJob || paper.status === 'error' || staleNotice || regionMode || memoMode ? (
        <div className="notices">
          {paper.status === 'analyzing' || analyzeJob ? (
            <div className="notice" role="status">
              <span className="spinner" /> {analyzeJob?.message || t('rd.analyzing')} {t('rd.analyzingNote')}
            </div>
          ) : null}
          {paper.status === 'error' ? (
            <div className="notice error" role="alert">
              {paper.error || t('rd.analyzeFailed')}
              <button className="btn small" onClick={() => reanalyze()}>
                {t('rd.reanalyze')}
              </button>
            </div>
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
        {tocOpen ? (
          <nav className="toc" aria-label={t('rd.toc')}>
            <div className="toc-head">
              <span>{t('rd.toc')}</span>
              <button className="x" onClick={() => setTocOpen(false)} aria-label={t('rd.tocClose')} title={t('rd.tocClose')}>
                <IconClose />
              </button>
            </div>
            {toc.length ? (
              toc.map((t, i) => (
                <button
                  key={i}
                  className={'toc-item l' + Math.min(4, t.level)}
                  onClick={() => {
                    if (t.seg) goToSeg(t.seg)
                    else pdfRef.current?.goToPage(t.page)
                    // 700 이하에서 목차는 화면을 덮는 판: 고르면 닫아서 옮겨 간 자리를 보여 준다
                    if (matchMedia('(max-width: 700px)').matches) setTocOpen(false)
                  }}
                  title={t.title}
                >
                  <span>{t.title}</span>
                  <span className="toc-page">{t.page}</span>
                </button>
              ))
            ) : (
              <div className="muted small pad">{structure ? t('rd.tocNone') : t('rd.analyzingShort')}</div>
            )}
          </nav>
        ) : null}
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
              messages={messages}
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
        <section className="col-text">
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
              onCancel={() => tj && cancelJob(tj.id)}
              onOpenSettings={onOpenSettings}
              onFeedbackSeg={
                IS_WEB
                  ? undefined
                  : (seg, tr) =>
                      onOpenFeedback({
                        mode: 'compose',
                        category: 'translation_ai',
                        featureType: 'translate_full',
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
        {aiOpen ? (
          <aside className="col-ai">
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
              tab={tab}
              setTab={setTab}
              structure={structure}
              keyConfigured={keyConfigured}
              models={models}
              summary={summary}
              summaryJob={summaryJob}
              onMakeSummary={makeSummary}
              onCancelJob={cancelJob}
              messages={messages}
              streaming={streaming}
              pending={pending}
              clearPending={() => setPending((p) => ({ ...p, sel: null, region: null }))}
              clearQuote={() => setPending((p) => ({ ...p, quote: null }))}
              onSend={onSend}
              onStop={() => abortRef.current?.abort()}
              onClearChat={async () => {
                await send('DELETE', `/api/papers/${pid}/messages`)
                setMessages([])
                setMarks((ms) => ms.filter((m) => m.kind !== 'ask')) // 서버도 질문 표시를 함께 지운다
              }}
              focusMsg={focusMsg}
              usage={usage}
              onReanalyze={(latest) => reanalyze(false, latest)}
              latestLayout={settings?.layout}
              onClearTranslations={async () => {
                await send('DELETE', `/api/papers/${pid}/translations`)
                const t2 = await get<TransState>(`/api/papers/${pid}/translations`)
                setTrans(t2)
              }}
              reports={reports}
              onGoPage={(n) => pdfRef.current?.goToPage(n)}
              onDeleteReport={deleteReport}
              onReportPage={(n, note) => addReport({ page: n, bbox: [0, 0, 1, 1] }, note)}
              onCite={onCite}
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
              <div className="dock-find group find open">
                <IconSearch className="find-icon" />
                <input
                  ref={findRef}
                  value={findQ}
                  placeholder={t('rd.findCtrlF')}
                  aria-label={t('rd.find')}
                  onChange={(e) => {
                    setFindQ(e.target.value)
                    if (!e.target.value) clearFind()
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') runFind(e.shiftKey)
                    if (e.key === 'Escape') {
                      e.stopPropagation()
                      closeFind()
                    }
                  }}
                />
                {findStatus && findQ ? <span className="find-count">{findStatus.state === 'notfound' ? t('c.none') : `${findStatus.current}/${findStatus.total}`}</span> : null}
                <button className="dock-icon" onClick={() => runFind(true)} disabled={!findQ.trim()} aria-label={t('rd.findPrev')} title={t('rd.findPrev') + ' (Shift+Enter)'}>
                  <IconUp />
                </button>
                <button className="dock-icon" onClick={() => runFind(false)} disabled={!findQ.trim()} aria-label={t('rd.findNext')} title={t('rd.findNext') + ' (Enter)'}>
                  <IconDown />
                </button>
                <button className="dock-icon" onClick={closeFind} aria-label={t('rd.findClose')} title={t('rd.findClose') + ' (Esc)'}>
                  <IconClose />
                </button>
              </div>
            </div>
          </div>
          {/* 겹쳐 보기 옵션 막대: 늘 DOM에 있다(숨어 있어도 단축키 D·O가 단추를 누른다) */}
          <div className="r3-ob" id="r3-ob" ref={obRef} role="toolbar" aria-label={t('rd.obToolbar')} hidden>
            <button
              type="button"
              className={'dock-btn r3-tg o-side' + (dualOn ? ' on' : '')}
              data-sc="dual"
              aria-pressed={dualOn}
              aria-label={t('rd.dual')}
              onClick={() => {
                // 어느 보기에서든: 다른 보기에서 누르면 겹쳐 보기로 바꾸고 켠다
                if (viewRef.current === 'overlay') setDual(!dual)
                else {
                  setView('overlay')
                  setDual(true)
                }
              }}
              title={t('rd.dualTitle') + scHint('dual')}
            >
              <IconSide />
              <span>{t('rd.dual')}</span>
            </button>
            {/* 원문 보기 ↔ 다시 덮기: 두 이름을 한 칸에 겹쳐 두어 넓은 쪽 폭으로(바뀌어도 단추·막대가 안 움직임). 겹쳐 보기에서만 */}
            <button
              type="button"
              className={'dock-btn r3-tg o-peek' + (peekOn ? ' on peeking' : '') + (ov ? '' : ' is-off')}
              data-sc="peek"
              aria-pressed={peekOn}
              aria-label={peekOn ? t('rd.cover') : t('rd.peek')}
              aria-disabled={!ov}
              tabIndex={ov ? undefined : -1}
              onMouseDown={(e) => !ov && e.preventDefault()}
              onClick={() => viewRef.current === 'overlay' && setPeek((p) => !p)}
              title={
                ov
                  ? (peekOn ? t('rd.coverTitle') : t('rd.peekTitle')) + scHint('peek')
                  : t('rd.peekOff')
              }
            >
              <i className="r3-ic r3-ic-show">
                <IconPeekShow />
              </i>
              <i className="r3-ic r3-ic-cover">
                <IconPeekCover />
              </i>
              <span className="r3-swap">
                <span className="r3-sw-a">{t('rd.peek')}</span>
                <span className="r3-sw-b" aria-hidden="true">
                  {t('rd.cover')}
                </span>
              </span>
            </button>
            <span className="r3-sep" aria-hidden="true" />
            <button
              type="button"
              className={'dock-btn o-pdf' + (pdfReady ? ' on' : '')}
              aria-label={pdfLabel}
              disabled={!pdfReady && (!!exporting || !trCount.done)}
              onClick={IS_WEB && !isSample ? () => showDemoLocked(t('gd.pdfFeature')) : pdfReady ? sharePdf : exportPdf}
              title={pdfReady ? t('rd.pdfShareTitle') : t('rd.pdfSaveTitle')}
            >
              <IconExport />
              <span>{pdfLabel}</span>
            </button>
          </div>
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
        <FloatingBar anchor={selTool.anchor}>
          {selTool.sel.at?.rects?.length || selTool.sel.at?.ko?.length ? <HlDots last={hlColor} onPick={(c, kind) => highlight(selTool.sel, c, kind)} /> : null}
          {selTool.sel.at ? (
            <button data-sc="sel-memo" onMouseDown={(e) => e.preventDefault()} onClick={() => memoFromSel(selTool.sel)} title={t('rd.selMemoTitle') + scHint('sel-memo')}>
              {t('rd.memo')}
            </button>
          ) : null}
          {selTool.sel.at ? <span className="fb-sep" /> : null}
          {!fromTranslation(selTool.sel) && paper?.translatable !== false ? (
            <button data-sc="sel-translate" title={t('rd.selTranslateTitle') + scHint('sel-translate')} onMouseDown={(e) => e.preventDefault()} onClick={() => runAction('translate', { sel: selTool.sel })}>
              {t('rd.translate')}
            </button>
          ) : null}
          <button data-sc="sel-explain" title={t('rd.selExplainTitle') + scHint('sel-explain')} onMouseDown={(e) => e.preventDefault()} onClick={() => explainSel(selTool.sel)}>
            {t('rd.explain')}
          </button>
          <button
            data-sc="sel-ask"
            title={t('rd.selAskTitle') + scHint('sel-ask')}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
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
          >
            {t('rd.ask')}
          </button>
          <button
            className="sub"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              navigator.clipboard?.writeText(selTool.sel.text).then(() => flash(t('rd.copied')), () => {})
              setSelTool(null)
            }}
          >
            {t('c.copy')}
          </button>
        </FloatingBar>
      ) : null}

      {quoteTool ? (
        <FloatingBar anchor={quoteTool.anchor} width={150}>
          <button onMouseDown={(e) => e.preventDefault()} onClick={() => quoteAnswer(quoteTool)} title={t('rd.quoteAskTitle')}>
            {t('rd.ask')}
          </button>
          <button
            className="sub"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              navigator.clipboard?.writeText(quoteTool.quote.text).then(() => flash(t('rd.copied')), () => {})
              setQuoteTool(null)
            }}
          >
            {t('c.copy')}
          </button>
        </FloatingBar>
      ) : null}

      {askBox ? <AskBox key={askBox.sel.text + askBox.anchor.top} anchor={askBox.anchor} quote={askBox.label ?? askBox.sel.text} what={askBox.what} onSend={sendAskBox} onClose={() => setAskBox(null)} /> : null}

      {regionTool ? (
        <>
          <div
            className="region-mark"
            style={{ left: regionTool.anchor.left, top: regionTool.anchor.top, width: regionTool.anchor.width, height: regionTool.anchor.height }}
          />
          {reportNote !== null ? (
            <FloatingBar anchor={regionTool.anchor}>
              <input
                className="fb-input"
                autoFocus
                value={reportNote}
                maxLength={300}
                placeholder={t('rd.reportPlaceholder')}
                aria-label={t('rd.reportNote')}
                onChange={(e) => setReportNote(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    saveReport()
                  }
                }}
              />
              <button onClick={saveReport}>
                {t('rd.report')}
              </button>
              <button className="sub" onClick={() => setReportNote(null)}>
                {t('c.cancel')}
              </button>
            </FloatingBar>
          ) : (
          <FloatingBar anchor={regionTool.anchor}>
            <button
              onClick={() => {
                setRegionTool(null)
                setRegionMode(false)
                addToNote(drawnFigure(structure, regionTool.region), noteDraw && noteDraw.content === note?.content ? noteDraw.at : undefined)
              }}
              data-sc="tool-note"
              title={t('rd.regionNoteTitle') + scHint('tool-note')}
            >
              {t('rd.addToNote')}
            </button>
            <span className="fb-sep" />
            <button
              data-sc="tool-explain"
              title={t('rd.regionExplainTitle') + scHint('tool-explain')}
              onClick={() => {
                setRegionMode(false)
                runAction('region', { region: regionTool.region })
              }}
            >
              {t('rd.explainThis')}
            </button>
            <button
              data-sc="tool-ask"
              title={t('rd.regionAskTitle') + scHint('tool-ask')}
              onClick={() => {
                setPending((p) => ({ ...p, sel: null, region: regionTool.region }))
                setRegionTool(null)
                setRegionMode(false)
                setAiOpen(true)
                setTab('chat')
                setTimeout(() => chatInputRef.current?.focus(), 50)
              }}
            >
              {t('rd.ask')}
            </button>
            <span className="fb-sep" />
            {REPORTS ? <button data-sc="tool-report" title={t('rd.reportTitle') + scHint('tool-report')} onClick={() => setReportNote('')}>
              {t('rd.reportBtn')}
            </button> : null}
            <button className="sub" onClick={() => setRegionTool(null)}>
              {t('c.cancel')}
            </button>
          </FloatingBar>
          )}
        </>
      ) : null}

      {figTool ? (
        <>
          <div className="region-mark" style={{ left: figTool.box.left, top: figTool.box.top, width: figTool.box.width, height: figTool.box.height }} />
          <FloatingBar anchor={figTool.anchor} width={figTool.hit.type === 'eq' ? 230 : 330}>
            <button data-sc="tool-memo" onClick={() => figureMemo(figTool.hit)} title={t('rd.figMemoTitle')(figTool.hit.type) + scHint('tool-memo')}>
              {t('rd.memo')}
            </button>
            {figTool.hit.type !== 'eq' && structure ? (
              <button
                onClick={() => {
                  setFigTool(null)
                  addToNote(noteFigure(structure, figTool.hit))
                }}
                data-sc="tool-note"
                title={t('rd.figNoteTitle')(figTool.hit.type) + scHint('tool-note')}
              >
                {t('rd.addToNote')}
              </button>
            ) : null}
            <span className="fb-sep" />
            <button data-sc="tool-explain" onClick={() => figureExplain(figTool.hit)} title={(figTool.hit.type === 'eq' ? t('rd.eqExplainTitle') : t('rd.figExplainTitle')) + scHint('tool-explain')}>
              {t('rd.explain')}
            </button>
            <button data-sc="tool-ask" onClick={() => figureQuestion(figTool.hit, figTool.anchor)} title={(figTool.hit.type === 'eq' ? t('rd.eqAskTitle') : t('rd.figAskTitle')) + scHint('tool-ask')}>
              {t('rd.ask')}
            </button>
          </FloatingBar>
        </>
      ) : null}

      {markTool
        ? (() => {
            const m = marks.find((x) => x.id === markTool.id)
            if (!m) return null
            const ul = m.kind === 'ul'
            return (
              <FloatingBar anchor={markTool.anchor}>
                <span className="fb-dots" role="group" aria-label={t('rd.markColors')(ul)}>
                  {MARK_COLORS.map(([c, n]) => (
                    <button
                      key={c}
                      className={`${ul ? 'ul-dot' : 'hl-dot'} c-${c}${m.color === c ? ' on' : ''}`}
                      data-sc={`mark-${c}`}
                      title={t('rd.toColor')(n) + scHint(`mark-${c}`)}
                      aria-label={t('rd.toColor')(n)}
                      aria-pressed={m.color === c}
                      onClick={() => {
                        updateMark(m.id, { color: c })
                        if (m.kind === 'hl') setHlColor(c)
                        setMarkTool(null)
                      }}
                    />
                  ))}
                </span>
                <button data-sc="mark-memo" onClick={() => memoForMark(m)} title={t('rd.markMemoTitle')(ul) + scHint('mark-memo')}>
                  {t('rd.addMemo')}
                </button>
                <span className="fb-sep" />
                <button
                  className="sub"
                  data-sc="mark-copy"
                  title={t('c.copy') + scHint('mark-copy')}
                  onClick={() => {
                    navigator.clipboard?.writeText(m.quote).then(() => flash(t('rd.copied')), () => {})
                    setMarkTool(null)
                  }}
                >
                  {t('c.copy')}
                </button>
                <button className="sub" data-sc="mark-delete" title={t('c.delete') + scHint('mark-delete')} onClick={() => deleteMark(m.id)}>
                  {t('c.delete')}
                </button>
              </FloatingBar>
            )
          })()
        : null}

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

/** 번역 글에서 고른 것이면 '번역' 단추는 뺀다. 겹쳐 보기에서 고른 글은 출처가 늘 분명하지 않아 한국어 출력이면 한글 비율도 본다 */
function fromTranslation(sel: Selection) {
  return sel.source === 'translation' || !!sel.at?.ko?.length || (outLang() === 'ko' && mostlyKorean(sel.text))
}

function mostlyKorean(s: string) {
  const letters = s.replace(/[\s\d\p{P}\p{S}]/gu, '')
  if (!letters) return false
  const ko = (letters.match(/[\uAC00-\uD7A3\u3131-\u318E]/g) || []).length
  return ko / letters.length > 0.4
}

/** 고른 글 바로 아래에 뜨는 질문 상자. 원문 위 질문 카드(.pl-ask)와 같은 링크 미리보기 창 모양이고,
 *  보내면 닫히고 그 글 옆에 펼친 질문 카드가 붙어 답이 거기 쓰인다. Enter 보내기, Shift+Enter 줄 바꿈, Esc 닫기.
 *  바깥을 누르면 닫되, 쓰던 질문이 있으면 남긴다 */
function AskBox({ anchor, quote, what, onSend, onClose }: { anchor: DOMRect; quote: string; what?: string; onSend: (q: string) => boolean; onClose: () => void }) {
  const [q, setQ] = useState('')
  const boxRef = useRef<HTMLDivElement>(null)
  const qRef = useRef(q)
  qRef.current = q
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!boxRef.current?.contains(e.target as Node) && !qRef.current.trim()) onClose()
    }
    window.addEventListener('pointerdown', away, true)
    return () => window.removeEventListener('pointerdown', away, true)
  }, [onClose])
  const send = () => {
    const t = q.trim()
    if (t && onSend(t)) setQ('')
  }
  const w = Math.min(560, window.innerWidth - 16)
  const h = 230 // 대략의 높이(아래 자리가 모자라면 글 위로)
  const gap = isTouch() ? 30 : 8
  const left = Math.max(8, Math.min(window.innerWidth - w - 8, anchor.right - w / 2))
  const top = anchor.bottom + gap + h < window.innerHeight ? anchor.bottom + gap : Math.max(8, anchor.top - h - gap)
  const flat = quote.replace(/\s+/g, ' ').trim()
  return (
    <div ref={boxRef} className="pl-link-pop pl-ask-box" style={{ left, top, width: w }} role="dialog" aria-label={t('rd.askBoxAria')}>
      <div className="pl-link-pop-head">
        <span className="pl-ask-title" dangerouslySetInnerHTML={{ __html: QUESTION_SVG + t('rd.ask') }} />
        <button type="button" className="pl-ask-close" title={t('c.close') + ' (Esc)'} aria-label={t('c.close')} onClick={onClose}>
          <IconClose />
        </button>
      </div>
      <div className="pl-ask-quote" title={flat}>
        {flat.length > 160 ? flat.slice(0, 160) + '…' : flat}
      </div>
      <div className="pl-ask-more">
        <textarea
          className="pl-ask-input"
          rows={1}
          autoFocus
          value={q}
          placeholder={t('rd.askPlaceholder')(what)}
          aria-label={t('rd.question')}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              send()
            }
          }}
        />
        <button type="button" className="pl-ask-send" disabled={!q.trim()} onClick={send}>
          {t('c.send')}
        </button>
      </div>
    </div>
  )
}

/** 고른 글 막대의 형광펜 색 동그라미. 동그라미에 마우스를 잠시 올려 두면(손가락은 길게 누르면) 그 아래에 같은 색 '밑줄' 단추가 뜬다
 *  (밑줄 단추 4개를 막대에 늘 두니 막대가 너무 길다고 해서 숨겼다. 사용자 요청 2026-11-20) */
const PEEK_MS = 450
function HlDots({ last, onPick }: { last: MarkColor; onPick: (c: MarkColor, kind: PaintKind) => void }) {
  // up: 막대가 화면 아래 끝 가까이면 밑줄 단추를 동그라미 위에
  const [peek, setPeek] = useState<{ c: MarkColor; up: boolean } | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const hide = useRef<ReturnType<typeof setTimeout>>(undefined)
  const byTouch = useRef(false) // 길게 눌러 띄운 뒤 손을 떼면 오는 click은 형광펜으로 치지 않는다
  useEffect(
    () => () => {
      clearTimeout(timer.current)
      clearTimeout(hide.current)
    },
    [],
  )
  const show = (c: MarkColor, el: HTMLElement) => setPeek({ c, up: el.getBoundingClientRect().bottom + 48 > window.innerHeight })
  return (
    <span
      className="fb-dots"
      role="group"
      aria-label={t('rd.highlight')}
      onMouseLeave={() => {
        clearTimeout(timer.current)
        hide.current = setTimeout(() => setPeek(null), 350)
      }}
      onMouseEnter={() => clearTimeout(hide.current)}
    >
      {MARK_COLORS.map(([c, n]) => (
        <span key={c} className="hl-wrap">
          <button
            className={`hl-dot c-${c}${last === c ? ' last' : ''}`}
            title={t('rd.hlTitle')(n) + scHint(`sel-hl-${c}`)}
            aria-label={t('rd.hlAria')(n)}
            onMouseDown={(e) => e.preventDefault()}
            onMouseEnter={(e) => {
              const el = e.currentTarget
              clearTimeout(timer.current)
              if (peek) show(c, el) // 밑줄 단추가 떠 있으면 옆 색으로 옮길 때 바로 바꾼다
              else timer.current = setTimeout(() => show(c, el), PEEK_MS)
            }}
            onTouchStart={(e) => {
              const el = e.currentTarget
              byTouch.current = false
              clearTimeout(timer.current)
              timer.current = setTimeout(() => {
                byTouch.current = true
                show(c, el)
              }, 500)
            }}
            onTouchMove={() => clearTimeout(timer.current)}
            onTouchEnd={() => clearTimeout(timer.current)}
            onContextMenu={(e) => e.preventDefault()}
            onClick={() => {
              if (byTouch.current) {
                byTouch.current = false
                return
              }
              onPick(c, 'hl')
            }}
          />
          {peek?.c === c ? (
            <button
              className={`ul-peek c-${c}${peek.up ? ' up' : ''}`}
              title={t('rd.ulTitle')(n) + scHint(`sel-ul-${c}`)}
              aria-label={t('rd.ulAria')(n)}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => onPick(c, 'ul')}
            >
              {t('rd.underline')}
            </button>
          ) : null}
        </span>
      ))}
    </span>
  )
}

function FloatingBar({ anchor, children, width = 440 }: { anchor: DOMRect; children: React.ReactNode; width?: number }) {
  // 형광펜 색 동그라미와 '메모'가 붙어 막대가 넓어졌다(좁은 화면에서는 두 줄로 접힌다). 단추가 적은 막대는 width를 좁혀 고른 글 끝 가까이에
  const w = Math.min(width, window.innerWidth - 16)
  // 손가락으로 고를 때는 선택 손잡이와 iOS 선택 메뉴(보통 선택 위쪽)에 겹치지 않게 아래로 더 띄운다
  const gap = isTouch() ? 30 : 8
  const left = Math.max(8, Math.min(window.innerWidth - w - 8, anchor.right - w / 2))
  const below = anchor.bottom + gap + 44 < window.innerHeight
  const top = below ? anchor.bottom + gap : Math.max(8, anchor.top - 44 - gap)
  return (
    // data-anchor-top: 아래 막대와 겹치면 Reader가 고른 글 위로 올린다
    <div className="floatbar" style={{ left, top }} data-anchor-top={anchor.top} role="toolbar" aria-label={t('rd.floatbar')}>
      {children}
    </div>
  )
}
