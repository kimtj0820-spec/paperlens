// 화면 글자(한국어): 사용 가이드·첫 투어(Onboarding.tsx)와 읽기 화면의 샘플·안내 글. 열쇠 앞머리 'gd.'
// 굵은 글씨·코드가 끼는 문장은 그 조각을 감싸는 함수를 받아 차례대로 놓은 배열을 돌려준다
import type { ReactNode } from 'react'

type Wrap = (s: string) => ReactNode

export const koGuide = {
  // ----- 첫 투어(ReaderTour) -----
  'gd.tour.overlay': {
    title: '원문 모양 그대로 겹쳐 보기 & PDF 저장',
    body: '하단 막대에서 원문·겹쳐 보기·대조·번역을 한 번에 전환합니다. "겹쳐 보기" 버튼에 마우스를 올리면 원문 나란히 보기와 번역본 PDF 저장 막대가 열려요.',
    tip: '단축키: 1 원문 · 2 겹쳐 보기 · 3 대조 · 4 번역 · D 원문 나란히',
  },
  'gd.tour.select': {
    title: '드래그로 형광펜·질문, 그림 클릭으로 노트',
    body: '궁금한 문장을 드래그하면 형광펜·밑줄·쉽게 설명·질문하기 막대가 뜹니다. 그림이나 표를 클릭하면 바로 노트에 넣거나 AI 설명을 들을 수 있어요.',
    tip: '번역에 칠한 형광펜은 원문으로 전환해도 뜻이 같은 구절에 자동 연결됩니다.',
  },
  'gd.tour.region': {
    title: '파란 링크 호버 미리보기 & 영역 질문',
    body: '본문의 Fig. 1, Eq. (1), [1] 같은 파란 링크에 마우스를 1초 올리면 페이지 이동 없이 원본을 미리 봅니다. 수식이나 복잡한 그림은 ⬚ 영역 질문으로 네모를 그려 물어보세요.',
    tip: '단축키: R 영역 질문 · M 포스트잇 메모 · Ctrl+F 원문 검색',
  },
  'gd.tour.ai': {
    title: '근거 문장으로 점프하는 요약 & 질문 패널',
    body: '오른쪽 AI 패널의 요약과 답변에는 p.1, p.2 같은 근거 칩이 붙습니다. 칩을 누르면 해당 원문 문장으로 바로 이동하고, 상단 "읽던 곳으로"로 되돌아올 수 있어요.',
    tip: '단축키: A AI 패널 · S 요약 · Q 질문 · N 노트 · Backspace 읽던 곳으로',
  },
  'gd.tour.aria': 'PaperLens 핵심 기능 안내',
  'gd.tour.step': (n: number, total: number) => `빠른 안내 ${n} / ${total}`,
  'gd.tour.closeAria': '안내 닫기',
  'gd.tour.skipTitle': '건너뛰기 (Esc)',
  'gd.tour.skip': '건너뛰기',
  'gd.tour.prev': '이전',
  'gd.tour.next': '다음',
  'gd.tour.start': '시작하기',

  // ----- 사용 가이드(GuideModal) -----
  'gd.title': 'PaperLens 사용 가이드',
  'gd.reopenHint': '읽기 화면 어디서나 ? 키로 다시 열 수 있어요',
  'gd.closeTitle': '닫기 (Esc)',
  'gd.tabsAria': '가이드 탭',
  'gd.tab.features': '핵심 기능 한눈에',
  'gd.tab.shortcuts': '단축키 치트시트',
  'gd.tab.installWeb': '로컬 무료 설치 (GitHub)',
  'gd.tab.install': '설치·팁 & 후원',
  'gd.tab.installNoSponsor': '설치·팁',

  'gd.card.overlay': {
    title: '겹쳐 보기 & 번역본 PDF 저장',
    desc: '그림·수식·표는 원문 그대로 두고 문단 자리에 한국어 번역을 겹쳐 봅니다. 하단 "겹쳐 보기" 버튼에 마우스를 올리면 원문 나란히 보기와 PDF로 저장이 나타납니다.',
  },
  'gd.card.select': {
    title: '드래그 형광펜 · 쉽게 설명 · 질문',
    desc: '원문이나 번역을 드래그하면 색 형광펜(오래 올리면 밑줄), 메모, 쉽게 설명, 질문하기가 뜹니다. 답변 카드는 문단 바깥 여백에 붙어 본문을 가리지 않습니다.',
  },
  'gd.card.region': {
    title: '링크 미리보기 & 영역 질문',
    desc: 'Fig. 1, Table 1, Eq. (1), [3]에 마우스를 1초 올리면 페이지 이동 없이 원본을 미리 봅니다. 수식·그림은 하단 ⬚ 영역 질문으로 네모를 그려 물어보세요.',
  },
  'gd.card.notes': {
    title: '근거가 찍히는 요약 & 그림 노트',
    desc: '요약과 AI 답변의 p.3 칩을 누르면 근거 문장으로 점프하고 노랗게 표시합니다. 원문의 그림·표를 클릭해 "노트에 넣기"로 논문별 연구 노트를 만드세요.',
  },
  'gd.card.library': {
    title: '서재 검색 · 폴더 추천 · 내보내기',
    desc: '제목·저자·학술지·키워드로 즉시 찾고, 폴더 추천받기와 Excel(.xlsx)·Markdown(.md) 요약을 한 번에 내보낼 수 있습니다.',
  },
  'gd.card.multi': {
    title: '여러 논문 비교 대화 (최대 30편)',
    desc: '서재 왼쪽 하단 "여러 논문 대화"에서 폴더나 논문 여러 편을 묶어 방법론·결과를 비교하고, 근거 칩으로 각 논문 원문으로 바로 이동합니다.',
  },
  'gd.replayTour': '4스텝 화면 투어 다시 보기',
  'gd.trySample': '샘플 논문으로 바로 체험하기',
  'gd.toolbarHint': '하단 도구막대가 숨으면 아래 가운데로 마우스를 가져가거나 📌 버튼으로 고정하세요.',

  'gd.sc.off': '꺼짐',
  'gd.sc.openGuide': '사용 가이드 / 단축키 열기',
  'gd.sc.edit': '설정에서 단축키 직접 바꾸기 →',

  'gd.install.lead': (b: Wrap) => [
    'PaperLens는 ',
    b('내 컴퓨터(127.0.0.1)에서 무료로 실행하는 오픈소스 앱'),
    '입니다. 내 Claude Pro/Max 구독(Claude Code)을 그대로 연동하므로 ',
    b('별도 API 과금 없이'),
    ' 무제한 논문을 번역·요약·비교할 수 있습니다.',
  ],
  'gd.install.s1t': '1. GitHub에서 최신 릴리스 내려받기',
  'gd.install.s1': 'Windows 또는 Apple Silicon Mac(M1 이상)용 압축 파일을 받아 원하는 폴더에 풉니다.',
  'gd.install.s2t': '2. 더블클릭으로 자동 준비',
  'gd.install.s2': (c: Wrap) => ['Windows는 ', c('start.bat'), ', Mac은 ', c('start.command'), '를 더블클릭하면 Python·패키지·Claude Code 로그인까지 안내합니다.'],
  'gd.install.s3t': '3. 무제한 로컬 서재 시작',
  'gd.install.s3': '논문 PDF, 번역본, 형광펜, 노트가 모두 내 컴퓨터 안에만 영구 저장되며 광고도 전혀 없습니다.',
  'gd.install.get': 'GitHub에서 무료 설치하기',
  'gd.install.repo': 'GitHub 저장소',

  // ----- 읽기 화면(Reader.tsx)의 샘플·체험판 안내 -----
  'gd.ahaSample': '겹쳐 보기 번역과 근거 요약이 마음에 드셨나요? 내 PC에 무료로 설치하면 모든 논문에 제한 없이 쓸 수 있어요.',
  'gd.samplePdfFlash': '샘플 논문은 미리보기 전용입니다. 내 PDF를 올리거나 GitHub 로컬 설치판에서 번역본 PDF를 저장해 보세요.',
  'gd.samplePdfAha': '번역본 PDF 저장은 내 논문이나 GitHub 무료 로컬 설치판에서 무제한으로 쓸 수 있어요.',
  'gd.sampleChipTitle': '오픈액세스 체험 논문(AI 사용량 0)',
  'gd.sampleChip': '샘플 체험',
  'gd.pdfFeature': '번역본 PDF 저장',
}
