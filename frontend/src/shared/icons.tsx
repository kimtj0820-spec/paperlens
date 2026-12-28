// 화면에 쓰는 작은 선 그림(글자색을 따른다). 단추 글씨 옆에 붙여 쓰는 것이라 크기는 1em 기준.
import type { SVGProps } from 'react'

type P = SVGProps<SVGSVGElement>

const base = (p: P) => ({
  width: '1em',
  height: '1em',
  viewBox: '0 0 16 16',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
  focusable: false,
  ...p,
})

export const IconBack = (p: P) => (
  <svg {...base(p)}>
    <path d="M10 3.5 5.5 8l4.5 4.5" />
  </svg>
)

/** 목차: 들여쓴 줄 */
export const IconToc = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 4h11M5 8h8.5M5 12h8.5" />
    <path d="M2.5 8h.01M2.5 12h.01" strokeWidth={2} />
  </svg>
)

export const IconSearch = (p: P) => (
  <svg {...base(p)}>
    <circle cx="7" cy="7" r="4.25" />
    <path d="m10.2 10.2 3.3 3.3" />
  </svg>
)

/** 영역 질문: 점선으로 그린 네모 */
export const IconRegion = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 5V2.5H5M11 2.5h2.5V5M13.5 11v2.5H11M5 13.5H2.5V11" />
    <path d="M7 2.5h2M7 13.5h2M2.5 7v2M13.5 7v2" strokeWidth={1.2} />
  </svg>
)

/** AI 패널: 여백에 적은 메모 */
export const IconNote = (p: P) => (
  <svg {...base(p)}>
    <path d="M3 2.5h10v8.25L10.25 13.5H3z" />
    <path d="M10.25 13.5v-2.75H13M5.5 5.5h5M5.5 8h3.5" />
  </svg>
)

/** 포스트잇 메모: 한쪽 귀가 접힌 네모 */
export const IconSticky = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 2.5h11v7l-4 4h-7z" />
    <path d="M9.5 13.5v-4h4" />
  </svg>
)

export const IconClose = (p: P) => (
  <svg {...base(p)}>
    <path d="m4 4 8 8M12 4l-8 8" />
  </svg>
)

export const IconUp = (p: P) => (
  <svg {...base(p)}>
    <path d="M4 10l4-4 4 4" />
  </svg>
)

export const IconDown = (p: P) => (
  <svg {...base(p)}>
    <path d="M4 6l4 4 4-4" />
  </svg>
)

export const IconPlus = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 3.5v9M3.5 8h9" />
  </svg>
)

export const IconMinus = (p: P) => (
  <svg {...base(p)}>
    <path d="M3.5 8h9" />
  </svg>
)

export const IconFile = (p: P) => (
  <svg {...base(p)}>
    <path d="M4 1.75h5.5L12.5 4.75v9.5H4z" />
    <path d="M9.5 1.75v3h3M8.25 7.5v4.5M6 9.75h4.5" />
  </svg>
)

export const IconFolder = (p: P) => (
  <svg {...base(p)}>
    <path d="M1.75 4.25v8.5h12.5v-7H7.5L6 3.75H1.75z" />
  </svg>
)

/** 내보내기: 상자에서 위로 나가는 화살표 */
export const IconExport = (p: P) => (
  <svg {...base(p)}>
    <path d="M5.75 6.25H4.5a1 1 0 0 0-1 1v5.75a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1V7.25a1 1 0 0 0-1-1h-1.25" />
    <path d="M8 9.5V1.75M5.5 4.25 8 1.75l2.5 2.5" />
  </svg>
)

/** 안 읽음: 덮인 책 */
export const IconBook = (p: P) => (
  <svg {...base(p)}>
    <path d="M3 12.5v-9A1.5 1.5 0 0 1 4.5 2H13v12H4.5a1.5 1.5 0 0 1 0-3H13" />
  </svg>
)

/** 읽는 중: 펼친 책 */
export const IconBookOpen = (p: P) => (
  <svg {...base(p)}>
    <path d="M1.5 3h4A2.5 2.5 0 0 1 8 5.5v8a2 2 0 0 0-2-2H1.5zM14.5 3h-4A2.5 2.5 0 0 0 8 5.5v8a2 2 0 0 1 2-2h4.5z" />
  </svg>
)

/** 읽음: 다 읽고 덮은 책(표지에 체크) */
export const IconBookDone = (p: P) => (
  <svg {...base(p)}>
    <path d="M3 12.5v-9A1.5 1.5 0 0 1 4.5 2H13v12H4.5a1.5 1.5 0 0 1 0-3H13" />
    <path d="m5.75 6.5 1.6 1.6 3-3" />
  </svg>
)

