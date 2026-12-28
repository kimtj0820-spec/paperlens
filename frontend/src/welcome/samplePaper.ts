// 1클릭 즉시 체험용 샘플 논문 번들: KAN: Kolmogorov-Arnold Networks(Liu et al., arXiv:2404.19756, CC BY 4.0)의 짧은 발췌.
// PDF·구조는 tools/make_sample_pdf.py가 만든다(출처·라이선스·바꾼 점은 PDF 꼬리말과 NOTICE). 번역·요약·답은 PaperLens가 쓴 예시.
// 백엔드·AI 호출 없이 실제 PaperLens 리더(겹쳐 보기·대조·번역·근거 칩·링크 미리보기·형광펜·질문)를 100% 체험할 수 있다.
import { getLang, outLang } from '../i18n'
import { cropUrl } from '../shared/api'
import sampleData from './samplePaperData.json'
import { EN_ANSWER, EN_ANSWER_MODEL, EN_NOTE, EN_QUESTION, EN_SUMMARY, EN_SUMMARY_MODEL, EN_TITLE, EN_WORDS, enReply, type Topic } from './samplePaper.en'
import { IS_WEB, SAMPLE_PAPER_ID } from '../release'
import type { Mark, Message, Paper, PaperNote, Structure, Summary, Translation } from '../shared/types'

export const SAMPLE_PDF_URL = '/sample/kan.pdf'
export const isSamplePaper = (id?: string | null) => id === SAMPLE_PAPER_ID

// 웹 체험판의 영어: 제목·노트는 화면 언어, 요약·대화·답은 AI 출력 언어를 따른다. 번역은 늘 한국어(견본). 설치판은 전처럼 한국어만
const enScreen = () => IS_WEB && getLang() === 'en'
const enOut = () => IS_WEB && outLang() === 'en'

const NOW = Math.floor(Date.now() / 1000)

export const SAMPLE_STRUCTURE = sampleData as unknown as Structure

export const SAMPLE_PAPER: Paper = {
  id: SAMPLE_PAPER_ID,
  title: 'KAN: Kolmogorov-Arnold Networks (샘플 체험 논문)',
  filename: 'kan-kolmogorov-arnold-networks-sample.pdf',
  pages: 2,
  sizeBytes: 59246,
  status: 'ready',
  error: null,
  addedAt: NOW,
  openedAt: NOW,
  position: { page: 1, offset: 0, scale: 'page-width', view: 'overlay' },
  translatedSegments: 17,
  translatableSegments: 17,
  hasSummary: true,
  keywords: ['Kolmogorov-Arnold Networks', 'MLP', 'Spline', 'Interpretability'],
  keywordsFrom: 'paper',
  questions: 1,
  jobs: [],
  folderIds: [],
  mustRead: false,
  readState: 'unread',
  method: 'KAN (learnable activations on edges)',
  topKeywords: ['Kolmogorov-Arnold Networks', 'Spline'],
  authors: 'Ziming Liu, Yixuan Wang, Sachin Vaidya et al.',
  year: '2024',
  journal: 'ICLR 2025 (arXiv:2404.19756, CC BY 4.0 sample excerpt)',
  journalAbbr: 'ICLR 2025',
}

const makeTr = (ko: string): Translation => ({ ko, model: 'sample-demo', at: NOW, stale: false })

