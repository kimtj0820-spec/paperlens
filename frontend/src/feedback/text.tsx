// 피드백 화면의 작은 조각: 날짜, 두 번 눌러 지우기, 웹으로 가는 링크
import { useState } from 'react'
import { getLang, locale, t } from '../i18n'
import { IconExternal } from '../shared/icons'
import { pageHref } from '../welcome/publicPages'

export function fmtIso(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  return d.toLocaleDateString(locale(), { year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric', month: 'short', day: 'numeric' })
}

/** 지우기. 한 번 더 묻는다 */
export function DeleteButton({ onYes }: { onYes: () => Promise<void> }) {
  const [ask, setAsk] = useState(false)
  const [busy, setBusy] = useState(false)
  if (!ask)
    return (
      <button type="button" className="btn small ghost" onClick={() => setAsk(true)}>
        {t('fb.delete')}
      </button>
    )
  return (
    <span className="fb-ask">
      <button type="button" className="btn small danger" autoFocus disabled={busy} onClick={() => (setBusy(true), void onYes().finally(() => (setBusy(false), setAsk(false))))}>
        {t('fb.deleteYes')}
      </button>
      <button type="button" className="btn small ghost" onClick={() => setAsk(false)}>
        {t('fb.cancel')}
      </button>
    </span>
  )
}

/** 앱에서 웹의 게시판으로. id가 있으면 그 글로(비공개 글은 웹에서 볼 수 없어 부르는 쪽이 이 링크를 두지 않는다) */
export const WebLink = ({ id }: { id?: string }) => (
  <a className="btn small ghost" href={pageHref('feedback', getLang(), id ? `?p=${id}` : '')} target="_blank" rel="noopener noreferrer">
    <IconExternal />
    {t('fb.goWeb')}
  </a>
)
