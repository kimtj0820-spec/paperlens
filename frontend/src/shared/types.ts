export type Job = {
  id: string
  kind: 'analyze' | 'translate' | 'summary' | 'vision' | string
  paperId: string
  title: string
  status: 'running' | 'done' | 'error' | 'cancelled'
  done: number
  total: number
  message: string
  partial: any
  result: any
  error: string | null
  usage: Usage
}

export type Usage = { input: number; output: number; cacheWrite: number; cacheRead: number; costUsd: number }

export type Paper = {
  id: string
  title: string
  filename: string
  pages: number
  sizeBytes: number
  status: 'analyzing' | 'ready' | 'error'
  error: string | null
  addedAt: number
  openedAt: number
  position: Position | null
  translatedSegments?: number
  translatableSegments?: number
  /** 원문 언어(서버가 글자 비율로 정함)와 지금 AI 출력 언어. 둘이 같으면 translatable이 거짓: 번역 기능을 숨긴다 */
  sourceLang?: string
  outputLang?: string
  translatable?: boolean
  hasSummary?: boolean
  /** 서재 목록에서 제목 밑에 보이는 키워드: 논문에 적힌 것(paper), 없으면 요약의 '핵심 용어'(summary) */
  keywords?: string[]
  keywordsFrom?: 'paper' | 'summary' | null
  questions?: number
  jobs?: Job[]
  /** 글자가 없거나 부정확한 PDF(스캔·글꼴 깨짐·옛 OCR 글자)의 Vision LLM 모드 상태. 정상 논문에는 없다.
   *  ask 물어볼 것, declined '나중에', partial 일부만 읽음(또는 아직 적용 안 함), done 다 됨, few 불량 쪽이 적어 분석 정보 탭의 단추만 */
  vision?: 'ask' | 'declined' | 'partial' | 'done' | 'few'
  /** 든 폴더들(폴더 차례, 비었으면 '폴더 없음') */
  folderIds: number[]
  /** 꼭 읽을 논문(별표). 서버: 읽음으로 하면 지워지고, 읽은 논문에 달면 안 읽음으로 돌아간다 */
  mustRead: boolean
  /** 서재에서 사용자가 고르는 읽음 상태 */
  readState?: ReadState
  /** 서재 줄의 핵심 방법 이름(AI가 지음). null은 아직 안 물음, ''은 뚜렷한 이름 없음 */
  method?: string | null
  /** 서재 줄에 방법 이름과 함께 보이는, AI가 고른 중요한 키워드 0~2개. null은 아직 안 물음 */
  topKeywords?: string[] | null
  /** 제목 아래의 저자·출판 연도(AI가 1쪽에서 뽑음). null은 아직 안 물음, ''은 못 찾음 */
  authors?: string | null
  year?: string | null
  /** 학술지 이름(서버가 PDF에서 AI 없이 찾음, 서재 검색에 씀). null은 아직 안 찾음, ''은 못 찾음 */
  journal?: string | null
  /** 논문에 함께 적힌 학술지 약어(예: Int. J. Numer. Meth. Engng). null은 아직 안 찾음, ''은 없음 */
  journalAbbr?: string | null
}

export type ReadState = 'unread' | 'reading' | 'read'

/** GET /api/papers/{id}/vision. pages: 불량 쪽, done: 다 읽은 쪽 수, failed: 끝내 못 읽은 조각 수, estimate: 남은 쪽의 어림(번역 뺌) */
export type VisionStatus = {
  state: 'none' | NonNullable<Paper['vision']>
  pages: number[]
  why: Record<string, string>
  done: number
  failed: number
  estimate: { calls: number; minutes: number; tokens: number }
  job: Job | null
}

/** 서재 폴더(사용자가 정한 차례 position). 논문 하나는 여러 폴더에 들 수 있다. */
/** 서재 폴더. parentId: 든 폴더(null은 맨 위), path: '부모 / 자식' 이름(서버가 지음) */
export type Folder = { id: number; name: string; createdAt: number; position: number; parentId: number | null; path: string }

export type Position = { page: number; offset: number; scale: string; view: ViewMode; seg?: string; orig?: string[] }
export type ViewMode = 'pdf' | 'overlay' | 'split' | 'text'

