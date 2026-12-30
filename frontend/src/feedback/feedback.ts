// 피드백 게시판의 순수 로직: 종류 짐작, 비슷한 글, 보낼 것 조립(발췌와 그림은 직접 고른 것만), 오류 글.
// DOM·React 없이 써서 node 시험(tests/feedback.test.ts)으로 본다.
import { t } from '../i18n'
import { ApiError } from '../shared/api'
import type { FeedbackAttachment, FeedbackAutoMeta, FeedbackCategory, FeedbackPost, FeedbackPrivatePayload, FeedbackSeverity, FeedbackStatus, ViewMode } from '../shared/types'

// 아래 목록은 서버에 저장되는 id다. 화면 이름은 그릴 때 사전(i18n/*/feedback.ts)에서 읽는다
export const CATEGORIES: FeedbackCategory[] = ['bug', 'translation_ai', 'layout', 'feature']
export const STATUSES: FeedbackStatus[] = ['new', 'triaged', 'in_progress', 'resolved', 'wont_fix', 'duplicate']
export const SEVERITIES: FeedbackSeverity[] = ['critical', 'normal', 'minor']
export const FEATURES = [
  'translate_full',
  'translate_overlay',
  'translate_selection',
  'summary',
  'qa_single',
  'multichat',
  'pdf_export',
  'library_search',
  'marks_notes',
  'chrome_ext',
  'mobile_remote',
  'install_setup',
  'other',
]
export const ISSUE_TAGS: Partial<Record<FeedbackCategory, string[]>> = {
  translation_ai: ['mistranslation', 'terminology', 'term_inconsistent', 'unnatural_korean', 'omission', 'math_tag_broken', 'citation_broken', 'overlay_overflow', 'bad_grounding', 'hallucination'],
  layout: ['formula_as_text', 'table_figure_broken', 'reading_order', 'title_caption_miss', 'header_footer_tr', 'reference_miss'],
}

/** 고른 스크린샷. 서버에 못 닿아도 남게 올리기 전 그림을 들고 있는다. sent는 서버가 받은 뒤의 값 */
export type Shot = { blob: Blob; url: string; width: number; height: number; sent?: FeedbackAttachment }

export type FeedbackDraft = {
  title: string
  description: string
  category: FeedbackCategory | ''
  /** 종류를 직접 골랐다(제목으로 짐작하지 않는다) */
  picked: boolean
  secret: boolean
  /** null이면 아직 안 정함(앱은 기억해 둔 닉네임을 쓴다) */
  alias: string | null
  // 앱이 아는 것(자동으로 보냄)
  paperId: string
  segId: string
  segmentKind: string
  viewMode: ViewMode | ''
  llmModel: string
  // 발췌: excerpt를 켜야만 보낸다
  excerpt: boolean
  page: number | null
  sourceText: string
  modelOutput: string
  userCorrection: string
  layout: Record<string, any> | null
  // 사진: 올릴 때도, 올린 뒤에도 붙인다
  shots: Shot[]
  shotErr: string
  consent: boolean
  // 올린 뒤에 보태는 것
  featureType: string
  issueTags: string[]
  severity: FeedbackSeverity | ''
  /** 올린 글(있으면 보태는 칸을 보인다) */
  posted: FeedbackPost | null
  /** 발췌를 글과 함께 이미 보냈다 */
  excerptSent: boolean
  /** 이미 이 글에 붙은 사진 수(글 하나에 MAX_SHOTS장까지) */
  shotsSent: number
  /** 글마다 쓰던 댓글 */
  comments: Record<string, string>
  busy: boolean
  error: string
}