// 절 제목은 원문 그대로 보인다(서버는 ai/texts.py의 shown_ko가 GET /translations에서 바꾸지만 샘플은 서버를 거치지 않는다).
// 번역이 원문과 같으면 겹쳐 보기가 덮지 않는다(overlay.ts)
export const SAMPLE_TRANSLATIONS: Record<string, Translation> = {
  s4: makeTr(
    'Kolmogorov-Arnold 표현 정리에서 영감을 받아, 다층 퍼셉트론(MLP)의 유망한 대안으로 Kolmogorov-Arnold 네트워크(KAN)를 제안한다. MLP는 노드("뉴런")에 고정된 활성화 함수를 두는 반면, KAN은 엣지("가중치")에 학습 가능한 활성화 함수를 둔다. KAN에는 선형 가중치가 전혀 없으며, 모든 가중치 파라미터가 스플라인으로 매개화된 일변수 함수로 바뀐다. 이처럼 단순해 보이는 변화만으로도 소규모 AI + 과학 과제에서 KAN이 정확도와 해석 가능성 모두에서 MLP를 능가함을 보인다.',
  ),
  s5: makeTr('1. Introduction'),
  s6: makeTr(
    '다층 퍼셉트론(MLP) [1]은 완전 연결 순방향 신경망이라고도 불리며, 오늘날 딥러닝 모델의 기본 구성 요소다. MLP는 보편 근사 정리 [2]가 보장하는 표현력 덕분에 머신러닝에서 비선형 함수를 근사하는 기본 모델이므로, 그 중요성은 아무리 강조해도 지나치지 않다. 그러나 MLP가 우리가 만들 수 있는 최선의 비선형 회귀 모델일까?',
  ),
  s7: makeTr(
    '우리는 MLP의 유망한 대안으로 Kolmogorov-Arnold 네트워크(KAN)를 제안한다. MLP가 보편 근사 정리에서 영감을 받았다면, KAN은 Kolmogorov-Arnold 표현 정리 [3]에서 영감을 받았다. KAN도 MLP처럼 완전 연결 구조를 갖는다. 그러나 Fig. 1에서 보듯, MLP는 노드("뉴런")에 고정된 활성화 함수를 두는 반면 KAN은 엣지("가중치")에 학습 가능한 활성화 함수를 둔다.',
  ),
  s8: makeTr(
    '그 결과 KAN에는 선형 가중치 행렬이 전혀 없다. 대신 각 가중치 파라미터는 스플라인으로 매개화된 학습 가능한 1차원 함수로 바뀐다. KAN의 노드는 들어오는 신호를 비선형 변환 없이 단순히 더하기만 한다. MLP의 가중치 파라미터 하나하나가 KAN에서는 스플라인 함수가 되므로 계산 비용이 지나치게 클까 걱정할 수도 있다. 다행히 KAN은 보통 MLP보다 훨씬 작은 계산 그래프로도 충분하다.',
  ),
  s9: makeTr('2. Kolmogorov-Arnold Networks'),
  s10: makeTr(
    '다층 퍼셉트론(MLP)은 보편 근사 정리에서 영감을 받았다. 우리는 대신 Kolmogorov-Arnold 표현 정리에 주목하며, 이 정리는 Kolmogorov-Arnold 네트워크(KAN)라는 새로운 유형의 신경망으로 구현할 수 있다. 학습할 함수가 모두 일변수 함수이므로, 각 1차원 함수를 국소 B-스플라인 기저 함수의 학습 가능한 계수로 이루어진 B-스플라인 곡선으로 매개화할 수 있다.',
  ),
  s12: makeTr(
    'Fig. 1. 다층 퍼셉트론(MLP)과 Kolmogorov-Arnold 네트워크(KAN): 노드의 고정 활성화 함수 대 엣지의 학습 가능한 활성화 함수(원 논문 Figure 0.1을 단순화해 다시 그림).',
  ),
  s13: makeTr('3. Kolmogorov-Arnold Representation Theorem'),
  s14: makeTr(
    'Vladimir Arnold와 Andrey Kolmogorov는 f가 유계 영역에서 정의된 다변수 연속 함수라면, f를 일변수 연속 함수들과 덧셈이라는 이항 연산의 유한한 합성으로 쓸 수 있음을 밝혔다. 더 구체적으로, [0,1]^n에서 정의된 매끄러운 함수 f는 일변수 안쪽 함수와 바깥쪽 함수로 Eq. (1)처럼 쓸 수 있다.',
  ),
  s16: makeTr(
    '어떤 의미에서 그들은 유일한 진짜 다변수 함수는 덧셈뿐임을 보인 셈이다. 다른 모든 함수는 일변수 함수와 합으로 쓸 수 있기 때문이다. 그러나 이 1차원 함수들은 매끄럽지 않거나 심지어 프랙털일 수 있어 실제로는 학습하지 못할 수도 있다 [4]. 이런 병적인 성질 때문에 Kolmogorov-Arnold 표현 정리는 이론적으로는 옳지만 실용적으로는 쓸모없다고 여겨져, 머신러닝에서는 사실상 사형 선고를 받았다 [4].',
  ),
  s17: makeTr('4. KAN Architecture'),
  s18: makeTr(
    '입력이 n_in차원이고 출력이 n_out차원인 KAN 층은 1차원 함수들의 행렬로 정의할 수 있다. Eq. (1)의 Kolmogorov-Arnold 표현은 단순히 KAN 층 두 개를 합성한 것이다. 이제 더 깊은 Kolmogorov-Arnold 표현이 무엇인지 분명해진다. KAN 층을 더 쌓으면 된다! 일반적인 KAN 네트워크는 Eq. (2)처럼 L개 층의 합성이다.',
  ),
  s20: makeTr('Table 1. 원 논문 본문을 바탕으로 정리한 MLP와 KAN 비교(학습 속도는 같은 파라미터 수 기준).'),
  s22: makeTr('5. Should I Use KANs or MLPs?'),
  s23: makeTr(
    '현재 KAN의 가장 큰 병목은 느린 학습이다. 같은 파라미터 수라면 KAN은 보통 MLP보다 10배 느리다. 솔직히 말하면 우리는 KAN의 효율을 최적화하려고 크게 애쓰지 않았으므로, KAN의 느린 학습은 근본적인 한계라기보다 앞으로 개선할 공학적 문제에 가깝다고 본다.',
  ),
  s24: makeTr(
    '모델을 빠르게 학습해야 한다면 MLP를 써야 한다. 그 밖의 경우에는 KAN이 MLP와 비슷하거나 더 나을 것이므로 시도해 볼 가치가 있다. 요컨대 해석 가능성이나 정확도가 중요하고 느린 학습이 큰 문제가 아니라면, 적어도 소규모 AI + 과학 문제에서는 KAN을 써 볼 것을 권한다.',
  ),
}

