// 피드백 창: 목록·쓰기·글 보기를 오가는 틀, 서버와 주고받기, 쓰는 글과 거르기의 상태
import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { get, send } from '../shared/api'
import { buildFeedbackPayload, createDraft, validateDraft, type FeedbackDraft } from './feedback'
import { t } from '../i18n'
import { IconBack, IconClose, IconFeedback, IconPlus, IconSettings } from '../shared/icons'
import type {
  FeedbackAttachment,
  FeedbackAutoMeta,
  FeedbackComment,
  FeedbackConfig,
  FeedbackPost,
  FeedbackPrefill,
  FeedbackPrivatePayload,
  FeedbackStatus,
} from '../shared/types'
import { ComposeForm } from './ComposeForm'
import { ConnSettings } from './ConnSettings'
import { MAX_ATTACHMENTS, prepareImage } from './image'
import { PostDetail } from './PostDetail'
import { PostList, type FilterTab } from './PostList'

type Props = {
  prefill?: FeedbackPrefill | null
  onClose: () => void
}

type View = 'list' | 'compose' | 'detail'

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
          <ConnSettings
            cfg={cfg}
            connUrl={connUrl}
            setConnUrl={setConnUrl}
            connCode={connCode}
            setConnCode={setConnCode}
            connAlias={connAlias}
            setConnAlias={setConnAlias}
            connMsg={connMsg}
            connBusy={connBusy}
            saveConn={saveConn}
          />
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
            <PostList
              tab={tab}
              setTab={setTab}
              query={query}
              setQuery={setQuery}
              statusFilter={statusFilter}
              setStatusFilter={setStatusFilter}
              sort={sort}
              setSort={setSort}
              cfg={cfg}
              listErr={listErr}
              loadPosts={loadPosts}
              loading={loading}
              posts={posts}
              total={total}
              setView={setView}
              openDetail={openDetail}
              toggleVote={toggleVote}
            />
          ) : null}

          {/* ==================== 2. 피드백 작성 폼 ==================== */}
          {view === 'compose' ? (
            <ComposeForm
              draft={draft}
              setDraft={setDraft}
              autoMeta={autoMeta}
              langOpen={langOpen}
              setLangOpen={setLangOpen}
              metaOpen={metaOpen}
              setMetaOpen={setMetaOpen}
              uploadImageFile={uploadImageFile}
              uploading={uploading}
              previews={previews}
              formErr={formErr}
              setView={setView}
              submitting={submitting}
              submitPost={submitPost}
            />
          ) : null}

          {/* ==================== 3. 상세 보기 ==================== */}
          {view === 'detail' ? (
            <PostDetail
              detailLoading={detailLoading}
              detailErr={detailErr}
              detail={detail}
              toggleVote={toggleVote}
              commentText={commentText}
              setCommentText={setCommentText}
              commentBusy={commentBusy}
              submitComment={submitComment}
            />
          ) : null}
        </div>
      </div>
    </div>,
    document.body,
  )
}
