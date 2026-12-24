// 피드백 게시판 순수 로직: 카테고리·태그·언어 정의, 입력 검증, 제출 페이로드 조립(민감 발췌는 opt-in일 때만 포함).
// DOM·React 없이 작성해 node 단위 시험(tests/feedback.test.ts)으로 검증한다.

import type {
  FeedbackAttachment,
  FeedbackAutoMeta,
  FeedbackCategory,
  FeedbackPrefill,
  FeedbackPrivatePayload,
  FeedbackSeverity,
  FeedbackStatus,
  FeedbackUrgency,
  FeedbackVisibility,
  ViewMode,
} from '../shared/types'
import { t } from '../i18n'

// 아래 목록은 id(서버·DB에 저장되는 값)만 갖고, 화면 이름은 그릴 때 사전(i18n/*/feedback.ts)에서 읽는다(언어 바뀜을 따라가게)
export const CATEGORIES: FeedbackCategory[] = ['bug', 'translation_ai', 'layout', 'feature']

export const STATUSES: FeedbackStatus[] = ['new', 'triaged', 'in_progress', 'resolved', 'wont_fix', 'duplicate']

export const FEATURES: { id: string; cats: FeedbackCategory[] }[] = [
  { id: 'translate_full', cats: ['translation_ai', 'bug', 'feature'] },
  { id: 'translate_overlay', cats: ['translation_ai', 'bug', 'layout', 'feature'] },
  { id: 'translate_selection', cats: ['translation_ai', 'bug'] },
  { id: 'summary', cats: ['translation_ai', 'bug', 'feature'] },
  { id: 'qa_single', cats: ['translation_ai', 'bug', 'feature'] },
  { id: 'qa_explain', cats: ['translation_ai', 'bug'] },
  { id: 'multichat', cats: ['translation_ai', 'bug', 'feature'] },
  { id: 'layout_parse', cats: ['layout', 'bug'] },
  { id: 'pdf_export', cats: ['bug', 'layout', 'feature'] },
  { id: 'library_search', cats: ['bug', 'feature'] },
  { id: 'marks_notes', cats: ['bug', 'feature'] },
  { id: 'chrome_ext', cats: ['bug', 'feature'] },
  { id: 'mobile_remote', cats: ['bug', 'feature'] },
  { id: 'install_setup', cats: ['bug'] },
  { id: 'other', cats: ['bug', 'translation_ai', 'layout', 'feature'] },
]

export const LANGUAGES: string[] = ['en', 'ko', 'ja', 'zh', 'de', 'fr', 'auto']

export const DOMAINS: string[] = [
  '',
  'mechanical_acoustics',
  'cs_ai',
  'electrical_electronics',
  'physics_math',
  'chemistry_materials',
  'bio_med',
  'civil_aero',
  'humanities_social',
  'other',
]

export const ISSUE_TAGS: Record<'translation_ai' | 'layout', string[]> = {
  translation_ai: [
    'mistranslation',
    'terminology',
    'term_inconsistent',
    'unnatural_korean',
    'omission',
    'math_tag_broken',
    'citation_broken',
    'overlay_overflow',
    'bad_grounding',
    'hallucination',
  ],
  layout: ['formula_as_text', 'table_figure_broken', 'reading_order', 'title_caption_miss', 'header_footer_tr', 'reference_miss'],
}

export const SEVERITIES: FeedbackSeverity[] = ['critical', 'normal', 'minor']

export const URGENCIES: FeedbackUrgency[] = ['must', 'nice', 'idea']

export type FeedbackDraft = {
  category: FeedbackCategory
  visibility: FeedbackVisibility
  title: string
  description: string
  authorAlias: string
  featureType: string
  viewMode: ViewMode | ''
  severity: FeedbackSeverity
  urgency: FeedbackUrgency
  sourceLang: string
  targetLang: string
  academicDomain: string
  rating: number | null
  issueTags: string[]
  segmentKind: string
  paperId: string
  segId: string
  llmModel: string
  page: string
  // opt-in 비공개 첨부
  includeExcerpt: boolean
  sourceText: string
  modelOutput: string
  userCorrection: string
  contextBefore: string
  includeLayout: boolean
  layoutPayload: Record<string, any> | null
  includeDiagnostics: boolean
  diagnosticsNote: string
  attachments: FeedbackAttachment[]
  consentTraining: boolean
}

export function createDraft(alias = '', prefill?: FeedbackPrefill | null): FeedbackDraft {
  const category: FeedbackCategory = prefill?.category || 'bug'
  const hasExcerpt = Boolean(prefill?.sourceText || prefill?.modelOutput)
  return {
    category,
    visibility: 'public',
    title: '',
    description: '',
    authorAlias: alias,
    featureType:
      prefill?.featureType ||
      (category === 'translation_ai' ? 'translate_full' : category === 'layout' ? 'layout_parse' : category === 'feature' ? 'library_search' : 'translate_overlay'),
    viewMode: prefill?.viewMode || '',
    severity: 'normal',
    urgency: 'nice',
    sourceLang: 'en',
    targetLang: 'ko',
    academicDomain: '',
    rating: prefill?.rating ?? null,
    issueTags: [],
    segmentKind: prefill?.segmentKind || '',
    paperId: prefill?.paperId || '',
    segId: prefill?.segId || '',
    llmModel: prefill?.llmModel || '',
    page: prefill?.page ? String(prefill.page) : '',
    // 저작권·개인정보 보호: 원문/번역 발췌는 사용자가 직접 체크(opt-in)해야만 포함된다
    includeExcerpt: false,
    sourceText: prefill?.sourceText || '',
    modelOutput: prefill?.modelOutput || '',
    userCorrection: '',
    contextBefore: '',
    includeLayout: false,
    layoutPayload: null,
    includeDiagnostics: category === 'bug',
    diagnosticsNote: '',
    attachments: [],
    consentTraining: category === 'translation_ai' || category === 'layout',
    // 참고: hasExcerpt는 UI에서 "선택한 문단 발췌를 첨부할 수 있습니다" 안내에 사용
    ...(hasExcerpt ? {} : {}),
  }
}

