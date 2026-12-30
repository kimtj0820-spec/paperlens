// 원문 칸(PdfPane)이 밖에 내주는 함수들(PdfHandle)과 받는 값(Props)의 형식
import type { AnswerQuote } from '../answerquote'
import type { BackSpot, BackTo } from '../backspot'
import type { PdfLink, PreviewContent, PreviewTarget } from '../linkpreview'
import type { TourCandidate } from '../tourtarget'
import type { XrefIndex, XrefType } from '../xref'
import type { SegLookup } from '../../shared/markdown'
import type { Mark, Message, Region, Selection, Structure, Translation } from '../../shared/types'
import type { FigureHit } from './figmenu'
import type { OverlayFont } from './overlay'
import type { ExportPage } from './pdfexport'

export type PdfHandle = {
  goToPage: (page: number) => void
  goToSeg: (seg: string) => void
  /** '읽던 곳으로'의 자리를 고르려고 잰 화면 위치: 옮겨 간 곳(근거 문장이 있으면 그 문장), 그 둘레 쪽의 글·그림 블록, 보이는 칸 */
  backSpot: (to: BackTo) => BackSpot | null
  zoomIn: () => void
  zoomOut: () => void
  setScale: (v: string) => void
  find: (query: string, opts?: { again?: boolean; previous?: boolean }) => void
  clearFind: () => void
  /** 다른 칸과 같은 자리로 옮긴다(원문 나란히 보기). 이렇게 옮긴 스크롤은 다시 보고하지 않는다. */
  syncTo: (page: number, offset: number, x?: number) => void
  /** 쪽의 한 지점(y pt)이 화면 위쪽에 오도록 옮기고, 문단을 잠깐 표시한다(그림·표·식으로 이동). x(pt)가 화면 밖이면 옆으로도 옮긴다 */
  goToPoint: (page: number, y: number, flashSeg?: string, x?: number) => void
  /** 예전 위치(쪽·쪽 안 비율, 가로 스크롤 비율)로 돌아간다 */
  goToView: (page: number, offset: number, x?: number) => void
  /** 지금 보고 있는 자리(goToView로 되돌아올 때 쓴다) */
  getView: () => { page: number; offset: number; x: number } | null
  /** 겹쳐 보기를 PDF로 내보낼 자리(상자·글자·수식 그림)를 모든 쪽에서 모은다 */
  collectPdf: (onProgress?: (done: number, total: number) => void) => Promise<ExportPage[]>
  /** 메모를 고치는 칸을 연다(새로 붙였을 때) */
  editMemo: (id: number) => void
  /** 고치는 중인 메모의 글 칸을 다른 창·기기에서 고친 글로 바꾼다(평소에는 칸의 글을 건드리지 않는다: 커서와 한글 조합이 깨진다) */
  setMemoText: (id: number, note: string) => void
  /** 링크 미리보기 내용(번역 칸의 링크도 이 PDF에서 그린다) */
  preview: (t: PreviewTarget, signal: AbortSignal) => Promise<PreviewContent | null>
  /** 문단의 근거 문장(quote가 든 문장)을 잠깐 칠한다. 못 찾으면 문단 전체를 */
  flashQuote: (seg: string, quote: string) => void
  /** 근거를 가려 잠깐 물음표·전구로 줄여 둔 카드들을 펼친다(읽던 스크롤 그대로) */
  showCards: (ids: number[]) => void
  /** 빠른 안내가 가리킬 문장의 화면 자리: 후보(tourCandidates) 중 화면에 다 보이는 첫 것, 없으면 화면에 보이는 첫 본문 문단의 첫 문장.
   *  겹쳐 보기면 번역 상자 글, 아니면 원문 글자 층에서 잰다. 아직 그려지지 않았거나 못 찾으면 null */
  tourTarget: (cands: TourCandidate[]) => DOMRect | null
  /** 빠른 안내의 첫 후보(초록, 없으면 서론) 문장이 화면에 다 보이지 않으면 그 문단으로 바로 옮긴다. 옮겼으면 true */
  tourReveal: (c: TourCandidate) => boolean
}

