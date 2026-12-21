# PaperLens 피드백 게시판 — Supabase 설정 안내

로컬 PaperLens 앱(`/api/feedback/*` 프록시)과 향후 독립 웹 포털(`feedback.paperlens.app`)이 **하나의 Supabase DB + Edge Function**을 공유합니다.

## 1. 프로젝트 생성 및 스키마 적용

1. [Supabase](https://supabase.com)에서 무료 프로젝트를 생성합니다.
2. SQL Editor에서 `supabase/migrations/001_feedback_schema.sql` 전체를 실행합니다.
   - `feedback_posts` (공개 게시판 + 정형 메타데이터)
   - `feedback_private_payloads` (원문·번역 발췌·수정안·스크린샷·레이아웃 스냅샷 — 작성자 본인 & 관리자 전용)
   - `feedback_comments`, `feedback_votes`
   - `feedback-attachments` 비공개 Storage 버킷
   - `v_feedback_training_ready` 모델 개선용 조회 뷰

## 2. Edge Function 배포 및 Secrets 설정

```bash
supabase login
supabase link --project-ref <YOUR_PROJECT_REF>

# 베타 접근 코드 및 관리자 키 설정
supabase secrets set \
  FEEDBACK_BETA_CODE="paperlens-beta-2026" \
  FEEDBACK_ADMIN_SECRET="<랜덤-긴-문자열>" \
  FEEDBACK_ALLOWED_ORIGINS="https://feedback.paperlens.app"

# Edge Function 배포 (무로그인 익명 UUID + 베타 코드 검증을 함수 내부에서 수행하므로 --no-verify-jwt)
supabase functions deploy feedback-api --no-verify-jwt
```

배포가 끝나면 함수 URL은 다음 형식이 됩니다:

```text
https://<YOUR_PROJECT_REF>.supabase.co/functions/v1/feedback-api
```

## 3. PaperLens 앱 연결

두 가지 방법 중 하나를 선택합니다.

- **방법 A (배포판/환경변수 주입)**: 실행 환경에 아래 값을 설정하거나, 앱 내 피드백 게시판 상단 **연결 설정**에서 입력합니다.
  - `PAPERLENS_FEEDBACK_URL=https://<YOUR_PROJECT_REF>.supabase.co/functions/v1/feedback-api`
  - `PAPERLENS_FEEDBACK_BETA_CODE=paperlens-beta-2026`
- **방법 B (앱 UI)**: 서재 왼쪽 하단 **피드백** → 오른쪽 위 **연결 설정**에서 서버 주소와 베타 코드를 입력해 저장(`data/settings.json`에 보관).

## 4. 무료 티어 자동 일시정지(7일 비활성) 방지

무료 프로젝트는 7일간 트래픽이 없으면 일시정지됩니다. GitHub Actions 등에 주 2회 헬스체크를 걸어 두면 방지할 수 있습니다:

```yaml
on:
  schedule:
    - cron: '0 3 * * 1,4'
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: curl -fsS "https://<YOUR_PROJECT_REF>.supabase.co/functions/v1/feedback-api/health"
```

## 5. 모델 개선용 데이터 내보내기

Supabase Table Editor에서 검수한 항목의 `training_status`를 `approved`로 바꾼 뒤, 개발자 PC에서 아래 명령을 실행합니다:

```powershell
$env:SUPABASE_URL = "https://<YOUR_PROJECT_REF>.supabase.co"
$env:SUPABASE_SERVICE_ROLE_KEY = "<service_role_key>"
.venv\Scripts\python.exe tools\dev\export_feedback.py --dry-run
.venv\Scripts\python.exe tools\dev\export_feedback.py --out ..\PaperLens_work\feedback_dataset --mark-exported
```

생성되는 파일:
- `translation_pairs.jsonl`: 원문(`prompt`) + 모델 출력(`rejected`) + 사용자 개선안(`chosen`) (SFT/DPO 바로 활용)
- `eval_cases.jsonl`: 저평점·태그 지정된 번역/요약/질문 회귀 평가 케이스
- `layout_feedback.jsonl`: `PaperLens_layout`의 `reports.jsonl`과 호환되는 레이아웃 오류 케이스