export const SAMPLE_SUMMARY: Summary = {
  markdown: `## 한 줄 요약
- MLP의 **노드에 고정된 활성화 함수와 선형 가중치**를 **엣지 위의 학습 가능한 1차원 함수(스플라인)**로 바꾼 **KAN**을 제안하고, 소규모 AI + 과학 과제에서 정확도와 해석 가능성이 MLP보다 낫다고 보였다 [[s4:"KANs have no linear weights at all - every weight parameter is replaced by a univariate function parametrized as a spline."]] [[s4:"makes KANs outperform MLPs in terms of accuracy and interpretability, on small-scale AI + Science tasks"]].

## 연구 질문
- 딥러닝의 기본 부품인 MLP가 정말 우리가 만들 수 있는 최선의 비선형 회귀 모델인가 [[s6:"However, are MLPs the best nonlinear regressors we can build?"]]?

## 핵심 아이디어
- **Kolmogorov-Arnold 표현 정리**: 다변수 연속 함수는 일변수 함수와 덧셈의 합성으로 쓸 수 있다. $f(\\mathbf{x})=\\sum_{q=1}^{2n+1}\\Phi_q\\left(\\sum_{p=1}^{n}\\phi_{q,p}(x_p)\\right)$ [[s14:"f can be written as a finite composition of continuous functions of a single variable and the binary operation of addition"]].
- **엣지 위의 학습 가능한 활성화**: 각 1차원 함수를 B-스플라인으로 매개화하고, 노드는 들어온 신호를 더하기만 한다 [[s10:"we can parametrize each 1D function as a B-spline curve"]] [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]].
- **더 깊게 쌓기**: 원래 정리는 KAN 층 두 개의 합성이지만, 층을 더 쌓아 임의의 너비·깊이로 일반화한다 [[s18:"The Kolmogorov-Arnold representations in Eq. (1) are simply compositions of two KAN layers."]] [[s18:"simply stack more KAN layers!"]].

## 한계와 권고
- 같은 파라미터 수에서 학습이 **약 10배 느리다**. 저자들은 이를 근본적인 한계보다 공학 문제로 본다 [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].
- 해석 가능성·정확도가 중요하고 느린 학습이 큰 문제가 아니라면 KAN을 써 보라고 권한다 [[s24:"if you care about interpretability and/or accuracy, and slow training is not a major concern, we suggest trying KANs"]].`,
  citations: [],
  model: 'PaperLens 샘플 요약',
  createdAt: NOW,
}

