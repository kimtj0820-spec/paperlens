// 화면 글자(한국어): 웹 체험판 안내(DemoCta.tsx)와 서재의 체험판 글. 열쇠 앞머리 'dm.'
// 글 속에 굵은 글씨·코드가 끼는 문장은 그 조각을 받아 차례대로 놓은 배열을 돌려준다(b: 굵게, c: 코드로 감싸는 함수)
import type { ReactNode } from 'react'

type Wrap = (s: string) => ReactNode

export const koDemo = {
  // -- 서버 한도(DemoCta의 demoLeft·DemoLimitModal, api.ts의 429) --
  'dm.kind.upload': '논문',
  'dm.kind.translate': '전체 번역',
  'dm.kind.summary': '요약',
  'dm.kind.ask': '질문',
  /** 서버 demo.py MESSAGES의 kind별 글(화면 언어로). 모르는 kind면 undefined(서버 글을 쓴다). n: 올릴 수 있는 논문 수 */
  'dm.limit': (kind: string, n: number): string | undefined =>
    (
      {
        upload: `체험판에서는 논문 ${n}편까지 올릴 수 있어요. 설치판은 제한이 없어요.`,
        translate: '체험판의 전체 번역을 다 썼어요. 설치판에서는 마음껏 번역할 수 있어요.',
        summary: '체험판의 요약을 다 썼어요. 설치판에서는 마음껏 요약할 수 있어요.',
        ask: '체험판의 질문 횟수를 다 썼어요. 설치판에서는 마음껏 물어볼 수 있어요.',
        ip: '이 네트워크에서 오늘 쓸 수 있는 체험 횟수를 다 썼어요. 내일 다시 오시거나 설치판을 써 주세요.',
        budget: '오늘 체험판 AI 사용량이 다 찼어요. 읽기는 계속할 수 있어요. 내일 다시 오시거나 설치판을 써 주세요.',
        rate: '요청이 너무 잦아요. 잠시 뒤 다시 해 주세요.',
      } as Record<string, string>
    )[kind],
  'dm.limitDefault': '체험판 한도를 다 썼어요.',
  'dm.locked': (feature: string) => `${feature}은(는) 설치판에서 쓸 수 있어요.`,
  // -- 광고 칸(소개 화면) --
  'dm.ad.aria': '스폰서 광고',
  'dm.ad.label': 'Sponsored · 운영 지원 슬롯 A',
  'dm.ad.title': 'PaperLens 무료 웹 체험 서버 운영비를 지원하는 스폰서 영역',
  'dm.ad.copy': '추후 AdSense / EthicalAds / Carbon Ads 스크립트로 1:1 교체할 수 있도록 고정 높이(CLS=0)로 예약되어 있습니다.',
  'dm.ad.size': '728 × 90 (모바일 320 × 100)',
  'dm.ad.noAd': '광고 없이 로컬 설치 →',
  // -- 쿼터 배지·사이드바 카드 --
  'dm.badge.title': (limit: number) => `웹 체험판은 내 논문 ${limit}편 + 샘플 1편까지 무료입니다. 클릭해 GitHub 무료 설치 안내를 보세요.`,
  'dm.badge.label': (used: number, limit: number) => `웹 체험 ${used}/${limit}편`,
  'dm.side.aria': '무료 설치 및 개발자 후원',
  'dm.side.tag': (used: number, limit: number) => `웹 체험판 · ${used}/${limit}편`,
  'dm.side.compareTitle': '웹 체험판과 로컬 설치판 비교',
  'dm.side.compare': '비교',
  'dm.side.desc': '내 PC에 무료로 설치하면 무제한 논문 · 여러 논문 비교 · 광고 없이 쓸 수 있어요.',
  'dm.ghInstall': 'GitHub 무료 설치',
  // -- 설치 안내 창(LimitModal) --
  'dm.lm.multichat': '여러 논문 비교 대화는 로컬 설치판에서 무료로 쓸 수 있어요',
  'dm.lm.upload': (limit: number) => `웹 체험판에서는 내 논문 ${limit}편까지 체험할 수 있어요`,
  'dm.lm.limit': '설치하면 제한 없이 쓸 수 있어요',
  'dm.lm.info': 'PaperLens는 내 PC에서 무제한 무료로 쓰는 오픈소스 앱이에요',
  'dm.lm.badge': 'Open Source · 무료',
  'dm.closeEsc': '닫기 (Esc)',
  'dm.lm.lead': (b: Wrap) => [
    'PaperLens는 유료 구독 앱이 아닙니다. GitHub에서 무료로 내려받아 내 컴퓨터에서 실행하면, 이미 쓰고 있는 Claude 구독(또는 API 키)으로 ',
    b('논문 수 제한 없이, 광고 없이, 파일 유출 걱정 없이'),
    ' 영구 보관하며 사용할 수 있습니다.',
  ],
  'dm.lm.perk1': (b: Wrap) => [b('무제한 논문 & 폴더 정리'), ' — PDF를 몇 편이든 올리고 AI 폴더 추천·Excel/Markdown 내보내기'],
  'dm.lm.perk2': (b: Wrap) => [b('여러 논문 비교 대화 (최대 30편)'), ' — 폴더 전체를 묶어 논문 간 방법론·결과를 근거 쪽과 함께 비교'],
  'dm.lm.perk3': (b: Wrap, c: Wrap) => [b('100% 로컬 보관 & 광고 없음'), ' — Windows(', c('start.bat'), ') · Mac(', c('start.command'), ') 3분 설치, 크롬 확장 지원'],
  'dm.lm.install': 'GitHub에서 무료 설치하기',
  'dm.lm.repo': '저장소 보기',
  'dm.lm.replaceText': (b: Wrap, title: string) => ['웹에서 다른 논문으로 계속 체험하고 싶다면, 기존 체험 논문(', b(title), ')을 교체할 수 있어요.'],
  'dm.lm.replaceWith': (name: string) => `'${name}'로 교체하기`,
  'dm.lm.replace': '기존 논문 교체하고 올리기',
  'dm.lm.sampleText': 'PDF 파일이 당장 없다면 번역·요약이 완료된 오픈액세스 샘플 논문으로 10초 만에 체험해 보세요.',
  'dm.lm.sample': '샘플 논문 열어보기',
  // -- 아하 카드(PostAhaBanner) --
  'dm.aha.tag': '마음에 드셨나요?',
  'dm.sponsorShort': '후원하기',
  // -- 서재(Library.tsx)의 체험판 글 --
  'dm.pickOne': '체험할 논문 PDF 1편을 아래로 끌어다 놓거나 [PDF 고르기]를 눌러 주세요.',
  'dm.trimmed': (limit: number) => `웹 체험판에서는 내 논문 ${limit}편까지 체험할 수 있어 첫 번째 파일만 올립니다.`,
  'dm.replacing': '기존 체험 논문 정리 중…',
  'dm.toLanding': 'PaperLens 소개 페이지로 이동',
  'dm.strip.aria': '웹 체험판 안내',
  'dm.strip.tag': '웹 체험판',
  'dm.strip.left': (left: string, aiOpen: boolean, hours: number) =>
    `남은 양: ${left}${aiOpen ? '' : ' · 오늘은 AI 사용량이 다 찼어요(읽기는 그대로)'}. 논문은 마지막으로 연 뒤 ${hours}시간이 지나면 지워져요.`,
  'dm.strip.trying': (limit: number) => `내 논문 ${limit}편 + 샘플 1편 무료 체험 중입니다.`,
  'dm.strip.pitch': '무제한 논문·여러 논문 비교·광고 없는 환경은 로컬 설치판에서 무료로 쓰실 수 있어요.',
  'dm.strip.sample': '샘플 체험',
  'dm.strip.close': '안내 닫기',
}