/** 꼭 읽을 논문: 별(빈 것), 칠한 것은 IconStarFilled */
const STAR = 'M8 2.2L9.62 6.38L14.09 6.62L10.62 9.45L11.76 13.78L8 11.35L4.24 13.78L5.38 9.45L1.91 6.62L6.38 6.38z'
export const IconStar = (p: P) => (
  <svg {...base(p)}>
    <path d={STAR} />
  </svg>
)
export const IconStarFilled = (p: P) => (
  <svg {...base({ fill: 'currentColor', ...p })}>
    <path d={STAR} />
  </svg>
)

/** 정렬: 위아래 화살표 */
export const IconSort = (p: P) => (
  <svg {...base(p)}>
    <path d="M5 13V3M2.5 5.5 5 3l2.5 2.5M11 3v10M8.5 10.5 11 13l2.5-2.5" />
  </svg>
)

/** 설정: 톱니바퀴 */
export const IconSettings = (p: P) => (
  <svg {...base(p)}>
    <path d="M6.61 3.2L6.98 1.58L9.02 1.58L9.39 3.2L10.41 3.62L11.82 2.74L13.26 4.18L12.38 5.59L12.8 6.61L14.42 6.98L14.42 9.02L12.8 9.39L12.38 10.41L13.26 11.82L11.82 13.26L10.41 12.38L9.39 12.8L9.02 14.42L6.98 14.42L6.61 12.8L5.59 12.38L4.18 13.26L2.74 11.82L3.62 10.41L3.2 9.39L1.58 9.02L1.58 6.98L3.2 6.61L3.62 5.59L2.74 4.18L4.18 2.74L5.59 3.62z" />
    <circle cx="8" cy="8" r="2.1" />
  </svg>
)

/** 사이드바 열고 닫기: 왼쪽 칸이 있는 창 */
export const IconSidebar = (p: P) => (
  <svg {...base(p)}>
    <rect x="2" y="2.75" width="12" height="10.5" rx="1.75" />
    <path d="M6.25 2.75v10.5" />
  </svg>
)

/** 더 보기: 점 세 개 */
export const IconMore = (p: P) => (
  <svg {...base(p)}>
    <path d="M3.5 8h.01M8 8h.01M12.5 8h.01" strokeWidth={2} />
  </svg>
)

// 읽기 화면 아래 막대(R3 '숨는 막대')의 그림
/** 늘 보이기: 압정 */
export const IconPin = (p: P) => (
  <svg {...base(p)}>
    <path d="M5.5 2h5" />
    <path d="M6.5 2v3.75L4.5 9h7L9.5 5.75V2" />
    <path d="M8 9v5" />
  </svg>
)
/** 원문 나란히: 왼쪽은 원문 쪽(줄), 오른쪽은 번역을 겹친 쪽(칠한 상자) */
export const IconSide = (p: P) => (
  <svg {...base(p)}>
    <rect x="1.25" y="2.75" width="6" height="10.5" rx="1" />
    <path d="M2.75 5.5h3M2.75 7.75h3M2.75 10h2" />
    <rect x="8.75" y="2.75" width="6" height="10.5" rx="1" />
    <rect x="10" y="6.25" width="3.5" height="4.5" rx=".5" fill="currentColor" stroke="none" opacity=".55" />
  </svg>
)
/** 원문 보기: 큰 A(원문) 앞, 작은 가(번역) 옅게 */
export const IconPeekShow = (p: P) => (
  <svg {...base(p)}>
    <g opacity=".4">
      <path d="M1.25 2.5h2c0 1.9-.7 3.3-2.1 4.4M5.6 1.5V7M5.6 4.1h1" />
    </g>
    <path d="M7.25 14.75 10.75 5.5l3.5 9.25M8.45 11.6h4.6" />
  </svg>
)
/** 다시 덮기: 큰 가(번역) 앞, 작은 A(원문) 옅게 */
export const IconPeekCover = (p: P) => (
  <svg {...base(p)}>
    <g opacity=".4">
      <path d="M1.5 7.25 3.6 1.75l2.1 5.5M2.15 5.6h2.9" />
    </g>
    <path d="M7.25 7h3.6c0 3.4-1.3 5.9-3.85 7.75M13.75 5.5V15M13.75 10.1h1.5" />
  </svg>
)
/** 폭에 맞추기: 네 귀퉁이 */
export const IconZoomFit = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 5.5v-3h3M10.5 2.5h3v3M13.5 10.5v3h-3M5.5 13.5h-3v-3" />
  </svg>
)