export const blankDraft = (): FeedbackDraft => ({
  title: '',
  description: '',
  category: '',
  picked: false,
  secret: false,
  alias: null,
  paperId: '',
  segId: '',
  segmentKind: '',
  viewMode: '',
  llmModel: '',
  excerpt: false,
  page: null,
  sourceText: '',
  modelOutput: '',
  userCorrection: '',
  layout: null,
  featureType: '',
  issueTags: [],
  severity: '',
  shots: [],
  shotErr: '',
  consent: false,
  posted: null,
  excerptSent: false,
  shotsSent: 0,
  comments: {},
  busy: false,
  error: '',
})

/** 종류를 고르지 않았을 때 제목으로 고른다(다르면 쓴 사람이 바꾼다) */
export function guessCategory(title: string): FeedbackCategory {
  if (/있으면|좋겠|싶|추가해|기능 ?(추가|제안)|would be (nice|great)|please add|could you add|support for|i wish/i.test(title)) return 'feature'
  if (/수식|표(?![시현준])|그림|2단|두 단|순서|잘려|잘립|equation|formula|table|figure|column|reading order|cut off/i.test(title)) return 'layout'
  if (/번역|용어|오역|요약|답변|어색|translat|terminology|summar|answer|wording/i.test(title)) return 'translation_ai'
  return 'bug'
}

// 어느 글에나 나와서 비슷한지 가리는 데 도움이 안 되는 말
const COMMON = new Set('있습 있어 없습 없어 합니 입니 됩니 됐습 않습 않아 안됩 안돼 하는 하고 해서 그리 너무 자꾸 계속 논문 때문 경우 좋겠 싶습 the and for with not when this that but are was can paper'.split(' '))

/** 낱말의 줄기: 한글은 앞 두 글자(뒤의 조사·어미를 뗀 셈), 영어는 끝의 s·ed·ing을 뗀 낱말 */
function stems(text: string): Set<string> {
  const words = text.toLowerCase().match(/[가-힣]{2,}|[a-z0-9]{3,}/g) ?? []
  return new Set(words.map((w) => (/[가-힣]/.test(w) ? w.slice(0, 2) : w.replace(/(ing|ed|es|s)$/, ''))).filter((w) => !COMMON.has(w)))
}

/** 제목과 낱말이 둘 넘게 겹치는 공개 글을 많이 겹친 차례로 세 개까지 */
export function similarPosts(title: string, posts: FeedbackPost[]): FeedbackPost[] {
  const mine = [...stems(title)]
  if (mine.length < 2) return []
  return posts
    .filter((p) => p.visibility === 'public' && !p.hidden)
    .map((p) => {
      const theirs = stems(`${p.title} ${p.description}`)
      return { p, n: mine.filter((w) => theirs.has(w)).length }
    })
    .filter((x) => x.n >= 2)
    .sort((a, b) => b.n - a.n || b.p.upvote_count - a.p.upvote_count)
    .slice(0, 3)
    .map((x) => x.p)
}

/** 체크한 발췌만. 레이아웃 좌표는 그 문단의 쪽 것이라 발췌에 묶는다 */
function excerptOf(d: FeedbackDraft): FeedbackPrivatePayload {
  const out: FeedbackPrivatePayload = {}
  if (!d.excerpt) return out
  if (d.sourceText.trim()) out.source_text = d.sourceText.trim()
  if (d.modelOutput.trim()) out.model_output = d.modelOutput.trim()
  if (d.userCorrection.trim()) out.user_correction = d.userCorrection.trim()
  if (d.layout && (out.source_text || out.model_output)) out.layout_payload = d.layout
  return out
}

/** 발췌와, 서버가 받은 사진 */
function privateOf(d: FeedbackDraft): FeedbackPrivatePayload {
  const priv = excerptOf(d)
  if (d.shots.length) priv.attachments = d.shots.flatMap((s) => (s.sent ? [s.sent] : []))
  return priv
}

const some = (o: object) => Object.keys(o).length > 0

