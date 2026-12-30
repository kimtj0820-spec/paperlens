"""PDF 분석기. 들머리는 analyze.py(analyze_for·analyze_pdf), 이미 있는 분석을 새 결과와 맞추는 곳은 reanalyze.py와 migrate.py.

이름을 다시 내보내지 않는다: 늘 맡은 파일을 거쳐 부른다(analyze.analyze_for). ai를 불러오지 않는다(ai/texts.py와 ai/flaws.py가 migrate를 쓴다).
바꿔 끼우는 값은 한 곳에만 있고 그 모듈을 거쳐 읽는다(복사해 오면 바꾼 것이 조용히 안 먹는다): common.ANALYSIS_VERSION·LAYOUT_VERSION,
analyze.DEFAULT_ENGINE, own_model.OWN_STEPS, layout_model.DEFAULT·CONF·detect.

아래쪽 파일이 위쪽 파일을 부른다(거꾸로 부르지 않는다):
  common, patterns, font_maps                  함께 쓰는 자료형과 도우미, 글 종류 정규식, 글꼴과 글자 지도
  raw_lines, line_order, rich_text             글자·줄 뽑기, 줄 차례, 줄을 글로 조립(수식·첨자)
  prose_rows, columns                          문장인지 식인지, 단과 읽기 순서
  paragraphs, formulas, figures                상자 나누기·고치기(문단, 식, 그림·표·캡션)
  text_rules, layout_model, own_model          내 레이아웃 모델 길
  quality, restore                             글을 믿을 수 없는 쪽 판정, 쪽 그림에서 읽은 글로 되살리기
  page_raw                                     한 쪽 분석
  overlay, segments, postprocess, outline      겹쳐 보기 정보, 문단 목록, 문서 전체 보정, 목차
  analyze, reanalyze                           들머리, 다시 분석. migrate(번역 옮기기)는 따로 선다
"""
