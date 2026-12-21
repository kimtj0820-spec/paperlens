// PaperLens 피드백 게시판 통합 API (Supabase Edge Function, Deno)
// - 로컬 PaperLens 앱 프록시(/api/feedback/*)와 향후 독립 웹 포털이 이 단일 엔드포인트를 공유한다.
// - 무로그인(익명 UUID + 선택적 닉네임 + 베타 코드) 기반.
// - 공개 게시글과 민감 발췌(원문·번역·스크린샷·진단)를 엄격히 분리해, 민감 데이터는 작성자 본인(tester_id) 또는 관리자만 열람할 수 있다.
//
// 필수 환경변수 (Supabase Secrets):
//   SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (자동 주입)
// 선택 환경변수:
//   FEEDBACK_BETA_CODE        : 비어 있지 않으면 X-Beta-Code 헤더 일치 필수
//   FEEDBACK_ADMIN_SECRET     : 관리자 상태 변경·공식 답변용 헤더(X-Admin-Secret)
//   FEEDBACK_ALLOWED_ORIGINS  : 웹 포털 CORS 허용 오리진(쉼표 구분, 예: "https://feedback.paperlens.app")

import { createClient } from 'https://esm.sh/@supabase/supabase-js@2.49.1'

const SUPABASE_URL = Deno.env.get('SUPABASE_URL') ?? ''
const SERVICE_KEY = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY') ?? ''
const BETA_CODE = (Deno.env.get('FEEDBACK_BETA_CODE') ?? '').trim()
const ADMIN_SECRET = (Deno.env.get('FEEDBACK_ADMIN_SECRET') ?? '').trim()
const ALLOWED_ORIGINS = new Set(
  (Deno.env.get('FEEDBACK_ALLOWED_ORIGINS') ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean),
)

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const CATEGORIES = new Set(['bug', 'translation_ai', 'layout', 'feature'])
const STATUSES = new Set(['new', 'triaged', 'in_progress', 'resolved', 'wont_fix', 'duplicate'])
const VISIBILITIES = new Set(['public', 'private'])
const VIEW_MODES = new Set(['pdf', 'overlay', 'split', 'text'])
const SEVERITIES = new Set(['critical', 'normal', 'minor'])
const URGENCIES = new Set(['must', 'nice', 'idea'])
const SENTIMENTS = new Set(['positive', 'neutral', 'negative'])
const ALLOWED_MIME: Record<string, string> = {
  'image/png': 'png',
  'image/jpeg': 'jpg',
  'image/webp': 'webp',
}
const MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024 // 2MB

// 인스턴스 메모리 기준 간단한 레이트리밋 (분당 쓰기 횟수 제한)
const writeHits = new Map<string, number[]>()
function rateLimited(key: string, limitPerMin: number): boolean {
  const now = Date.now()
  const cutoff = now - 60_000
  const arr = (writeHits.get(key) ?? []).filter((t) => t > cutoff)
  if (arr.length >= limitPerMin) {
    writeHits.set(key, arr)
    return true
  }
  arr.push(now)
  writeHits.set(key, arr)
  return false
}

function corsHeaders(req: Request): Record<string, string> {
  const origin = req.headers.get('origin') ?? ''
  const headers: Record<string, string> = {
    'Access-Control-Allow-Methods': 'GET, POST, PATCH, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, X-Beta-Code, X-Tester-Id, X-Admin-Secret',
    'Vary': 'Origin',
  }
  if (origin && ALLOWED_ORIGINS.has(origin)) {
    headers['Access-Control-Allow-Origin'] = origin
  }
  return headers
}

function json(req: Request, data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...corsHeaders(req) },
  })
}

function cleanStr(v: unknown, max: number): string {
  return typeof v === 'string' ? v.trim().slice(0, max) : ''
}

function cleanOpt(v: unknown, max: number): string | null {
  const s = cleanStr(v, max)
  return s ? s : null
}

function cleanTags(v: unknown): string[] {
  if (!Array.isArray(v)) return []
  const out: string[] = []
  for (const x of v) {
    if (typeof x !== 'string') continue
    const t = x.trim().slice(0, 40)
    if (t && !out.includes(t)) out.push(t)
    if (out.length >= 12) break
  }
  return out
}

function subPath(url: URL): string {
  // Supabase Edge Function 경로: /functions/v1/feedback-api/<subpath> 또는 /feedback-api/<subpath>
  return url.pathname
    .replace(/^\/functions\/v1\/feedback-api/, '')
    .replace(/^\/feedback-api/, '')
    .replace(/\/+$/, '') || '/'
}