const answerModel = () => (enOut() ? EN_ANSWER_MODEL : 'PaperLens 체험 응답')

function initialMessages(): Message[] {
  const question = enOut() ? EN_QUESTION : 'KAN은 MLP와 무엇이 다른가요?'
  return [
    {
      id: 1,
      role: 'user',
      action: 'ask',
      content: question,
      payload: { question },
      createdAt: NOW - 60,
    },
    {
      id: 2,
      role: 'assistant',
      action: 'ask',
      content: enOut()
        ? EN_ANSWER
        : "MLP는 노드(뉴런)에 **고정된 활성화 함수**를 두고 엣지에는 선형 가중치를 둡니다. KAN은 반대로 **엣지마다 학습 가능한 1차원 함수(스플라인)**를 두어, 선형 가중치 행렬이 아예 없습니다 [[s8:\"each weight parameter is replaced by a learnable 1D function parametrized as a spline\"]].\n\nKAN의 노드는 들어온 신호를 **더하기만** 하고 비선형 변환을 하지 않습니다 [[s8:\"KANs' nodes simply sum incoming signals without applying any non-linearities.\"]]. 대신 같은 파라미터 수에서 학습이 약 10배 느립니다 [[s23:\"KANs are usually 10x slower than MLPs, given the same number of parameters.\"]].\n\n> **팁:** 위의 파란 `p.1`·`p.2` 칩에 마우스를 올리면 근거 문장이 미리 보이고, 클릭하면 원문의 해당 문장으로 바로 이동합니다!",
      payload: { model: answerModel(), citations: [] },
      createdAt: NOW - 58,
    },
  ]
}

// 샘플 논문 세션 상태(브라우저 메모리 내 유지 — 형광펜·메모·질문·노트 체험 지원)
let samplePosition = { ...SAMPLE_PAPER.position! }
let sampleMarks: Mark[] = []
let sampleNextMarkId = 100
let sampleNote: PaperNote | null = null // 고치기 전에는 화면 언어의 처음 노트
const firstNote = (): PaperNote => ({
  content: enScreen() ? EN_NOTE : '샘플 체험 노트입니다.\n\n- 왼쪽 PDF의 Fig. 1이나 Table 1을 클릭한 뒤 "노트에 넣기"를 눌러 보세요.\n- 원문이나 번역을 드래그해 형광펜·쉽게 설명·질문하기도 바로 써 볼 수 있어요.',
  updatedAt: NOW,
})
let sampleCleared = false // 대화를 지웠으면 미리 적은 문답도 보이지 않는다
let sampleMessages: Message[] = [] // 방문자가 물은 것과 그 답
let sampleNextMsgId = 10