/** POST /api/feedback/posts에 보낼 것 */
export function postPayload(d: FeedbackDraft, viewport: string, targetLang: string): Record<string, any> {
  const priv = privateOf(d)
  return {
    category: d.category || guessCategory(d.title),
    visibility: d.secret ? 'private' : 'public',
    title: d.title.trim(),
    description: d.description.trim(),
    author_alias: d.alias?.trim() || t('fb.anon'),
    feature_type: d.featureType || null,
    view_mode: d.viewMode || null,
    target_lang: targetLang,
    segment_kind: d.segmentKind || null,
    paper_id: d.paperId || null,
    seg_id: d.segId || null,
    llm_model: d.llmModel || null,
    viewport,
    consent_training: d.consent && some(priv),
    ...(some(priv) ? { private_payload: priv } : {}),
  }
}

/** 올린 글에 보탤 것(POST …/extra). 채운 칸만 담고, 보탤 것이 없으면 null */
export function extraPayload(d: FeedbackDraft): Record<string, any> | null {
  const out: Record<string, any> = {}
  if (d.description.trim()) out.description = d.description.trim()
  if (d.featureType && d.featureType !== d.posted?.feature_type) out.feature_type = d.featureType
  if (d.issueTags.length) out.issue_tags = d.issueTags
  if (d.severity) out.severity = d.severity
  const priv = privateOf(d)
  if (some(priv)) Object.assign(out, { private_payload: priv, consent_training: d.consent })
  return some(out) ? out : null
}

/** 올린 뒤의 초안: 보태는 칸이 이어받을 것만 남긴다 */
export function afterPost(d: FeedbackDraft, posted: FeedbackPost): FeedbackDraft {
  const sent = some(excerptOf(d))
  const keep = sent ? {} : { segId: d.segId, page: d.page, sourceText: d.sourceText, modelOutput: d.modelOutput, layout: d.layout }
  return { ...blankDraft(), ...keep, alias: d.alias, comments: d.comments, category: posted.category, featureType: posted.feature_type || '', consent: posted.consent_training, posted, excerptSent: sent, shotsSent: d.shots.length }
}

/** 서버가 code를 붙인 오류는 이미 화면 언어의 쉬운 글이다. 나머지는 서버에 못 닿은 것 */
export const errorText = (e: unknown): string => (e instanceof ApiError && (e.code || e.status < 500) ? e.message : t('fb.err.net'))

/** 올리다 난 오류. 답이 늦었을 뿐이면 이미 올라갔을 수 있어 그렇게 알린다(두 번 올라가지 않게) */
export const isLate = (e: unknown): boolean => e instanceof ApiError && e.code === 'feedback_timeout'

/** 사전의 id→이름 표에서 찾고, 없으면(모르는 id) id 그대로. 남이 보낸 id가 '__proto__'면 table[id]가 객체라 화면이 멈춘다 */
export const label = (table: Record<string, string>, id: string): string => (Object.hasOwn(table, id) ? table[id] : id)

/** 자동으로 함께 가는 정보를 (이름, 값)으로 */
export function metaRows(m: FeedbackAutoMeta): [string, string][] {
  const rows: [string, string | null | undefined][] = [
    [t('fb.meta.app'), m.app_version],
    [t('fb.meta.ai'), m.ai_engine && (m.ai_engine === 'claude_code' ? t('fb.meta.sub') : m.ai_engine)],
    [t('fb.meta.model'), m.llm_model && m.llm_model + (m.llm_effort ? ` (${m.llm_effort})` : '')],
    [t('fb.meta.prompt'), m.prompt_version],
    [t('fb.meta.analyzer'), m.analysis_version == null ? null : String(m.analysis_version)],
    [t('fb.meta.layout'), [m.layout_engine, m.layout_model].filter(Boolean).join(' / ')],
    [t('fb.meta.os'), m.os_platform],
    [t('fb.meta.view'), m.view_mode && label(t('fb.views'), m.view_mode)],
    [t('fb.meta.screen'), m.viewport && label(t('fb.screens'), m.viewport)],
  ]
  return rows.filter((r): r is [string, string] => Boolean(r[1]))
}
