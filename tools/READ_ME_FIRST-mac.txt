PaperLens 시험판(맥용) — 먼저 읽어 주세요

PaperLens는 논문 PDF를 원문 그대로 보면서 한국어 번역을 나란히 읽고, 요약을 보고,
궁금한 부분을 AI에게 물어보는 프로그램입니다.
내 컴퓨터에서만 돌아가고, 번역·요약·질문은 각자 자기 Claude 요금제(Pro/Max)로 처리합니다.


■ 필요한 것
- 애플 실리콘(M1·M2·M3·M4 등) 맥
  (인텔 맥은 안 됩니다. 왼쪽 위 사과 메뉴 → '이 Mac에 관하여'의 '칩'이 'Apple M…'이면 됩니다)
- 본인의 Claude Pro 또는 Max 계정
- 인터넷


■ 알아 둘 점
- 번역·요약·질문은 내 Claude 사용 한도(Claude 채팅과 같은 한도)에서 차감됩니다.
  긴 논문 하나를 통째로 번역하면 한도를 꽤 씁니다.
- 이 프로그램은 Anthropic이 만든 것이 아니라 개인이 만든 오픈소스 시험판입니다.
  내 맥의 공식 Claude Code를 대신 실행해서 내 계정으로 씁니다. 이렇게 쓰는 것이 Anthropic 규정에서
  괜찮은지 공식 확인을 받지는 않았습니다. 걱정되면 쓰지 않으셔도 됩니다.
- 내 계정은 내 맥에서만 쓰세요. 다른 사람이 내 맥의 PaperLens에 들어와 쓰게 하면 계정 공유가 됩니다.
- AI 기능을 쓰면 논문 내용이 Anthropic(Claude)으로 전송됩니다.
  외부로 보내면 안 되는 문서에는 AI 기능을 쓰지 마세요. PDF를 열어 읽기만 할 때는 아무것도 보내지 않습니다.
- 맥용은 아직 시험 중입니다. 잘 안 되면 터미널 창을 캡처해서 보내 주세요.


■ 설치 (처음 한 번, 10분쯤)
1. 압축 풀기
   받은 zip 파일을 두 번 클릭하면 옆에 PaperLens 폴더가 생깁니다. 이 폴더를 '문서' 등 원하는 곳으로 옮깁니다.

2. start.command 두 번 클릭
   PaperLens 폴더의 start.command 를 두 번 클릭하면 터미널 창이 열립니다.
   - 처음에는 '"start.command"이(가) 열리지 않음'(Apple이 악성 코드를 확인할 수 없음) 창이 뜰 수 있습니다.
     '완료'를 누르고(휴지통으로 이동 말고), 시스템 설정 → 개인정보 보호 및 보안 → 아래쪽의
     'start.command … 차단되었습니다' 옆 '그래도 열기'를 누른 뒤 start.command 를 다시 두 번 클릭 → '열기'.
     (예전 macOS는 start.command 를 오른쪽 클릭 → '열기' → '열기')
     그래도 안 되면: 응용 프로그램 → 유틸리티 → 터미널을 열고, bash 와 빈칸 하나를 친 뒤
     start.command 파일을 터미널 창으로 끌어다 놓고 Enter.
   - 터미널 창이 묻는 말에는 Enter를 누르면 '예'입니다. 필요한 것만 차례로 묻습니다.
       ① 파이썬이 없으면: python.org에서 받아 설치할지 (약 68MB)
          설치 창이 열리면 '계속' → '동의' → '설치'(맥 암호 입력) → '닫기'를 누릅니다.
       ② 필요한 프로그램 묶음(약 100MB)은 묻지 않고 받습니다(1~5분)
       ③ Claude Code가 없으면: 공식 설치 명령으로 설치할지 (1~2분)
       ④ 로그인이 안 되어 있으면: 로그인할지
          브라우저가 열리면 본인 Claude 계정으로 로그인합니다. 터미널에 승인 코드를 붙여 넣으라고 나오면
          Cmd+V로 붙여 넣고 Enter.
   - 다 되면 브라우저에 PaperLens가 열립니다.

3. 연결 확인
   PaperLens의 '설정' → 'AI 연결'에서 '지금 상태'가 'Claude 구독으로 연결됨'인지 확인하고
   '연결 시험'을 누릅니다.


■ 쓰는 법
- 터미널 창이 켜져 있는 동안만 쓸 수 있습니다. 끝낼 때는 터미널 창을 닫고,
  다시 쓸 때는 start.command 를 두 번 클릭합니다.
- 자세한 사용법과 문제 해결은 README.md 와 docs/manual 폴더에 있습니다(텍스트 편집기로 열면 됩니다).
  설명서의 '파일 탐색기에서 열기', '앱 창으로 쓰기'는 윈도우에만 있는 기능입니다.
- 크롬에서 보던 논문 PDF를 바로 PaperLens로 열려면 browser-extension 폴더의 크롬 확장을 설치합니다
  (설명서 docs/manual/chrome-extension.md).
- 내 논문·번역·대화는 PaperLens 폴더 안의 data 폴더에만 저장됩니다.


■ 잘 안 될 때
- '인텔 칩입니다'가 나오면: 인텔 맥에서는 쓸 수 없습니다.
- 파이썬 자동 설치가 안 되면: 아래 주소에서 설치 파일을 받아 열고 설치한 뒤 start.command 를 다시 실행합니다.
      https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg
- Claude Code 설치가 오류로 끝나면: 인터넷 연결(학교망이 막는지)을 확인하고 start.command 를 다시 실행하세요.
- 묻는 말에 N을 눌러 건너뛰었으면: start.command 를 다시 켜면 또 물어봅니다.
  (PaperLens의 설정 화면에도 터미널에 붙여 넣을 명령이 나옵니다.)


■ 새 버전을 받으면
터미널 창을 닫고, 새 zip을 풀어서 나온 파일을 기존 PaperLens 폴더에 덮어씁니다.
내 논문·번역은 data 폴더에 있어서 그대로 남습니다.
주의: PaperLens 폴더를 통째로 끌어다 '대치'하면 data 폴더까지 지워집니다. 꼭 새 PaperLens 폴더 '안의'
파일과 폴더(paperlens, browser-extension, docs, licenses, start.command, README.md, requirements.txt,
LICENSE, NOTICE, READ_ME_FIRST.txt)를 모두 골라
기존 PaperLens 폴더 안으로 끌어다 놓고 '대치'를 누르세요.


■ 피드백 보내기
GitHub의 Issues(https://github.com/kimtj0820-spec/paperlens/issues)나 kimtj0820@gmail.com으로 알려 주세요. 무엇이든 좋습니다.
- 번역이 어색한 문단, 글자가 깨지거나 겹친 곳, 느린 곳, 헷갈리는 버튼, 있으면 좋겠는 기능
- 보내 주실 때: 논문 제목, 쪽 번호, 무엇이 이상했는지, 화면 캡처(Cmd+Shift+4)