/** 물은 말의 낱말로 미리 적은 답을 고른다. 영어로 답할 때는 물은 글의 영어 낱말(EN_WORDS)도 본다 */
function topicOf(action: string, question: string, selectedText?: string): Topic {
  const q = `${question} ${selectedText || ''}`.toLowerCase()
  const en = (k: Topic) => enOut() && !!EN_WORDS[k]?.test(question)
  if (action === 'translate' && selectedText) return 'translate'
  if (q.includes('table') || q.includes('비교') || q.includes('차이') || q.includes('mlp') || q.includes('다른') || en('compare')) return 'compare'
  if (q.includes('fig') || q.includes('구조') || q.includes('엣지') || q.includes('노드') || q.includes('architecture') || q.includes('층') || en('structure')) return 'structure'
  if (q.includes('spline') || q.includes('스플라인') || q.includes('b-')) return 'spline'
  if (q.includes('속도') || q.includes('느') || q.includes('slow') || q.includes('언제') || q.includes('써야') || en('speed')) return 'speed'
  if (q.includes('정리') || q.includes('theorem') || q.includes('수식') || q.includes('eq') || q.includes('kolmogorov') || q.includes('콜모고로프') || en('theorem')) return 'theorem'
  if (action === 'explain') return 'explain'
  return 'other'
}

function demoReply(action: string, question: string, selectedText?: string): string {
  const topic = topicOf(action, question, selectedText)
  if (enOut()) return enReply(topic, selectedText)
  const note = '*(웹 샘플 체험용 즉시 응답입니다. 내 논문 PDF를 올리면 AI가 논문 전체를 읽고 답하고, 설치판에서는 내 Claude 구독으로 물어볼 수 있어요.)*'
  if (topic === 'translate') {
    return `선택하신 구절의 핵심 의미:\n\n> ${selectedText!.slice(0, 180)}\n\n본 샘플 논문은 이미 전체 한국어 번역이 완료되어 있습니다. 하단 도구막대의 **겹쳐 보기** 또는 **대조** 모드에서 전체 번역을 바로 확인해 보세요 [[s4:"we propose Kolmogorov-Arnold Networks (KANs) as promising alternatives to Multi-Layer Perceptrons (MLPs)"]].`
  }
  if (topic === 'compare') {
    return `**MLP와 KAN 비교**입니다:\n\n- **활성화 함수의 자리**: MLP는 노드에 고정된 활성화 함수를, KAN은 엣지에 학습 가능한 활성화 함수를 둡니다 [[s4:"While MLPs have fixed activation functions on nodes"]].\n- **선형 가중치**: KAN에는 선형 가중치 행렬이 없고, 가중치마다 학습하는 1차원 스플라인 함수가 들어갑니다 [[s8:"each weight parameter is replaced by a learnable 1D function parametrized as a spline"]].\n- **학습 속도**: 같은 파라미터 수에서 KAN이 약 10배 느립니다 [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].\n- 한눈에 보는 정리는 2쪽 **Table 1**에 있습니다.`
  }
  if (topic === 'structure') {
    return `**KAN 구조(Fig. 1)** 요약입니다:\n\n- **(a) MLP**: 노드마다 고정된 활성화 함수 σ가 있고, 엣지는 학습하는 선형 가중치입니다 [[s7:"Like MLPs, KANs have fully-connected structures."]].\n- **(b) KAN**: 엣지마다 학습하는 1차원 함수(작은 곡선)가 있고, 노드는 들어온 값을 더하기만 합니다 [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]].\n- **깊게 쌓기**: KAN 층을 여러 개 합성해 더 깊은 네트워크를 만듭니다(Eq. (2)) [[s18:"simply stack more KAN layers!"]].`
  }
  if (topic === 'spline') {
    return `KAN은 엣지의 1차원 함수를 **B-스플라인 곡선**으로 나타내고, 그 국소 기저 함수의 계수를 학습합니다 [[s10:"we can parametrize each 1D function as a B-spline curve, with learnable coefficients of local B-spline basis functions."]].\n\n스플라인은 저차원 함수를 정확하게 맞추기 좋아서, KAN은 바깥은 MLP처럼 연결하고 안쪽은 스플라인으로 정밀하게 근사하는 셈입니다.`
  }
  if (topic === 'speed') {
    return `KAN의 가장 큰 단점은 **느린 학습**입니다. 같은 파라미터 수에서 보통 MLP보다 10배 느립니다 [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].\n\n그래서 저자들은 빨리 학습해야 하면 MLP를, 해석 가능성·정확도가 더 중요하면 KAN을 권합니다 [[s24:"If one wants to train a model fast, one should use MLPs."]] [[s24:"we suggest trying KANs, at least for small-scale AI + Science problems"]].`
  }
  if (topic === 'theorem') {
    return `**Kolmogorov-Arnold 표현 정리(Eq. (1))**는 다변수 연속 함수를 일변수 함수와 덧셈만으로 쓸 수 있다는 정리입니다 [[s14:"f can be written as a finite composition of continuous functions of a single variable and the binary operation of addition"]].\n\n$$f(\\mathbf{x})=\\sum_{q=1}^{2n+1}\\Phi_q\\left(\\sum_{p=1}^{n}\\phi_{q,p}(x_p)\\right)$$\n\n다만 그 1차원 함수들이 매끄럽지 않거나 프랙털일 수 있어, 머신러닝에서는 오랫동안 실용성이 없다고 여겨졌습니다 [[s16:"these 1D functions can be non-smooth and even fractal"]].`
  }
  if (topic === 'explain') {
    return `### 쉽게 풀어서 설명\n\n${selectedText ? `선택하신 내용(*"${selectedText.slice(0, 110)}${selectedText.length > 110 ? '…' : ''}"*)은 ` : ''}**KAN이 MLP의 '노드에 고정된 활성화 + 엣지의 숫자 가중치'를 '엣지마다 학습하는 작은 함수 + 노드는 더하기만'으로 바꾼다**는 핵심 아이디어와 이어집니다 [[s4:"KANs have learnable activation functions on edges"]] [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]].\n\n${note}`
  }
  return `질문하신 내용에 대한 **KAN: Kolmogorov-Arnold Networks** 핵심 근거입니다:\n\n- **핵심 구조**: 엣지마다 학습하는 1차원 스플라인 함수를 두고, 선형 가중치는 없습니다 [[s4:"every weight parameter is replaced by a univariate function parametrized as a spline"]].\n- **이론 배경**: Kolmogorov-Arnold 표현 정리(Eq. (1))를 임의의 너비·깊이로 일반화했습니다 [[s18:"simply stack more KAN layers!"]].\n- **한계**: 같은 파라미터 수에서 학습이 약 10배 느립니다 [[s23:"KANs are usually 10x slower than MLPs"]].\n\n${note}`
}