export type PageInfo = { w: number; h: number; rotation: number; chars: number; scanned: boolean; empty: boolean; garbled: boolean; restored?: boolean }
/** 겹쳐 보기용 블록 정보(분석기 7판부터). fs 글자 크기, nl 줄 수, lp 줄 간격, al 정렬, ind 첫 줄 들여쓰기, b 굵게, c 글자 색, tb 실제 글자 영역, bl 첫 줄 기준선(17판부터) */
export type BlockLayout = { fs: number; nl?: number; lp?: number; al?: 'j' | 'l' | 'c' | 'r'; ind?: number; b?: number; c?: string; tb?: [number, number, number, number]; bl?: number; holes?: [number, number, number, number][]; ex?: [number, number, number, number][] }
export type Block = { id: string; page: number; bbox: [number, number, number, number]; kind: string; seg: string | null; lay?: BlockLayout }
export type Segment = {
  id: string
  kind: string
  level: number
  page: number
  blocks: string[]
  text: string
  plain: string
  translatable: boolean
  table_md?: string
  /** 글 속 수식(<m>) 조각마다 원문 위치 [쪽, x0, y0, x1, y1, 기준선, 글자 크기, 묶음 번호] (분석기 8판부터) */
  mb?: (number[] | null)[]
  /** 수식 표시 밖의 □(글자 정보가 없는 기호)마다 원문 위치(형식은 mb와 같음, 묶음 번호 없음) */
  ub?: (number[] | null)[]
  /** 수식이 든 낱말마다 원문 위치 [쪽, x0, y0, x1, y1, 기준선, 글자 크기, 열쇠(빈칸 뺀 글)] (분석기 14판부터) */
  mw?: [number, number, number, number, number, number, number, string][]
}
export type TocEntry = { title: string; page: number; level: number; seg: string | null }
/** detail: 쪽마다 까닭(check_pages: 분석이 이상할 수 있는 쪽) */
export type Warning = { code: string; level: 'info' | 'warn' | 'error'; message: string; pages?: number[]; detail?: Record<string, string> }
export type Structure = {
  version: number
  layoutVersion?: number
  /** 내 레이아웃 모델로 분석했을 때만(없으면 예전 모델 PyMuPDF Layout) */
  layout?: { engine: string; model: string }
  pageCount: number
  pages: PageInfo[]
  blocks: Block[]
  segments: Segment[]
  toc: TocEntry[]
  title: string
  warnings: Warning[]
  stats: { bodySize: number; kinds: Record<string, number>; translatableChars: number; translatableSegments: number; seconds: number }
}

export type Translation = { ko: string; model: string; at: number; stale: boolean }

export type Citation = { n: number; seg: string; page: number; quote: string }

export type Message = {
  id: number
  role: 'user' | 'assistant'
  action: 'ask' | 'explain' | 'translate' | 'region'
  content: string
  payload: any
  createdAt: number
  streaming?: boolean
  status?: string
}

/** 여러 논문 대화의 논문. n은 대화 안의 번호(근거 표시 [[P2:s12]]의 2), missing은 서재에서 지운 논문, removed는 대화에서 뺀 논문 */
export type ChatPaper = { n: number; id: string; title: string; removed: boolean; missing: boolean; status: string | null }
export type Chat = { id: number; title: string; titleAuto: boolean; folderId: number | null; createdAt: number; updatedAt: number; papers: ChatPaper[]; questions: number }
/** 답을 만들 때 논문마다 넣은 자료: 요약이 있었는지, 본문을 전부(full)·일부(partial)·안(none) 넣었는지 */
export type ChatContext = { n: number; summary: boolean; text: 'full' | 'partial' | 'none' }
export type ChatMessage = {
  id: number
  role: 'user' | 'assistant'
  content: string
  /** 답: model, usage, context(ChatContext[]), cites({"2:s12": [쪽, 문단 앞부분]}), error, stopped */
  payload: any
  createdAt: number
  streaming?: boolean
  status?: string
}
/** 관련 논문(서재 안) */
export type RelatedPaper = { id: string; title: string; score: number; shared: string[] }
/** 관련 논문(바깥 검색, OpenAlex) */
export type FoundPaper = { title: string; authors: string; year: number | null; venue: string; cited: number; abstract: string; url: string; pdf: string; inLibrary: string | null }

export type Summary = {
  markdown: string
  citations: Citation[]
  model: string
  createdAt: number
  usage?: Usage
}

export type Engine = 'claude_code' | 'api'

export type Settings = {
  engine: Engine
  claudeCode: { path: string }
  models: Record<string, string>
  effort: Record<string, string>
  translation: { batchChars: number; concurrency: number }
  prices: Record<string, { input: number; output: number; cacheRead: number }>
  /** 화면 언어('' = 아직 안 정함) */
  uiLanguage: string
  /** AI 출력 언어('auto' = 화면 언어와 같게) */
  outputLanguage: string
  /** 새 버전 자동 확인 */
  updateCheck: boolean
}

