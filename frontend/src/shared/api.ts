// 서버 API. 상태를 바꾸는 요청에는 X-PaperLens 헤더를 붙인다(다른 사이트의 요청 차단용).
import { langHeaders, locale, t } from '../i18n'
import { DEMO_PAPER_LIMIT } from '../release'
import { handleSampleGet, handleSampleSend, handleSampleStream } from '../welcome/samplePaper'

const H = () => ({ 'X-PaperLens': '1', ...langHeaders() })

// 피드백 게시판의 관리자 키(FeedbackPage.tsx). 피드백 주소에만 싣는다
let adminKey = ''
export const setAdminKey = (key: string) => {
  adminKey = key
}
const headers = (url: string) => (adminKey && url.startsWith('/api/feedback/') ? { ...H(), 'X-Admin-Secret': adminKey } : H())

export class ApiError extends Error {
  status: number
  /** 서버가 붙인 오류 종류(화면이 글 대신 이것으로 판단한다). 'ai_setup' = AI 연결이 안 됨(키·로그인·설치) */
  code: string
  constructor(message: string, status: number, code = '') {
    super(message)
    this.status = status
    this.code = code
  }
}

/** 서버에 닿지 못하거나 받다가 끊기면(TypeError) 브라우저의 영어 글('Failed to fetch') 대신 화면 언어로.
 *  status는 없는 채로 둔다(marksave·note가 그것으로 '못 닿음'과 거절을 가려 다시 보낸다). 멈춘 것(AbortError)은 그대로 */
const offline = (e: any): never => {
  throw e?.name === 'TypeError' ? new Error(t('c.offline'), { cause: e }) : e
}
const request = (url: string, init: RequestInit) => fetch(url, init).catch(offline)

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = t('c.requestFailed')(res.status)
    let code = ''
    try {
      const j = await res.json()
      if (j?.error) msg = j.error
      if (typeof j?.code === 'string') code = j.code
      // 웹 체험판의 한도(서버 demo.py의 429): 어느 화면에서 났든 설치 안내 창을 띄운다(DemoCta.tsx의 DemoLimitModal). 부른 곳은 평소처럼 오류를 받는다.
      // 서버 글은 서버 언어라 방문자의 화면 언어로 kind별 글을 쓴다(모르는 kind면 서버 글).
      // shortcut: 논문 수는 빌드 값 DEMO_PAPER_LIMIT(서버 한도 limits.upload와 다르게 켜면 글의 숫자가 틀린다)
      if (code === 'demo_limit') {
        msg = t('dm.limit')(j.kind, DEMO_PAPER_LIMIT) ?? msg
        window.dispatchEvent(new CustomEvent('pl-demo-limit', { detail: { kind: j.kind, message: msg } }))
      }
    } catch {
      /* empty */
    }
    throw new ApiError(msg, res.status, code)
  }
  return res.json().catch(offline) as Promise<T>
}

export async function get<T = any>(url: string): Promise<T> {
  const sample = handleSampleGet(url)
  if (sample !== undefined) return sample as T
  return handle<T>(await request(url, { headers: headers(url) }))
}

/** keepalive: 창을 닫는 중에도 끝까지 보낸다(보내는 글이 64KB 아래일 때만 쓸 수 있다) */
export async function send<T = any>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', url: string, body?: unknown, keepalive = false): Promise<T> {
  const sample = handleSampleSend(method, url, body)
  if (sample !== undefined) return sample as T
  return handle<T>(
    await request(url, {
      method,
      headers: body !== undefined ? { ...headers(url), 'Content-Type': 'application/json' } : headers(url),
      body: body !== undefined ? JSON.stringify(body) : undefined,
      keepalive,
    }),
  )
}

/** POST 후 받은 파일(Blob) */
export async function sendForBlob(url: string, body: unknown): Promise<Blob> {
  const res = await request(url, { method: 'POST', headers: { ...H(), 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!res.ok) await handle(res)
  return res.blob().catch(offline)
}

export async function getBlob(url: string): Promise<Blob> {
  const res = await request(url, { headers: headers(url) })
  if (!res.ok) await handle(res)
  return res.blob().catch(offline)
}

/** 받은 파일을 내려받기 폴더로 저장한다 */
export function downloadBlob(blob: Blob, name: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 60000)
}

export async function upload<T = any>(url: string, file: File | FormData): Promise<T> {
  let fd = file
  if (fd instanceof File) {
    fd = new FormData()
    fd.append('file', file as File)
  }
  return handle<T>(await request(url, { method: 'POST', headers: headers(url), body: fd }))
}

/** POST 후 server-sent events를 읽는다. */
export async function stream(url: string, body: unknown, onEvent: (ev: any) => void, signal?: AbortSignal): Promise<void> {
  if (await handleSampleStream(url, body, onEvent, signal)) return
  const res = await request(url, {
    method: 'POST',
    headers: { ...H(), 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
  })
  if (!res.ok || !res.body) {
    await handle(res)
    return
  }
  const reader = res.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read().catch(offline)
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      for (const line of chunk.split('\n')) {
        if (line.startsWith('data: ')) {
          try {
            onEvent(JSON.parse(line.slice(6)))
          } catch {
            /* empty */
          }
        }
      }
    }
  }
}

export function cropUrl(pid: string, page: number, bb: number[], dpi = 160) {
  const [x0, y0, x1, y1] = bb.map((v) => Math.max(0, Math.min(1, v)).toFixed(4))
  return `/api/papers/${pid}/crop?page=${page}&x0=${x0}&y0=${y0}&x1=${x1}&y1=${y1}&dpi=${dpi}`
}

export function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

export function fmtDate(t: number) {
  const d = new Date(t * 1000)
  const now = new Date()
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  return d.toLocaleDateString(locale(), { year: 'numeric', month: 'short', day: 'numeric' })
}

export function fmtUsd(v: number) {
  if (!v) return '$0'
  if (v < 0.01) return `$${v.toFixed(4)}`
  return `$${v.toFixed(3)}`
}
