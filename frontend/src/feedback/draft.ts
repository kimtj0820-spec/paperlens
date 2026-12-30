// 쓰던 글. 창을 닫거나 다른 화면에 가도 남게 부품 밖에 둔다. 보내는 중에 창을 닫아도 답이 여기로 와서 두 번 올라가지 않는다.
// 새로 고쳐도 남는 것은 글(제목·내용·종류·비공개·닉네임)뿐이다. 논문 발췌와 그림은 브라우저에 저장하지 않는다.
import { useSyncExternalStore, type ClipboardEvent, type DragEvent } from 'react'
import { get, send, upload } from '../shared/api'
import { outLang, t } from '../i18n'
import { pref, setPref } from '../shared/theme'
import type { FeedbackAttachment, FeedbackAutoMeta, FeedbackPost, FeedbackPrefill } from '../shared/types'
import { afterPost, blankDraft, errorText, extraPayload, guessCategory, isLate, postPayload, type FeedbackDraft } from './feedback'
import { MAX_SHOTS, prepareImage } from './image'

const KEY = 'pl.fbDraft'
const SAVED = ['title', 'description', 'category', 'picked', 'secret', 'alias'] as const

const load = (): FeedbackDraft => {
  try {
    return { ...blankDraft(), ...JSON.parse(pref(KEY, '{}')) }
  } catch {
    return blankDraft()
  }
}

let draft = load()
const empty = blankDraft()
const heard = new Set<() => void>()

export const getDraft = () => draft

export function setDraft(patch: Partial<FeedbackDraft>) {
  draft = { ...draft, ...patch }
  setPref(KEY, JSON.stringify(draft.posted ? { alias: draft.alias } : Object.fromEntries(SAVED.map((k) => [k, draft[k]]))))
  heard.forEach((f) => f())
}

export const useDraft = (): FeedbackDraft =>
  useSyncExternalStore(
    (f) => (heard.add(f), () => void heard.delete(f)),
    getDraft,
    () => empty,
  )

/** 다 썼다: 닉네임과 쓰던 댓글만 남긴다 */
export function clearDraft() {
  draft.shots.forEach((s) => URL.revokeObjectURL(s.url))
  setDraft({ ...blankDraft(), alias: draft.alias, comments: draft.comments })
}

/** 앱에서 창을 열 때. 문단을 들고 왔으면 그 문단으로 바꾸고(체크는 다시 받는다), 아니면 쓰던 글이 없을 때만 지금 화면을 적어 둔다 */
export function beginDraft(p: FeedbackPrefill) {
  if (draft.busy) return
  if (!p.segId && (draft.title.trim() || draft.posted)) return
  if (p.segId && p.segId === draft.segId && p.paperId === draft.paperId) return
  if (draft.posted) clearDraft()
  setDraft({
    paperId: p.paperId || '',
    viewMode: p.viewMode || '',
    segId: p.segId || '',
    segmentKind: p.segmentKind || '',
    llmModel: p.llmModel || '',
    page: p.page ?? null,
    sourceText: p.sourceText || '',
    modelOutput: p.modelOutput || '',
    userCorrection: '',
    layout: null,
    excerpt: false,
    featureType: p.segId ? 'translate_full' : '',
    category: draft.picked ? draft.category : p.segId ? 'translation_ai' : draft.title.trim() ? guessCategory(draft.title) : '',
  })
}

/** 앱: 함께 갈 정보를 받아 온다. 문단을 들고 왔으면 그 쪽의 칸 좌표도(발췌를 체크할 때만 보낸다) */
export async function loadContext(): Promise<FeedbackAutoMeta> {
  const { paperId, segId, viewMode, featureType } = draft
  const qs = new URLSearchParams()
  if (paperId) qs.set('paper_id', paperId)
  if (segId) qs.set('seg_id', segId)
  if (viewMode) qs.set('view_mode', viewMode)
  if (featureType) qs.set('feature_type', featureType)
  const r = await get<{ autoMeta: FeedbackAutoMeta; excerptCandidate: { layout_payload: FeedbackDraft['layout'] } }>(`/api/feedback/context?${qs}`)
  if (segId && draft.segId === segId && draft.paperId === paperId) setDraft({ layout: r.excerptCandidate.layout_payload })
  return r.autoMeta
}