export const IconCheck = (p: P) => (
  <svg {...base(p)}>
    <path d="m3.5 8.5 3 3 6-6.5" />
  </svg>
)

/** 서재 전체: 목록 */
export const IconList = (p: P) => (
  <svg {...base(p)}>
    <path d="M5.5 4h8M5.5 8h8M5.5 12h8" />
    <path d="M2.5 4h.01M2.5 8h.01M2.5 12h.01" strokeWidth={2} />
  </svg>
)

/** 여러 논문 대화: 말풍선 */
export const IconChat = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 3h11v7.5H8.25L5 13.25V10.5H2.5z" />
  </svg>
)

// 설정 창의 탭과 안내(설정 시안 S2의 그림)
/** AI 연결: 플러그 */
export const IconPlug = (p: P) => (
  <svg {...base(p)}>
    <path d="M5.75 1.75v3M10.25 1.75v3" />
    <path d="M3.75 4.75h8.5v2a4.25 4.25 0 0 1-8.5 0z" />
    <path d="M8 11v3.25" />
  </svg>
)
/** 모델: 조절 막대 */
export const IconSliders = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 4.5h5.4M11.9 4.5h1.6M2.5 11.5h1.6M8.1 11.5h5.4" />
    <circle cx="9.9" cy="4.5" r="1.7" />
    <circle cx="6.1" cy="11.5" r="1.7" />
  </svg>
)
/** 화면: 반쯤 칠한 동그라미 */
export const IconContrast = (p: P) => (
  <svg {...base(p)}>
    <circle cx="8" cy="8" r="5.75" />
    <path d="M8 2.25a5.75 5.75 0 0 1 0 11.5z" fill="currentColor" stroke="none" />
  </svg>
)
/** 화면 언어: 지구 */
export const IconGlobe = (p: P) => (
  <svg {...base(p)}>
    <circle cx="8" cy="8" r="5.75" />
    <path d="M2.25 8h11.5M8 2.25c-1.6 1.6-2.4 3.5-2.4 5.75s.8 4.15 2.4 5.75M8 2.25c1.6 1.6 2.4 3.5 2.4 5.75s-.8 4.15-2.4 5.75" />
  </svg>
)
/** 단축키: 자판 */
export const IconKeyboard = (p: P) => (
  <svg {...base(p)}>
    <rect x="1.75" y="3.75" width="12.5" height="8.5" rx="1.75" />
    <path d="M4.6 6.6h.01M7 6.6h.01M9.4 6.6h.01M11.6 6.6h.01M4.6 9.4h.01M11.6 9.4h.01" strokeWidth={1.9} />
    <path d="M6.7 9.4h2.6" />
  </svg>
)
/** 사용량: 막대 그래프 */
export const IconGauge = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.25 13.5h11.5" />
    <path d="M4.5 13.5V9.25M8 13.5V4.25M11.5 13.5V7" />
  </svg>
)
/** 데이터·개인정보: 방패 */
export const IconShield = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 1.75 13.25 3.6v4.1c0 3.05-2.2 5.35-5.25 6.55C4.95 13.05 2.75 10.75 2.75 7.7V3.6z" />
  </svg>
)
export const IconChevR = (p: P) => (
  <svg {...base(p)}>
    <path d="M6 3.5 10.5 8 6 12.5" />
  </svg>
)
export const IconCopy = (p: P) => (
  <svg {...base(p)}>
    <rect x="5.5" y="5.5" width="8.25" height="8.25" rx="1.5" />
    <path d="M10.5 5.5V3.75a1.5 1.5 0 0 0-1.5-1.5H3.75a1.5 1.5 0 0 0-1.5 1.5V9a1.5 1.5 0 0 0 1.5 1.5H5.5" />
  </svg>
)
export const IconAlert = (p: P) => (
  <svg {...base(p)}>
    <circle cx="8" cy="8" r="6.25" />
    <path d="M8 4.75v3.75" />
    <path d="M8 11.1h.01" strokeWidth={2} />
  </svg>
)
export const IconClock = (p: P) => (
  <svg {...base(p)}>
    <circle cx="8" cy="8" r="6.25" />
    <path d="M8 4.5V8l2.25 1.5" />
  </svg>
)
/** 여러 논문 대화: 보내기(위 화살표), 멈추기(꽉 찬 네모), 이름 바꾸기, 지우기, 다시 보내기, 전구 */
export const IconSend = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 13V3.5M4 7.5 8 3.5l4 4" />
  </svg>
)
export const IconStop = (p: P) => (
  <svg {...base(p)} stroke="none">
    <rect x="4.25" y="4.25" width="7.5" height="7.5" rx="1.5" fill="currentColor" />
  </svg>
)
export const IconPencil = (p: P) => (
  <svg {...base(p)}>
    <path d="M10.5 2.75 13.25 5.5 5.5 13.25H2.75V10.5z" />
  </svg>
)
export const IconTrash = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.75 4.25h10.5M6.25 4.25V2.75h3.5v1.5M4 4.25l.6 9h6.8l.6-9" />
  </svg>
)
export const IconRetry = (p: P) => (
  <svg {...base(p)}>
    <path d="M13 8a5 5 0 1 1-1.47-3.54M13.25 2.5v2.75H10.5" />
  </svg>
)
export const IconBulb = (p: P) => (
  <svg {...base(p)}>
    <path d="M6 11.25C6 9.4 3.75 8.8 3.75 6.1a4.25 4.25 0 0 1 8.5 0c0 2.7-2.25 3.3-2.25 5.15zM6.4 14.1h3.2" />
  </svg>
)
/** 피드백 게시판: 말풍선 안 느낌표/선 */
export const IconFeedback = (p: P) => (
  <svg {...base(p)}>
    <path d="M2.5 3.25h11a.75.75 0 0 1 .75.75v6.75a.75.75 0 0 1-.75.75H6.5l-3 2.5v-2.5H2.5a.75.75 0 0 1-.75-.75V4a.75.75 0 0 1 .75-.75z" />
    <path d="M5.25 6.25h5.5M5.25 8.75h3.5" />
  </svg>
)
/** 공감(추천): 위쪽 화살표 삼각형 */
export const IconUpvote = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 3.5 12.75 10.75H3.25z" />
  </svg>
)
/** 비공개/잠금 표시 */
export const IconLock = (p: P) => (
  <svg {...base(p)}>
    <rect x="3.25" y="7" width="9.5" height="6.5" rx="1.25" />
    <path d="M5.25 7V5.25a2.75 2.75 0 0 1 5.5 0V7" />
  </svg>
)
/** 이미지 첨부 */
export const IconImage = (p: P) => (
  <svg {...base(p)}>
    <rect x="2.25" y="3" width="11.5" height="10" rx="1.25" />
    <circle cx="5.75" cy="6.25" r="1" />
    <path d="m3 11.25 3.25-3 2.25 2 2-1.75 2.5 2.75" />
  </svg>
)

