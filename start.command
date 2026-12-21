#!/bin/bash
# PaperLens 맥 실행 파일: Finder에서 두 번 클릭하면 터미널 창에서 켜진다(윈도우의 start.bat과 같은 일).
# 처음에는 파이썬(없으면 python.org 공식 설치 파일)·패키지·Claude Code 설치와 로그인을 차례로 묻는다.
# 이 파일은 줄바꿈이 LF여야 하고, 배포 zip(tools/make_release.py)에서 실행 권한을 붙인다.
cd "$(dirname "$0")" || exit 1
printf '\033]0;PaperLens\007'

PY_VER=3.13.17
PY_PKG="python-$PY_VER-macos11.pkg"
PY_SHA256=3053592af66128269efab37fe7851a4894920b27c442aeec99ce4d34d17c07e3  # python.org 릴리스 페이지의 값

wait_close() {
  read -r -p "Enter 키를 누르면 끝납니다. " _
}

manual_python() {
  echo "파이썬 3.13을 직접 설치해 주세요:"
  echo "  https://www.python.org/ftp/python/$PY_VER/$PY_PKG"
  echo "받은 파일을 열어 설치한 뒤 start.command를 다시 실행하면 됩니다."
  wait_close
  exit 1
}

# 파이썬 3.11~3.13. /usr/bin/python3는 부르지 않는다(맥 개발 도구가 없으면 설치 창이 뜨고, 버전도 낮다)
find_python() {
  local v p
  for v in 3.13 3.12 3.11; do
    for p in "/Library/Frameworks/Python.framework/Versions/$v/bin/python$v" "/opt/homebrew/bin/python$v" "/usr/local/bin/python$v"; do
      if [ -x "$p" ]; then
        echo "$p"
        return 0
      fi
    done
  done
  return 1
}

# PDF 부품(PyMuPDF·onnxruntime)은 맥용으로 애플 실리콘(M1 이후) 것만 나온다
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" != "1" ]; then
  echo "[PaperLens] 이 맥은 인텔 칩입니다. PaperLens는 애플 실리콘(M1 이후) 맥에서만 쓸 수 있습니다"
  echo "(PDF를 읽는 부품이 인텔 맥용으로는 나오지 않습니다)."
  wait_close
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[PaperLens] 처음 실행: .venv에 파이썬 환경을 만듭니다 ..."
  PY="$(find_python)"
  if [ -z "$PY" ]; then
    echo "[PaperLens] 파이썬 3.11~3.13을 찾지 못했습니다."
    echo "python.org의 공식 파이썬 $PY_VER 설치 파일(약 68MB)을 받아 설치 창을 열 수 있습니다."
    read -r -p "지금 설치할까요? [Y/n] " ans
    case "$ans" in
      n* | N* | ㅜ*) manual_python ;;
    esac
    f="${TMPDIR:-/tmp}/$PY_PKG"
    echo "파이썬 $PY_VER 받는 중 ..."
    if ! curl -fL --progress-bar -o "$f" "https://www.python.org/ftp/python/$PY_VER/$PY_PKG"; then
      rm -f "$f"
      echo "[PaperLens] 내려받지 못했습니다. 인터넷 연결을 확인해 주세요."
      manual_python
    fi
    # 받은 파일이 python.org에 적힌 것과 같은지 확인한 뒤 연다
    if [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" != "$PY_SHA256" ]; then
      rm -f "$f"
      echo "[PaperLens] 받은 파일이 손상되었습니다(확인값 불일치)."
      manual_python
    fi
    echo "설치 창이 열립니다. '계속' → '동의' → '설치'를 누르고(맥 암호를 물으면 입력), 끝나면 '닫기'를 누르세요."
    echo "설치 창을 닫으면 여기서 이어서 진행합니다."
    open -W "$f"
    rm -f "$f"
    PY="$(find_python)" || manual_python
    echo "[PaperLens] 파이썬을 설치했습니다. .venv에 파이썬 환경을 만듭니다 ..."
  fi
  if ! "$PY" -m venv .venv; then
    echo "[PaperLens] 파이썬 환경(.venv)을 만들지 못했습니다."
    wait_close
    exit 1
  fi
fi

if ! cmp -s requirements.txt .venv/installed-requirements.txt; then
  echo "[PaperLens] 필요한 패키지를 설치합니다(처음 실행이나 업데이트 때만, 1~5분) ..."
  .venv/bin/python -m pip install --disable-pip-version-check -q --upgrade pip
  if ! .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt; then
    echo "[PaperLens] 패키지 설치에 실패했습니다. 인터넷 연결을 확인하고 start.command를 다시 실행해 주세요."
    wait_close
    exit 1
  fi
  cp requirements.txt .venv/installed-requirements.txt
fi

# 옵션 없이 켰을 때만 Claude Code 설치·로그인을 묻는다
if [ $# -eq 0 ]; then
  .venv/bin/python -m paperlens.claude_setup
fi
.venv/bin/python -m paperlens "$@" || wait_close
