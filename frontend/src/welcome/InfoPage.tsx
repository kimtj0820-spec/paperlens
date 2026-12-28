// 웹 체험판의 안내 페이지 /privacy(개인정보처리방침)·/terms(이용약관)·/about(소개 및 문의).
// 주소마다 따로 있는 실제 페이지다(광고 심사가 찾는다): 빌드 때 HTML로 찍고(prerender.tsx), 브라우저에서는 main.tsx가 주소를 보고 이 화면을 그린다.
// 글은 한국어로만 둔다. 내용을 바꾸면 UPDATED(시행일)도 바꾼다
import type { ReactNode } from 'react'
import { CONTACT_EMAIL, GITHUB_RELEASES_URL, GITHUB_URL } from '../release'

import type { PageName } from './publicPages'
import { SiteChrome } from './SiteChrome'

export type InfoPageName = Exclude<PageName, 'home' | 'features' | 'feedback'>

const TITLES: Record<InfoPageName, string> = { privacy: '개인정보처리방침', terms: '이용약관', about: '소개 및 문의' }
/** 페이지 제목(<title>)과 검색 결과에 보일 설명 */
export const INFO_META: Record<InfoPageName, { title: string; desc: string }> = {
  about: { title: 'PaperLens 소개 및 문의', desc: '영어 논문 PDF를 원문 레이아웃 그대로 읽으면서 번역·요약·질문을 돕는 오픈소스 도구 PaperLens의 소개와 문의처입니다.' },
  privacy: { title: '개인정보처리방침 — PaperLens', desc: 'PaperLens 웹 체험판이 어떤 정보를 왜, 얼마 동안 다루고 어디로 보내는지 알려 드립니다.' },
  terms: { title: '이용약관 — PaperLens', desc: 'PaperLens 웹 체험판의 이용 조건과 한도, 올린 자료의 권리, AI 결과에 관한 약관입니다.' },
}
const UPDATED = '2026년 12월 29일'

const Ext = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} target="_blank" rel="noopener noreferrer">
    {children}
  </a>
)

const Sec = ({ title, children }: { title: string; children: ReactNode }) => (
  <section>
    <h2>{title}</h2>
    {children}
  </section>
)

const ISSUES_URL = `${GITHUB_URL}/issues`

