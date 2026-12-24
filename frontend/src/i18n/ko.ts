// 화면 글자(한국어). 열쇠의 기준이다: 다른 언어 사전은 이 모양을 그대로 따른다(빠진 열쇠는 tsc가 잡는다).
// 값은 글자이거나, 숫자·이름을 받아 글자를 만드는 함수(조사·복수는 언어마다 그 함수 안에서 맞춘다).
// 영역마다 ko/<영역>.ts에 두고 열쇠 앞머리로 나눈다(c. 공통, set. 설정, lib. 서재, rd. 읽기 화면, pn. 칸·패널, lp. 첫 화면, st. 공개 페이지의 머리글·아래 줄, ft. 기능 페이지 등).
import { koCommon } from './ko/common'
import { koDemo } from './ko/demo'
import { koFeatures } from './ko/features'
import { koFeedback } from './ko/feedback'
import { koGuide } from './ko/guide'
import { koLanding } from './ko/landing'
import { koLibrary } from './ko/library'
import { koPanes } from './ko/panes'
import { koReader } from './ko/reader'
import { koSettings } from './ko/settings'
import { koSite } from './ko/site'

export const ko = {
  'lang.label': '화면 언어',
  'lang.title': '화면에 쓸 언어를 고릅니다',
  'out.label': 'AI 출력 언어',
  'out.title': 'AI가 번역·요약·답을 쓸 언어',
  'out.auto': (name: string) => `화면 언어와 같게 (${name})`,
  'out.hint': '번역과 요약은 언어별로 따로 저장됩니다. 언어를 바꿔도 이미 만든 결과는 그대로 남아요. 원문이 고른 언어로 쓰인 논문은 번역 기능을 숨기고 요약·설명·질문만 그 언어로 합니다.',
  'out.noTranslate': '원문이 이 언어로 쓰여 있어 번역 기능을 숨겼습니다',
  'out.noTranslateWeb': '원문이 이미 AI 출력 언어로 쓰여 있어 번역 기능을 숨겼어요. 위 막대의 언어 고르기에서 다른 언어를 고르면 번역할 수 있어요.',
  ...koCommon,
  ...koSettings,
  ...koLibrary,
  ...koReader,
  ...koPanes,
  ...koDemo,
  ...koFeedback,
  ...koGuide,
  ...koLanding,
  ...koSite,
  ...koFeatures,
}