export type Props = {
  pdfUrl: string
  structure: Structure | null
  initial?: { page: number; offset: number; scale: string } | null
  hoverSeg: string | null
  /** 대조 화면에서 마우스를 올린 번역 문장과 짝인 원문 문장(들): 원문 글자 층에서 칠한다 */
  hoverSent?: { seg: string; src: string } | null
  activeSeg: string | null
  regionMode: boolean
  /** 겹쳐 보기: 번역을 원문 자리에 그린다 */
  overlay: boolean
  translations: Record<string, Translation>
  overlayFont: OverlayFont
  /** 겹쳐 보기 중 잠깐 원문 보기 */
  peek?: boolean
  /** 겹쳐 보기에서 '원문'으로 바꿔 둔 문단(논문마다 기억한다) */
  revealed?: string[]
  onRevealed?: (segs: string[]) => void
  /** 다른 칸을 따라가는 칸(원문 나란히 보기의 왼쪽): 사용자가 이 칸을 직접 움직일 때만 위치를 보고한다 */
  follower?: boolean
  /** 번역 상자 속 상호 참조(Fig. 3, Eq. (5) …) */
  xrefs?: XrefIndex | null
  onXref?: (type: XrefType, key: string, fromSeg: string | null, from?: 'pdf' | 'text') => void
  /** PDF에 들어 있는 논문 안 링크를 눌렀을 때 */
  onLink?: (link: PdfLink, fromSeg: string | null) => void
  /** 형광펜·포스트잇 메모(따라가는 칸에는 원문에 칠한 형광펜만 그린다) */
  marks?: Mark[]
  /** 메모 붙이기: 쪽을 누르면 그 자리(쪽 비율)에 새 메모 */
  memoMode?: boolean
  onPlaceMemo?: (page: number, x: number, y: number) => void
  /** 칠한 형광펜을 눌렀을 때(색 바꾸기·지우기 막대를 띄운다) */
  onMarkClick?: (id: number, anchor: DOMRect) => void
  /** 메모 내용·색·접기를 바꾸거나 끌어 옮겼을 때 */
  onMemoChange?: (id: number, fields: Partial<Mark>) => void
  /** 메모 고치기를 마쳤을 때(비었으면 지운다) */
  onMemoDone?: (id: number) => void
  onMemoDelete?: (id: number) => void
  /** 질문 표시를 눌렀을 때(그 질문의 대화 번호) */
  onAskOpen?: (msg: number) => void
  /** 원문에서 고른 글의 표시(형광펜·밑줄·메모·질문)가 번역 상자에 덮였는데 짝인 번역 글(koPair)을 모를 때: 찾아서 marks를 고쳐 준다
   *  (같은 표시·같은 번역 글은 부른 쪽이 한 번만 묻는다) */
  onKoPair?: (id: number) => void
  /** 번역 글에서 고른 표시가 원문으로 보이는데 짝인 원문 자리(enPair)를 모를 때(한 번만 묻는 것은 부른 쪽이) */
  onEnPair?: (id: number) => void
  /** 질문 카드에서 이어 묻기(보냈으면 true). historyIds는 그 카드 대화의 질문 번호들 */
  /** quote: 카드의 답에서 골라 인용한 글(있으면) */
  onAskMore?: (mark: Mark, question: string, historyIds: number[], quote?: AnswerQuote | null) => boolean
  /** 이 논문의 AI 대화(질문 표시를 펼치면 그 자리의 질문과 답을 대화로 보인다) */
  messages?: Message[]
  /** 질문 카드 답의 근거 칩: 문단 → 쪽·글 */
  segLookup?: SegLookup
  /** 카드의 근거 칩을 눌렀을 때. covered는 근거를 가려 잠깐 줄인 카드들('읽던 곳으로'에서 showCards로 되돌린다) */
  onCite?: (seg: string, quote: string | undefined, covered: number[]) => void
  onSelectText: (sel: Selection | null, anchor: DOMRect | null) => void
  onRegion: (r: Region, anchor: DOMRect) => void
  /** 그림·표를 눌렀을 때(메모·쉽게 설명·질문 막대). anchor는 누른 자리, box는 그 그림·표 영역(화면 좌표) */
  onFigure?: (hit: FigureHit, anchor: DOMRect, box: DOMRect) => void
  /** 문단을 눌렀을 때. 문단이 없는 빈 곳을 누르면 null(문단 표시를 지운다) */
  onClickSeg: (seg: string | null) => void
  onView: (v: { page: number; offset: number; scale: string; topSeg: string | null; x: number }) => void
  onPages: (n: number) => void
  onScale: (scale: number, preset: string) => void
  onFindStatus: (s: { current: number; total: number; state: string }) => void
  onError: (msg: string) => void
}