function samplePath(url: string): string | null {
  const m = url.match(/^\/api\/papers\/sample(\/.*)?(?:\?.*)?$/)
  return m ? m[1] || '' : null
}

export function handleSampleGet(url: string): unknown | undefined {
  const p = samplePath(url)
  if (p === null) return undefined
  if (p === '') return { paper: { ...SAMPLE_PAPER, ...(enScreen() ? { title: EN_TITLE } : {}), position: samplePosition }, jobs: [] }
  if (p === '/structure') return SAMPLE_STRUCTURE
  if (p === '/translations') return { items: SAMPLE_TRANSLATIONS, total: 17, translated: 17, job: null }
  if (p === '/summary') return { summary: enOut() ? { ...SAMPLE_SUMMARY, markdown: EN_SUMMARY, model: EN_SUMMARY_MODEL } : SAMPLE_SUMMARY, job: null }
  if (p === '/messages') return { messages: [...(sampleCleared ? [] : initialMessages()), ...sampleMessages] }
  if (p === '/marks') return { marks: sampleMarks, note: sampleNote ?? firstNote() }
  if (p === '/usage') return { items: [], totalCostUsd: 0 }
  if (p === '/reports') return { reports: [] }
  return undefined
}

export function handleSampleSend(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', url: string, body?: any): unknown | undefined {
  const p = samplePath(url)
  if (p === null) return undefined
  if (method === 'POST' && p === '/opened') return { ok: true }
  if (method === 'PUT' && p === '/position') {
    if (body && typeof body === 'object') samplePosition = { ...samplePosition, ...body }
    return { ok: true }
  }
  if (method === 'POST' && p === '/marks') {
    const m: Mark = {
      id: ++sampleNextMarkId,
      kind: body?.kind || 'hl',
      msg: body?.msg,
      color: body?.color || 'yellow',
      page: body?.page || 1,
      x: body?.x ?? 0.5,
      y: body?.y ?? 0.2,
      seg: body?.seg ?? null,
      rects: body?.rects,
      ko: body?.ko,
      folded: body?.folded,
      quote: body?.quote || '',
      note: body?.note || '',
      createdAt: Math.floor(Date.now() / 1000),
      updatedAt: Math.floor(Date.now() / 1000),
    }
    sampleMarks = [...sampleMarks, m]
    return { mark: m }
  }
  const mm = p.match(/^\/marks\/(\d+)$/)
  if (mm) {
    const id = Number(mm[1])
    if (method === 'PUT') {
      let updated: Mark | undefined
      sampleMarks = sampleMarks.map((m) => {
        if (m.id !== id) return m
        const next: Mark = { ...m, ...(body || {}), updatedAt: Math.floor(Date.now() / 1000) }
        updated = next
        return next
      })
      return { mark: updated }
    }
    if (method === 'DELETE') {
      sampleMarks = sampleMarks.filter((m) => m.id !== id)
      return { ok: true }
    }
  }
  if (method === 'PUT' && p === '/note') {
    sampleNote = { content: String(body?.content ?? ''), updatedAt: Math.floor(Date.now() / 1000), by: body?.by ?? null }
    return { note: sampleNote }
  }
  if (method === 'DELETE' && p === '/messages') {
    sampleMessages = []
    sampleCleared = true
    sampleMarks = sampleMarks.filter((m) => m.kind !== 'ask')
    return { ok: true }
  }
  if (method === 'POST' && (p === '/marks/pair' || p.endsWith('/pair'))) return { ok: true }
  return { ok: true }
}

