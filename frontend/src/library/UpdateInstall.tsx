// '업데이트' 버튼과 진행. 서재의 새 버전 띠와 설정의 '지금 확인'이 함께 쓴다
import { useEffect, useState, useSyncExternalStore } from 'react'
import { get, send } from '../shared/api'
import { t } from '../i18n'
import type { InstallStatus } from '../shared/types'
import { installPercent, isBusy, needsReload } from './update'

const URL_ = '/api/update/install'

// 두 곳이 같은 진행을 본다(설정 창은 서재 띠 위에 뜬다)
let status: InstallStatus = { state: 'idle', done: 0, total: 0, error: null }
const subs = new Set<() => void>()
const subscribe = (f: () => void) => {
  subs.add(f)
  return () => void subs.delete(f)
}
const apply = (next: InstallStatus) => {
  if (needsReload(status, next)) location.reload()
  status = next
  subs.forEach((f) => f())
}
/** 묻는 사이에 상태가 바뀌었으면(버튼을 눌렀으면) 늦게 온 답은 버린다. 답이 없으면(앱이 꺼짐) 그대로 둔다 */
const ask = () => {
  const before = status
  return get<InstallStatus>(URL_).then(
    (s) => void (status === before && apply(s)),
    () => {},
  )
}

/** on: 이 화면에 버튼이 있는지. 보일 때 한 번 읽고, 받거나 설치하는 동안에는 1초마다 묻는다 */
export function useInstall(on: boolean) {
  const now = useSyncExternalStore(subscribe, () => status)
  const [sending, setSending] = useState(false)
  const busy = isBusy(now)
  useEffect(() => {
    if (on) ask()
  }, [on])
  useEffect(() => {
    if (!busy) return
    let timer: number
    let gone = false
    const tick = () => {
      timer = window.setTimeout(async () => {
        await ask()
        if (!gone) tick()
      }, 1000)
    }
    tick()
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [busy])
  const start = async () => {
    setSending(true)
    try {
      apply(await send<InstallStatus>('POST', URL_))
    } catch (e: any) {
      apply({ state: 'error', done: 0, total: 0, error: e.message })
    } finally {
      setSending(false)
    }
  }
  return { status: now, sending, start }
}

export function InstallControl({ install, url }: { install: ReturnType<typeof useInstall>; url: string }) {
  const { status: s, sending, start } = install
  return (
    <>
      {s.state === 'error' ? (
        <span className="error-text" role="alert">
          {s.error}
        </span>
      ) : null}
      {/* 화면 읽기 프로그램에는 단계만 알린다. 1초마다 바뀌는 퍼센트는 status 밖에 둔다 */}
      <span role="status">
        {s.state === 'downloading' ? t('lib.up.downloading') : s.state === 'installing' ? t('lib.up.installing') : ''}
      </span>
      {s.state === 'downloading' ? (
        <span role="progressbar" aria-label={t('lib.up.downloading')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={installPercent(s)}>
          {installPercent(s)}%
        </span>
      ) : null}
      {isBusy(s) ? (
        <span className="spinner" />
      ) : (
        <button type="button" className="btn small primary" disabled={sending} onClick={start}>
          {t('lib.up.install')}
        </button>
      )}
      {s.state === 'error' ? (
        <a className="btn small" href={url} target="_blank" rel="noopener noreferrer">
          {t('lib.up.self')}
        </a>
      ) : null}
    </>
  )
}
