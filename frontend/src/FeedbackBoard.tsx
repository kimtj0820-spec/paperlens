import { useCallback, useEffect, useRef, useState, type ClipboardEvent as ReactClipboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { get, send } from './api'
import {
  buildFeedbackPayload,
  CATEGORIES,
  categoryLabel,
  createDraft,
  DOMAINS,
  domainLabel,
  featureLabel,
  FEATURES,
  ISSUE_TAGS,
  issueTagLabel,
  LANGUAGES,
  langLabel,
  SEVERITIES,
  STATUSES,
  statusLabel,
  summarizeAutoMeta,
  URGENCIES,
  validateDraft,
  type FeedbackDraft,
} from './feedback'
import { locale, t } from './i18n'
import { IconBack, IconCheck, IconClose, IconFeedback, IconImage, IconLock, IconPlus, IconSearch, IconSettings, IconUpvote } from './icons'
import type {
  FeedbackAttachment,
  FeedbackAutoMeta,
  FeedbackCategory,
  FeedbackComment,
  FeedbackConfig,
  FeedbackPost,
  FeedbackPrefill,
  FeedbackPrivatePayload,
  FeedbackStatus,
} from './types'

type Props = {
  prefill?: FeedbackPrefill | null
  onClose: () => void
}

type View = 'list' | 'compose' | 'detail'
type FilterTab = 'all' | FeedbackCategory | 'mine'

const MAX_ATTACHMENTS = 3
const MAX_DIM = 1920
const FILTER_TABS: FilterTab[] = ['all', 'bug', 'translation_ai', 'layout', 'feature', 'mine']
const B = (s: string) => <b key={s}>{s}</b>
const C = (s: string) => <code key={s}>{s}</code>

function fmtIso(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString(locale(), { year: 'numeric', month: 'short', day: 'numeric' })
}

/** 이미지를 캔버스에 다시 그려 EXIF 메타데이터를 제거하고 최대 해상도(1920px)·WebP/PNG로 줄인다 */
async function prepareImage(file: File): Promise<{ blob: Blob; mime: string; width: number; height: number; previewUrl: string }> {
  const bmp = await createImageBitmap(file)
  try {
    const scale = Math.min(1, MAX_DIM / Math.max(bmp.width, bmp.height))
    const width = Math.max(1, Math.round(bmp.width * scale))
    const height = Math.max(1, Math.round(bmp.height * scale))
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error(t('fb.img.failed'))
    ctx.drawImage(bmp, 0, 0, width, height)

    const toBlob = (type: string, q?: number) =>
      new Promise<Blob | null>((resolve) => canvas.toBlob((b) => resolve(b), type, q))

    let mime = 'image/webp'
    let blob = await toBlob('image/webp', 0.86)
    if (!blob || blob.type !== 'image/webp') {
      mime = 'image/png'
      blob = await toBlob('image/png')
    }
    if (!blob) throw new Error(t('fb.img.convert'))
    if (blob.size > 2 * 1024 * 1024) {
      mime = 'image/jpeg'
      blob = await toBlob('image/jpeg', 0.82)
      if (!blob || blob.size > 2 * 1024 * 1024) throw new Error(t('fb.img.tooBig'))
    }
    return { blob, mime, width, height, previewUrl: URL.createObjectURL(blob) }
  } finally {
    bmp.close()
  }
}

export function FeedbackBoard({ prefill, onClose }: Props) {
  const [cfg, setCfg] = useState<FeedbackConfig | null>(null)
  const [view, setView] = useState<View>(prefill?.mode === 'compose' ? 'compose' : 'list')
  const [showConn, setShowConn] = useState(false)
  const [connUrl, setConnUrl] = useState('')
  const [connCode, setConnCode] = useState('')
  const [connAlias, setConnAlias] = useState('')
  const [connMsg, setConnMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [connBusy, setConnBusy] = useState(false)

  // 목록 상태
  const [tab, setTab] = useState<FilterTab>('all')
  const [statusFilter, setStatusFilter] = useState<'' | FeedbackStatus>('')
  const [sort, setSort] = useState<'latest' | 'upvotes'>('latest')
  const [query, setQuery] = useState('')
  const [posts, setPosts] = useState<FeedbackPost[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [listErr, setListErr] = useState<string | null>(null)

  // 상세 상태
  const [detail, setDetail] = useState<{
    post: FeedbackPost
    comments: FeedbackComment[]
    private_payload: FeedbackPrivatePayload | null
  } | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailErr, setDetailErr] = useState<string | null>(null)
  const [commentText, setCommentText] = useState('')
  const [commentBusy, setCommentBusy] = useState(false)

  // 작성 폼 상태
  const [draft, setDraft] = useState<FeedbackDraft>(() => createDraft('', prefill))
  const [autoMeta, setAutoMeta] = useState<FeedbackAutoMeta | null>(null)
  const [langOpen, setLangOpen] = useState(false)
  const [metaOpen, setMetaOpen] = useState(false)
  const [previews, setPreviews] = useState<Record<string, string>>({})
  const [uploading, setUploading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [formErr, setFormErr] = useState<string | null>(null)
  const [flashMsg, setFlashMsg] = useState<string | null>(null)

  const dlgRef = useRef<HTMLDivElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose

  // 모달 열릴 때 뒤 화면 inert + Esc 닫기 + 제목
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    const root = document.getElementById('root')
    if (root) root.inert = true
    const prevTitle = document.title
    document.title = t('fb.docTitle')
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        closeRef.current()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => {
      if (root) root.inert = false
      document.title = prevTitle
      window.removeEventListener('keydown', onKey, true)
      opener?.focus?.()
    }
  }, [])

  // Blob 미리보기 URL 정리
  useEffect(() => {
    return () => {
      Object.values(previews).forEach((u) => URL.revokeObjectURL(u))
    }
  }, [previews])

  const loadConfig = useCallback(async () => {
    try {
      const c = await get<FeedbackConfig>('/api/feedback/config')
      setCfg(c)
      setConnUrl(c.url || '')
      setConnAlias(c.alias || '')
      setAutoMeta((prev) => prev || c.context)
      setDraft((d) => (d.authorAlias ? d : { ...d, authorAlias: c.alias || '' }))
      if (!c.configured) setShowConn(true)
      return c
    } catch (e: any) {
      setListErr(e.message || t('fb.err.config'))
      return null
    }
  }, [])

  // 읽기 화면 등 맥락(prefill)으로 열렸을 때 추가 컨텍스트·발췌 후보 로드
  useEffect(() => {
    void loadConfig()
    if (!prefill) return
    const qs = new URLSearchParams()
    if (prefill.paperId) qs.set('paper_id', prefill.paperId)
    if (prefill.segId) qs.set('seg_id', prefill.segId)
    if (prefill.featureType) qs.set('feature_type', prefill.featureType)
    if (prefill.viewMode) qs.set('view_mode', prefill.viewMode)
    if (prefill.page) qs.set('page', String(prefill.page))
    get<{ autoMeta: FeedbackAutoMeta; excerptCandidate: any }>(`/api/feedback/context?${qs.toString()}`)
      .then((res) => {
        setAutoMeta(res.autoMeta)
        const ex = res.excerptCandidate || {}
        setDraft((d) => ({
          ...d,
          segmentKind: d.segmentKind || res.autoMeta.segment_kind || '',
          llmModel: d.llmModel || res.autoMeta.llm_model || '',
          sourceText: d.sourceText || ex.source_text || '',
          modelOutput: d.modelOutput || ex.model_output || '',
          contextBefore: ex.context_before || '',
          page: d.page || (ex.page ? String(ex.page) : ''),
          layoutPayload: ex.layout_payload || null,
        }))
      })
      .catch(() => {})
  }, [loadConfig, prefill])

  const loadPosts = useCallback(
    async (c?: FeedbackConfig | null) => {
      const activeCfg = c ?? cfg
      if (activeCfg && !activeCfg.configured) {
        setPosts([])
        setTotal(0)
        setListErr(null)
        return
      }
      setLoading(true)
      setListErr(null)
      try {
        const qs = new URLSearchParams()
        if (tab === 'mine') qs.set('mine', '1')
        else if (tab !== 'all') qs.set('category', tab)
        if (statusFilter) qs.set('status', statusFilter)
        qs.set('sort', sort)
        if (query.trim()) qs.set('q', query.trim())
        const res = await get<{ posts: FeedbackPost[]; total: number }>(`/api/feedback/posts?${qs.toString()}`)
        setPosts(res.posts || [])
        setTotal(res.total ?? (res.posts || []).length)
      } catch (e: any) {
        setListErr(e.message || t('fb.err.list'))
      } finally {
        setLoading(false)
      }
    },
    [cfg, tab, statusFilter, sort, query],
  )

  useEffect(() => {
    if (view === 'list' && cfg?.configured) {
      const timer = window.setTimeout(() => void loadPosts(cfg), query ? 220 : 0)
      return () => window.clearTimeout(timer)
    }
  }, [view, cfg, tab, statusFilter, sort, query, loadPosts])

  const openDetail = async (id: string) => {
    setView('detail')
    setDetail(null)
    setDetailErr(null)
    setDetailLoading(true)
    setCommentText('')
    try {
      const res = await get<{ post: FeedbackPost; comments: FeedbackComment[]; private_payload: FeedbackPrivatePayload | null }>(
        `/api/feedback/posts/${id}`,
      )
      setDetail(res)
    } catch (e: any) {
      setDetailErr(e.message || t('fb.err.post'))
    } finally {
      setDetailLoading(false)
    }
  }

  const toggleVote = async (postId: string, e?: React.MouseEvent) => {
    e?.stopPropagation()
    try {
      const res = await send<{ voted: boolean; upvote_count: number }>('POST', `/api/feedback/posts/${postId}/vote`)
      setPosts((ps) => ps.map((p) => (p.id === postId ? { ...p, voted: res.voted, upvote_count: res.upvote_count } : p)))
      setDetail((d) =>
        d && d.post.id === postId ? { ...d, post: { ...d.post, voted: res.voted, upvote_count: res.upvote_count } } : d,
      )
    } catch (err: any) {
      setFlashMsg(err.message || t('fb.err.vote'))
    }
  }

  const saveConn = async () => {
    setConnBusy(true)
    setConnMsg(null)
    try {
      const patch: Record<string, string> = { url: connUrl.trim(), alias: connAlias.trim() }
      if (connCode.trim()) patch.betaCode = connCode.trim()
      const updated = await send<FeedbackConfig>('PUT', '/api/feedback/config', patch)
      setCfg(updated)
      setConnCode('')
      setDraft((d) => ({ ...d, authorAlias: updated.alias || d.authorAlias }))
      if (updated.configured) {
        const test = await send<{ ok: boolean; betaCodeRequired?: boolean }>('POST', '/api/feedback/test')
        setConnMsg({
          ok: true,
          text: test.betaCodeRequired ? t('fb.conn.okBeta') : t('fb.conn.ok'),
        })
        setShowConn(false)
        if (view === 'list') void loadPosts(updated)
      } else {
        setConnMsg({ ok: true, text: t('fb.conn.saved') })
      }
    } catch (e: any) {
      setConnMsg({ ok: false, text: e.message || t('fb.conn.failed') })
    } finally {
      setConnBusy(false)
    }
  }

  const uploadImageFile = async (file: File) => {
    if (draft.attachments.length >= MAX_ATTACHMENTS) {
      setFormErr(t('fb.att.max')(MAX_ATTACHMENTS))
      return
    }
    if (!file.type.startsWith('image/')) {
      setFormErr(t('fb.att.type'))
      return
    }
    setUploading(true)
    setFormErr(null)
    try {
      const prep = await prepareImage(file)
      const fd = new FormData()
      const ext = prep.mime === 'image/webp' ? 'webp' : prep.mime === 'image/jpeg' ? 'jpg' : 'png'
      fd.append('file', prep.blob, `screenshot.${ext}`)
      fd.append('width', String(prep.width))
      fd.append('height', String(prep.height))
      const res = await fetch('/api/feedback/attachments', {
        method: 'POST',
        headers: { 'X-PaperLens': '1' },
        body: fd,
      })
      if (!res.ok) {
        const j = await res.json().catch(() => ({}))
        throw new Error(j?.error || t('fb.att.failedStatus')(res.status))
      }
      const j = (await res.json()) as { attachment: FeedbackAttachment }
      setPreviews((p) => ({ ...p, [j.attachment.path]: prep.previewUrl }))
      setDraft((d) => ({ ...d, attachments: [...d.attachments, j.attachment] }))
    } catch (e: any) {
      setFormErr(e.message || t('fb.att.failed'))
    } finally {
      setUploading(false)
    }
  }

  const onPaste = (e: ReactClipboardEvent) => {
    const items = e.clipboardData?.items
    if (!items) return
    for (const it of items) {
      if (it.type.startsWith('image/')) {
        const f = it.getAsFile()
        if (f) {
          e.preventDefault()
          void uploadImageFile(f)
          return
        }
      }
    }
  }

  const submitPost = async () => {
    const err = validateDraft(draft)
    if (err) {
      setFormErr(err)
      return
    }
    if (!cfg?.configured) {
      setFormErr(t('fb.err.notConnected'))
      setShowConn(true)
      return
    }
    setSubmitting(true)
    setFormErr(null)
    try {
      const viewport = window.innerWidth <= 700 ? 'mobile' : 'desktop'
      const body = buildFeedbackPayload(draft, viewport)
      const res = await send<{ post: FeedbackPost }>('POST', '/api/feedback/posts', body)
      setFlashMsg(t('fb.posted'))
      setDraft(createDraft(draft.authorAlias))
      setLangOpen(false)
      await openDetail(res.post.id)
      void loadPosts()
    } catch (e: any) {
      setFormErr(e.message || t('fb.err.submit'))
    } finally {
      setSubmitting(false)
    }
  }

  const submitComment = async () => {
    if (!detail || !commentText.trim()) return
    setCommentBusy(true)
    try {
      const res = await send<{ comment: FeedbackComment }>('POST', `/api/feedback/posts/${detail.post.id}/comments`, {
        body: commentText.trim(),
        author_alias: draft.authorAlias || cfg?.alias || t('fb.anon'),
      })
      setDetail((d) => (d ? { ...d, comments: [...d.comments, res.comment], post: { ...d.post, comment_count: d.post.comment_count + 1 } } : d))
      setCommentText('')
    } catch (e: any) {
      setFlashMsg(e.message || t('fb.err.comment'))
    } finally {
      setCommentBusy(false)
    }
  }

  const toggleTag = (tag: string) => {
    setDraft((d) => ({
      ...d,
      issueTags: d.issueTags.includes(tag) ? d.issueTags.filter((x) => x !== tag) : [...d.issueTags, tag],
    }))
  }

  const switchCategory = (cat: FeedbackCategory) => {
    setDraft((d) => ({
      ...d,
      category: cat,
      issueTags: [],
      featureType: FEATURES.some((f) => f.id === d.featureType && f.cats.includes(cat))
        ? d.featureType
        : FEATURES.find((f) => f.cats.includes(cat))?.id || 'other',
      consentTraining: cat === 'translation_ai' || cat === 'layout' ? true : d.consentTraining,
      includeDiagnostics: cat === 'bug' ? true : d.includeDiagnostics,
    }))
  }

  const metaRows = summarizeAutoMeta(autoMeta)
  const filteredFeatures = FEATURES.filter((f) => f.cats.includes(draft.category))
  const tagList = draft.category === 'translation_ai' || draft.category === 'layout' ? ISSUE_TAGS[draft.category] : []

  return createPortal(
    <div
      className="fb-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="fb-modal" ref={dlgRef} role="dialog" aria-modal="true" aria-label={t('fb.aria')}>
        {/* 상단 머리줄 */}
        <header className="fb-head">
          <div className="fb-head-l">
            {view !== 'list' ? (
              <button type="button" className="icon-btn" onClick={() => setView('list')} aria-label={t('fb.back')} title={t('fb.back')}>
                <IconBack />
              </button>
            ) : (
              <span className="fb-head-ic">
                <IconFeedback />
              </span>
            )}
            <h2>{view === 'compose' ? t('fb.title.compose') : view === 'detail' ? t('fb.title.detail') : t('fb.title.list')}</h2>
            {cfg?.configured ? <span className="fb-pill ok">{t('fb.connected')}</span> : <span className="fb-pill warn">{t('fb.disconnected')}</span>}
          </div>
          <div className="fb-head-r">
            <button type="button" className="btn small" onClick={() => setShowConn((v) => !v)} aria-expanded={showConn}>
              <IconSettings /> {t('fb.connSettings')}
            </button>
            {view !== 'compose' ? (
              <button
                type="button"
                className="btn small primary"
                onClick={() => {
                  setFormErr(null)
                  setView('compose')
                }}
              >
                <IconPlus /> {t('fb.write')}
              </button>
            ) : null}
            <button type="button" className="icon-btn" onClick={onClose} aria-label={t('fb.close')} title={t('fb.closeEsc')}>
              <IconClose />
            </button>
          </div>
        </header>

        {/* 연결 설정(Supabase Edge Function 주소 + 베타 코드 + 기본 닉네임) */}
        {showConn ? (
          <section className="fb-conn" aria-label={t('fb.conn.aria')}>
            <div className="fb-conn-grid">
              <label className="fb-field">
                <span>{t('fb.conn.url')}</span>
                <input
                  type="url"
                  placeholder="https://<project-ref>.supabase.co/functions/v1/feedback-api"
                  value={connUrl}
                  onChange={(e) => setConnUrl(e.target.value)}
                />
              </label>
              <label className="fb-field">
                <span>{t('fb.conn.code')(Boolean(cfg?.hasBetaCode))}</span>
                <input
                  type="password"
                  placeholder={t('fb.conn.codePh')}
                  value={connCode}
                  onChange={(e) => setConnCode(e.target.value)}
                />
              </label>
              <label className="fb-field">
                <span>{t('fb.conn.alias')}</span>
                <input
                  type="text"
                  maxLength={40}
                  placeholder={t('fb.conn.aliasPh')}
                  value={connAlias}
                  onChange={(e) => setConnAlias(e.target.value)}
                />
              </label>
            </div>
            <div className="fb-conn-foot">
              <span className="fb-muted">
                {t('fb.conn.anonId')(cfg?.testerId?.slice(0, 8) || '…', C)}
              </span>
              <div className="fb-conn-acts">
                {connMsg ? <span className={connMsg.ok ? 'fb-msg ok' : 'fb-msg err'}>{connMsg.text}</span> : null}
                <button type="button" className="btn small primary" disabled={connBusy} onClick={saveConn}>
                  {connBusy ? t('fb.conn.checking') : t('fb.conn.save')}
                </button>
              </div>
            </div>
          </section>
        ) : null}

        {flashMsg ? (
          <div className="fb-flash" role="status">
            <span>{flashMsg}</span>
            <button type="button" className="icon-btn" onClick={() => setFlashMsg(null)} aria-label={t('fb.flashClose')}>
              <IconClose />
            </button>
          </div>
        ) : null}

        {/* 본문 영역 */}
        <div className="fb-body">
          {/* ==================== 1. 게시판 목록 ==================== */}
          {view === 'list' ? (
            <div className="fb-list-wrap">
              <div className="fb-filters">
                <div className="fb-tabs" role="tablist" aria-label={t('fb.tabsAria')}>
                  {FILTER_TABS.map((id) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={tab === id}
                      className={'fb-tab' + (tab === id ? ' on' : '')}
                      onClick={() => setTab(id)}
                    >
                      {t('fb.tabs')[id]}
                    </button>
                  ))}
                </div>
                <div className="fb-controls">
                  <div className="fb-search">
                    <IconSearch />
                    <input
                      type="search"
                      placeholder={t('fb.searchPh')}
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      aria-label={t('fb.searchAria')}
                    />
                  </div>
                  <select
                    aria-label={t('fb.statusAria')}
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value as '' | FeedbackStatus)}
                  >
                    <option value="">{t('fb.allStatus')}</option>
                    {STATUSES.map((st) => (
                      <option key={st} value={st}>
                        {statusLabel(st)}
                      </option>
                    ))}
                  </select>
                  <select aria-label={t('fb.sortAria')} value={sort} onChange={(e) => setSort(e.target.value as 'latest' | 'upvotes')}>
                    <option value="latest">{t('fb.sort.latest')}</option>
                    <option value="upvotes">{t('fb.sort.upvotes')}</option>
                  </select>
                </div>
              </div>

              {!cfg?.configured ? (
                <div className="fb-empty">
                  <p>
                    <strong>{t('fb.empty.noConn')}</strong>
                  </p>
                  <p className="fb-muted">
                    {t('fb.empty.noConnHint')(B)}
                  </p>
                </div>
              ) : listErr ? (
                <div className="fb-empty err">
                  <p>{listErr}</p>
                  <button type="button" className="btn small" onClick={() => void loadPosts()}>
                    {t('fb.reload')}
                  </button>
                </div>
              ) : loading && !posts.length ? (
                <div className="fb-empty">{t('fb.loading')}</div>
              ) : !posts.length ? (
                <div className="fb-empty">
                  <p>{t('fb.empty.none')}</p>
                  <button type="button" className="btn small primary" onClick={() => setView('compose')}>
                    <IconPlus /> {t('fb.empty.first')}
                  </button>
                </div>
              ) : (
                <>
                  <div className="fb-list-meta">{t('fb.listMeta')(total)}</div>
                  <ul className="fb-cards">
                    {posts.map((p) => (
                      <li key={p.id} className="fb-card" onClick={() => void openDetail(p.id)}>
                        <button
                          type="button"
                          className={'fb-vote' + (p.voted ? ' on' : '')}
                          onClick={(e) => void toggleVote(p.id, e)}
                          aria-pressed={p.voted}
                          title={t('fb.voteTitle')}
                        >
                          <IconUpvote />
                          <span>{p.upvote_count}</span>
                        </button>
                        <div className="fb-card-main">
                          <div className="fb-card-top">
                            <span className={'fb-badge cat-' + p.category}>{categoryLabel(p.category)}</span>
                            <span className={'fb-badge st-' + p.status}>{statusLabel(p.status)}</span>
                            {p.visibility === 'private' ? (
                              <span className="fb-badge priv" title={t('fb.privTitle')}>
                                <IconLock /> {t('fb.private')}
                              </span>
                            ) : null}
                            {p.rating ? <span className="fb-rating">{'★'.repeat(p.rating)}</span> : null}
                            {p.feature_type ? <span className="fb-chip">{featureLabel(p.feature_type)}</span> : null}
                            {p.llm_model ? <span className="fb-chip">{p.llm_model}</span> : null}
                          </div>
                          <div className="fb-card-title">{p.title}</div>
                          {p.description ? <div className="fb-card-desc">{p.description}</div> : null}
                          <div className="fb-card-foot">
                            <span>{p.author_alias}</span>
                            <span>·</span>
                            <span>{fmtIso(p.created_at)}</span>
                            {p.comment_count > 0 ? (
                              <>
                                <span>·</span>
                                <span>{t('fb.comments')(p.comment_count)}</span>
                              </>
                            ) : null}
                            {p.issue_tags?.slice(0, 3).map((tg) => (
                              <span key={tg} className="fb-tag-sm">
                                #{issueTagLabel(tg)}
                              </span>
                            ))}
                          </div>
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          ) : null}

          {/* ==================== 2. 피드백 작성 폼 ==================== */}
          {view === 'compose' ? (
            <div className="fb-compose" onPaste={onPaste}>
              {/* 카테고리 선택 */}
              <div className="fb-cat-grid" role="radiogroup" aria-label={t('fb.typeAria')}>
                {CATEGORIES.map((id) => (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={draft.category === id}
                    className={'fb-cat-btn' + (draft.category === id ? ' on' : '')}
                    onClick={() => switchCategory(id)}
                  >
                    <strong>{t('fb.cats')[id].label}</strong>
                    <span>{t('fb.cats')[id].hint}</span>
                  </button>
                ))}
              </div>

              {/* 공통 필수/기본 필드 */}
              <div className="fb-sec">
                <label className="fb-field">
                  <span>{t('fb.f.title')}</span>
                  <input
                    type="text"
                    maxLength={150}
                    placeholder={t('fb.titlePh')[draft.category]}
                    value={draft.title}
                    onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                  />
                </label>

                <div className="fb-row-2">
                  <label className="fb-field">
                    <span>{t('fb.f.feature')}</span>
                    <select value={draft.featureType} onChange={(e) => setDraft({ ...draft, featureType: e.target.value })}>
                      {filteredFeatures.map((f) => (
                        <option key={f.id} value={f.id}>
                          {featureLabel(f.id)}
                        </option>
                      ))}
                    </select>
                  </label>

                  {draft.category === 'bug' ? (
                    <div className="fb-field">
                      <span>{t('fb.f.severity')}</span>
                      <div className="fb-chips">
                        {SEVERITIES.map((s) => (
                          <button
                            key={s}
                            type="button"
                            className={'fb-chip-btn' + (draft.severity === s ? ' on' : '')}
                            onClick={() => setDraft({ ...draft, severity: s })}
                          >
                            {t('fb.sev')[s]}
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : draft.category === 'feature' ? (
                    <div className="fb-field">
                      <span>{t('fb.f.urgency')}</span>
                      <div className="fb-chips">
                        {URGENCIES.map((u) => (
                          <button
                            key={u}
                            type="button"
                            className={'fb-chip-btn' + (draft.urgency === u ? ' on' : '')}
                            onClick={() => setDraft({ ...draft, urgency: u })}
                          >
                            {t('fb.urg')[u]}
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <label className="fb-field">
                      <span>{t('fb.f.domain')}</span>
                      <select value={draft.academicDomain} onChange={(e) => setDraft({ ...draft, academicDomain: e.target.value })}>
                        {DOMAINS.map((dm) => (
                          <option key={dm} value={dm}>
                            {domainLabel(dm)}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>

                {/* 번역·AI 전용: 만족도 평점 + 언어 쌍(기본 en -> ko 접힘, 필요 시 변경) */}
                {draft.category === 'translation_ai' ? (
                  <div className="fb-tr-box">
                    <div className="fb-tr-row">
                      <div className="fb-field">
                        <span>{t('fb.f.rating')}</span>
                        <div className="fb-stars" role="radiogroup" aria-label={t('fb.f.rating')}>
                          {[1, 2, 3, 4, 5].map((n) => (
                            <button
                              key={n}
                              type="button"
                              className={'fb-star' + (draft.rating != null && n <= draft.rating ? ' on' : '')}
                              onClick={() => setDraft({ ...draft, rating: draft.rating === n ? null : n })}
                              aria-label={t('fb.ratingN')(n)}
                            >
                              ★
                            </button>
                          ))}
                          <span className="fb-muted">
                            {draft.rating ? t('fb.ratingOf')(draft.rating) : t('fb.ratingNone')}
                          </span>
                        </div>
                      </div>

                      <div className="fb-field">
                        <span>{t('fb.f.langPair')}</span>
                        <div className="fb-lang-summary">
                          <span>
                            {langLabel(draft.sourceLang)} → {langLabel(draft.targetLang)}
                          </span>
                          <button type="button" className="btn small" onClick={() => setLangOpen((v) => !v)}>
                            {langOpen ? t('fb.collapse') : t('fb.change')}
                          </button>
                        </div>
                      </div>
                    </div>

                    {langOpen ? (
                      <div className="fb-row-2 fb-lang-pick">
                        <label className="fb-field">
                          <span>{t('fb.f.srcLang')}</span>
                          <select value={draft.sourceLang} onChange={(e) => setDraft({ ...draft, sourceLang: e.target.value })}>
                            {LANGUAGES.map((code) => (
                              <option key={code} value={code}>
                                {langLabel(code)} ({code})
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="fb-field">
                          <span>{t('fb.f.tgtLang')}</span>
                          <select value={draft.targetLang} onChange={(e) => setDraft({ ...draft, targetLang: e.target.value })}>
                            {LANGUAGES.filter((code) => code !== 'auto').map((code) => (
                              <option key={code} value={code}>
                                {langLabel(code)} ({code})
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {/* 번역·AI / 레이아웃 문제 유형 태그 다중 선택 */}
                {tagList.length ? (
                  <div className="fb-field">
                    <span>{t('fb.f.tags')}</span>
                    <div className="fb-chips">
                      {tagList.map((tg) => (
                        <button
                          key={tg}
                          type="button"
                          className={'fb-chip-btn' + (draft.issueTags.includes(tg) ? ' on' : '')}
                          onClick={() => toggleTag(tg)}
                          aria-pressed={draft.issueTags.includes(tg)}
                        >
                          {draft.issueTags.includes(tg) ? <IconCheck /> : null}
                          {issueTagLabel(tg)}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}

                <label className="fb-field">
                  <span>{t('fb.f.desc')}</span>
                  <textarea
                    rows={4}
                    maxLength={4000}
                    placeholder={t('fb.descPh')[draft.category === 'bug' || draft.category === 'feature' ? draft.category : 'other']}
                    value={draft.description}
                    onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                  />
                </label>
              </div>

              {/* 비공개 발췌 영역 (원문·출력·개선안 / 레이아웃 블록) — 모델 강화 핵심 */}
              {draft.category === 'translation_ai' || draft.category === 'layout' ? (
                <div className="fb-priv-box">
                  <div className="fb-priv-head">
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={draft.includeExcerpt}
                        onChange={(e) => setDraft({ ...draft, includeExcerpt: e.target.checked })}
                      />
                      <strong>
                        <IconLock /> {t('fb.ex.attach')}
                      </strong>
                    </label>
                    <span className="fb-muted">{t('fb.ex.note')}</span>
                  </div>

                  {draft.includeExcerpt ? (
                    <div className="fb-excerpt-grid">
                      <label className="fb-field">
                        <span>{t('fb.ex.source')}</span>
                        <textarea
                          rows={3}
                          placeholder={t('fb.ex.sourcePh')}
                          value={draft.sourceText}
                          onChange={(e) => setDraft({ ...draft, sourceText: e.target.value })}
                        />
                      </label>
                      <label className="fb-field">
                        <span>{t('fb.ex.output')}</span>
                        <textarea
                          rows={3}
                          placeholder={t('fb.ex.outputPh')}
                          value={draft.modelOutput}
                          onChange={(e) => setDraft({ ...draft, modelOutput: e.target.value })}
                        />
                      </label>
                      {draft.category === 'translation_ai' ? (
                        <label className="fb-field fb-span-2">
                          <span>{t('fb.ex.correction')}</span>
                          <textarea
                            rows={2}
                            placeholder={t('fb.ex.correctionPh')}
                            value={draft.userCorrection}
                            onChange={(e) => setDraft({ ...draft, userCorrection: e.target.value })}
                          />
                        </label>
                      ) : null}
                    </div>
                  ) : null}

                  {draft.category === 'layout' ? (
                    <div className="fb-layout-opt">
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={draft.includeLayout}
                          onChange={(e) => setDraft({ ...draft, includeLayout: e.target.checked })}
                        />
                        <span>{t('fb.ex.layout')}</span>
                      </label>
                      <label className="fb-inline-page">
                        <span>{t('fb.ex.page')}</span>
                        <input
                          type="number"
                          min={1}
                          max={9999}
                          placeholder={t('fb.ex.pagePh')}
                          value={draft.page}
                          onChange={(e) => setDraft({ ...draft, page: e.target.value })}
                        />
                      </label>
                    </div>
                  ) : null}
                </div>
              ) : null}

              {/* 스크린샷 첨부 (비공개 Storage) */}
              <div className="fb-attach-box">
                <div className="fb-attach-top">
                  <span>
                    <IconImage /> {t('fb.att.label')(MAX_ATTACHMENTS, C)}
                  </span>
                  <input
                    ref={fileRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    hidden
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) void uploadImageFile(f)
                      e.target.value = ''
                    }}
                  />
                  <button
                    type="button"
                    className="btn small"
                    disabled={uploading || draft.attachments.length >= MAX_ATTACHMENTS}
                    onClick={() => fileRef.current?.click()}
                  >
                    {uploading ? t('fb.att.uploading') : t('fb.att.pick')}
                  </button>
                </div>
                {draft.attachments.length ? (
                  <div className="fb-thumbs">
                    {draft.attachments.map((a) => (
                      <div key={a.path} className="fb-thumb">
                        {previews[a.path] ? <img src={previews[a.path]} alt={t('fb.att.alt')} /> : <span>{t('fb.att.attached')}</span>}
                        <button
                          type="button"
                          className="fb-thumb-x"
                          aria-label={t('fb.att.remove')}
                          onClick={() => setDraft((d) => ({ ...d, attachments: d.attachments.filter((x) => x.path !== a.path) }))}
                        >
                          <IconClose />
                        </button>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>

              {/* 작성자 · 공개 범위 · 동의 · 자동 수집 메타데이터 미리보기 */}
              <div className="fb-sec fb-meta-sec">
                <div className="fb-row-2">
                  <label className="fb-field">
                    <span>{t('fb.f.alias')}</span>
                    <input
                      type="text"
                      maxLength={40}
                      placeholder={t('fb.anon')}
                      value={draft.authorAlias}
                      onChange={(e) => setDraft({ ...draft, authorAlias: e.target.value })}
                    />
                  </label>
                  <div className="fb-field">
                    <span>{t('fb.f.visibility')}</span>
                    <div className="fb-chips">
                      <button
                        type="button"
                        className={'fb-chip-btn' + (draft.visibility === 'public' ? ' on' : '')}
                        onClick={() => setDraft({ ...draft, visibility: 'public' })}
                      >
                        {t('fb.vis.public')}
                      </button>
                      <button
                        type="button"
                        className={'fb-chip-btn' + (draft.visibility === 'private' ? ' on' : '')}
                        onClick={() => setDraft({ ...draft, visibility: 'private' })}
                      >
                        <IconLock /> {t('fb.vis.private')}
                      </button>
                    </div>
                  </div>
                </div>

                <label className="check fb-consent">
                  <input
                    type="checkbox"
                    checked={draft.consentTraining}
                    onChange={(e) => setDraft({ ...draft, consentTraining: e.target.checked })}
                  />
                  <span>{t('fb.consent')}</span>
                </label>

                <div className="fb-auto-meta">
                  <button type="button" className="fb-link-btn" onClick={() => setMetaOpen((v) => !v)}>
                    {metaOpen ? '▾' : '▸'} {t('fb.metaPreview')(metaRows.length)}
                  </button>
                  {metaOpen ? (
                    <dl className="fb-meta-dl">
                      {metaRows.map(([k, v]) => (
                        <div key={k}>
                          <dt>{k}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : null}
                </div>
              </div>

              {formErr ? <div className="fb-form-err">{formErr}</div> : null}

              <div className="fb-compose-foot">
                <button type="button" className="btn" onClick={() => setView('list')}>
                  {t('fb.cancel')}
                </button>
                <button type="button" className="btn primary" disabled={submitting || uploading} onClick={() => void submitPost()}>
                  {submitting ? t('fb.submitting') : t('fb.submit')}
                </button>
              </div>
            </div>
          ) : null}

          {/* ==================== 3. 상세 보기 ==================== */}
          {view === 'detail' ? (
            <div className="fb-detail">
              {detailLoading ? (
                <div className="fb-empty">{t('fb.loading')}</div>
              ) : detailErr ? (
                <div className="fb-empty err">{detailErr}</div>
              ) : detail ? (
                <>
                  <div className="fb-detail-head">
                    <div className="fb-card-top">
                      <span className={'fb-badge cat-' + detail.post.category}>{categoryLabel(detail.post.category)}</span>
                      <span className={'fb-badge st-' + detail.post.status}>{statusLabel(detail.post.status)}</span>
                      {detail.post.visibility === 'private' ? (
                        <span className="fb-badge priv">
                          <IconLock /> {t('fb.private')}
                        </span>
                      ) : null}
                      {detail.post.rating ? <span className="fb-rating">{'★'.repeat(detail.post.rating)}</span> : null}
                    </div>
                    <h3>{detail.post.title}</h3>
                    <div className="fb-card-foot">
                      <span>{detail.post.author_alias}</span>
                      <span>·</span>
                      <span>{fmtIso(detail.post.created_at)}</span>
                      {detail.post.feature_type ? (
                        <>
                          <span>·</span>
                          <span>{featureLabel(detail.post.feature_type)}</span>
                        </>
                      ) : null}
                      {detail.post.category === 'translation_ai' ? (
                        <>
                          <span>·</span>
                          <span>
                            {langLabel(detail.post.source_lang)} → {langLabel(detail.post.target_lang)}
                          </span>
                        </>
                      ) : null}
                      {detail.post.llm_model ? (
                        <>
                          <span>·</span>
                          <span>
                            {detail.post.llm_model}
                            {detail.post.llm_effort ? ` (${detail.post.llm_effort})` : ''}
                          </span>
                        </>
                      ) : null}
                    </div>
                  </div>

                  <div className="fb-detail-body">
                    {detail.post.description ? <p className="fb-detail-desc">{detail.post.description}</p> : <p className="fb-muted">{t('fb.noDesc')}</p>}

                    {detail.post.issue_tags?.length ? (
                      <div className="fb-chips">
                        {detail.post.issue_tags.map((tg) => (
                          <span key={tg} className="fb-tag-sm">
                            #{issueTagLabel(tg)}
                          </span>
                        ))}
                      </div>
                    ) : null}

                    <div className="fb-detail-acts">
                      <button
                        type="button"
                        className={'btn small' + (detail.post.voted ? ' primary' : '')}
                        onClick={() => void toggleVote(detail.post.id)}
                      >
                        <IconUpvote /> {t('fb.upvote')(detail.post.upvote_count)}
                      </button>
                      {detail.post.consent_training ? <span className="fb-muted">{t('fb.consented')}</span> : null}
                    </div>
                  </div>

                  {/* 비공개 첨부 영역 (작성자 본인 & 관리자만 서버에서 반환) */}
                  {detail.private_payload ? (
                    <section className="fb-priv-box" aria-label={t('fb.priv.aria')}>
                      <div className="fb-priv-head">
                        <strong>
                          <IconLock /> {t('fb.priv.head')}
                        </strong>
                      </div>
                      {detail.private_payload.source_text ? (
                        <div className="fb-priv-item">
                          <div className="fb-priv-label">{t('fb.priv.source')}</div>
                          <pre>{detail.private_payload.source_text}</pre>
                        </div>
                      ) : null}
                      {detail.private_payload.model_output ? (
                        <div className="fb-priv-item">
                          <div className="fb-priv-label">{t('fb.priv.output')}</div>
                          <pre>{detail.private_payload.model_output}</pre>
                        </div>
                      ) : null}
                      {detail.private_payload.user_correction ? (
                        <div className="fb-priv-item">
                          <div className="fb-priv-label">{t('fb.priv.correction')}</div>
                          <pre>{detail.private_payload.user_correction}</pre>
                        </div>
                      ) : null}
                      {detail.private_payload.attachments?.length ? (
                        <div className="fb-priv-item">
                          <div className="fb-priv-label">{t('fb.priv.shots')}</div>
                          <div className="fb-thumbs">
                            {detail.private_payload.attachments.map((a) =>
                              a.signed_url ? (
                                <a key={a.path} href={a.signed_url} target="_blank" rel="noreferrer" className="fb-thumb">
                                  <img src={a.signed_url} alt={t('fb.att.alt')} />
                                </a>
                              ) : null,
                            )}
                          </div>
                        </div>
                      ) : null}
                    </section>
                  ) : detail.post.has_private_data ? (
                    <div className="fb-priv-locked">
                      <IconLock /> {t('fb.priv.locked')}
                    </div>
                  ) : null}

                  {/* 댓글 */}
                  <section className="fb-comments" aria-label={t('fb.commentsAria')}>
                    <h4>{t('fb.comments')(detail.comments.length)}</h4>
                    {detail.comments.length ? (
                      <ul className="fb-comment-list">
                        {detail.comments.map((c) => (
                          <li key={c.id} className={'fb-comment' + (c.is_admin ? ' admin' : '')}>
                            <div className="fb-comment-meta">
                              <strong>{c.author_alias}</strong>
                              {c.is_admin ? <span className="fb-badge admin">{t('fb.admin')}</span> : null}
                              <span>{fmtIso(c.created_at)}</span>
                            </div>
                            <p>{c.body}</p>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="fb-muted">{t('fb.noComments')}</p>
                    )}

                    <div className="fb-comment-form">
                      <textarea
                        rows={2}
                        maxLength={3000}
                        placeholder={t('fb.commentPh')}
                        value={commentText}
                        onChange={(e) => setCommentText(e.target.value)}
                      />
                      <button
                        type="button"
                        className="btn small primary"
                        disabled={commentBusy || !commentText.trim()}
                        onClick={() => void submitComment()}
                      >
                        {commentBusy ? t('fb.submitting') : t('fb.commentSubmit')}
                      </button>
                    </div>
                  </section>
                </>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </div>,
    document.body,
  )
}