export async function handleSampleStream(url: string, body: any, onEvent: (ev: any) => void, signal?: AbortSignal): Promise<boolean> {
  const p = samplePath(url)
  if (p !== '/ask') return false
  const action = body?.action || 'ask'
  const question = String(body?.question || '')
  const selectedText = body?.selection?.text ? String(body.selection.text) : undefined
  const uId = ++sampleNextMsgId
  const aId = ++sampleNextMsgId
  const now = Math.floor(Date.now() / 1000)
  const uMsg: Message = {
    id: uId,
    role: 'user',
    action,
    content: question || selectedText || '',
    // 영역 질문의 그림: 서버 질문처럼 자른 그림 주소를 남긴다(없으면 다시 열었을 때 그림이 빠진다). 그림은 서버가 샘플 PDF에서 자른다
    payload: { question, selection: body?.selection, region: body?.region, cropUrl: body?.region ? cropUrl(SAMPLE_PAPER_ID, body.region.page, body.region.bbox, 200) : null, answerQuote: body?.answerQuote },
    createdAt: now,
  }
  onEvent({ type: 'start', userMessageId: uId })
  const reply = demoReply(action, question, selectedText)
  const chunks = reply.match(/.{1,18}/gs) || [reply]
  for (const ch of chunks) {
    if (signal?.aborted) break
    await new Promise((r) => setTimeout(r, 16))
    if (signal?.aborted) break
    onEvent({ type: 'text', block: 0, text: ch })
  }
  const aMsg: Message = {
    id: aId,
    role: 'assistant',
    action,
    content: reply,
    payload: { model: answerModel(), citations: [] },
    createdAt: Math.floor(Date.now() / 1000),
  }
  sampleMessages = [...sampleMessages, uMsg, aMsg]
  onEvent({ type: 'done', message: aMsg })
  return true
}