/** 사진을 붙인다. 못 붙인 까닭은 shotErr에 */
export async function addShots(files: File[]) {
  setDraft({ shotErr: '' })
  for (const f of files) {
    if (draft.shots.length + draft.shotsSent >= MAX_SHOTS) return setDraft({ shotErr: t('fb.shots.max')(MAX_SHOTS) })
    try {
      const shot = await prepareImage(f)
      setDraft({ shots: [...draft.shots, shot] })
    } catch {
      setDraft({ shotErr: t('fb.shots.bad') })
    }
  }
}

/** 게시판을 감싼 칸에 단다: 그림을 붙여 넣거나 끌어다 놓으면 쓰는 글에 붙는다. 아래 목록(댓글 쓰는 칸)에 넣은 것은 받지 않는다 */
const takeShots = (e: ClipboardEvent | DragEvent, data: DataTransfer) => {
  const files = [...data.files]
  if (!files.length) return
  e.preventDefault() // 놓은 그림을 브라우저가 열어 쓰던 창을 덮지 않게
  if (!draft.busy && !(e.target as Element).closest('.fb-list')) void addShots(files)
}
export const shotInput = {
  // 글과 함께 복사한 것(워드·엑셀)은 글로 붙는다
  onPaste: (e: ClipboardEvent) => e.clipboardData.types.includes('text/plain') || takeShots(e, e.clipboardData),
  onDrop: (e: DragEvent) => takeShots(e, e.dataTransfer),
  onDragOver: (e: DragEvent) => {
    if (e.dataTransfer.types.includes('Files')) e.preventDefault()
  },
}

/** 고른 사진을 하나씩 올린다. 이미 올린 것은 다시 올리지 않는다 */
async function sendShots() {
  for (const s of draft.shots) {
    if (s.sent) continue
    const fd = new FormData()
    fd.append('file', s.blob, 'screenshot')
    fd.append('width', String(s.width))
    fd.append('height', String(s.height))
    const { attachment } = await upload<{ attachment: FeedbackAttachment }>('/api/feedback/attachments', fd)
    setDraft({ shots: draft.shots.map((x) => (x.url === s.url ? { ...x, sent: attachment } : x)) })
  }
}

/** 하루가 지나 서버가 치운 사진일 수 있다: 다음에는 다시 올린다 */
const unsent = (e: unknown) => ((e as { code?: string }).code === 'feedback_invalid' ? { shots: draft.shots.map((s) => ({ ...s, sent: undefined })) } : {})

export const viewport = () => (window.innerWidth <= 700 ? 'mobile' : 'desktop')

/** 올린 글을 돌려준다. 못 올리면 null이고 쓰던 글은 그대로 남는다 */
export async function submitPost(): Promise<FeedbackPost | null> {
  if (draft.busy || draft.title.trim().length < 2) return null
  setDraft({ busy: true, error: '', shotErr: '' })
  let posting = false
  try {
    await sendShots()
    posting = true
    const { post } = await send<{ post: FeedbackPost }>('POST', '/api/feedback/posts', postPayload(draft, viewport(), outLang()))
    draft.shots.forEach((s) => URL.revokeObjectURL(s.url))
    setDraft(afterPost(draft, post))
    return post
  } catch (e) {
    setDraft({ busy: false, error: posting && isLate(e) ? t('fb.err.late') : `${t('fb.notSent')} ${errorText(e)}`, ...unsent(e) })
    return null
  }
}

/** 올린 글에 보탠다. 실패해도 고른 사진은 남는다 */
export async function submitExtra(): Promise<FeedbackPost | null> {
  const { posted } = draft
  if (draft.busy || !posted || !extraPayload(draft)) return null
  setDraft({ busy: true, error: '', shotErr: '' })
  try {
    await sendShots()
    const { post } = await send<{ post: FeedbackPost }>('POST', `/api/feedback/posts/${posted.id}/extra`, extraPayload(draft))
    clearDraft()
    return post
  } catch (e) {
    setDraft({ busy: false, error: `${t('fb.notSent')} ${errorText(e)}`, ...unsent(e) })
    return null
  }
}
