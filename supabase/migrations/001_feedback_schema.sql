-- PaperLens 피드백 게시판 + 모델 개선 데이터 파이프라인 스키마 (Supabase / PostgreSQL)
-- 하이브리드 구조: 로컬 PaperLens 앱 프록시 및 향후 공개 웹 포털이 동일한 DB와 Edge Function을 공유한다.
-- 공개 게시판 필드(feedback_posts)와 민감/모델 학습용 발췌(feedback_private_payloads)를 1:1 분리한다.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1) 공개 게시판 글 (민감한 논문 원문·스크린샷은 절대 이 테이블에 넣지 않는다)
CREATE TABLE IF NOT EXISTS public.feedback_posts (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  category          TEXT NOT NULL CHECK (category IN ('bug', 'translation_ai', 'layout', 'feature')),
  status            TEXT NOT NULL DEFAULT 'new'
                    CHECK (status IN ('new', 'triaged', 'in_progress', 'resolved', 'wont_fix', 'duplicate')),
  visibility        TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'private')),
  title             TEXT NOT NULL CHECK (char_length(trim(title)) BETWEEN 2 AND 150),
  description       TEXT NOT NULL DEFAULT '' CHECK (char_length(description) <= 4000),
  author_alias      TEXT NOT NULL DEFAULT '익명 테스터' CHECK (char_length(author_alias) <= 40),
  tester_id         UUID NOT NULL,

  -- 핵심 정형 메타데이터 (SQL 필터링 · 집계 · 모델 분석용)
  feature_type      TEXT,
  view_mode         TEXT CHECK (view_mode IS NULL OR view_mode IN ('pdf', 'overlay', 'split', 'text')),
  severity          TEXT CHECK (severity IS NULL OR severity IN ('critical', 'normal', 'minor')),
  urgency           TEXT CHECK (urgency IS NULL OR urgency IN ('must', 'nice', 'idea')),
  source_lang       TEXT NOT NULL DEFAULT 'en',
  target_lang       TEXT NOT NULL DEFAULT 'ko',
  academic_domain   TEXT,
  rating            SMALLINT CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
  sentiment         TEXT CHECK (sentiment IS NULL OR sentiment IN ('positive', 'neutral', 'negative')),
  issue_tags        TEXT[] NOT NULL DEFAULT '{}',
  segment_kind      TEXT,

  -- 모델 · 프롬프트 · 분석기 버전 재현성 메타데이터
  app_version       TEXT,
  build_id          TEXT,
  ai_engine         TEXT,
  llm_model         TEXT,
  llm_effort        TEXT,
  prompt_version    TEXT,
  analysis_version  INTEGER,
  layout_engine     TEXT,
  layout_model      TEXT,
  os_platform       TEXT,
  viewport          TEXT,
  paper_hash        TEXT,
  source_channel    TEXT NOT NULL DEFAULT 'desktop_app'
                    CHECK (source_channel IN ('desktop_app', 'web_portal')),

  -- 데이터 거버넌스 및 게시판 통계
  has_private_data  BOOLEAN NOT NULL DEFAULT false,
  consent_training  BOOLEAN NOT NULL DEFAULT false,
  training_status   TEXT NOT NULL DEFAULT 'pending'
                    CHECK (training_status IN ('pending', 'approved', 'rejected', 'exported')),
  upvote_count      INTEGER NOT NULL DEFAULT 0,
  comment_count     INTEGER NOT NULL DEFAULT 0,
  admin_note        TEXT,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2) 민감 · 모델 학습용 비공개 페이로드 (작성자 본인 & 관리자 service_role만 조회)
CREATE TABLE IF NOT EXISTS public.feedback_private_payloads (
  post_id           UUID PRIMARY KEY REFERENCES public.feedback_posts(id) ON DELETE CASCADE,
  tester_id         UUID NOT NULL,
  source_text       TEXT CHECK (source_text IS NULL OR char_length(source_text) <= 8000),
  model_output      TEXT CHECK (model_output IS NULL OR char_length(model_output) <= 8000),
  user_correction   TEXT CHECK (user_correction IS NULL OR char_length(user_correction) <= 8000),
  context_before    TEXT CHECK (context_before IS NULL OR char_length(context_before) <= 4000),
  layout_payload    JSONB,
  diagnostics       JSONB,
  attachments       JSONB NOT NULL DEFAULT '[]'::jsonb,
  pii_scrubbed      BOOLEAN NOT NULL DEFAULT false,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 3) 댓글 (개발자 공식 답변은 is_admin = true)
