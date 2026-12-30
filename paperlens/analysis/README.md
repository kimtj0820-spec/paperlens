# paperlens/analysis/ (PDF 분석기)

PDF를 블록·문단(segments) 구조 `data\papers\<id>\structure.json`으로 만든다. 번역은 문단 번호에 붙는다.
들머리는 `analyze.py`(`analyze_for`·`analyze_pdf`), 예전 분석을 새 결과와 맞추는 곳은 `reanalyze.py`와 `migrate.py`.
파일마다 맡은 일과 부르는 차례는 [`__init__.py`](__init__.py) 머리글과 각 파일 머리글에 있다.

| 무엇 | 파일 |
|---|---|
| 판 번호, 자료형, 함께 쓰는 도우미 / 글 종류를 알아보는 정규식 | `common.py` / `patterns.py` |
| 글자·줄 뽑기, 글 조립(수식·첨자) | `font_maps.py`, `raw_lines.py`, `line_order.py`, `rich_text.py` |
| 상자: 문단·식·그림·표·캡션, 단과 읽는 순서 | `prose_rows.py`, `columns.py`, `paragraphs.py`, `formulas.py`, `figures.py` |
| 내 레이아웃 모델 길 | `layout_model.py`, `text_rules.py`, `own_model.py` |
| 글을 믿을 수 없는 쪽: 판정 / 쪽 그림에서 읽은 글로 되살리기 | `quality.py` / `restore.py` |
| 한 쪽 → 문서 전체 | `page_raw.py`, `overlay.py`, `segments.py`, `postprocess.py`, `outline.py` |
| 다시 분석, 번역 옮기기 | `reanalyze.py`, `migrate.py` |

## 레이아웃 엔진

