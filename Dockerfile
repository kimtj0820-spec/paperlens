# PaperLens 웹 체험판 서버 이미지(Fly.io: fly.toml). 설치판과 같은 코드를 PAPERLENS_MODE=demo로 켠다(PLAN-web-demo.md).
# 1) 화면을 체험판용(VITE_PL_MODE=web)으로 빌드 → 2) Python 3.13 이미지에 서버와 그 화면만 담는다.
# 비밀값(GEMINI_API_KEY)은 이미지에 넣지 않는다: fly secrets set으로 넣는다.

FROM node:24-slim AS web
ARG VITE_PL_CONTACT_EMAIL=kimtj0820@gmail.com
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# vite.config.ts의 outDir(../paperlens/static) → /src/paperlens/static
# VITE_PL_ADS=0: 랜딩의 빈 광고 칸을 숨긴다(광고를 실제로 붙일 때 이 줄에서 뺀다)
RUN VITE_PL_MODE=web VITE_PL_ADS=0 VITE_PL_CONTACT_EMAIL="${VITE_PL_CONTACT_EMAIL}" npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PAPERLENS_MODE=demo \
    PAPERLENS_HOST=0.0.0.0 \
    PAPERLENS_PORT=8080 \
    PAPERLENS_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
# static.zip은 넣지 않는다(.dockerignore): 있으면 켤 때 설치판 화면으로 풀어 덮는다
COPY paperlens/ paperlens/
COPY --from=web /src/paperlens/static/ paperlens/static/
RUN useradd --system --uid 10001 --no-create-home paperlens && mkdir -p /data && chown paperlens:paperlens /data
EXPOSE 8080
# Fly 볼륨(/data)은 root 소유로 붙는다: 켤 때 주인만 바꾸고 root가 아닌 계정으로 내려가 실행한다
CMD ["sh", "-c", "chown -R paperlens:paperlens /data && exec setpriv --reuid=paperlens --regid=paperlens --init-groups python -m paperlens --no-browser"]
