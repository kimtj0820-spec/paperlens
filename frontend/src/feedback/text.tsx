// 피드백 창의 글 도우미: 굵은 글·코드 조각, 날짜
import { locale } from '../i18n'

export const B = (s: string) => <b key={s}>{s}</b>
export const C = (s: string) => <code key={s}>{s}</code>

export function fmtIso(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString(locale(), { year: 'numeric', month: 'short', day: 'numeric' })
}