function Contact() {
  return (
    <ul>
      {CONTACT_EMAIL ? (
        <li>
          이메일: <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
        </li>
      ) : null}
      <li>
        GitHub Issues: <Ext href={ISSUES_URL}>{ISSUES_URL.replace(/^https:\/\//, '')}</Ext>
      </li>
    </ul>
  )
}

// shortcut: 보관 기간은 서버 값을 옮겨 적은 것이다(DEMO_KEEP_HOURS 72시간, demo.finish의 쿠키 30일, demo.expired의 31일, 피드백은 feedback_hub.py의 하루). 바꾸면 여기도
function Privacy() {
  return (
    <>
      <p>
        PaperLens 웹 체험판(paperlens-ai.com, 이하 ‘서비스’)은 「개인정보 보호법」 등 관련 법령을 지키며, 어떤 정보를 왜, 얼마 동안 다루는지 이 방침으로 알려 드립니다. 서비스에는 회원가입과 로그인이 없고 이름·이메일·전화번호를 받지 않습니다. 다만 후원은 예외이며 7항에서 설명합니다.
      </p>

      <Sec title="1. 처리하는 정보와 목적">
        <table className="info-table">
          <thead>
            <tr>
              <th>정보</th>
              <th>목적</th>
              <th>보관 기간</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>무작위 방문자 번호(쿠키 pl_vid)</td>
              <td>올린 논문을 본인만 보게 하고, 내가 쓴 피드백을 알아보고, 한도를 세기 위해</td>
              <td>30일</td>
            </tr>
            <tr>
              <td>올린 논문 PDF와 그 번역·요약·질문·형광펜·노트</td>
              <td>체험 기능을 제공하기 위해</td>
              <td>마지막으로 연 뒤 72시간이 지나면 자동 삭제</td>
            </tr>
            <tr>
              <td>접속 IP 주소</td>
              <td>남용을 막고 하루 체험 한도를 세기 위해. IP 원문은 저장하지 않고 되돌릴 수 없는 값(해시)으로 바꿔 한도 기록에만 씁니다</td>
              <td>31일(피드백 한도 기록은 하루)</td>
            </tr>
            <tr>
              <td>피드백 게시판에 올린 글·댓글·닉네임·공감과 함께 온 기술 정보</td>
              <td>문제를 확인해 고치고 답하기 위해</td>
              <td>쓴 사람이나 운영자가 지울 때까지</td>
            </tr>
            <tr>
              <td>피드백에 직접 골라 붙인 원문·번역 발췌와 스크린샷</td>
              <td>문제를 확인하기 위해. 따로 동의한 경우에만 번역과 레이아웃 분석의 품질을 고치는 데에도 씁니다</td>
              <td>그 글을 지울 때까지</td>
            </tr>
          </tbody>
        </table>
        <p>
          화면 밝기·화면 배치 같은 설정은 이용자의 브라우저(localStorage)에만 저장되고 서버로 보내지 않습니다. 화면 언어와 결과 언어는 브라우저에 저장하고, 그 언어로 결과를 만들기 위해 서버에 요청할 때 함께 보냅니다. 서버를 운영하는 호스팅 업체에는 접속 시각·IP 주소·요청 주소 같은 일반적인 서버 접속 기록이 남을 수 있습니다.
        </p>
      </Sec>

      <Sec title="2. AI 처리를 위한 외부 전송">
        <p>
          번역·요약·질문 기능을 쓰면 그 일에 필요한 논문 본문과 질문이 Google의 Gemini API로 전송되어 처리됩니다. 전송된 내용은 <Ext href="https://ai.google.dev/gemini-api/terms">Gemini API 이용약관</Ext>에 따라 처리됩니다. 샘플 논문은 미리 만들어 둔 결과를 보여 주므로 외부로 보내지 않습니다.
        </p>
      </Sec>

      <Sec title="3. 피드백 게시판">
        <ul>
          <li>글과 댓글은 올리는 즉시 누구나 볼 수 있게 공개됩니다. ‘비공개 글’로 올린 글과 그 댓글은 쓴 사람과 운영자만 봅니다. 설치판에서 올린 글도 이 서버에 저장되고 같은 게시판에 보입니다.</li>
          <li>원문·번역 발췌와 스크린샷은 이용자가 직접 골라 붙일 때만 전송되고, 공개 글에 붙여도 쓴 사람과 운영자만 봅니다.</li>
          <li>
            글을 올리면 앱 버전, 화면 크기 구분(컴퓨터·휴대폰), 고른 언어가 함께 저장됩니다. 설치판에서는 AI 연결 방식과 모델, 프롬프트·분석기·레이아웃 분석의 판, 운영체제, 쓰던 기능과 보기 방식, 논문을 알아볼 수 없게 바꾼 번호도 저장됩니다. 논문 제목과 파일 이름은 자동으로 보내지 않습니다.
          </li>
          <li>글쓴이를 알아보기 위해 방문자 번호(설치판은 설치할 때 만든 무작위 번호)를 되돌릴 수 없는 값으로 바꿔 글·댓글·공감과 함께 저장합니다. 하루 한도를 세는 기록에는 같은 방법으로 바꾼 IP 값도 넣으며, 하루가 지난 기록은 다음 기록을 남길 때 지웁니다.</li>
          <li>
            내가 쓴 글과 댓글은 쓴 브라우저나 설치판에서 ‘지우기’로 지울 수 있습니다. 글을 지우면 댓글·공감·붙인 자료도 함께 지워집니다. 웹에서 쓴 글은 쿠키가 사라지면(길어도 30일) 직접 지울 수 없으니 글 주소를 문의처로 알려 주세요. 운영자가 사고에 대비해 받아 둔 백업에는 지운 글이 남아 있을 수 있습니다.
          </li>
        </ul>
      </Sec>

      <Sec title="4. Google AdSense 광고와 쿠키">
        <ul>
          <li>서비스는 Google AdSense를 통해 제3자 광고를 게재합니다.</li>
          <li>Google을 포함한 제3자 공급업체는 쿠키를 사용하여 이용자가 이 웹사이트나 다른 웹사이트를 이전에 방문한 기록을 바탕으로 광고를 게재합니다.</li>
          <li>Google은 광고 쿠키를 사용하여, 이용자가 이 사이트 및 인터넷의 다른 사이트를 방문한 기록을 바탕으로 Google과 그 파트너가 광고를 게재할 수 있게 합니다.</li>
          <li>
            이용자는 <Ext href="https://www.google.com/settings/ads">Google 광고 설정</Ext>에서 맞춤 광고를 해제할 수 있습니다. 제3자 공급업체의 맞춤 광고용 쿠키는 <Ext href="https://www.aboutads.info/choices/">www.aboutads.info</Ext>에서 해제할 수 있습니다.
          </li>
          <li>
            Google이 정보를 사용하는 방법은 <Ext href="https://policies.google.com/technologies/partner-sites">Google 파트너 사이트의 정보 사용 방식</Ext>과 <Ext href="https://policies.google.com/technologies/ads">Google 광고 정책</Ext>에서 볼 수 있습니다.
          </li>
        </ul>
      </Sec>

      <Sec title="5. 쿠키를 거부하는 방법">
        <p>
          브라우저 설정에서 쿠키 저장을 막거나 저장된 쿠키를 지울 수 있습니다. 서비스의 쿠키를 막으면 논문 올리기·번역 같은 체험 기능을 쓸 수 없고 피드백에 쓴 글을 내 글로 알아볼 수 없지만, 소개 화면과 안내 페이지는 그대로 볼 수 있습니다.
        </p>
      </Sec>

      <Sec title="6. 제3자 제공과 처리 위탁(국외 이전 포함)">
        <p>개인정보를 팔거나 제3자에게 제공하지 않습니다. 서비스 운영을 위해 다음 업체에 처리를 맡기며, 자료는 인터넷으로 전송되어 각 업체의 서버에 저장·처리됩니다.</p>
        <ul>
          <li>Fly.io, Inc.(미국): 서버 호스팅. 서버와 자료는 일본 도쿄 지역에 있습니다. 보관 기간은 1항과 같습니다.</li>
          <li>Google LLC(미국): Gemini API(AI 번역·요약·질문 처리), AdSense(광고 게재).</li>
        </ul>
      </Sec>

      <Sec title="7. 후원">
        <ul>
          <li>‘개발자 응원하기’ 단추는 외부 후원 페이지(리틀리, Ko-fi, GitHub Sponsors)를 열 뿐이며, PaperLens는 카드·계좌 같은 결제 정보를 받거나 저장하지 않습니다.</li>
          <li>후원할 때 넣은 정보는 리틀리, Ko-fi, GitHub 가운데 이용한 곳이 그 서비스의 정책에 따라 처리·보관합니다.</li>
          <li>운영자는 후원을 확인하기 위해 그 서비스에서 후원 내역(후원자의 이름, 이메일 주소, 메시지가 보일 수 있습니다)을 볼 수 있으며, 이를 PaperLens 서버에 저장하지 않습니다.</li>
        </ul>
      </Sec>

      <Sec title="8. 파기">
        <p>보관 기간이 정해진 자료는 기간이 지나면 서버가 자동으로 지우며 되살릴 수 없습니다. 피드백은 3항의 방법으로 지웁니다. 이용자는 체험 서재에서 올린 논문을 언제든 직접 지울 수 있고, 브라우저에서 쿠키를 지우면 방문자 번호도 사라집니다.</p>
      </Sec>

      <Sec title="9. 이용자의 권리">
        <p>
          이용자는 자신의 정보를 열람·정정·삭제하거나 처리 정지를 요청할 수 있습니다. 서비스는 계정이 없어 이용자를 따로 확인할 수 없으므로, 위의 방법으로 직접 지우는 것이 가장 빠릅니다. 그 밖의 요청은 아래 문의처로 보내 주세요.
        </p>
      </Sec>

      <Sec title="10. 개인정보 보호책임자와 문의처">
        <p>서비스는 개인 개발자가 운영하며, 운영자가 개인정보 보호책임자를 맡습니다.</p>
        <Contact />
      </Sec>

      <Sec title="11. 방침의 변경">
        <p>이 방침이 바뀌면 이 페이지에 알리고 아래 시행일을 고칩니다.</p>
      </Sec>
    </>
  )
}

function Terms() {
  return (
    <>
      <Sec title="제1조 (목적)">
        <p>이 약관은 PaperLens 웹 체험판(paperlens-ai.com, 이하 ‘서비스’)을 이용하는 조건과 절차, 운영자와 이용자의 권리·의무를 정합니다.</p>
      </Sec>

      <Sec title="제2조 (서비스 내용)">
        <p>
          서비스는 학술 논문 PDF를 원문 레이아웃 그대로 읽으면서 번역·요약·질문을 도와주는 도구 PaperLens를 설치 없이 무료로 써 보는 체험판입니다. 샘플 논문을 열어 보거나, 내 논문을 올려 AI 번역·요약·질문을 체험할 수 있습니다.
        </p>
      </Sec>

      <Sec title="제3조 (이용 조건과 한도)">
        <ul>
          <li>서비스는 회원가입이나 로그인 없이 누구나 무료로 이용할 수 있습니다.</li>
          <li>올릴 수 있는 논문 수·파일 크기·쪽수와 번역·요약·질문 횟수에는 한도가 있으며, 한도는 체험 화면에 표시됩니다. 서비스 전체의 하루 AI 사용량이 정해진 양에 이르면 AI 기능이 잠시 멈출 수 있습니다.</li>
          <li>올린 논문과 그 결과는 마지막으로 연 뒤 72시간이 지나면 자동으로 지워집니다. 오래 보관할 자료는 무료 설치판을 써 주세요.</li>
        </ul>
      </Sec>

      <Sec title="제4조 (이용자의 의무)">
        <p>이용자는 다음 행위를 해서는 안 됩니다. 어기면 운영자는 이용을 제한하거나 올린 자료를 지울 수 있습니다.</p>
        <ul>
          <li>저작권 등 다른 사람의 권리를 침해하는 자료나, 개인정보·기밀이 담긴 자료를 올리는 행위</li>
          <li>자동화 도구로 대량 요청을 보내거나 한도를 우회하는 행위, 서버를 공격하거나 운영을 방해하는 행위</li>
          <li>그 밖에 법령이나 공공질서에 어긋나는 행위</li>
        </ul>
      </Sec>

      <Sec title="제5조 (올린 자료의 권리)">
        <p>
          올린 논문의 권리는 이용자 또는 원저작자에게 있습니다. 운영자는 체험 기능을 제공하는 데에만 자료를 쓰며, AI 처리를 위해 필요한 내용이 Google Gemini API로 전송됩니다. 자세한 내용은 <a href="/privacy">개인정보처리방침</a>을 보세요.
        </p>
        <p>피드백 게시판에 올린 글과 댓글은 바로 공개되며, 운영자는 이 약관에 어긋나거나 게시판의 목적에 맞지 않는 글과 댓글을 숨기거나 지울 수 있습니다.</p>
      </Sec>

      <Sec title="제6조 (AI 결과와 면책)">
        <ul>
          <li>번역·요약·답변은 AI가 자동으로 만든 것으로, 틀리거나 빠진 내용이 있을 수 있습니다. 연구·학업·출판 등 중요한 판단에는 반드시 원문을 확인해 주세요.</li>
          <li>서비스는 무료 체험판으로 ‘있는 그대로’ 제공되며, 특정 목적에 맞는다거나 중단·오류 없이 동작한다는 것을 보증하지 않습니다.</li>
          <li>운영자의 고의 또는 중대한 과실이 없는 한, 서비스 이용이나 이용하지 못한 것, 자료의 삭제·손실로 생긴 손해에 대해 책임지지 않습니다.</li>
        </ul>
      </Sec>

      <Sec title="제7조 (서비스의 변경과 중단)">
        <p>서비스는 체험판이므로 운영자가 기능이나 한도를 바꾸거나 서비스를 중단할 수 있습니다. 중요한 변경은 가능한 한 미리 이 사이트에 알립니다.</p>
      </Sec>

      <Sec title="제8조 (광고)">
        <p>서비스에는 Google AdSense를 통한 광고가 게재될 수 있습니다. 광고와 쿠키에 관한 내용은 개인정보처리방침에 있습니다.</p>
      </Sec>

      <Sec title="제9조 (후원)">
        <p>후원은 하고 싶은 분만 하는 것이며, 후원하지 않아도 쓸 수 있는 기능은 같습니다. 후원은 외부 서비스(리틀리, Ko-fi, GitHub Sponsors)에서 이루어지고, 결제와 환불은 그 서비스의 정책을 따릅니다.</p>
      </Sec>

      <Sec title="제10조 (오픈소스)">
        <p>
          PaperLens의 소스 코드는 GNU AGPL-3.0 라이선스로 <Ext href={GITHUB_URL}>GitHub</Ext>에 공개되어 있습니다. 소스 코드의 이용은 이 약관이 아니라 그 라이선스를 따릅니다.
        </p>
      </Sec>

      <Sec title="제11조 (약관의 변경)">
        <p>운영자는 관련 법령을 어기지 않는 범위에서 이 약관을 바꿀 수 있으며, 바뀐 약관은 시행일과 함께 이 페이지에 알립니다.</p>
      </Sec>

      <Sec title="문의">
        <Contact />
      </Sec>
    </>
  )
}

function About() {
  return (
    <>
      <p>
        PaperLens는 영어 학술 논문 PDF를 원문 레이아웃 그대로 읽으면서 번역·요약·질문을 도와주는 오픈소스 논문 읽기 보조 도구입니다. 번역기 탭과 PDF 뷰어, 메모장, AI 채팅창을 오가지 않고 한 화면에서 논문을 읽도록 만들었습니다.
      </p>

      <Sec title="주요 기능">
        <ul>
          <li>
            <strong>겹쳐 보기 번역</strong>: 수식·그림·표는 원문 그대로 두고, 문단만 한국어로 원문 자리에 겹쳐 보여 줍니다. 설치판에서는 번역본 PDF로 저장할 수도 있습니다.
          </li>
          <li>
            <strong>근거 문장 요약</strong>: AI 요약의 근거 표시를 누르면 그 내용이 나온 원문 문장으로 옮겨 가 표시합니다.
          </li>
          <li>
            <strong>논문에 질문하기</strong>: 논문 내용이나 그림·표 영역을 골라 바로 물어볼 수 있습니다.
          </li>
          <li>
            <strong>그림·수식 미리보기</strong>: 본문의 Fig.·Eq. 링크에 마우스를 올리면 페이지를 옮기지 않고 미리 봅니다.
          </li>
          <li>
            <strong>형광펜과 노트</strong>: 읽으면서 표시하고 메모를 남길 수 있습니다.
          </li>
        </ul>
      </Sec>

      <Sec title="웹 체험판과 설치판">
        <p>
          이 사이트는 설치 없이 샘플 논문과 내 논문 한 편으로 PaperLens를 써 보는 웹 체험판이며, AI 기능은 Google Gemini API로 동작합니다. 무료 설치판(Windows·Mac)은 내 컴퓨터에서 돌아가 논문이 내 PC에만 저장되고, 이미 쓰고 있는 Claude 구독으로 AI 기능을 씁니다. 설치판에서도 번역·요약·질문을 하거나 서재에 저자·연도를 자동으로 채울 때는 필요한 논문 내용이 Anthropic(Claude)으로 전송됩니다. 설치판은 <Ext href={GITHUB_RELEASES_URL}>GitHub</Ext>에서 받을 수 있습니다.
        </p>
      </Sec>

      <Sec title="운영자">
        <p>
          PaperLens는 개인 개발자가 만들고 운영하는 오픈소스 프로젝트입니다. 소스 코드는 <Ext href={GITHUB_URL}>GitHub</Ext>에 공개되어 있습니다.
        </p>
      </Sec>

      <Sec title="문의">
        <p>서비스 이용, 오류 제보, 개인정보·이용약관에 관한 문의는 아래로 보내 주세요.</p>
        <Contact />
      </Sec>
    </>
  )
}

export function InfoPage({ page }: { page: InfoPageName }) {
  return (
    <SiteChrome page={page} className="info-page">
      <main className="info-main">
        <article className="info-doc">
          <h1>{TITLES[page]}</h1>
          {page === 'privacy' ? <Privacy /> : page === 'terms' ? <Terms /> : <About />}
          <p className="info-date">시행일: {UPDATED}</p>
        </article>
      </main>
    </SiteChrome>
  )
}
