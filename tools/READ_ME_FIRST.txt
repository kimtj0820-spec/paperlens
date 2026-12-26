PaperLens 시험판(윈도우용) — 먼저 읽어 주세요

PaperLens는 논문 PDF를 원문 그대로 보면서 한국어 번역을 나란히 읽고, 요약을 보고,
궁금한 부분을 AI에게 물어보는 프로그램입니다.
내 컴퓨터에서만 돌아가고, 번역·요약·질문은 각자 자기 Claude 요금제(Pro/Max)로 처리합니다.


■ 필요한 것
- Windows 10 또는 11 PC (맥용은 따로 있습니다)
- 본인의 Claude Pro 또는 Max 계정
- 인터넷


■ 알아 둘 점
- 번역·요약·질문은 내 Claude 사용 한도(Claude 채팅과 같은 한도)에서 차감됩니다.
  긴 논문 하나를 통째로 번역하면 한도를 꽤 씁니다.
- 이 프로그램은 Anthropic이 만든 것이 아니라 개인이 만든 오픈소스 시험판입니다.
  내 PC의 공식 Claude Code를 대신 실행해서 내 계정으로 씁니다. 이렇게 쓰는 것이 Anthropic 규정에서
  괜찮은지 공식 확인을 받지는 않았습니다. 걱정되면 쓰지 않으셔도 됩니다.
- 내 계정은 내 PC에서만 쓰세요. 다른 사람이 내 PC의 PaperLens에 들어와 쓰게 하면 계정 공유가 됩니다.
- AI 기능을 쓰면 논문 내용이 Anthropic(Claude)으로 전송됩니다.
  외부로 보내면 안 되는 문서에는 AI 기능을 쓰지 마세요. PDF를 열어 읽기만 할 때는 아무것도 보내지 않습니다.


■ 설치 (처음 한 번, 10분쯤)
1. 압축 풀기
   받은 zip 파일을 오른쪽 클릭 → '모두 압축 풀기'로 짧은 경로(예: 문서 폴더, C:\PaperLens)에 풉니다.
   zip 안에서 바로 실행하면 안 됩니다.

2. start.bat 더블클릭
   풀어 둔 PaperLens 폴더의 start.bat 을 그냥 더블클릭합니다('관리자 권한으로 실행'은 쓰지 마세요).
   - 'Windows의 PC 보호' 창이 뜨면 '추가 정보' → '실행'을 누릅니다.
   - 검은 창이 묻는 말에는 Enter를 누르면 '예'입니다. 필요한 것만 차례로 묻습니다.
       ① Python이 없으면: python.org에서 받아 설치할지 (약 30MB, 이 사용자에게만 설치)
       ② 필요한 프로그램 묶음(약 100MB)은 묻지 않고 받습니다(1~5분)
       ③ Claude Code가 없으면: 공식 설치 명령으로 설치할지 (1~2분)
       ④ 로그인이 안 되어 있으면: 로그인할지
          브라우저가 열리면 본인 Claude 계정으로 로그인합니다. 검은 창에 승인 코드를 붙여 넣으라고 나오면
          마우스 오른쪽 클릭으로 붙여 넣고 Enter.
   - 다 되면 브라우저에 PaperLens가 열립니다.

3. 연결 확인
   PaperLens의 '설정' → 'AI 연결'에서 '지금 상태'가 'Claude 구독으로 연결됨'인지 확인하고
   '연결 시험'을 누릅니다.


■ 쓰는 법
- 검은 창이 켜져 있는 동안만 쓸 수 있습니다. 끝낼 때는 검은 창을 닫고, 다시 쓸 때는 start.bat 을 실행합니다.
- 자세한 사용법과 문제 해결은 README.md 와 docs\manual 폴더에 있습니다(메모장으로 열면 됩니다).
- 검은 창에 'ConnectionResetError … 강제로 끊겼습니다'가 보여도 괜찮습니다.
  브라우저 탭을 닫거나 새로 고침할 때 나오는 메시지입니다.
- 크롬에서 보던 논문 PDF를 바로 PaperLens로 열려면 browser-extension 폴더의 크롬 확장을 설치합니다
  (설명서 docs\manual\chrome-extension.md).
- 내 논문·번역·대화는 PaperLens 폴더 안의 data 폴더에만 저장됩니다.


■ 잘 안 될 때
- 'Long Path' 오류로 설치가 멈추면: 폴더가 너무 깊은 곳에 있는 것입니다.
  PaperLens 폴더를 C:\PaperLens로 옮기고, 안의 .venv 폴더를 지운 뒤 start.bat 을 다시 실행하세요.
- Python 자동 설치가 안 되면: 아래 주소에서 설치 파일을 받아 실행하고,
  첫 화면 아래 'Add python.exe to PATH'에 체크 → 'Install Now'. 그다음 start.bat 을 다시 실행합니다.
      https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe
- Claude Code 설치가 빨간 오류로 끝나면: 인터넷 연결(학교망이 막는지)과 백신 프로그램을 확인하고
  start.bat 을 다시 실행하세요.
- 묻는 말에 N을 눌러 건너뛰었으면: start.bat 을 다시 켜면 또 물어봅니다.
  (PaperLens의 설정 화면에도 PowerShell에 붙여 넣을 명령이 나옵니다.)


■ 새 버전을 받으면
검은 창을 닫고, 새 zip을 풀어서 나온 파일을 기존 PaperLens 폴더에 덮어씁니다.
내 논문·번역은 data 폴더에 있어서 그대로 남습니다.


■ 피드백 보내기
GitHub의 Issues(https://github.com/kimtj0820-spec/paperlens/issues)나 kimtj0820@gmail.com으로 알려 주세요. 무엇이든 좋습니다.
- 번역이 어색한 문단, 글자가 깨지거나 겹친 곳, 느린 곳, 헷갈리는 버튼, 있으면 좋겠는 기능
- 보내 주실 때: 논문 제목, 쪽 번호, 무엇이 이상했는지, 화면 캡처(Win+Shift+S)