/** GET /api/update: 새 릴리스가 있는지. kind 'setup'이면 url에서 설치 파일을 바로 받고, 'page'면 릴리스 페이지다. notes는 바뀐 점이 적힌 릴리스 페이지 주소 */
export type UpdateInfo = {
  enabled: boolean
  current: string
  latest: string | null
  newer: boolean
  url: string | null
  notes: string | null
  kind: 'setup' | 'page'
  /** 윈도우 설치판이 앱 안에서 받아 설치할 수 있다 */
  canInstall: boolean
}

/** GET·POST /api/update/install: 앱 안에서 업데이트하는 진행. done·total은 바이트 */
export type InstallStatus = {
  state: 'idle' | 'downloading' | 'installing' | 'error'
  done: number
  total: number
  error: string | null
}

export type ClaudeCodeStatus = {
  installed: boolean
  path: string | null
  version: string | null
  loggedIn: boolean
  authMethod: string | null
  subscription: boolean
  error: string | null
  envApiKeyIgnored: boolean
  subscriptionType?: string | null
}

export type RateWindow = { utilization: number | null; resetsAt: number | null } | null
/** Claude Code가 마지막으로 알려 준 구독 한도 상태 */
export type RateLimit = {
  status: string | null
  type: string | null
  resetsAt: number | null
  fiveHour: RateWindow
  sevenDay: RateWindow
  usingOverage: boolean
  overageOff: boolean
  checkedAt: number
}

export type EngineStatus = { engine: Engine; ready: boolean; claudeCode?: ClaudeCodeStatus; key?: SettingsView['key']; rateLimit?: RateLimit | null }

export type SettingsView = {
  settings: Settings
  /** 'auto'를 푼 지금 AI 출력 언어 */
  outputLang?: string
  engineStatus: EngineStatus
  engineDefaults: Record<Engine, { models: Record<string, string>; effort: Record<string, string> }>
  key: { configured: boolean; source: 'env' | 'local' | null; storage: 'dpapi' | 'file'; storedKeyExists: boolean; envName: string }
  dataDir: string
  dataBytes: number
  platform: string
  version: string
  /** 윈도우 설치 파일로 깐 것(start.bat·.venv가 없다) */
  installed: boolean
  /** 새 논문을 분석할 레이아웃 모델(engine 'own'이면 model·ready가 있다) */
  layout?: { engine: string; model?: string; ready?: boolean }
}

/** 형광펜·밑줄·포스트잇 메모의 색 */
export type MarkColor = 'yellow' | 'green' | 'blue' | 'pink'
/** 번역 글에 칠한 조각: 문단, 칠한 글(빈칸 뺌), 바로 앞 글(같은 글이 여러 번 나올 때 어느 것인지 가린다) */
export type KoPart = { seg: string; q: string; pre: string }
/** 형광펜(hl)·밑줄(ul, 형광펜과 같고 칠하는 모양만 글자 아래 줄)·포스트잇 메모(memo). 자리는 쪽 크기에 대한 비율(0~1). 형광펜은 원문 PDF의 네모(rects) 또는 번역 글 조각(ko).
 *  글을 골라 붙인 메모도 그 글의 rects 또는 ko를 가진다(원문 칸에서 메모와 그 글을 점선으로 잇는다).
 *  질문 표시(ask): 글을 골라 한 질문을 원문 위에 메모처럼 보인다(note는 질문, 비었으면 쉽게 설명(전구). msg는 그 질문의 대화 번호) */
export type Mark = {
  id: number
  kind: 'hl' | 'ul' | 'memo' | 'ask'
  msg?: number
  color: MarkColor
  page: number
  x: number
  y: number
  /** 가까운 문단(번역 칸에서 메모를 보일 자리, 번역 보기에서 옮겨 갈 자리) */
  seg: string | null
  /** [쪽, x0, y0, x1, y1] */
  rects?: number[][]
  ko?: KoPart[]
  /** ko를 칠한 번역 글의 언어(지금 출력 언어의 번역에만 칠한다) */
  lang?: string
  /** 원문에서 고른 글(rects)과 뜻이 같은 번역 글(AI가 찾아 둔다): 그 문단의 번역이 보이면(겹쳐 보기로 덮음, 번역 칸) 형광펜·밑줄을 여기에 칠한다 */
  koPair?: KoPart[]
  /** koPair를 찾은 번역의 언어(지금 출력 언어와 다르면 다시 찾는다) */
  koPairLang?: string
  /** 번역 글에서 고른 글(ko)과 뜻이 같은 원문의 글자 자리(rects와 같은 꼴, AI가 찾아 둔다): 원문으로 보면 여기에 칠한다. []는 못 찾음 */
  enPair?: number[][]
  folded?: boolean
  quote: string
  note: string
  createdAt: number
  updatedAt: number
}
/** by: 이 저장본을 쓴 저장 전 글의 이름(note.ts. 서버를 다시 켜면 모른다) */
export type PaperNote = { content: string; updatedAt: number | null; by?: string | null }
/** 노트에 넣은 그림·표: 이름('Fig. 3'), 쪽, 영역(쪽 비율). 문단 번호는 다시 분석하면 바뀌므로 쓰지 않는다.
 *  exact: 손으로 그린 영역이라 넓히지 않고 그대로 자른다 */