CREATE TABLE IF NOT EXISTS public.feedback_comments (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  post_id           UUID NOT NULL REFERENCES public.feedback_posts(id) ON DELETE CASCADE,
  tester_id         UUID,
  author_alias      TEXT NOT NULL DEFAULT '익명 테스터' CHECK (char_length(author_alias) <= 40),
  is_admin          BOOLEAN NOT NULL DEFAULT false,
  body              TEXT NOT NULL CHECK (char_length(trim(body)) BETWEEN 1 AND 3000),
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 4) 공감(추천) 중복 방지
CREATE TABLE IF NOT EXISTS public.feedback_votes (
  post_id           UUID NOT NULL REFERENCES public.feedback_posts(id) ON DELETE CASCADE,
  tester_id         UUID NOT NULL,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (post_id, tester_id)
);

-- 인덱스
CREATE INDEX IF NOT EXISTS idx_fb_posts_cat_status ON public.feedback_posts (category, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fb_posts_tester     ON public.feedback_posts (tester_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fb_posts_upvotes    ON public.feedback_posts (upvote_count DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fb_posts_training   ON public.feedback_posts (consent_training, training_status, category);
CREATE INDEX IF NOT EXISTS idx_fb_posts_model_ver  ON public.feedback_posts (llm_model, prompt_version, rating);
CREATE INDEX IF NOT EXISTS idx_fb_posts_tags_gin   ON public.feedback_posts USING GIN (issue_tags);
CREATE INDEX IF NOT EXISTS idx_fb_comments_post    ON public.feedback_comments (post_id, created_at ASC);

-- updated_at 자동 갱신
CREATE OR REPLACE FUNCTION public.fb_touch_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_fb_posts_updated_at ON public.feedback_posts;
CREATE TRIGGER trg_fb_posts_updated_at
  BEFORE UPDATE ON public.feedback_posts
  FOR EACH ROW EXECUTE FUNCTION public.fb_touch_updated_at();

-- 추천 수 동기화 트리거
CREATE OR REPLACE FUNCTION public.fb_sync_upvote_count()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    UPDATE public.feedback_posts SET upvote_count = upvote_count + 1 WHERE id = NEW.post_id;
    RETURN NEW;
  ELSIF TG_OP = 'DELETE' THEN
    UPDATE public.feedback_posts SET upvote_count = GREATEST(0, upvote_count - 1) WHERE id = OLD.post_id;
    RETURN OLD;
  END IF;
  RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_fb_votes_sync ON public.feedback_votes;
CREATE TRIGGER trg_fb_votes_sync
  AFTER INSERT OR DELETE ON public.feedback_votes
  FOR EACH ROW EXECUTE FUNCTION public.fb_sync_upvote_count();

-- 댓글 수 동기화 트리거
CREATE OR REPLACE FUNCTION public.fb_sync_comment_count()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    UPDATE public.feedback_posts SET comment_count = comment_count + 1 WHERE id = NEW.post_id;
    RETURN NEW;
  ELSIF TG_OP = 'DELETE' THEN
    UPDATE public.feedback_posts SET comment_count = GREATEST(0, comment_count - 1) WHERE id = OLD.post_id;
    RETURN OLD;
  END IF;
  RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_fb_comments_sync ON public.feedback_comments;
CREATE TRIGGER trg_fb_comments_sync
  AFTER INSERT OR DELETE ON public.feedback_comments
  FOR EACH ROW EXECUTE FUNCTION public.fb_sync_comment_count();

-- Row Level Security: 모든 클라이언트 접근은 Edge Function(service_role)을 통해서만 수행하도록
-- anon/authenticated 직접 접근을 기본 차단(deny-by-default)해 민감 데이터 노출과 베타 코드 우회를 막는다.
ALTER TABLE public.feedback_posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.feedback_private_payloads ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.feedback_comments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.feedback_votes ENABLE ROW LEVEL SECURITY;

-- 스크린샷 전용 비공개 Storage 버킷 (최대 2MB, PNG/JPEG/WebP만 허용)
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'feedback-attachments',
  'feedback-attachments',
  false,
  2097152,
  ARRAY['image/png', 'image/jpeg', 'image/webp']
)
ON CONFLICT (id) DO NOTHING;

-- 모델 개선용 분석 뷰 (Supabase Studio / SQL Editor에서 바로 현황 확인)
CREATE OR REPLACE VIEW public.v_feedback_training_ready AS
SELECT
  p.id,
  p.category,
  p.feature_type,
  p.view_mode,
  p.source_lang,
  p.target_lang,
  p.academic_domain,
  p.rating,
  p.sentiment,
  p.issue_tags,
  p.segment_kind,
  p.ai_engine,
  p.llm_model,
  p.llm_effort,
  p.prompt_version,
  p.analysis_version,
  p.layout_engine,
  p.layout_model,
  p.training_status,
  p.created_at,
  pr.source_text,
  pr.model_output,
  pr.user_correction,
  pr.context_before,
  pr.layout_payload,
  pr.attachments
FROM public.feedback_posts p
LEFT JOIN public.feedback_private_payloads pr ON pr.post_id = p.id
WHERE p.consent_training = true;