/** 도움말·사용 가이드: 동그라미 속 물음표 */
export const IconHelp = (p: P) => (
  <svg {...base(p)}>
    <circle cx="8" cy="8" r="6.25" />
    <path d="M6.1 6a1.95 1.95 0 1 1 2.75 1.8c-.5.25-.85.65-.85 1.2" />
    <path d="M8 11.3h.01" strokeWidth={2} />
  </svg>
)

/** GitHub 로고(단색 채움) */
export const IconGitHub = (p: P) => (
  <svg width="1em" height="1em" viewBox="0 0 16 16" fill="currentColor" aria-hidden focusable={false} {...p}>
    <path d="M8 1.25a6.75 6.75 0 0 0-2.13 13.15c.34.06.46-.15.46-.32v-1.15c-1.88.41-2.28-.9-2.28-.9-.3-.78-.75-.99-.75-.99-.61-.42.05-.41.05-.41.68.05 1.04.7 1.04.7.6 1.04 1.59.74 1.98.56.06-.44.24-.74.43-.91-1.5-.17-3.08-.75-3.08-3.34 0-.74.26-1.34.7-1.81-.07-.17-.3-.86.07-1.79 0 0 .57-.18 1.86.69a6.47 6.47 0 0 1 3.38 0c1.29-.87 1.86-.69 1.86-.69.37.93.14 1.62.07 1.79.44.47.7 1.07.7 1.81 0 2.6-1.58 3.17-3.09 3.34.24.21.46.63.46 1.26v1.87c0 .18.12.39.46.32A6.75 6.75 0 0 0 8 1.25Z" />
  </svg>
)

/** 개발자 후원: 하트 */
export const IconHeart = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 13.6s-5-3.1-5-7A3.1 3.1 0 0 1 8 4.45a3.1 3.1 0 0 1 5 2.15c0 3.9-5 7-5 7Z" />
  </svg>
)

