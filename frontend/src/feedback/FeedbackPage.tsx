// 웹의 피드백 페이지(/feedback, /en/feedback). 글 하나는 ?p=<번호>, 관리자는 #admin.
// 빌드 때 node에서도 그리므로 처음 그릴 때 window를 쓰지 않는다
import { useEffect, useState } from 'react'
import { t } from '../i18n'
import { get, setAdminKey } from '../shared/api'
import { ErrorBoundary } from '../shared/ErrorBoundary'
import { SiteChrome } from '../welcome/SiteChrome'
import { Board } from './Board'
import { shotInput } from './draft'
import { errorText } from './feedback'

const KEY = 'pl.fbAdmin' // 이 탭의 sessionStorage에만

const inUrl = () => /^[0-9a-f-]{36}$/.exec(new URLSearchParams(window.location.search).get('p') ?? '')?.[0] ?? null

function AdminDoor({ onIn, onCancel }: { onIn: () => void; onCancel: () => void }) {
  const [key, setKey] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const enter = async () => {
    setBusy(true)
    setErr('')
    setAdminKey(key.trim())
    try {
      // 헤더에 못 싣는 글자(한글 등)면 보내지 못하고 여기서 걸린다: 못 닿은 것이 아니라 틀린 키다
      if (!/^[\x21-\x7e]+$/.test(key.trim())) throw new Error()
      await get('/api/feedback/admin')
      sessionStorage.setItem(KEY, key.trim())
      onIn()
    } catch (e) {
      setAdminKey('')
      setErr(e instanceof Error && !e.message ? t('fb.admin.bad') : errorText(e))
      setBusy(false)
    }
  }
  return (
    <form
      className="fb-door"
      onSubmit={(e) => {
        e.preventDefault()
        void enter()
      }}
    >
      <label>
        <span>{t('fb.admin.key')}</span>
        <input type="password" autoComplete="off" autoFocus value={key} onChange={(e) => setKey(e.target.value)} />
      </label>
      <button type="submit" className="btn primary" disabled={busy || !key.trim()}>
        {t('fb.admin.enter')}
      </button>
      <button type="button" className="btn ghost" onClick={onCancel}>
        {t('fb.cancel')}
      </button>
      {err ? (
        <span className="error-text" role="alert">
          {err}
        </span>
      ) : null}
    </form>
  )
}

export function FeedbackPage() {
  const [openId, setOpenId] = useState<string | null>(null)
  const [admin, setAdmin] = useState<boolean | null>(null) // null이면 아직 주소와 저장된 키를 안 봤다
  const [door, setDoor] = useState(false)

  useEffect(() => {
    let key = ''
    try {
      key = sessionStorage.getItem(KEY) ?? ''
    } catch {
      /* 저장소를 못 쓰는 브라우저 */
    }
    setAdminKey(key)
    setAdmin(Boolean(key))
    const look = () => {
      setOpenId(inUrl())
      setDoor(window.location.hash === '#admin')
    }
    look()
    window.addEventListener('popstate', look) // 뒤로 가기, #이 바뀔 때도 온다
    return () => window.removeEventListener('popstate', look)
  }, [])

  /** 글을 열면 주소가 바뀌고 뒤로 가기가 목록으로 온다. 글에서 글로 옮길 때는 칸을 늘리지 않는다 */
  const open = (id: string | null) => {
    const url = window.location.pathname + (id ? `?p=${id}` : '')
    const pushed = window.history.state?.fb === 1
    if (id && !openId) window.history.pushState({ fb: 1 }, '', url)
    else if (!id && openId && pushed) return window.history.back()
    else window.history.replaceState(pushed ? { fb: 1 } : null, '', url)
    setOpenId(id)
  }
  const shut = () => {
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search)
    setDoor(false)
  }
  const leave = () => {
    sessionStorage.removeItem(KEY)
    setAdminKey('')
    setAdmin(false)
    shut()
  }

  return (
    <SiteChrome page="feedback" className="fb-page">
      <main className="fb fb-web">
        <h1>{t('fb.name')}</h1>
        <p className="fb-intro">{t('fb.intro')}</p>
        <noscript>
          <p className="fb-intro">{t('fb.noscript')}</p>
        </noscript>
        {admin ? (
          <div className="fb-in">
            <span>{t('fb.admin.in')}</span>
            <button type="button" className="btn small" onClick={leave}>
              {t('fb.admin.out')}
            </button>
          </div>
        ) : door ? (
          <AdminDoor
            onIn={() => {
              setAdmin(true)
              shut()
            }}
            onCancel={shut}
          />
        ) : null}
        {admin === null ? null : (
          <div className="fb-sheet" {...shotInput}>
            <ErrorBoundary onBack={() => open(null)} back={t('fb.toList')}>
              <Board app={false} admin={admin} openId={openId} onOpen={open} />
            </ErrorBoundary>
          </div>
        )}
      </main>
    </SiteChrome>
  )
}