export type NoteFig = { label: string; page: number; bbox: [number, number, number, number]; exact?: true }

/** 원문 선택(텍스트 또는 영역) */
export type Selection = {
  text: string
  page: number
  segIds: string[]
  source: 'pdf' | 'translation'
  /** 형광펜·메모를 붙일 자리: 원문 PDF에서 고른 글의 네모(rects) 또는 번역 글 조각(ko), 그리고 고른 글 끝(메모 자리, 쪽 비율) */
  at?: { rects?: number[][]; ko?: KoPart[]; page: number; x: number; y: number }
}
export type Region = { page: number; bbox: [number, number, number, number] }
/** 레이아웃이 이상한 곳 신고(영역 막대의 '이상해요'). bbox는 쪽 비율, engine·model은 그때의 분석 */
export type Report = { id: number; page: number; bbox: [number, number, number, number]; note: string; engine: string | null; model: string | null; created: number }

export type FeedbackCategory = 'bug' | 'translation_ai' | 'layout' | 'feature'
export type FeedbackStatus = 'new' | 'triaged' | 'in_progress' | 'resolved' | 'wont_fix' | 'duplicate'
export type FeedbackVisibility = 'public' | 'private'
export type FeedbackSeverity = 'critical' | 'normal' | 'minor'

export type FeedbackAutoMeta = {
  app_version?: string | null
  build_id?: string | null
  ai_engine?: string | null
  llm_model?: string | null
  llm_effort?: string | null
  prompt_version?: string | null
  analysis_version?: number | null
  layout_engine?: string | null
  layout_model?: string | null
  os_platform?: string | null
  source_lang?: string
  target_lang?: string
  feature_type?: string | null
  view_mode?: ViewMode | null
  segment_kind?: string | null
  viewport?: string | null
  paper_hash?: string | null
}

export type FeedbackAttachment = {
  path: string
  mime: string
  size?: number
  width?: number | null
  height?: number | null
  signed_url?: string | null
}

export type FeedbackPrivatePayload = {
  source_text?: string | null
  model_output?: string | null
  user_correction?: string | null
  context_before?: string | null
  layout_payload?: Record<string, any> | null
  diagnostics?: Record<string, any> | null
  attachments?: FeedbackAttachment[]
}

export type FeedbackPost = {
  id: string
  category: FeedbackCategory
  status: FeedbackStatus
  visibility: FeedbackVisibility
  title: string
  description: string
  author_alias: string
  feature_type?: string | null
  view_mode?: ViewMode | null
  severity?: FeedbackSeverity | null
  source_lang: string
  target_lang: string
  issue_tags: string[]
  segment_kind?: string | null
  llm_model?: string | null
  llm_effort?: string | null
  prompt_version?: string | null
  layout_engine?: string | null
  layout_model?: string | null
  has_private_data: boolean
  consent_training: boolean
  upvote_count: number
  comment_count: number
  is_mine?: boolean
  voted?: boolean
  // 쓴 사람과 관리자에게만 온다
  app_version?: string | null
  ai_engine?: string | null
  analysis_version?: number | null
  os_platform?: string | null
  viewport?: string | null
  /** 관리자에게만 온다 */
  hidden?: boolean
  created_at: string
  updated_at: string
}

export type FeedbackComment = {
  id: string
  author_alias: string
  is_admin: boolean
  body: string
  created_at: string
  is_mine?: boolean
}

export type FeedbackConfig = {
  configured: boolean
  alias: string
  context: FeedbackAutoMeta
  adminEnabled: boolean
}

/** 읽기 화면 등에서 피드백 창을 열 때 넘기는 것 */
export type FeedbackPrefill = {
  viewMode?: ViewMode
  paperId?: string
  segId?: string
  segmentKind?: string
  page?: number
  sourceText?: string
  modelOutput?: string
  llmModel?: string
}