/** 컵: Ko-fi로 후원 */
export const IconCup = (p: P) => (
  <svg {...base(p)}>
    <path d="M3 6h8v4a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6Z" />
    <path d="M11 7h.75a1.75 1.75 0 0 1 0 3.5H11M5.5 2.5v1.25M8.5 2.5v1.25" />
  </svg>
)

/** 반짝이: 샘플·추천 강조 */
export const IconSpark = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 2.2 9.4 6.6 13.8 8 9.4 9.4 8 13.8 6.6 9.4 2.2 8 6.6 6.6 8 2.2Z" />
  </svg>
)

/** 내려받기: 아래 화살표 */
export const IconDownload = (p: P) => (
  <svg {...base(p)}>
    <path d="M8 2.5v7.5M5.25 7.5 8 10.25 10.75 7.5M3 13h10" />
  </svg>
)

/** 외부 링크 */
export const IconExternal = (p: P) => (
  <svg {...base(p)}>
    <path d="M9.5 2.5h4v4M13.5 2.5 7.5 8.5M12 9.5v3.25a.75.75 0 0 1-.75.75h-8a.75.75 0 0 1-.75-.75v-8A.75.75 0 0 1 3.25 4H6.5" />
  </svg>
)

/** 질문: 동그라미 속 물음표(위 책 그림들과 같은 선 그림). 원문 위 드래그 질문 표시(접은 표시, 펼친 카드 머리줄)에 쓴다.
 *  PdfPane은 React 밖에서 DOM을 직접 그리므로 SVG 글로 둔다 */
/** IconBack·IconClose와 같은 그림(HTML 문자열로 그리는 곳: 원문 위 질문 카드의 '질문으로 돌아가기') */
const SVG_OPEN = '<svg width="1em" height="1em" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
export const BACK_SVG = SVG_OPEN + '<path d="M10 3.5 5.5 8l4.5 4.5"/></svg>'
export const CLOSE_SVG = SVG_OPEN + '<path d="m4 4 8 8M12 4l-8 8"/></svg>'

export const QUESTION_SVG =
  '<svg width="1em" height="1em" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' +
  '<circle cx="8" cy="8" r="6.25"/><path d="M6.1 6a1.95 1.95 0 1 1 2.75 1.8c-.5.25-.85.65-.85 1.2"/><path d="M8 11.3h.01" stroke-width="2"/></svg>'

/** 쉽게 설명: 전구(QUESTION_SVG와 같은 선 그림·크기) */
export const BULB_SVG =
  SVG_OPEN + '<path d="M6 11.25C6 9.4 3.75 8.8 3.75 6.1a4.25 4.25 0 0 1 8.5 0c0 2.7-2.25 3.3-2.25 5.15zM6.4 14.1h3.2"/></svg>'

/** PaperLens 표시: 종이 한 장과 형광펜 한 줄 */
/** 앱 로고(작은 크기용): frontend/icon/paperlens-symbol-small.svg. 돋보기 테·손잡이 색은 어두운 화면에서 바뀐다(styles/base.css --logo-*) */
export const Mark = (p: P) => (
  <svg width="1.4em" height="1.4em" viewBox="0 0 256 256" aria-hidden focusable={false} {...p}>
    <path d="M56 26H134L180 72V186a26 26 0 0 1-26 26H56a26 26 0 0 1-26-26V52a26 26 0 0 1 26-26z" fill="#FFFFFF" stroke="#9EA8D2" strokeWidth="12" strokeLinejoin="round" />
    <path d="M134 26L180 72H144a10 10 0 0 1-10-10z" fill="#DCE3F6" stroke="#9EA8D2" strokeWidth="12" strokeLinejoin="round" />
    <rect x="60" y="62" width="82" height="20" rx="10" fill="#2F6FE0" />
    <rect x="60" y="100" width="92" height="16" rx="8" fill="#BFC5D6" />
    <rect x="60" y="128" width="58" height="16" rx="8" fill="#FFC23D" />
    <line x1="192" y1="194" x2="224" y2="226" stroke="var(--logo-handle)" strokeWidth="30" strokeLinecap="round" />
    <circle cx="156" cy="158" r="50" fill="#D2E6FF" stroke="var(--logo-ring)" strokeWidth="26" />
    <path d="M226 76Q232.72 93.28 250 100Q232.72 106.72 226 124Q219.28 106.72 202 100Q219.28 93.28 226 76z" fill="#FFC23D" />
  </svg>
)
