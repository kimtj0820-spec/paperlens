// 화면 글자(한국어): 랜딩(Landing.tsx). 열쇠 앞머리 'lp.'
// 글 속에 굵은 글씨·코드·링크가 끼는 문장은 그 조각을 받아 차례대로 놓은 배열을 돌려준다(b: 굵게, c: 코드, m: 형광펜, x: 파란 링크)
import type { ReactNode } from 'react'

type Wrap = (s: string) => ReactNode

export const koLanding = {
  'lp.docTitle': 'PaperLens — 원문 레이아웃 그대로 읽는 AI 논문 도구',

  // -- 위쪽 줄 --
  'lp.nav.aria': '섹션 이동',
  'lp.nav.features': '주요 기능',
  'lp.nav.trust': '왜 무료인가요?',
  'lp.nav.compare': '체험판 vs 설치판',
  'lp.nav.sponsor': '후원',
  'lp.theme': '화면 밝기',
  'lp.themeTitle': '밝은/어두운 화면 전환',
  'lp.openApp': '내 체험 서재 열기',
  'lp.tryFree': '무료 체험하기',

  // -- 첫 화면 --
  'lp.eyebrow': '연구자를 위한 로컬 오픈소스 논문 읽기·번역·AI 분석 도구',
  'lp.h1a': '영어 논문, PDF 모양 그대로',
  'lp.h1b': '한국어로 읽고 바로 물어보세요.',
  'lp.lead': (b: Wrap) => [
    '수식·그림·표는 원문 그대로 지키고 문단만 한국어로 겹쳐 보여 줍니다. 근거 문장으로 바로 점프하는 요약과 인라인 AI 질문까지 — 내 컴퓨터에서 내 Claude 구독으로 돌려 ',
    b('별도 API 과금 없이 무료'),
    '로 쓰세요.',
  ],
  'lp.cta.sample': '샘플 논문 10초 만에 열어보기',
  'lp.cta.upload': (n: number) => `내 논문 ${n}편 무료 체험하기`,
  'lp.getInstall': 'Windows / Mac 무료 설치판 받기 (GitHub)',
  'lp.guide': '전체 기능 가이드 보기',

  // -- 미리보기 창 --
  'lp.sc.aria': 'PaperLens 화면 미리보기',
  'lp.sc.tabsAria': '미리보기 기능 전환',
  'lp.sc.tab1': '① 원문 ↔ 겹쳐 보기 비교',
  'lp.sc.tab2': '② 근거 문장 요약',
  'lp.sc.tab3': '③ 그림·수식 호버 미리보기',
  'lp.sc.try': '직접 써보기 →',
  'lp.ov.meta': 'arXiv 2024 · PaperLens 겹쳐 보기 (수식·그림 원문 유지)',
  'lp.sl.orig': '원문 PDF',
  'lp.sl.overlay': 'PaperLens 겹쳐 보기',
  'lp.sl.aria': '원문과 한국어 겹쳐 보기 비교 슬라이더',
  // 아래 미리보기 글은 샘플 논문(KAN, arXiv:2404.19756, CC BY 4.0)의 발췌와 그 번역이다(출처는 NOTICE)
  'lp.sum.para': (m: Wrap) => [
    '현재 KAN의 가장 큰 병목은 느린 학습이다. ',
    m('같은 파라미터 수라면 KAN은 보통 MLP보다 10배 느리다.'),
    ' 우리는 KAN의 효율을 최적화하려고 크게 애쓰지 않았으므로, 이는 근본적인 한계라기보다 앞으로 개선할 공학적 문제에 가깝다고 본다.',
  ],
  'lp.sum.head': 'AI 요약 · 근거 칩 클릭 시 원문 문장으로 점프',
  'lp.sum.items': [
    { title: '핵심 아이디어', text: '다변수 함수를 일변수 함수와 덧셈의 합성으로 쓰는 Kolmogorov-Arnold 표현 정리를 신경망으로 옮겼다' },
    { title: '깊게 쌓기', text: '원래 정리는 KAN 층 두 개의 합성이며, 층을 더 쌓아 깊은 네트워크로 일반화한다' },
    { title: '한계', text: '같은 파라미터 수에서 학습이 MLP보다 약 10배 느리다' },
  ],
  'lp.hv.meta': 'p.1 · 1. Introduction (페이지 이동 없이 미리보기)',
  'lp.hv.para': (x: Wrap) => [
    '그러나 ',
    x('Fig. 1'),
    '에서 보듯, MLP는 노드("뉴런")에 고정된 활성화 함수를 두는 반면 KAN은 엣지("가중치")에 학습 가능한 활성화 함수를 둔다.',
  ],
  'lp.hv.popHead': 'Fig. 1 · p.1 미리보기 (AI 사용량 0)',
  'lp.hv.go': '이동 →',

  // -- 핵심 기능 --
  'lp.f.kicker': '핵심 기능',
  'lp.f.h2': '논문 읽기의 번거로움만 덜어냈습니다',
  'lp.f.sub': '번역기 탭과 PDF 뷰어, 메모장, AI 채팅창을 오가지 않고 한 화면에서 끝내세요.',
  'lp.f1.title': 'PDF 레이아웃 그대로 겹쳐 보기 & 번역본 PDF 저장',
  'lp.f1.body': (b: Wrap) => [
    '2단 학술 논문, 수식, 표, 그림 캡션의 자리를 정확히 재어 한국어 번역을 원문 위에 얹습니다. 원문으로 두고 싶은 문단만 골라 둔 채 ',
    b('번역본 PDF로 저장'),
    '해 아이패드에서도 그대로 읽으세요.',
  ],
  'lp.f2.title': '근거가 찍히는 요약 & 인라인 질문',
  'lp.f2.body': (c: Wrap) => [
    '모든 요약과 답변에 ',
    c('p.3'),
    ' 근거 칩이 붙어 클릭 한 번으로 원문 문장으로 점프합니다. 드래그해 물으면 문단 바깥 여백에 질문 카드가 붙어 본문을 가리지 않습니다.',
  ],
  'lp.f3.title': '그림·표·수식·참고문헌 1초 미리보기',
  'lp.f3.body': (b: Wrap, c: Wrap) => [
    c('Fig. 3'),
    ', ',
    c('Eq. (5)'),
    ', ',
    c('[12]'),
    '에 마우스를 올리면 페이지 이동 없이 원본 크롭이 뜹니다. 수식이나 그래프는 ',
    b('영역 질문'),
    '으로 네모를 그려 물어보세요.',
  ],
  'lp.f4.title': '여러 논문 비교 대화 & 연구실 서재 자동 정리',
  'lp.f4.body': (b: Wrap, c: Wrap) => [
    '폴더별 최대 30편을 한꺼번에 비교해 ',
    c('Liu 2024 p.2'),
    ' 형태로 근거를 확인하고, AI 폴더 추천·읽음 상태 관리·',
    b('Excel(.xlsx) / Markdown(.md)'),
    ' 일괄 정리까지 지원합니다.',
  ],

  // -- 무료·안전 --
  'lp.t.kicker': '왜 무료이고, 왜 안전한가요?',
  'lp.t.h2': '구독료도, 서버 업로드 걱정도 없는 구조',
  'lp.t1.num': '0원',
  'lp.t1.title': '내 Claude 구독 그대로 연동',
  'lp.t1.body': '이미 사용 중인 Claude Pro/Max 계정(Claude Code)을 호출하므로 별도 API 과금이 없습니다. 원하면 API 키 방식도 설정에서 선택할 수 있습니다.',
  'lp.t2.title': '100% 내 컴퓨터 로컬 저장',
  'lp.t2.body': (c: Wrap) => [
    '로컬 설치판은 내 PC에서만 열리며, 미공개 원고·PDF·형광펜·노트가 외부 DB에 쌓이지 않고 내 폴더(',
    c('data/'),
    ')에만 안전하게 보관됩니다.',
  ],
  'lp.t3.num': '3분',
  'lp.t3.title': '더블클릭 설치 + 크롬 확장',
  'lp.t3.body': (c: Wrap) => [
    'Windows ',
    c('start.bat'),
    ' / Apple Silicon Mac ',
    c('start.command'),
    '를 두 번 클릭하면 끝. 크롬에서 논문 PDF를 보다가 버튼 한 번으로 서재에 보냅니다.',
  ],

  // -- 체험판 vs 설치판 --
  'lp.c.kicker': '웹 체험판 vs 로컬 설치판',
  'lp.c.h2': '웹에서 가볍게 써 보고, 마음에 들면 무료로 설치하세요',
  'lp.c.web.badge': '설치 없음 · 즉시 시작',
  'lp.c.web.title': '웹 체험판',
  'lp.c.web.sub': '브라우저에서 바로 PaperLens의 핵심 읽기 경험을 체험합니다.',
  'lp.c.web.l1': '오픈액세스 샘플 논문 10초 즉시 체험',
  'lp.c.web.l2': (b: Wrap, n: number) => ['내 논문 PDF ', b(`${n}편`), ' 무료 체험'],
  'lp.c.web.l3': '겹쳐 보기 · 대조 · 번역 · 요약 · 링크 미리보기',
  'lp.c.web.l4': '브라우저 세션 임시 보관 (운영비 지원 배너 포함)',
  'lp.c.web.upload': (n: number) => `내 논문 ${n}편 체험하기`,
  'lp.c.web.sample': '샘플 논문 먼저 보기',
  'lp.c.pro.badge': '추천 · 100% 무료 오픈소스',
  'lp.c.pro.title': '로컬 무료 설치판 (GitHub)',
  'lp.c.pro.sub': '내 컴퓨터에 한 번 설치하면 모든 기능을 제한 없이 영구 무료로 씁니다.',
  'lp.c.pro.l1': (b: Wrap) => [b('논문 수 무제한'), ' · 폴더/하위폴더 & AI 폴더 추천'],
  'lp.c.pro.l2': (b: Wrap) => [b('여러 논문 비교 대화'), ' (최대 30편 동시 근거 비교)'],
  'lp.c.pro.l3': '번역본 PDF · Excel(.xlsx) · Markdown(.md) 무제한 저장',
  'lp.c.pro.l4': (b: Wrap) => [b('광고 없음'), ' · 크롬 확장 · 파일 탐색기 우클릭 · 모바일(Tailscale)'],
  'lp.c.pro.install': 'GitHub에서 무료 설치하기',
  'lp.c.pro.source': '소스 코드 & 설치 가이드',

  // -- 후원 --
  'lp.s.h2': '연구자가 매일 쓰려고 직접 만든 도구를 모두에게 공개합니다',
  'lp.s.body':
    'PaperLens는 매일 영어 논문을 읽으며 느끼던 불편함—깨지는 번역 레이아웃, 수식 누락, 매번 창을 오가는 AI 질문—을 해결하려고 시작했습니다. 도움이 되셨다면 GitHub Star를 눌러 주시거나, 웹 체험 서버 운영과 지속적인 개발을 위해 따뜻한 커피 한 잔을 후원해 주세요.',
  'lp.s.bodyNoSponsor':
    'PaperLens는 매일 영어 논문을 읽으며 느끼던 불편함—깨지는 번역 레이아웃, 수식 누락, 매번 창을 오가는 AI 질문—을 해결하려고 시작했습니다. 도움이 되셨다면 GitHub Star를 눌러 주세요.',
  'lp.s.star': 'GitHub Star 누르기',

  // -- 자주 묻는 질문 --
  'lp.faq.kicker': '자주 묻는 질문',
  'lp.faq.h2': '시작하기 전에 궁금한 점',
  'lp.faq.items': (n: number) => [
    {
      q: '정말 무료인가요? AI 번역 비용은 어떻게 되나요?',
      a: 'PaperLens 앱 자체는 100% 무료 오픈소스입니다. 내 컴퓨터에 설치해 실행하면 이미 쓰고 계신 Claude Pro/Max 구독(Claude Code)을 그대로 연동하므로 별도 API 요금이 청구되지 않습니다. 원하시면 Claude API 키 방식도 선택할 수 있습니다.',
    },
    {
      q: '웹 체험판과 로컬 설치판은 무엇이 다른가요?',
      a: `웹 체험판에서는 설치 없이 바로 샘플 논문과 내 논문 ${n}편을 체험할 수 있습니다. GitHub에서 무료 로컬 설치판을 받으면 논문 수 무제한, 폴더 정리, 여러 논문 비교 대화(최대 30편), 크롬 확장, 광고 없는 영구 로컬 저장까지 모두 무료로 쓸 수 있습니다.`,
    },
    {
      q: '로컬 설치판에서 내 논문 파일이 외부로 유출되지 않나요?',
      a: '로컬 설치판은 내 컴퓨터(127.0.0.1)에서만 열리며 PDF·번역·형광펜·노트 파일이 내 PC 폴더(data/)에만 저장됩니다. 번역·요약·질문을 요청할 때만 해당 텍스트가 Claude로 전송됩니다.',
    },
    {
      q: '어떤 운영체제를 지원하나요?',
      a: 'Windows(start.bat 더블클릭)와 Apple Silicon Mac(M1 이상, start.command 더블클릭)을 지원합니다. 처음 실행 시 Python 환경과 패키지를 자동으로 준비해 주며, Tailscale을 연결하면 아이폰·아이패드에서도 내 서재를 열 수 있습니다.',
    },
  ],

  // -- 아래쪽 줄 --
  'lp.foot.tag': '— 고요한 열람실, 오픈소스 논문 읽기·번역·분석 도구',
  'lp.foot.sample': '샘플 논문 체험',
  'lp.foot.app': '웹 체험 서재',
  'lp.foot.guide': '사용 가이드',
  'lp.foot.sponsor': '후원하기',
}