const sb = createClient(SUPABASE_URL, SERVICE_KEY, {
  auth: { persistSession: false, autoRefreshToken: false },
})

Deno.serve(async (req: Request) => {
  if (req.method === 'OPTIONS') {
    return new Response(null, { status: 204, headers: corsHeaders(req) })
  }

  const url = new URL(req.url)
  const path = subPath(url)

  if (req.method === 'GET' && path === '/health') {
    return json(req, { ok: true, betaCodeRequired: Boolean(BETA_CODE) })
  }

  const isAdmin = Boolean(ADMIN_SECRET) && req.headers.get('x-admin-secret') === ADMIN_SECRET

  // 베타 코드 검증 (관리자 요청 제외)
  if (BETA_CODE && !isAdmin) {
    const given = (req.headers.get('x-beta-code') ?? '').trim()
    if (given !== BETA_CODE) {
      return json(req, { error: '베타 코드가 올바르지 않습니다.' }, 401)
    }
  }

  const testerId = (req.headers.get('x-tester-id') ?? '').trim()
  const hasTester = UUID_RE.test(testerId)

  // ---------- GET /posts : 공개 목록 + 내 비공개 글 ----------
  if (req.method === 'GET' && path === '/posts') {
    const category = url.searchParams.get('category') ?? ''
    const status = url.searchParams.get('status') ?? ''
    const sort = url.searchParams.get('sort') ?? 'latest'
    const q = (url.searchParams.get('q') ?? '').trim().slice(0, 80)
    const mine = url.searchParams.get('mine') === '1'
    const limit = Math.max(1, Math.min(50, Number(url.searchParams.get('limit') ?? 30) || 30))
    const offset = Math.max(0, Number(url.searchParams.get('offset') ?? 0) || 0)

    let query = sb
      .from('feedback_posts')
      .select(
        'id, category, status, visibility, title, description, author_alias, tester_id, ' +
          'feature_type, view_mode, severity, urgency, source_lang, target_lang, academic_domain, ' +
          'rating, sentiment, issue_tags, segment_kind, llm_model, llm_effort, prompt_version, ' +
          'layout_engine, layout_model, has_private_data, consent_training, upvote_count, comment_count, ' +
          'created_at, updated_at',
        { count: 'exact' },
      )

    if (mine) {
      if (!hasTester) return json(req, { posts: [], total: 0 })
      query = query.eq('tester_id', testerId)
    } else if (!isAdmin) {
      // 공개 글 + 작성자 본인의 비공개 글만 반환
      if (hasTester) {
        query = query.or(`visibility.eq.public,tester_id.eq.${testerId}`)
      } else {
        query = query.eq('visibility', 'public')
      }
    }

    if (CATEGORIES.has(category)) query = query.eq('category', category)
    if (STATUSES.has(status)) query = query.eq('status', status)
    if (q) {
      const safe = q.replace(/[,()%*]/g, ' ').trim()
      if (safe) query = query.or(`title.ilike.%${safe}%,description.ilike.%${safe}%`)
    }

    if (sort === 'upvotes') {
      query = query.order('upvote_count', { ascending: false }).order('created_at', { ascending: false })
    } else {
      query = query.order('created_at', { ascending: false })
    }

    const { data: rows, error, count } = await query.range(offset, offset + limit - 1)
    if (error) return json(req, { error: error.message }, 500)

    // 내가 추천한 글 표시
    let votedSet = new Set<string>()
    if (hasTester && rows && rows.length) {
      const ids = rows.map((r: any) => r.id)
      const { data: votes } = await sb
        .from('feedback_votes')
        .select('post_id')
        .eq('tester_id', testerId)
        .in('post_id', ids)
      votedSet = new Set((votes ?? []).map((v: any) => v.post_id))
    }

    const posts = (rows ?? []).map((r: any) => ({
      ...r,
      is_mine: hasTester && r.tester_id === testerId,
      voted: votedSet.has(r.id),
      tester_id: undefined, // 다른 테스터의 UUID는 응답에 노출하지 않는다
    }))
    return json(req, { posts, total: count ?? posts.length })
  }

  // ---------- GET /posts/:id : 상세 + 댓글 (+ 본인/관리자만 비공개 발췌) ----------
  const detailMatch = path.match(/^\/posts\/([0-9a-f-]{36})$/i)
  if (req.method === 'GET' && detailMatch) {
    const postId = detailMatch[1]
    const { data: post, error } = await sb.from('feedback_posts').select('*').eq('id', postId).maybeSingle()
    if (error) return json(req, { error: error.message }, 500)
    if (!post) return json(req, { error: '피드백을 찾을 수 없습니다.' }, 404)

    const isOwner = hasTester && post.tester_id === testerId
    if (post.visibility === 'private' && !isOwner && !isAdmin) {
      return json(req, { error: '비공개 피드백입니다.' }, 403)
    }

    const { data: comments } = await sb
      .from('feedback_comments')
      .select('id, author_alias, is_admin, body, created_at, tester_id')
      .eq('post_id', postId)
      .order('created_at', { ascending: true })

    let voted = false
    if (hasTester) {
      const { data: v } = await sb
        .from('feedback_votes')
        .select('post_id')
        .eq('post_id', postId)
        .eq('tester_id', testerId)
        .maybeSingle()
      voted = Boolean(v)
    }

    let privatePayload: Record<string, unknown> | null = null
    if (isOwner || isAdmin) {
      const { data: priv } = await sb
        .from('feedback_private_payloads')
        .select('source_text, model_output, user_correction, context_before, layout_payload, diagnostics, attachments')
        .eq('post_id', postId)
        .maybeSingle()
      if (priv) {
        // 첨부 이미지에 대해 1시간 유효 서명 URL 생성
        const signedAttachments = []
        for (const att of Array.isArray(priv.attachments) ? priv.attachments : []) {
          if (att && typeof att.path === 'string') {
            const { data: signed } = await sb.storage
              .from('feedback-attachments')
              .createSignedUrl(att.path, 3600)
            signedAttachments.push({ ...att, signed_url: signed?.signedUrl ?? null })
          }
        }
        privatePayload = { ...priv, attachments: signedAttachments }
      }
    }

    return json(req, {
      post: {
        ...post,
        is_mine: isOwner,
        voted,
        tester_id: undefined,
      },
      comments: (comments ?? []).map((c: any) => ({
        id: c.id,
        author_alias: c.author_alias,
        is_admin: c.is_admin,
        body: c.body,
        created_at: c.created_at,
        is_mine: hasTester && c.tester_id === testerId,
      })),
      private_payload: privatePayload,
    })
  }

  // ---------- POST /posts : 피드백 작성 ----------
  if (req.method === 'POST' && path === '/posts') {
    if (!hasTester) return json(req, { error: '유효한 테스터 식별자(X-Tester-Id)가 필요합니다.' }, 400)
    if (rateLimited(`post:${testerId}`, 10)) {
      return json(req, { error: '요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.' }, 429)
    }

    let body: any
    try {
      body = await req.json()
    } catch {
      return json(req, { error: '잘못된 JSON 형식입니다.' }, 400)
    }

    const category = cleanStr(body.category, 30)
    if (!CATEGORIES.has(category)) return json(req, { error: '올바른 카테고리를 선택해 주세요.' }, 400)

    const title = cleanStr(body.title, 150)
    if (title.length < 2) return json(req, { error: '제목은 2자 이상 입력해 주세요.' }, 400)

    const visibility = VISIBILITIES.has(body.visibility) ? body.visibility : 'public'
    const ratingNum = body.rating == null || body.rating === '' ? null : Number(body.rating)
    const rating = ratingNum != null && Number.isInteger(ratingNum) && ratingNum >= 1 && ratingNum <= 5 ? ratingNum : null
    const sentiment = SENTIMENTS.has(body.sentiment)
      ? body.sentiment
      : rating == null
        ? null
        : rating >= 4
          ? 'positive'
          : rating === 3
            ? 'neutral'
            : 'negative'

    const priv = body.private_payload && typeof body.private_payload === 'object' ? body.private_payload : null
    const attachments = Array.isArray(priv?.attachments)
      ? priv.attachments
          .filter((a: any) => a && typeof a.path === 'string' && a.path.startsWith(`${testerId}/`))
          .slice(0, 3)
      : []
    const hasPrivateData = Boolean(
      priv &&
        (cleanOpt(priv.source_text, 8000) ||
          cleanOpt(priv.model_output, 8000) ||
          cleanOpt(priv.user_correction, 8000) ||
          priv.layout_payload ||
          priv.diagnostics ||
          attachments.length > 0),
    )

    const postRow = {
      category,
      visibility,
      title,
      description: cleanStr(body.description, 4000),
      author_alias: cleanStr(body.author_alias, 40) || '익명 테스터',
      tester_id: testerId,
      feature_type: cleanOpt(body.feature_type, 50),
      view_mode: VIEW_MODES.has(body.view_mode) ? body.view_mode : null,
      severity: SEVERITIES.has(body.severity) ? body.severity : null,
      urgency: URGENCIES.has(body.urgency) ? body.urgency : null,
      source_lang: cleanStr(body.source_lang, 16) || 'en',
      target_lang: cleanStr(body.target_lang, 16) || 'ko',
      academic_domain: cleanOpt(body.academic_domain, 50),
      rating,
      sentiment,
      issue_tags: cleanTags(body.issue_tags),
      segment_kind: cleanOpt(body.segment_kind, 32),
      app_version: cleanOpt(body.app_version, 32),
      build_id: cleanOpt(body.build_id, 40),
      ai_engine: cleanOpt(body.ai_engine, 32),
      llm_model: cleanOpt(body.llm_model, 80),
      llm_effort: cleanOpt(body.llm_effort, 20),
      prompt_version: cleanOpt(body.prompt_version, 40),
      analysis_version: Number.isInteger(body.analysis_version) ? body.analysis_version : null,
      layout_engine: cleanOpt(body.layout_engine, 32),
      layout_model: cleanOpt(body.layout_model, 60),
      os_platform: cleanOpt(body.os_platform, 80),
      viewport: cleanOpt(body.viewport, 32),
      paper_hash: cleanOpt(body.paper_hash, 32),
      source_channel: body.source_channel === 'web_portal' ? 'web_portal' : 'desktop_app',
      has_private_data: hasPrivateData,
      consent_training: Boolean(body.consent_training),
    }

    const { data: inserted, error: insErr } = await sb
      .from('feedback_posts')
      .insert(postRow)
      .select('*')
      .single()
    if (insErr) return json(req, { error: insErr.message }, 500)

    if (hasPrivateData && priv) {
      const { error: privErr } = await sb.from('feedback_private_payloads').insert({
        post_id: inserted.id,
        tester_id: testerId,
        source_text: cleanOpt(priv.source_text, 8000),
        model_output: cleanOpt(priv.model_output, 8000),
        user_correction: cleanOpt(priv.user_correction, 8000),
        context_before: cleanOpt(priv.context_before, 4000),
        layout_payload: priv.layout_payload && typeof priv.layout_payload === 'object' ? priv.layout_payload : null,
        diagnostics: priv.diagnostics && typeof priv.diagnostics === 'object' ? priv.diagnostics : null,
        attachments,
      })
      if (privErr) {
        // 민감 페이로드 저장 실패 시 롤백 성격으로 게시글 정리
        await sb.from('feedback_posts').delete().eq('id', inserted.id)
        return json(req, { error: `첨부 데이터 저장 실패: ${privErr.message}` }, 500)
      }
    }

    return json(
      req,
      { post: { ...inserted, is_mine: true, voted: false, tester_id: undefined } },
      201,
    )
  }

  // ---------- POST /posts/:id/vote : 공감 토글 ----------
  const voteMatch = path.match(/^\/posts\/([0-9a-f-]{36})\/vote$/i)
  if (req.method === 'POST' && voteMatch) {
    if (!hasTester) return json(req, { error: '유효한 테스터 식별자가 필요합니다.' }, 400)
    if (rateLimited(`vote:${testerId}`, 30)) return json(req, { error: '요청이 너무 많습니다.' }, 429)

    const postId = voteMatch[1]
    const { data: existing } = await sb
      .from('feedback_votes')
      .select('post_id')
      .eq('post_id', postId)
      .eq('tester_id', testerId)
      .maybeSingle()

    let voted: boolean
    if (existing) {
      await sb.from('feedback_votes').delete().eq('post_id', postId).eq('tester_id', testerId)
      voted = false
    } else {
      const { error } = await sb.from('feedback_votes').insert({ post_id: postId, tester_id: testerId })
      if (error) return json(req, { error: error.message }, 400)
      voted = true
    }

    const { data: post } = await sb.from('feedback_posts').select('upvote_count').eq('id', postId).maybeSingle()
    return json(req, { voted, upvote_count: post?.upvote_count ?? 0 })
  }

  // ---------- POST /posts/:id/comments : 댓글 작성 ----------
  const commentMatch = path.match(/^\/posts\/([0-9a-f-]{36})\/comments$/i)
  if (req.method === 'POST' && commentMatch) {
    if (!hasTester && !isAdmin) return json(req, { error: '유효한 테스터 식별자가 필요합니다.' }, 400)
    if (rateLimited(`comment:${testerId || 'admin'}`, 15)) {
      return json(req, { error: '요청이 너무 많습니다.' }, 429)
    }

    const postId = commentMatch[1]
    let body: any
    try {
      body = await req.json()
    } catch {
      return json(req, { error: '잘못된 JSON 형식입니다.' }, 400)
    }
    const text = cleanStr(body.body, 3000)
    if (!text) return json(req, { error: '댓글 내용을 입력해 주세요.' }, 400)

    const { data: post } = await sb
      .from('feedback_posts')
      .select('id, visibility, tester_id')
      .eq('id', postId)
      .maybeSingle()
    if (!post) return json(req, { error: '피드백을 찾을 수 없습니다.' }, 404)
    if (post.visibility === 'private' && post.tester_id !== testerId && !isAdmin) {
      return json(req, { error: '비공개 피드백에는 댓글을 작성할 수 없습니다.' }, 403)
    }

    const { data: comment, error } = await sb
      .from('feedback_comments')
      .insert({
        post_id: postId,
        tester_id: hasTester ? testerId : null,
        author_alias: isAdmin ? cleanStr(body.author_alias, 40) || 'PaperLens 개발팀' : cleanStr(body.author_alias, 40) || '익명 테스터',
        is_admin: isAdmin,
        body: text,
      })
      .select('id, author_alias, is_admin, body, created_at')
      .single()
    if (error) return json(req, { error: error.message }, 500)
    return json(req, { comment: { ...comment, is_mine: !isAdmin } }, 201)
  }

  // ---------- POST /attachments : 비공개 스크린샷 업로드 ----------
  if (req.method === 'POST' && path === '/attachments') {
    if (!hasTester) return json(req, { error: '유효한 테스터 식별자가 필요합니다.' }, 400)
    if (rateLimited(`upload:${testerId}`, 10)) return json(req, { error: '업로드 요청이 너무 많습니다.' }, 429)

    let body: any
    try {
      body = await req.json()
    } catch {
      return json(req, { error: '잘못된 JSON 형식입니다.' }, 400)
    }
    const mime = cleanStr(body.mime, 40)
    const ext = ALLOWED_MIME[mime]
    if (!ext) return json(req, { error: 'PNG, JPEG, WebP 이미지만 첨부할 수 있습니다.' }, 400)

    const b64 = typeof body.data_base64 === 'string' ? body.data_base64 : ''
    if (!b64 || b64.length > Math.ceil(MAX_ATTACHMENT_BYTES * 1.4)) {
      return json(req, { error: '이미지는 2MB 이하만 첨부할 수 있습니다.' }, 400)
    }
    let bytes: Uint8Array
    try {
      const bin = atob(b64)
      bytes = new Uint8Array(bin.length)
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    } catch {
      return json(req, { error: '이미지 인코딩이 올바르지 않습니다.' }, 400)
    }
    if (bytes.byteLength === 0 || bytes.byteLength > MAX_ATTACHMENT_BYTES) {
      return json(req, { error: '이미지는 2MB 이하만 첨부할 수 있습니다.' }, 400)
    }

    const storagePath = `${testerId}/${crypto.randomUUID()}.${ext}`
    const { error } = await sb.storage
      .from('feedback-attachments')
      .upload(storagePath, bytes, { contentType: mime, upsert: false })
    if (error) return json(req, { error: `업로드 실패: ${error.message}` }, 500)

    return json(
      req,
      {
        attachment: {
          path: storagePath,
          mime,
          size: bytes.byteLength,
          width: Number.isInteger(body.width) ? body.width : null,
          height: Number.isInteger(body.height) ? body.height : null,
        },
      },
      201,
    )
  }

  // ---------- PATCH /posts/:id : 관리자 상태/학습 검수 상태 변경 ----------
  if (req.method === 'PATCH' && detailMatch) {
    if (!isAdmin) return json(req, { error: '관리자 권한이 필요합니다.' }, 403)
    const postId = detailMatch[1]
    let body: any
    try {
      body = await req.json()
    } catch {
      return json(req, { error: '잘못된 JSON 형식입니다.' }, 400)
    }
    const patch: Record<string, unknown> = {}
    if (STATUSES.has(body.status)) patch.status = body.status
    if (['pending', 'approved', 'rejected', 'exported'].includes(body.training_status)) {
      patch.training_status = body.training_status
    }
    if (typeof body.admin_note === 'string') patch.admin_note = body.admin_note.trim().slice(0, 1000)
    if (!Object.keys(patch).length) return json(req, { error: '변경할 항목이 없습니다.' }, 400)

    const { data, error } = await sb
      .from('feedback_posts')
      .update(patch)
      .eq('id', postId)
      .select('id, status, training_status, admin_note, updated_at')
      .single()
    if (error) return json(req, { error: error.message }, 500)
    return json(req, { post: data })
  }

  return json(req, { error: 'Not Found' }, 404)
})
