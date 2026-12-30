// 설정 창의 탭들이 함께 쓰는 작은 부품: 한 줄(Row), 자세히, 결과, 확인, 글 쓰는 칸, 복사, 명령, 한도 막대
import { useEffect, useRef, useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { locale, t } from '../i18n'
import { copyText } from '../shared/clipboard'
import { IconAlert, IconCheck, IconClock, IconCopy, IconDown } from '../shared/icons'
import type { RateLimit, RateWindow } from '../shared/types'

/** 글 속 굵은 조각(사전의 b 인자로 넘긴다) */
export const B = (s: string) => <strong key={s}>{s}</strong>

export function CopyBtn({ text, label = t('c.copy') }: { text: string; label?: string }) {
  const [done, setDone] = useState<boolean | null>(null) // 방금 누른 결과: true 복사됨, false 실패
  return (
    <button
      type="button"
      className="btn small"
      onClick={() =>
        copyText(text).then((ok) => {
          setDone(ok)
          setTimeout(() => setDone(null), ok ? 1500 : 3000)
        })
      }
    >
      {done ? <IconCheck /> : done === false ? <IconAlert /> : <IconCopy />}
      {done ? t('set.copied') : done === false ? t('rd.copyFailed') : label}
    </button>
  )
}
/** 붙여 넣을 명령 한 줄과 복사 단추 */
export function Cmd({ text }: { text: string }) {
  return (
    <div className="st-cmd">
      <code>{text}</code>
      <CopyBtn text={text} />
    </div>
  )
}

/** 한 줄 = 왼쪽 이름과 설명, 오른쪽 조절 칸. after는 줄 아래 전체 폭(확인 칸, 결과) */
export function Row({ label, desc, ctl, after, cls, lid }: { label: ReactNode; desc?: ReactNode; ctl?: ReactNode; after?: ReactNode; cls?: string; lid?: string }) {
  return (
    <div className={'st-row' + (cls ? ' ' + cls : '')}>
      <div className="st-txt">
        <div className="st-label" id={lid}>
          {label}
        </div>
        {desc ? <div className="st-desc">{desc}</div> : null}
      </div>
      {ctl ? <div className="st-ctl">{ctl}</div> : null}
      {after}
    </div>
  )
}

/** 한 줄 요약 뒤의 '자세히'(누르면 아래에 전체 글) */
export function More({ open, set, id, label = t('set.more') }:{ open: boolean; set: (v: boolean) => void; id: string; label?: string }) {
  return (
    <button type="button" className="st-more-btn" aria-expanded={open} aria-controls={id} onClick={() => set(!open)}>
      {label}
      <IconDown />
    </button>
  )
}

export type Res = { kind: 'ok' | 'err' | 'info' | 'warn'; text: ReactNode }
export function Result({ r }: { r: Res | null }) {
  if (!r) return null
  return (
    <p className={'st-result ' + r.kind} role="status">
      {r.kind === 'ok' ? <IconCheck /> : r.kind === 'info' ? <IconClock /> : <IconAlert />}
      <span>{r.text}</span>
    </p>
  )
}

/** 읽지 못했을 때: 까닭과 '다시 읽기' */
export function ReadFailed({ text, onRetry }: { text: string; onRetry: () => void }) {
  return (
    <>
      <Result r={{ kind: 'err', text }} />
      <p className="st-foot">
        <button type="button" className="btn small" onClick={onRetry}>
          {t('set.reread')}
        </button>
      </p>
    </>
  )
}

/** 위험한 일·한꺼번에 바꾸는 일의 확인: 그 자리 아래에 펼친다(calm은 빨갛지 않은 것). 열리면 '취소'에 초점, Esc는 이것만 닫는다 */
export function Confirm({ msg, yes, onYes, onNo, calm, busy, children }: { msg: ReactNode; yes: string; onYes: () => void; onNo: () => void; calm?: boolean; busy?: boolean; children?: ReactNode }) {
  const no = useRef<HTMLButtonElement>(null)
  useEffect(() => no.current?.focus(), [])
  return (
    <div
      className={'st-confirm' + (calm ? ' calm' : '')}
      role="alertdialog"
      aria-label={t('c.ok')}
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return
        e.stopPropagation()
        onNo()
      }}
    >
      <span className="msg">
        {msg}
        {children}
      </span>
      <span className="acts">
        <button type="button" ref={no} className="btn small" onClick={onNo}>
          {t('c.cancel')}
        </button>
        <button type="button" className={'btn small ' + (calm ? 'primary' : 'fill-danger')} disabled={busy} onClick={onYes}>
          {busy ? <span className="spinner" aria-hidden="true" /> : null}
          {yes}
        </button>
      </span>
    </div>
  )
}

/** 글을 쓰는 칸: 칸을 떠나거나 Enter를 누를 때 저장한다(바뀐 때만). onSave가 돌려준 글(다듬은 값)을 칸에 남긴다 */
export function Field({ value, onSave, ...rest }: { value: string; onSave: (v: string) => string | void } & Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'>) {
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  const commit = () => {
    if (v === value) return
    const out = onSave(v)
    if (typeof out === 'string') setV(out)
  }
  return <input {...rest} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()} />
}

export function fmtWhen(ts?: number | null) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const hm = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit', hour12: false })
  if (d.toDateString() === new Date().toDateString()) return hm
  return t('set.dateTime')(d, hm)
}

/** Claude Code가 마지막으로 알려 준 구독 한도 사용률(5시간·주간). flat: 사용량 탭(위 선 없이) */
export function Meters({ rl, flat }: { rl: RateLimit; flat?: boolean }) {
  const one = (label: string, w: RateWindow) => {
    if (!w || w.utilization == null) return null
    const p = Math.max(0, Math.min(100, Math.round(w.utilization * 100)))
    return (
      <div className="st-meter">
        <b>{label}</b>
        <div className="st-bar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={p} aria-label={t('set.meter.aria')(label)}>
          <i style={{ width: `${p}%` }} className={p >= 90 ? 'hi' : p >= 70 ? 'mid' : ''} />
        </div>
        <span className="pct">{p}%</span>
        <span className="when">{w.resetsAt ? t('set.meter.resets')(fmtWhen(w.resetsAt)) : ''}</span>
      </div>
    )
  }
  if (!rl.fiveHour && !rl.sevenDay) return null
  return (
    <div className={'st-meters' + (flat ? ' flat' : '')}>
      {one(t('set.meter.fiveHour'), rl.fiveHour)}
      {one(t('set.meter.weekly'), rl.sevenDay)}
      <div className={'st-meter-note' + (rl.usingOverage ? ' err' : '')}>
        {t('set.meter.checked')(fmtWhen(rl.checkedAt))}{' '}
        {rl.usingOverage ? t('set.meter.overage') : rl.overageOff ? t('set.meter.overageOff') : ''}
      </div>
    </div>
  )
}

export const spin = (label: string) => (
  <>
    <span className="spinner" aria-hidden="true" />
    {label}
  </>
)
