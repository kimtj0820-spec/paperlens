# paperlens/export/ (내보내기)

| 파일 | 맡은 일 |
|---|---|
| `pdf_export.py` | 번역본 PDF: 화면이 잰 덮개·글자·수식 그림 자리를 원문 PDF에 그대로 놓는다 |
| `xlsx_export.py` | 여러 논문 요약을 엑셀로(논문 한 줄, 요약 항목 한 칸). AI를 부르지 않는다 |
| `md_export.py` | 같은 값을 Markdown 파일 하나로 |

주소는 `server/routes/export.py`(엑셀·Markdown)와 `server/routes/pdf.py`(번역본 PDF).
번역본 PDF의 자리 재기는 화면 쪽 `frontend/src/reader/pdf/pdfexport.ts`가 한다. 줄 나눔과 글자 간격은
화면에서 이미 정해졌으므로 여기서 다시 계산하지 않는다. 둘을 같이 고친다.

## 번역본 PDF 만드는 법

- 화면(`pdfexport.ts`)이 겹쳐 보기를 화면 밖에 그려 글자 하나하나의 자리를 잰다.
- 서버(`pdf_export.py`)가 원문 PDF 위 같은 자리에 같은 글꼴로 놓는다.
- PDF용 글꼴은 화면 글꼴을 TTF로 바꾼 `paperlens/fonts/`다(명조는 굵기 400·700으로 고정).
- 그 글꼴에 없는 글자는 윈도우 글꼴(Cambria, Segoe UI Symbol, 바탕)로 채운다.

## 겪은 함정 (바꾸지 말 것)

- PyMuPDF의 글자 지우기(redaction)는 덮개에 조금 걸친 이웃 수식의 글자까지 통째로 지운다. 그래서 **덮기만 한다.**
- `show_pdf_page`로 원문 조각을 옮기면 그 쪽의 그림·도형이 통째로 복사되어 파일이 두 배가 된다.
  그래서 글 속 수식은 400dpi 그림이다(아주 크게 확대하면 조금 흐리다. 코드에 `shortcut:` 주석).
- 글꼴에 없는 글자는 대체 글꼴을 쓴다. 맥에는 윈도우 글꼴이 없어 `MAC_FONTS`에서 찾고, 없으면 다음 글꼴로 넘어간다.
- 엑셀·Markdown의 저자 줄은 `&amp;` 같은 글자를 되돌리지 않는다(`rich_text.plain_from_rich`를 쓰면 된다).

## 고친 뒤

`tests\test_guard_and_export.py`(번역본 PDF, 엑셀, Markdown).