export function validateDraft(d: FeedbackDraft): string | null {
  const title = d.title.trim()
  if (title.length < 2) return t('fb.v.titleMin')
  if (title.length > 150) return t('fb.v.titleMax')
  if (d.description.trim().length > 4000) return t('fb.v.descMax')
  if (d.category === 'translation_ai' && d.rating != null && (d.rating < 1 || d.rating > 5)) {
    return t('fb.v.rating')
  }
  return null
}

/** 서버(/api/feedback/posts)에 보낼 JSON 페이로드를 조립한다.
 *  원문·번역 발췌·레이아웃 블록·진단 정보는 사용자가 opt-in 체크한 항목만 private_payload에 담는다. */
export function buildFeedbackPayload(d: FeedbackDraft, viewport: 'desktop' | 'mobile'): Record<string, any> {
  const payload: Record<string, any> = {
    category: d.category,
    visibility: d.visibility,
    title: d.title.trim(),
    description: d.description.trim(),
    author_alias: d.authorAlias.trim() || t('fb.anon'),
    feature_type: d.featureType || null,
    view_mode: d.viewMode || null,
    source_lang: d.sourceLang || 'en',
    target_lang: d.targetLang || 'ko',
    academic_domain: d.academicDomain || null,
    issue_tags: d.issueTags,
    segment_kind: d.segmentKind || null,
    paper_id: d.paperId || null,
    seg_id: d.segId || null,
    llm_model: d.llmModel || null,
    viewport,
    consent_training: d.consentTraining,
  }
  if (d.category === 'bug') payload.severity = d.severity
  if (d.category === 'feature') payload.urgency = d.urgency
  if (d.category === 'translation_ai' || d.rating != null) payload.rating = d.rating

  const priv: FeedbackPrivatePayload = {}
  if (d.includeExcerpt) {
    if (d.sourceText.trim()) priv.source_text = d.sourceText.trim()
    if (d.modelOutput.trim()) priv.model_output = d.modelOutput.trim()
    if (d.userCorrection.trim()) priv.user_correction = d.userCorrection.trim()
    if (d.contextBefore.trim()) priv.context_before = d.contextBefore.trim()
  }
  if (d.includeLayout && (d.layoutPayload || d.page.trim())) {
    priv.layout_payload = d.layoutPayload || { page: Number(d.page) || null }
  }
  if (d.includeDiagnostics) {
    const diag: Record<string, any> = { viewport }
    if (d.diagnosticsNote.trim()) diag.note = d.diagnosticsNote.trim()
    if (d.page.trim()) diag.page = Number(d.page) || d.page.trim()
    priv.diagnostics = diag
  }
  if (d.attachments.length) {
    priv.attachments = d.attachments.map((a) => ({
      path: a.path,
      mime: a.mime,
      size: a.size,
      width: a.width ?? null,
      height: a.height ?? null,
    }))
  }
  if (Object.keys(priv).length) payload.private_payload = priv
  return payload
}

/** 사전의 id→이름 표에서 찾고, 없으면(서버에서 온 모르는 id) id 그대로 */
const pick = (table: Record<string, string>, id: string) => table[id] || id

export function langLabel(code: string): string {
  return pick(t('fb.langs'), code)
}

export function featureLabel(id?: string | null): string {
  if (!id) return ''
  return pick(t('fb.features'), id)
}

export function categoryLabel(id: FeedbackCategory): string {
  return t('fb.cats')[id]?.short || id
}

export function statusLabel(id: FeedbackStatus): string {
  return t('fb.status')[id] || id
}

export function domainLabel(id: string): string {
  return pick(t('fb.domains'), id)
}

export function issueTagLabel(id: string): string {
  return pick(t('fb.tags'), id)
}

export function summarizeAutoMeta(meta?: FeedbackAutoMeta | null): [string, string][] {
  if (!meta) return []
  const rows: [string, string][] = []
  if (meta.app_version) rows.push([t('fb.meta.app'), meta.app_version])
  if (meta.ai_engine) rows.push([t('fb.meta.ai'), meta.ai_engine === 'claude_code' ? t('fb.meta.sub') : t('fb.meta.apiKey')])
  if (meta.llm_model) rows.push([t('fb.meta.model'), meta.llm_effort ? `${meta.llm_model} (effort: ${meta.llm_effort})` : meta.llm_model])
  if (meta.prompt_version) rows.push([t('fb.meta.prompt'), meta.prompt_version])
  if (meta.analysis_version != null) rows.push([t('fb.meta.analyzer'), `v${meta.analysis_version}`])
  if (meta.layout_engine) rows.push([t('fb.meta.layout'), meta.layout_model ? `${meta.layout_engine} / ${meta.layout_model}` : meta.layout_engine])
  if (meta.os_platform) rows.push([t('fb.meta.os'), meta.os_platform])
  return rows
}