- 새 논문은 내 레이아웃 모델(`engine="own"`, `layout_model.py`의 onnxruntime + `text_rules.py`), 예전 논문은 PyMuPDF Layout.
- **논문마다 처음 쓴 엔진과 모델 판을 지킨다**(`engine_for`, 결과의 `layout`). 판을 올려도 엔진은 안 바뀐다.
- 모델 파일은 `paperlens\models\`에 손으로 놓는다(git 밖). 판과 sha256은 `models\layout.json`.
  없거나 깨지면 새 논문은 옛 모델로, 내 모델로 분석했던 논문은 다시 분석하지 않고 둔다.
- 새 판을 넣을 때는 판을 더하고 `default`만 바꾼다. 예전 판의 설정과 파일은 지우지 않는다.
- `PAPERLENS_LAYOUT=pymupdf`면 새 논문도 옛 모델. 지금 상태는 `/api/health`의 `layout`.

## 그림에서 되살린 쪽(Vision LLM 모드)

- `quality.page_fault`가 스캔·글꼴 깨진 쪽, 스캔 그림 위의 옛 OCR 글자를 쓰는 쪽(`ocr`)을 찾아 `bad_text` 경고로만 알린다. 정상 쪽의 결과는 바이트까지 그대로여야 한다.
- `ocr`은 그림이 쪽의 80% 넘게 덮고 숨은 글자(render mode 3)가 절반을 넘는 쪽. 덮는 비율은 이미지 넓이의 합으로 본다(띠로 쪼갠 스캔). `scanned` 경고와 `image_cover`는 전처럼 가장 큰 이미지다.
  먼저 물을지(`warn`)는 `quality.ask`가 정한다. 그림뿐인 쪽(`picture`)과 기능어만 적은 쪽(`words`: 표·코드·이름 목록)은 따로 센다.
- 스캔과 그림 쪽은 글자 수로 못 가른다. 걸린 쪽에서만 레이아웃 모델을 한 번 더 불러 그림 속에 글 상자가 있는지 본다.
- 기능어(`quality._COMMON`)는 언어마다 따로 센다. 한 묶음으로 합치면 깨진 글이 우연히 맞아 놓친다. 언어를 더할 때는 `vision-mode.md`의 '감지'대로 깨진 표본도 잰다.
- 읽은 글은 논문 폴더의 `vision.json`에 따로 있고 `analyze_for(…, restored=pages)`로 넣는다. **다시 분석하는 모든 곳에서 함께 넘긴다**(빠뜨리면 되살린 글이 사라진다).
- 되살린 쪽은 저장된 상자를 쓰고 모델을 다시 부르지 않는다. 그 논문은 옛 모델로 분석했더라도 내 모델로 바뀐다(`engine_for`).
- 되살린 줄의 글자 자리는 짐작이다. 이것으로 원문 수식 그림을 자르지 않는다(mb·ub는 None, `restore.line_text`).

## 지킬 규칙

- **`ANALYSIS_VERSION`(지금 값은 `common.py`)을 올리면 앱을 켤 때 모든 논문을 다시 분석한다.** 번역이 있는 논문은
  번역이 버려지지 않고 다시 번역할 문단이 아주 적을 때만 새 결과를 쓴다(`migrate.plan`, `migrate.acceptable`).
- 한두 편만 바뀌면 판을 올리지 말고 그 논문만 '다시 분석'한다(`POST /api/papers/{id}/reanalyze?force=true`).
- `LAYOUT_VERSION`만 올리면 앱이 갱신하지 않는다. 분석 판도 올린다.
- 저장된 분석이 바뀌는 고침은 실제 논문의 복사본에서 `tools\dev\dryrun_reanalyze.py`로 먼저 잰다
  (버려지는 번역·다시 번역할 문단 수). 다시 번역은 사용량이 든다.
- 결과는 증상이 아니라 원인을 일반 규칙으로 고친다. 한 논문에 맞춘 규칙은 다른 논문에서 터진다.
- 바꿔 끼우는 값은 모듈을 거쳐 읽는다: `common.ANALYSIS_VERSION`·`LAYOUT_VERSION`, `analyze.DEFAULT_ENGINE`,
  `own_model.OWN_STEPS`, `layout_model.detect`·`DEFAULT`·`CONF`·`use`·`_sess`.
- `layout_model.py`는 학습 때와 같은 방식으로 쪽을 그려 넣는다. 여기를 바꾸면 모델 점수가 달라진다.
- `ai`를 불러오지 않는다(`ai`가 `migrate`를 쓴다).

## 겪은 함정

- 조건에 맞는 것이 하나도 없으면 `min()`·`max()`가 터져 그 논문 분석이 통째로 실패한다. 빈 목록을 먼저 본다.
- 글자 정보가 틀리거나 없는 글꼴이 많다(Type1, 수식 글꼴, 글리프 이름만 있는 부분 글꼴). 글자표를 고칠 때는
  글꼴별로만 바꾸고, **글만 보지 말고 수식 그림 자리(mb·mw)도 전후를 견준다.**
- MuPDF가 16비트로 자른 글자(수학 기울임이 한글로 보임)는 `_cut_math_glyphs`가 되돌린다. pdf.js 쪽은 `vite.config.ts`.
- 제어 문자는 □로 본다(분석기가 `\x00`·`\x01`을 표시로 쓴다). □는 화면에서 원문 그림으로 보인다.
- 영역 배정을 고칠 때는 저장해 둔 레이아웃 결과(캐시) 없이 새로 분석해 비교한다.
- **분석 결과만 보지 말고 번역 칸과 겹쳐 보기가 그리는 모습도 본다.** 그림 속 글을 문단마다 두었더니 화면에 조각 그림이 늘었다.
- 그림 속 이름표·범례는 번역하지 않고 그림에 합친다.
- 모델은 'Abstract' 머리글 없는 초록을 저자로 답하기도 한다. `_pp_front` 끝에서 산문이고 소속 낱말이 없는 저자 상자를 초록으로 고친다(1~2쪽에 초록 상자나 'Abstract' 머리글이 이미 있으면 하지 않는다).

## 고친 뒤

```
.venv\Scripts\python.exe tests\test_guard_and_export.py
.venv\Scripts\python.exe tests\test_layout_model.py
.venv\Scripts\python.exe tests\test_restore.py
```

`test_layout_model.py`와 `test_restore.py`는 `models\full-v4.onnx`가 있어야 돈다. 시험 함수를 더하면 파일 맨 아래 목록에도 넣는다.
