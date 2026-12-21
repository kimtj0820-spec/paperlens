import { useEffect, useRef, useState, type InputHTMLAttributes, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { fmtBytes, fmtUsd, get, send } from './api'
import { locale, t } from './i18n'
import { LanguageSelector, OutputLanguageSelector } from './LanguageSelector'
import { IconAlert, IconBack, IconCheck, IconChevR, IconClock, IconClose, IconContrast, IconCopy, IconDown, IconGauge, IconKeyboard, IconPlug, IconShield, IconSliders } from './icons'
import { LINK_PREVIEW_PREF } from './linkpreview'
import { IS_WEB } from './release'
import { keyOf, resetScKeys, SC_ACTIONS, SC_GROUPS, SC_RESERVED, scCustom, scGroupLabel, scKey, setScCustom, setScKey, type ScAction, type ScGroup } from './shortcuts'
import { getThemePref, pref as readPref, setPref as savePref, setThemePref, type ThemePref } from './theme'
import type { Engine, RateLimit, RateWindow, Settings as SettingsData, SettingsView } from './types'

// 설정: 지금 화면(서재·읽기) 위에 뜨는 창(설정 시안 S2). 왼쪽 탭 목록, 오른쪽 고른 탭 하나. 휴대폰은 탭 목록 → 탭 화면.
// 주소 #/settings/<탭>(App.tsx가 연다). 고친 값은 바로 저장하고 머리에 '저장됨'을 잠깐 보인다.

/** tab: 주소의 탭(''이면 넓은 화면은 마지막 탭, 휴대폰은 탭 목록). onTab은 주소만 바꾼다(기록을 쌓지 않음) */
type Props = { tab: string; view: SettingsView | null; onChange: (v: SettingsView) => void; onTab: (tab: string) => void; onClose: () => void; onWiped: () => void }

/** 탭 이름·설명·머리글은 set.tab.<id>.name/desc/lede(그릴 때 화면 언어로 읽는다) */
const ALL_TABS = [
  { id: 'ai', Icon: IconPlug },
  { id: 'model', Icon: IconSliders },
  { id: 'screen', Icon: IconContrast },
  { id: 'keys', Icon: IconKeyboard },
  { id: 'usage', Icon: IconGauge },
  { id: 'data', Icon: IconShield },
] as const
type TabId = (typeof ALL_TABS)[number]['id']
// 웹 체험판: AI·모델·사용량·데이터는 서버의 것이라 보이지 않는다(그 API도 막혀 있다)
const TABS = IS_WEB ? ALL_TABS.filter((x) => x.id === 'screen' || x.id === 'keys') : ALL_TABS
const tabName = (id: TabId) => t(`set.tab.${id}.name`)
const tabDesc = (id: TabId) => t(`set.tab.${id}.desc`)
const tabLede = (id: TabId) => t(`set.tab.${id}.lede`)
export const SETTINGS_TABS: string[] = TABS.map((x) => x.id)
const TAB_PREF = 'pl-settings-tab' // 마지막으로 본 탭(이 창에서만, sessionStorage)
const PHONE = '(max-width: 700px)'

/** 모델을 고르는 작업(이름은 set.task.<key>, 설명은 set.taskHint.<key>) */
const TASKS = ['translate', 'summary', 'qa'] as const
/** 사용량 표의 작업 차례(이름은 set.task.<key>). 폴더 제안·핵심 방법 이름은 늘 haiku, 밑줄 짝 찾기는 늘 sonnet, 여러 논문 대화는 질문 모델.
 *  용어집은 2026-11-08에 뺀 기능이지만 그 전의 사용량 기록에 남아 있다 */
const TASK_ORDER = ['translate', 'summary', 'qa', 'chat', 'folder', 'method', 'pair', 'glossary'] as const
type TaskName = (typeof TASK_ORDER)[number]
const taskName = (k: TaskName) => t(`set.task.${k}`)
const efforts = () => [
  ['', t('set.effort.default')],
  ['low', t('set.effort.low')],
  ['medium', 'medium'],
  ['high', 'high'],
  ['xhigh', 'xhigh'],
  ['max', t('set.effort.max')],
]
const INSTALL_CMD = 'irm https://claude.ai/install.ps1 | iex'
// 공식 설치 프로그램은 PATH를 바꾸지 않으므로 'claude'만 치면 "인식되지 않습니다"가 날 수 있다.
// PowerShell에서 전체 경로로 실행하는 명령을 보여 준다. 위치를 아직 모르면 두 위치 중 있는 쪽을 찾아 실행한다
// (다른 프로그램이 HOME 환경변수를 바꿔 둔 PC에서는 공식 설치 프로그램이 USERPROFILE 대신 HOME 아래에 설치한다).
const psCmd = (exe: string | null | undefined, args: string) =>
  exe
    ? `& "${exe}" ${args}`
    : `$c = @("$env:USERPROFILE\\.local\\bin\\claude.exe", "$env:HOME\\.local\\bin\\claude.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1; & $c ${args}`
// 맥: 터미널에 붙여 넣는 명령(공식 설치 위치는 ~/.local/bin)
const INSTALL_CMD_MAC = 'curl -fsSL https://claude.ai/install.sh | bash'
const shCmd = (exe: string | null | undefined, args: string) => `${exe ? `'${exe.replace(/'/g, `'\\''`)}'` : '~/.local/bin/claude'} ${args}`

// ---------- 작은 도우미 ----------
/** 글 속 굵은 조각(사전의 b 인자로 넘긴다) */
const B = (s: string) => <strong key={s}>{s}</strong>

function CopyBtn({ text, label = t('c.copy') }: { text: string; label?: string }) {
  const [done, setDone] = useState(false)
  return (
    <button
      type="button"
      className="btn small"
      onClick={() =>
        navigator.clipboard?.writeText(text).then(() => {
          setDone(true)
          setTimeout(() => setDone(false), 1500)
        })
      }
    >
      {done ? <IconCheck /> : <IconCopy />}
      {done ? t('set.copied') : label}
    </button>
  )
}
/** 붙여 넣을 명령 한 줄과 복사 단추 */
function Cmd({ text }: { text: string }) {
  return (
    <div className="st-cmd">
      <code>{text}</code>
      <CopyBtn text={text} />
    </div>
  )
}

/** 한 줄 = 왼쪽 이름과 설명, 오른쪽 조절 칸. after는 줄 아래 전체 폭(확인 칸, 결과) */
function Row({ label, desc, ctl, after, cls, lid }: { label: ReactNode; desc?: ReactNode; ctl?: ReactNode; after?: ReactNode; cls?: string; lid?: string }) {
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
function More({ open, set, id, label = t('set.more') }:{ open: boolean; set: (v: boolean) => void; id: string; label?: string }) {
  return (
    <button type="button" className="st-more-btn" aria-expanded={open} aria-controls={id} onClick={() => set(!open)}>
      {label}
      <IconDown />
    </button>
  )
}

type Res = { kind: 'ok' | 'err' | 'info' | 'warn'; text: ReactNode }
function Result({ r }: { r: Res | null }) {
  if (!r) return null
  return (
    <p className={'st-result ' + r.kind} role="status">
      {r.kind === 'ok' ? <IconCheck /> : r.kind === 'info' ? <IconClock /> : <IconAlert />}
      <span>{r.text}</span>
    </p>
  )
}

/** 위험한 일·한꺼번에 바꾸는 일의 확인: 그 자리 아래에 펼친다(calm은 빨갛지 않은 것). 열리면 '취소'에 초점, Esc는 이것만 닫는다 */
function Confirm({ msg, yes, onYes, onNo, calm, busy, children }: { msg: ReactNode; yes: string; onYes: () => void; onNo: () => void; calm?: boolean; busy?: boolean; children?: ReactNode }) {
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
function Field({ value, onSave, ...rest }: { value: string; onSave: (v: string) => string | void } & Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'>) {
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  const commit = () => {
    if (v === value) return
    const out = onSave(v)
    if (typeof out === 'string') setV(out)
  }
  return <input {...rest} value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()} />
}

function fmtWhen(ts?: number | null) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const hm = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit', hour12: false })
  if (d.toDateString() === new Date().toDateString()) return hm
  return t('set.dateTime')(d, hm)
}

/** Claude Code가 마지막으로 알려 준 구독 한도 사용률(5시간·주간). flat: 사용량 탭(위 선 없이) */
function Meters({ rl, flat }: { rl: RateLimit; flat?: boolean }) {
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

/** 설정 조각 합치기(서버 config._merge처럼 models·effort 같은 묶음은 그 안의 값만 바꾼다) */
type Patch = { engine?: Engine; claudeCode?: { path: string }; models?: Record<string, string>; effort?: Record<string, string>; translation?: Partial<SettingsData["translation"]>; outputLanguage?: string }
function merge<T extends object>(a: T, b: Patch): T {
  const out: Record<string, any> = { ...a }
  for (const [k, v] of Object.entries(b)) out[k] = v && typeof v === 'object' && out[k] && typeof out[k] === 'object' ? { ...out[k], ...v } : v
  return out as T
}

/** 머리의 '저장 중… → ✓ 저장됨'(되돌리기는 한꺼번에 바꾼 것에만) */
type Note = { text: string; busy?: boolean; err?: boolean; undo?: () => void; hide?: boolean }
/** 탭들이 같이 쓰는 것 */
type Ctx = {
  view: SettingsView
  draft: SettingsData
  /** 서버 설정 저장(바로). 이어서 바꾼 것은 모아 차례로 보낸다 */
  save: (patch: Patch, opt?: { undo?: () => void; done?: string }) => void
  notify: (n: Note | null) => void
  reload: (refresh?: boolean) => Promise<SettingsView>
  onTab: (tab: string) => void
  /** 모든 데이터를 지운 뒤(뒤의 서재를 새로 읽게) */
  onWiped: () => void
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

function useNarrow() {
  const [n, setN] = useState(() => matchMedia(PHONE).matches)
  useEffect(() => {
    const m = matchMedia(PHONE)
    const on = () => setN(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return n
}
function lastTab() {
  try {
    const t = sessionStorage.getItem(TAB_PREF)
    return t && SETTINGS_TABS.includes(t) ? t : SETTINGS_TABS[0]
  } catch {
    return SETTINGS_TABS[0]
  }
}

const spin = (label: string) => (
  <>
    <span className="spinner" aria-hidden="true" />
    {label}
  </>
)

// ---------- 창 ----------
export function Settings({ tab, view, onChange, onTab, onClose, onWiped }: Props) {
  const narrow = useNarrow()
  const cur = SETTINGS_TABS.includes(tab) ? tab : narrow ? '' : lastTab()
  const info = TABS.find((x) => x.id === cur)
  const [draft, setDraft] = useState(view?.settings || null)
  const [note, setNote] = useState<Note | null>(null)
  const noteTimer = useRef(0)
  const pending = useRef<Patch | null>(null)
  const saving = useRef(false)
  const saveSeq = useRef(0) // 저장할 때마다 1씩: 그 사이에 받은 설정 읽기 답은 낡은 것
  const viewRef = useRef(view)
  viewRef.current = view
  const saveOpt = useRef<{ undo?: () => void; done?: string }>({})
  const dlg = useRef<HTMLDivElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const title = useRef<HTMLHeadingElement>(null)
  const prevTab = useRef<string | null>(null)
  const closeRef = useRef(() => {})

  // 저장하는 동안 받은 설정으로는 덮지 않는다(화면에서 먼저 바꾼 값이 잠깐 되돌아가 보이지 않게)
  useEffect(() => {
    if (view && !saving.current) setDraft(view.settings)
  }, [view])

  const reload = async (refresh = false) => {
    const seq = saveSeq.current
    const busy = saving.current
    const v = await get<SettingsView>('/api/settings' + (refresh ? '?refresh=true' : ''))
    // 읽는 동안 저장이 있었으면 이 답의 설정은 낡았다: 설정은 지금 것을 두고 상태(로그인·한도 등)만 받는다
    const now = viewRef.current
    if ((busy || seq !== saveSeq.current) && now) {
      const out = { ...v, settings: now.settings, engineStatus: v.engineStatus?.engine === now.settings.engine ? v.engineStatus : now.engineStatus }
      onChange(out)
      return out
    }
    onChange(v)
    return v
  }
  const notify = (n: Note | null) => {
    window.clearTimeout(noteTimer.current)
    setNote(n)
    if (n && !n.busy) noteTimer.current = window.setTimeout(() => setNote({ text: n.text, err: n.err, hide: true }), n.undo ? 6000 : n.err ? 5000 : 2200)
  }
  const save: Ctx['save'] = (patch, opt = {}) => {
    saveSeq.current++
    pending.current = merge(pending.current || {}, patch)
    saveOpt.current = opt
    setDraft((d) => (d ? merge(d, patch) : d))
    notify({ text: t('c.saving'), busy: true })
    if (saving.current) return
    saving.current = true
    void (async () => {
      let v: SettingsView | null = null
      try {
        // 서버는 받은 칸만 합쳐 저장한다. 앞의 저장이 끝난 뒤에, 그동안 바꾼 것을 모아 한 번에 보낸다.
        // shortcut: PUT의 답은 Claude Code 상태를 매번 다시 확인해 조금 걸린다(0.25초쯤, 서버는 그대로 둠). 그동안 바꾼 것은 모아 보내니 겹치지 않는다
        while (pending.current) {
          const p = pending.current
          pending.current = null
          v = await send<SettingsView>('PUT', '/api/settings', p)
        }
        saving.current = false
        if (v) onChange(v)
        notify({ text: saveOpt.current.done || t('c.saved'), undo: saveOpt.current.undo })
      } catch (e: any) {
        pending.current = null
        saving.current = false
        notify({ text: t('set.saveFailed')(e.message), err: true })
        reload().catch(() => {})
      }
    })()
  }
  /** 창 안에서 초점을 받을 수 있고 보이는 것(휴대폰용 단추 등 숨긴 것은 뺀다) */
  const shown = () => [...(dlg.current?.querySelectorAll<HTMLElement>(FOCUSABLE) || [])].filter((el) => el.offsetParent !== null)
  const close = () => {
    ;(document.activeElement as HTMLElement | null)?.blur?.() // 고치던 칸(묶음 크기 등)은 칸을 떠나며 저장된다
    onClose()
  }
  closeRef.current = close

  // 열 때: 뒤 화면은 inert(누르기·초점 막기, 읽기 화면은 그대로 살아 있다), 제목, 최신 상태(로그인, 구독 사용량).
  // 창 밖(body)에 초점이 있을 때 누른 키도 여기서 받는다. 닫을 때 창을 연 단추로 초점을 돌려준다
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    const root = document.getElementById('root')
    if (root) root.inert = true
    const title0 = document.title
    document.title = t('set.docTitle')
    reload().catch(() => {})
    const outside = (e: KeyboardEvent) => {
      if (dlg.current?.contains(e.target as Node)) return
      e.stopPropagation() // 뒤 화면의 단축키·Esc가 돌지 않게(단축키 바꾸기는 window에서 먼저 가로챈다)
      if (e.key === 'Escape') closeRef.current()
      else if (e.key === 'Tab') {
        e.preventDefault()
        shown()[0]?.focus()
      }
    }
    document.addEventListener('keydown', outside, true)
    return () => {
      document.removeEventListener('keydown', outside, true)
      window.clearTimeout(noteTimer.current)
      if (root) root.inert = false
      document.title = title0
      if (opener?.isConnected) opener.focus({ preventScroll: true })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 초점: 처음 열 때는 고른 탭(휴대폰 목록이면 첫 탭)에, 휴대폰에서 탭으로 들어가면 제목에, 목록으로 돌아오면 보던 탭에
  useEffect(() => {
    const nav = (id: string | null) => (id ? dlg.current?.querySelector<HTMLElement>(`[data-nav="${id}"]`) : null)
    const prev = prevTab.current
    if (prev === null) (narrow && cur ? title.current : nav(cur) || nav('ai'))?.focus({ preventScroll: true })
    else if (narrow && cur && !prev) title.current?.focus({ preventScroll: true })
    else if (!cur && prev) nav(prev)?.focus({ preventScroll: true })
    prevTab.current = cur
    if (!cur) return
    if (body.current) body.current.scrollTop = 0
    try {
      sessionStorage.setItem(TAB_PREF, cur)
    } catch {
      /* empty */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cur])

  const onKey = (e: ReactKeyboardEvent) => {
    e.stopPropagation() // 뒤의 서재·읽기 화면 단축키가 돌지 않게
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'Tab') {
      // 창 안에서만 돈다
      const f = shown()
      if (!f.length) return
      const a = document.activeElement
      if (e.shiftKey && (a === f[0] || a === dlg.current)) {
        e.preventDefault()
        f[f.length - 1].focus()
      } else if (!e.shiftKey && a === f[f.length - 1]) {
        e.preventDefault()
        f[0].focus()
      }
    }
  }

  const ctx: Ctx | null = view && draft ? { view, draft, save, notify, reload, onTab, onWiped } : null
  const Tab = cur ? TAB_VIEWS[cur] : null
  const mac = view?.platform === 'Darwin'
  return createPortal(
    <>
      <div className="dlg-scrim" onClick={close} />
      <div ref={dlg} className={'dlg' + (cur ? '' : ' at-list')} role="dialog" aria-modal="true" aria-labelledby="dlg-h" tabIndex={-1} onKeyDown={onKey}>
        <aside className="dlg-side">
          <div className="dlg-side-top">
            <h2 id="dlg-h">{t('c.settings')}</h2>
            <button type="button" className="icon-btn dlg-x dlg-x-list" onClick={close} aria-label={t('set.closeAria')} title={t('set.closeTitle')}>
              <IconClose />
            </button>
          </div>
          <nav className="st-nav" aria-label={t('set.tabsAria')}>
            {TABS.map((x) => (
              <button
                key={x.id}
                type="button"
                data-nav={x.id}
                className={'nav-item' + (x.id === cur ? ' on' : '')}
                aria-current={x.id === cur ? 'page' : undefined}
                onClick={() => onTab(x.id)}
              >
                <x.Icon />
                <span className="nm">
                  <span className="nm-t">{tabName(x.id)}</span>
                  <span className="nm-d">{x.id === 'data' && mac ? t('set.tab.data.descMac') : tabDesc(x.id)}</span>
                </span>
                {x.id === 'ai' && view && !view.engineStatus?.ready ? <span className="nav-dot" role="img" aria-label={t('set.notConnected')} /> : null}
                <IconChevR className="nav-chev" />
              </button>
            ))}
          </nav>
        </aside>
        <section className="dlg-main" aria-labelledby="dlg-title">
          <header className="dlg-top">
            <button type="button" className="icon-btn dlg-up" onClick={() => onTab('')} aria-label={t('set.backToList')}>
              <IconBack />
            </button>
            <h3 id="dlg-title" ref={title} tabIndex={-1}>
              {info ? tabName(info.id) : null}
            </h3>
            <div className={'st-saved' + (note && !note.hide ? ' show' : '') + (note?.err ? ' err' : '')} role="status" aria-live="polite">
              {note?.busy ? (
                spin(t('c.saving'))
              ) : note ? (
                <>
                  {note.err ? <IconAlert /> : <IconCheck />}
                  <span>{note.text}</span>
                  {note.undo ? (
                    <button
                      type="button"
                      className="st-undo"
                      onClick={() => {
                        const u = note.undo!
                        notify(null)
                        u()
                      }}
                    >
                      {t('c.undo')}
                    </button>
                  ) : null}
                </>
              ) : null}
            </div>
            <button type="button" className="icon-btn dlg-x" onClick={close} aria-label={t('set.closeAria')} title={t('set.closeTitle')}>
              <IconClose />
            </button>
          </header>
          <div className="dlg-body" ref={body}>
            <div className="st-body">
              {!Tab || !info ? null : !ctx ? (
                <p className="st-lede">{t('c.loading')}</p>
              ) : (
                <>
                  <p className="st-lede">{tabLede(info.id)}</p>
                  <Tab c={ctx} />
                </>
              )}
            </div>
          </div>
        </section>
      </div>
    </>,
    document.body,
  )
}

// ---------- 탭: AI 연결 ----------
function AiTab({ c }: { c: Ctx }) {
  const { view, draft, save } = c
  const engine = (draft.engine || 'claude_code') as Engine
  const st = view.engineStatus
  const cc = st?.engine === 'claude_code' ? st.claudeCode : undefined
  const k = view.key
  // PaperLens가 도는 컴퓨터가 맥이면 설치·로그인 안내를 터미널 기준으로
  const mac = view.platform === 'Darwin'
  const shell = mac ? t('set.ai.terminal') : 'PowerShell'
  const cmd = mac ? shCmd : psCmd
  const [busy, setBusy] = useState<'' | 'recheck' | 'test' | 'key'>('')
  const [result, setResult] = useState<Res | null>(null)
  const [more, setMore] = useState(false)
  const [key, setKey] = useState('')
  const [keyMsg, setKeyMsg] = useState<Res | null>(null)
  const [askDel, setAskDel] = useState(false)
  const delBtn = useRef<HTMLButtonElement>(null)

  const switchEngine = (eng: Engine) => {
    if (eng === engine) return
    // 연결 방식을 바꾸면 모델·effort는 그 방식의 기본값으로(예전과 같다. 방식마다 따로 기억하지 않는다)
    const d = view.engineDefaults[eng]
    setResult(null)
    setKeyMsg(null)
    setAskDel(false)
    save({ engine: eng, models: { ...d.models }, effort: { ...d.effort } })
  }
  const recheck = async () => {
    setBusy('recheck')
    setResult(null)
    try {
      const was = !!st?.ready
      const v = await c.reload(true)
      setResult(
        v.engineStatus?.ready && !was ? { kind: 'ok', text: t('set.ai.connectedNow') } : { kind: 'info', text: t('set.ai.rechecked')(fmtWhen(Date.now() / 1000)) },
      )
    } catch (e: any) {
      setResult({ kind: 'err', text: e.message })
    } finally {
      setBusy('')
    }
  }
  const test = async () => {
    setBusy('test')
    setResult(null)
    try {
      const r = await send<{ ok: boolean; detail: string; ms: number }>('POST', '/api/engine/test')
      setResult({ kind: r.ok ? 'ok' : 'err', text: t('set.ai.testResult')(r.ok, r.detail, (r.ms / 1000).toFixed(1)) })
      if (r.ok) await c.reload() // 한도 사용률 갱신
    } catch (e: any) {
      setResult({ kind: 'err', text: e.message })
    } finally {
      setBusy('')
    }
  }
  const saveKey = async () => {
    if (!key) return
    setBusy('key')
    setKeyMsg(null)
    try {
      const r = await send<{ key: SettingsView['key']; test: { ok: boolean; error?: string; models?: unknown[] } }>('POST', '/api/settings/api-key', { key })
      setKey('')
      setKeyMsg(
        r.test.ok
          ? { kind: 'ok', text: t('set.ai.keyOk')(r.test.models?.length || 0) }
          : { kind: 'err', text: t('set.ai.keyFail')(r.test.error) },
      )
      await c.reload()
    } catch (e: any) {
      setKeyMsg({ kind: 'err', text: e.message })
    } finally {
      setBusy('')
    }
  }
  const deleteKey = async () => {
    setAskDel(false)
    try {
      await send('DELETE', '/api/settings/api-key')
      await c.reload()
      setKeyMsg({ kind: 'ok', text: t('set.ai.keyDeleted') })
    } catch (e: any) {
      setKeyMsg({ kind: 'err', text: e.message })
    }
  }

  const recheckBtn = (
    <button type="button" className="btn small" onClick={recheck} disabled={!!busy}>
      {busy === 'recheck' ? spin(t('set.checking')) : t('set.recheck')}
    </button>
  )
  const testBtn = (
    <button type="button" className="btn small" onClick={test} disabled={!!busy} title={t('set.ai.testTitle')}>
      {busy === 'test' ? spin(t('set.ai.testing')) : t('set.ai.test')}
    </button>
  )
  const hero = (dot: string, title: string, sub: ReactNode, acts: ReactNode, rest?: ReactNode) => (
    <div className="st-hero">
      <div className="st-hero-head">
        <span className={'st-dot ' + dot} aria-hidden="true" />
        <div className="st-hero-title">{title}</div>
        {acts ? <div className="st-hero-acts">{acts}</div> : null}
        <div className="st-hero-sub">{sub}</div>
      </div>
      {rest}
    </div>
  )

  let status: ReactNode
  if (engine === 'api') {
    status = hero(
      k.configured ? '' : 'warn',
      k.configured ? t('set.ai.apiOn') : t('set.ai.apiNone'),
      k.configured
        ? k.source === 'env'
          ? t('set.ai.keyEnv')(String(k.envName))
          : k.storage === 'dpapi'
            ? t('set.ai.keyDpapi')
            : t('set.ai.keyStored')
        : t('set.ai.keyNeeded'),
      k.configured && st?.engine === 'api' ? testBtn : null,
      <Result r={result} />,
    )
  } else if (!cc) {
    status = hero('warn', t('set.ai.checkingTitle'), t('set.ai.checkingSub'), null)
  } else {
    const ver = cc.version?.replace(/\s*\(Claude Code\)\s*$/i, '') || ''
    const notes = (
      <>
        {cc.envApiKeyIgnored ? (
          <Result r={{ kind: 'warn', text: t('set.ai.envKeyIgnored') }} />
        ) : null}
        {cc.error ? <Result r={{ kind: 'err', text: cc.error }} /> : null}
        <Result r={result} />
      </>
    )
    const easy = cc.loggedIn ? null : (
      <p className="st-easy">
        <strong>{t('set.ai.easyLabel')}</strong> {mac ? t('set.ai.easyMac')(<code key="c">start.command</code>) : t('set.ai.easyWin')(<code key="c">start.bat</code>)}
      </p>
    )
    const login = (
      <li>
        <div>
          {!cc.installed ? t('set.ai.loginAfterInstall')(shell) : t('set.ai.login')(shell)}
          <Cmd text={cmd(cc.path, 'auth login')} />
          <div className="st-desc">{t('set.ai.pathHint')(<code key="c">claude auth login</code>, mac)}</div>
        </div>
      </li>
    )
    const last = (
      <li>
        <div>{t('set.ai.lastStep')(B)}</div>
      </li>
    )
    if (cc.installed && cc.subscription) {
      const plan = cc.subscriptionType ? t('set.ai.plan')(`${cc.subscriptionType[0].toUpperCase()}${cc.subscriptionType.slice(1)}`) : t('set.ai.planGeneric')
      status = hero(
        '',
        t('set.ai.ccOn'),
        t('set.ai.loggedInAs')(ver, plan),
        <>
          {testBtn}
          {recheckBtn}
        </>,
        <>
          {notes}
          {st?.rateLimit ? <Meters rl={st.rateLimit} /> : null}
        </>,
      )
    } else if (!cc.installed) {
      status = hero(
        'bad',
        t('set.ai.notInstalled'),
        t('set.ai.notInstalledSub'),
        recheckBtn,
        <>
          {notes}
          {easy}
          <ol className="st-steps">
            <li>
              <div>
                {mac ? t('set.ai.installMac')(B) : t('set.ai.installWin')(B)}
                <Cmd text={mac ? INSTALL_CMD_MAC : INSTALL_CMD} />
              </div>
            </li>
            {login}
            {last}
          </ol>
        </>,
      )
    } else if (!cc.loggedIn) {
      status = hero(
        'bad',
        t('set.ai.notLoggedIn'),
        t('set.ai.notLoggedInSub')(ver),
        recheckBtn,
        <>
          {notes}
          {easy}
          <ol className="st-steps">
            {login}
            {last}
          </ol>
        </>,
      )
    } else {
      status = hero(
        'warn',
        t('set.ai.wrongAuth'),
        t('set.ai.wrongAuthSub')(cc.authMethod || undefined),
        recheckBtn,
        <>
          {notes}
          <ol className="st-steps">
            <li>
              <div>
                {t('set.ai.logoutFirst')(shell)}
                <Cmd text={cmd(cc.path, 'auth logout')} />
              </div>
            </li>
            {login}
            {last}
          </ol>
        </>,
      )
    }
  }

  const opts: [Engine, string, string][] = [
    ['claude_code', t('set.ai.optCc'), t('set.ai.optCcSub')],
    ['api', t('set.ai.optApi'), t('set.ai.optApiSub')],
  ]
  return (
    <>
      <section className="st-sec" aria-labelledby="h-engine">
        <h2 className="st-h" id="h-engine">
          {t('set.ai.method')}
        </h2>
        <div className="st-opts" role="radiogroup" aria-labelledby="h-engine">
          {opts.map(([v, name, s]) => (
            <label key={v} className={'st-opt' + (engine === v ? ' on' : '')}>
              <input type="radio" name="st-engine" checked={engine === v} onChange={() => switchEngine(v)} />
              <span className="st-opt-text">
                <b>{name}</b>
                <span>{s}</span>
              </span>
            </label>
          ))}
        </div>
      </section>
      <section className="st-sec" aria-labelledby="h-status">
        <h2 className="st-h" id="h-status">
          {t('set.ai.status')}
        </h2>
        {status}
        {engine === 'claude_code' ? (
          <>
            <p className="st-foot">
              {t('set.ai.foot')} <More open={more} set={setMore} id="more-ai" />
            </p>
            {more ? (
              <div className="st-detail" id="more-ai">
                <ul>
                  <li>{t('set.ai.more1')(B)}</li>
                  <li>{t('set.ai.more2')}</li>
                  <li>{t('set.ai.more3')}</li>
                  <li>{t('set.ai.more4')}</li>
                </ul>
              </div>
            ) : null}
          </>
        ) : null}
      </section>
      {engine === 'api' ? (
        <section className="st-sec" aria-labelledby="h-key">
          <h2 className="st-h" id="h-key">
            {t('set.ai.apiKey')}
          </h2>
          <div className="st-list">
            <Row
              cls="stack"
              label={k.configured ? t('set.ai.replaceKey') : t('set.ai.enterKey')}
              desc={t('set.ai.keyDesc')}
              ctl={
                <>
                  <input
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={t('set.ai.keyPlaceholder')}
                    value={key}
                    onChange={(e) => setKey(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && saveKey()}
                    aria-label={t('set.ai.apiKey')}
                  />
                  <button type="button" className="btn primary" onClick={saveKey} disabled={!key || !!busy}>
                    {busy === 'key' ? spin(t('set.checking')) : t('set.ai.saveKey')}
                  </button>
                </>
              }
              after={<Result r={keyMsg} />}
            />
            <Row
              label={t('set.ai.delKey')}
              desc={k.storedKeyExists ? t('set.ai.delKeyDesc') : t('set.ai.noStoredKey')}
              ctl={
                <button type="button" ref={delBtn} className="btn small danger" disabled={!k.storedKeyExists} onClick={() => setAskDel(true)}>
                  {t('c.delete')}
                </button>
              }
              after={
                askDel ? (
                  <Confirm
                    msg={t('set.ai.delKeyAsk')}
                    yes={t('set.ai.delKeyYes')}
                    onYes={deleteKey}
                    onNo={() => {
                      setAskDel(false)
                      delBtn.current?.focus()
                    }}
                  />
                ) : null
              }
            />
          </div>
          <p className="st-foot">{t('set.ai.keyFoot')}</p>
        </section>
      ) : (
        <details className="st-adv">
          <summary>{t('set.advanced')}</summary>
          <div className="st-list">
            <Row
              cls="stack"
              label={t('set.ai.ccPath')}
              lid="l-ccpath"
              desc={
                <>
                  {t('set.ai.ccPathDesc')}
                  {cc?.path ? (
                    <>
                      {' '}
                      {t('set.ai.ccPathFound')} <span className="st-path">{cc.path}</span>
                    </>
                  ) : null}
                </>
              }
              ctl={
                <Field
                  type="text"
                  spellCheck={false}
                  aria-labelledby="l-ccpath"
                  placeholder={t('set.ai.ccPathPlaceholder')}
                  value={draft.claudeCode?.path || ''}
                  onSave={(v) => {
                    const p = v.trim()
                    save({ claudeCode: { path: p } })
                    return p
                  }}
                />
              }
            />
          </div>
        </details>
      )}
      <section className="st-sec" aria-labelledby="h-out">
        <h2 className="st-h" id="h-out">
          {t('out.label')}
        </h2>
        <OutputLanguageSelector className="st-lang" value={draft.outputLanguage || 'auto'} onPick={(v) => save({ outputLanguage: v })} />
        <p className="st-foot">{t('out.hint')}</p>
      </section>
    </>
  )
}

// ---------- 탭: 모델 ----------
function ModelTab({ c }: { c: Ctx }) {
  const { view, draft, save } = c
  const engine = (draft.engine || 'claude_code') as Engine
  const [models, setModels] = useState<{ id: string; name: string }[] | null>(null)
  const [modelErr, setModelErr] = useState<string | null>(null)
  const [numMsg, setNumMsg] = useState<string | null>(null)
  useEffect(() => {
    get<{ models: { id: string; name: string }[]; error?: string }>('/api/models')
      .then((r) => {
        setModels(r.models || [])
        setModelErr(r.error || null)
      })
      .catch((e) => {
        setModels([])
        setModelErr(e.message)
      })
  }, [view.settings.engine, view.engineStatus?.ready])
  // 모델 목록을 못 받았으면(API 키 없음 등) 모델 이름을 직접 쓰는 칸. 받는 중에는 지금 값 하나만 있는 목록
  const list = models === null ? [] : models.length && engine === view.settings.engine ? models : null
  const d = view.engineDefaults[engine]
  const isDef = TASKS.every((k) => draft.models[k] === d.models[k] && (draft.effort[k] || '') === (d.effort[k] || ''))
  const label = (m: { id: string; name: string }) => m.name.replace(/^Claude /, '')
  const nameOf = (id: string) => {
    const m = list?.find((x) => x.id === id)
    return (m ? label(m) : id).replace(/ \(.*\)$/, '')
  }
  const eff = (e: string) => e || t('set.effort.default')
  const options = (current: string) => {
    const opts = (list || []).map((m) => (
      <option key={m.id} value={m.id} title={m.id}>
        {label(m)}
      </option>
    ))
    if (current && !list?.some((m) => m.id === current))
      opts.unshift(
        <option key={current} value={current}>
          {current}
        </option>,
      )
    return opts
  }
  const recommend = () => {
    const prev = { models: { ...draft.models }, effort: { ...draft.effort } }
    save({ models: { ...d.models }, effort: { ...d.effort } }, { undo: () => save(prev, { done: t('set.undone') }) })
  }
  /** 숫자 칸: 범위에만 맞추고(서버 config도 범위만 본다), 맞춘 때는 알린다 */
  const num = (k: 'batchChars' | 'concurrency', raw: string, min: number, max: number, name: string) => {
    const n = Number(raw)
    const v = Math.max(min, Math.min(max, Math.round(raw.trim() && Number.isFinite(n) ? n : min)))
    const fmt = (x: number) => x.toLocaleString(locale())
    setNumMsg(v !== n ? t('set.model.clamped')(name, fmt(min), fmt(max), fmt(v)) : null)
    if (v !== draft.translation[k]) save({ translation: { [k]: v } })
    return String(v)
  }
  return (
    <>
      <section className="st-sec" aria-labelledby="h-tasks">
        <h2 className="st-h" id="h-tasks">
          {t('set.model.perTask')}
          <span className="st-h-end">
            <button
              type="button"
              className="btn small ghost"
              disabled={isDef}
              onClick={recommend}
              title={TASKS.map((k) => `${taskName(k)} ${nameOf(d.models[k])}·${eff(d.effort[k])}`).join(', ')}
            >
              {t('set.model.recommend')}
            </button>
          </span>
        </h2>
        <div className="st-list">
          {TASKS.map((tk) => (
            <Row
              key={tk}
              cls="model"
              label={taskName(tk)}
              desc={t(`set.taskHint.${tk}`)}
              ctl={
                <>
                  {list ? (
                    <select className="model" value={draft.models[tk]} onChange={(e) => save({ models: { [tk]: e.target.value } })} aria-label={t('set.model.modelAria')(taskName(tk))}>
                      {options(draft.models[tk])}
                    </select>
                  ) : (
                    <Field
                      type="text"
                      className="model"
                      spellCheck={false}
                      aria-label={t('set.model.modelAria')(taskName(tk))}
                      value={draft.models[tk] || ''}
                      onSave={(v) => {
                        const x = v.trim()
                        save({ models: { [tk]: x } })
                        return x
                      }}
                    />
                  )}
                  <select className="effort" value={draft.effort[tk] || ''} onChange={(e) => save({ effort: { [tk]: e.target.value } })} aria-label={`${taskName(tk)} effort`}>
                    {efforts().map(([v, l]) => (
                      <option key={v} value={v}>
                        {l}
                      </option>
                    ))}
                  </select>
                </>
              }
            />
          ))}
        </div>
        {modelErr && view.engineStatus?.ready ? <Result r={{ kind: 'err', text: t('set.model.listFailed')(modelErr) }} /> : null}
        <p className="st-foot">
          {engine === 'claude_code' ? t('set.model.ccNote') : ''}
          {t('set.model.fixedNote')}
        </p>
      </section>
      <details className="st-adv">
        <summary>
          {t('set.advanced')} <span className="muted">{t('set.model.advSub')}</span>
        </summary>
        <div className="st-list">
          <Row
            cls="inline"
            label={t('set.model.batch')}
            lid="l-batch"
            desc={t('set.model.batchDesc')}
            ctl={
              <span className="st-num">
                <Field
                  type="number"
                  min={800}
                  max={12000}
                  step={200}
                  aria-labelledby="l-batch"
                  value={String(draft.translation.batchChars)}
                  onSave={(v) => num('batchChars', v, 800, 12000, t('set.model.batch'))}
                />
                {t('set.model.chars')}
              </span>
            }
          />
          <Row
            cls="inline"
            label={t('set.model.conc')}
            lid="l-conc"
            desc={t('set.model.concDesc')}
            ctl={
              <span className="st-num">
                <Field
                  type="number"
                  min={1}
                  max={8}
                  step={1}
                  aria-labelledby="l-conc"
                  value={String(draft.translation.concurrency)}
                  onSave={(v) => num('concurrency', v, 1, 8, t('set.model.conc'))}
                />
                {t('set.model.count')}
              </span>
            }
          />
        </div>
        {numMsg ? <p className="st-foot warn">{numMsg}</p> : null}
      </details>
    </>
  )
}

// ---------- 탭: 사용량 ----------
type UsageItem = { task: string; model: string; input: number; output: number; cacheWrite: number; cacheRead: number; costUsd: number; calls: number }
/** 사용량 표의 모델 이름: 별칭은 '(최신)', 'claude-sonnet-5-5'는 'Sonnet 5.5' */
function friendlyModel(id: string) {
  const alias: Record<string, string> = { sonnet: 'Sonnet', opus: 'Opus', haiku: 'Haiku', fable: 'Fable' }
  if (alias[id]) return t('set.usage.latest')(alias[id])
  const m = /^claude-([a-z]+)-(\d+)-(\d+)/.exec(id)
  return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id || '-'
}
/** 토큰 수: 한국어는 1만이 넘으면 '만' 단위, 영어는 K·M(정확한 수는 마우스를 올리면) */
const tok = (n: number) => t('set.usage.tok')(n)
const fmtN = (n: number) => n.toLocaleString(locale())
function UsageTab({ c }: { c: Ctx }) {
  const { view } = c
  const [usage, setUsage] = useState<{ items: UsageItem[]; totalCostUsd: number } | null>(null)
  useEffect(() => {
    get('/api/usage')
      .then(setUsage)
      .catch(() => setUsage({ items: [], totalCostUsd: 0 }))
  }, [])
  const cc = view.settings.engine !== 'api'
  const rl = view.engineStatus?.rateLimit
  const ready = !!view.engineStatus?.ready
  const items = usage?.items || []
  const anyCost = items.some((u) => u.costUsd > 0)
  const known = new Set<string>(TASK_ORDER)
  const groups = [...TASK_ORDER.map((k): [string, string] => [k, taskName(k)]), ...[...new Set(items.map((u) => u.task))].filter((x) => !known.has(x)).map((x): [string, string] => [x, x])]
  const inp = (u: UsageItem) => u.input + u.cacheWrite + u.cacheRead
  const sum = { calls: 0, inp: 0, out: 0 }
  for (const u of items) {
    sum.calls += u.calls
    sum.inp += inp(u)
    sum.out += u.output
  }
  return (
    <>
      <section className="st-sec" aria-labelledby="h-limit">
        <h2 className="st-h" id="h-limit">
          {cc ? t('set.usage.subLimit') : t('set.usage.apiCost')}
        </h2>
        {!cc ? (
          <p className="st-foot flush">{t('set.usage.apiCostNote')(<b key="b">{fmtUsd(usage?.totalCostUsd || 0)}</b>)}</p>
        ) : rl && (rl.fiveHour || rl.sevenDay) ? (
          <Meters rl={rl} flat />
        ) : (
          <p className="st-foot flush">
            {ready ? t('set.usage.noLimitYet') : t('set.usage.noLimitOffline')}{' '}
            {ready ? null : (
              <a
                href="#/settings/ai"
                onClick={(e) => {
                  e.preventDefault()
                  c.onTab('ai')
                }}
              >
                {t('set.usage.setupAi')}
              </a>
            )}
          </p>
        )}
      </section>
      <section className="st-sec" aria-labelledby="h-tbl">
        <h2 className="st-h" id="h-tbl">
          {t('set.usage.byTask')}<span className="st-h-end st-h-note">{t('set.usage.byTaskNote')}</span>
        </h2>
        {!usage ? (
          <p className="st-foot flush">{t('c.loading')}</p>
        ) : !items.length ? (
          <p className="st-foot flush">{t('set.usage.none')}</p>
        ) : (
          <>
            <table className="st-usage">
              <thead>
                <tr>
                  <th scope="col">{t('set.usage.colTask')}</th>
                  <th scope="col">{t('set.usage.colModel')}</th>
                  <th scope="col">{t('set.usage.colCalls')}</th>
                  <th scope="col">{t('set.usage.colIn')}</th>
                  <th scope="col">{t('set.usage.colOut')}</th>
                  {anyCost ? <th scope="col">{t('set.usage.colCost')}</th> : null}
                </tr>
              </thead>
              {groups.map(([task, name]) => {
                const rows = items.filter((u) => u.task === task).sort((a, b) => b.calls - a.calls)
                if (!rows.length) return null
                return (
                  <tbody key={task}>
                    {rows.map((u, i) => (
                      <tr key={u.model + i}>
                        <td className={'task' + (task === 'glossary' ? ' old' : '')}>{i ? '' : name}</td>
                        <td className="model">{friendlyModel(u.model)}</td>
                        <td>{fmtN(u.calls)}</td>
                        <td title={fmtN(inp(u))}>{tok(inp(u))}</td>
                        <td title={fmtN(u.output)}>{tok(u.output)}</td>
                        {anyCost ? <td>{u.costUsd ? fmtUsd(u.costUsd) : t('set.usage.sub')}</td> : null}
                      </tr>
                    ))}
                  </tbody>
                )
              })}
              <tfoot>
                <tr>
                  <td>{t('set.usage.total')}</td>
                  <td />
                  <td>{fmtN(sum.calls)}</td>
                  <td title={fmtN(sum.inp)}>{tok(sum.inp)}</td>
                  <td title={fmtN(sum.out)}>{tok(sum.out)}</td>
                  {anyCost ? <td>{fmtUsd(usage.totalCostUsd)}</td> : null}
                </tr>
              </tfoot>
            </table>
            <p className="st-foot">
              {anyCost ? t('set.usage.footCost') : t('set.usage.footSub')}
              {t('set.usage.footInput')}
              {cc ? t('set.usage.footCc') : ''}
            </p>
          </>
        )}
      </section>
    </>
  )
}

// ---------- 탭: 화면 ----------
function ScreenTab({ c }: { c: Ctx }) {
  const [pref, setP] = useState<ThemePref>(getThemePref)
  const [link, setLink] = useState(() => readPref(LINK_PREVIEW_PREF, '1') === '1')
  const [font, setFont] = useState(() => (readPref('pl.font', 'sans') === 'serif' ? 'serif' : 'sans'))
  const [pin, setPin] = useState(() => readPref('pl.barPin', '0') === '1')
  // 번역 글꼴·막대 늘 보이기는 열려 있는 읽기 화면(이 창 밑)에도 바로 맞춘다(Reader가 'pl-prefs'를 듣는다)
  const saveReader = (k: string, v: string) => {
    savePref(k, v)
    window.dispatchEvent(new Event('pl-prefs'))
    c.notify({ text: t('c.saved') })
  }
  const apple = /Mac|iPhone|iPad/.test(navigator.userAgent) // 지금 보고 있는 기기(맥·아이폰·아이패드)
  const opts: [ThemePref, string, string][] = [
    ['light', t('set.screen.light'), t('set.screen.lightHint')],
    ['dark', t('set.screen.dark'), t('set.screen.darkHint')],
    ['system', apple ? t('set.screen.systemApple') : t('set.screen.systemWin'), apple ? t('set.screen.systemAppleHint') : t('set.screen.systemWinHint')],
  ]
  return (
    <>
      <section className="st-sec" aria-labelledby="h-lang">
        <h2 className="st-h" id="h-lang">
          {t('lang.label')}
        </h2>
        <LanguageSelector className="st-lang" />
      </section>
      <section className="st-sec" aria-labelledby="h-theme">
        <h2 className="st-h" id="h-theme">
          {t('set.screen.theme')}
        </h2>
        <div className="st-opts three" role="radiogroup" aria-labelledby="h-theme">
          {opts.map(([v, label, hint]) => (
            <label key={v} className={'st-opt theme' + (pref === v ? ' on' : '')}>
              <span className={'sw ' + v} aria-hidden="true">
                <i />
              </span>
              <span className="st-opt-row">
                <input
                  type="radio"
                  name="st-theme"
                  checked={pref === v}
                  onChange={() => {
                    setP(v)
                    setThemePref(v)
                    c.notify({ text: t('c.saved') })
                  }}
                />
                <span className="st-opt-text">
                  <b>{label}</b>
                  <span>{hint}</span>
                </span>
              </span>
            </label>
          ))}
        </div>
        <p className="st-foot">{t('set.screen.themeFoot')}</p>
      </section>
      <section className="st-sec" aria-labelledby="h-read">
        <h2 className="st-h" id="h-read">
          {t('set.screen.reader')}
        </h2>
        <div className="st-list">
          <Row
            cls="inline"
            label={t('set.screen.link')}
            lid="l-link"
            desc={t('set.screen.linkDesc')}
            ctl={
              <label className="check switch">
                <input
                  type="checkbox"
                  role="switch"
                  aria-labelledby="l-link"
                  checked={link}
                  onChange={(e) => {
                    setLink(e.target.checked)
                    savePref(LINK_PREVIEW_PREF, e.target.checked ? '1' : '0')
                    c.notify({ text: t('c.saved') })
                  }}
                />
              </label>
            }
          />
          <Row
            cls="inline"
            label={t('set.screen.font')}
            lid="l-font"
            desc={t('set.screen.fontDesc')}
            ctl={
              <div className="font-toggle" role="group" aria-labelledby="l-font">
                {(
                  [
                    ['sans', t('set.screen.sans')],
                    ['serif', t('set.screen.serif')],
                  ] as const
                ).map(([v, label]) => (
                  <button
                    key={v}
                    type="button"
                    className={(font === v ? 'on ' : '') + v}
                    aria-pressed={font === v}
                    onClick={() => {
                      setFont(v)
                      saveReader('pl.font', v)
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            }
          />
          <Row
            cls="inline"
            label={t('set.screen.pin')}
            lid="l-pin"
            desc={t('set.screen.pinDesc')}
            ctl={
              <label className="check switch">
                <input
                  type="checkbox"
                  role="switch"
                  aria-labelledby="l-pin"
                  checked={pin}
                  onChange={(e) => {
                    setPin(e.target.checked)
                    saveReader('pl.barPin', e.target.checked ? '1' : '0')
                  }}
                />
              </label>
            }
          />
        </div>
      </section>
    </>
  )
}

// ---------- 탭: 단축키 ----------
/** 묶음 이름(짧게, set.keys.short.<묶음>). 긴 이름(scGroupLabel)은 목록의 설명에 쓴다 */
const scShort = (g: ScGroup) => t(`set.keys.short.${g}`)
/** 읽기 화면 단축키 바꾸기(shortcuts.ts). 키를 누른 뒤 새 키를 누르면 바뀌고, 같은 묶음에서 그 키를 쓰던 작업은 꺼 둔다 */
function KeysTab({ c }: { c: Ctx }) {
  const [g, setG] = useState<ScGroup>('reader')
  const [, redraw] = useState(0)
  const [rec, setRec] = useState<string | null>(null) // 새 키를 기다리는 작업
  const [msg, setMsg] = useState<{ text: string; err?: boolean } | null>(null)
  const [ask, setAsk] = useState(false)
  const resetBtn = useRef<HTMLButtonElement>(null)
  const changed = SC_ACTIONS.filter((a) => scKey(a.id) !== a.key).length // 화면에 있는 작업만(배포판에서 숨긴 키는 세지 않는다)
  const focusKey = (id: string) => requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-sck="${id}"]`)?.focus())
  const done = (id: string, off: ScAction[]) => {
    setMsg(off.length ? { text: t('set.keys.tookOver')(off.map((a) => a.label)) } : null)
    setRec(null)
    redraw((n) => n + 1)
    c.notify({ text: t('c.saved') })
    focusKey(id)
  }
  useEffect(() => {
    if (!rec) return
    // 창의 Esc(닫기)·뒤 화면 단축키보다 먼저 받는다
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault()
      e.stopPropagation()
      if (e.key === 'Escape') return setRec(null)
      const k = keyOf(e)
      if (!k || e.repeat) return
      if (SC_RESERVED.includes(k)) return setMsg({ text: t('set.keys.reserved')(k), err: true })
      done(rec, setScKey(rec, k))
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rec])
  const resetAll = () => {
    const prev = scCustom()
    resetScKeys()
    setAsk(false)
    setMsg({ text: t('set.keys.allReset') })
    redraw((n) => n + 1)
    c.notify({
      text: t('set.keys.resetDone'),
      undo: () => {
        setScCustom(prev)
        setMsg(null)
        redraw((n) => n + 1)
        c.notify({ text: t('set.undone') })
      },
    })
  }
  const title = scGroupLabel(g)
  return (
    <>
      <div className="sc-bar">
        <div className="sc-seg" role="tablist" aria-label={t('set.keys.groupsAria')}>
          {SC_GROUPS.map((x) => (
            <button
              key={x}
              type="button"
              role="tab"
              aria-selected={x === g}
              className={x === g ? 'on' : ''}
              title={scGroupLabel(x)}
              onClick={() => {
                setG(x)
                setRec(null)
              }}
            >
              {scShort(x)}
              <span className="n">{SC_ACTIONS.filter((a) => a.group === x).length}</span>
            </button>
          ))}
        </div>
        <button type="button" ref={resetBtn} className="btn small ghost" disabled={!changed || ask} onClick={() => setAsk(true)}>
          {t('set.keys.resetAll')}
        </button>
      </div>
      {ask ? (
        <div className="sc-confirm">
          <Confirm
            calm
            msg={t('set.keys.resetAsk')(changed)}
            yes={t('c.undo')}
            onYes={resetAll}
            onNo={() => {
              setAsk(false)
              requestAnimationFrame(() => resetBtn.current?.focus())
            }}
          />
        </div>
      ) : null}
      {msg ? (
        <p className={'st-msg' + (msg.err ? ' err' : '')} role="status">
          <span>{msg.text}</span>
        </p>
      ) : null}
      <div className="sc-list" role="tabpanel" aria-label={t('set.keys.listAria')(title)}>
        {SC_ACTIONS.filter((a) => a.group === g).map((a) => {
          const k = scKey(a.id)
          const r = rec === a.id
          // 키를 누르면 새 키를 기다린다. 그동안만 '끄기'·'취소'가 옆에 나온다. 바꾼 키에는 '기본값 X'가 늘 보인다
          return (
            <div key={a.id} className={'sc-row' + (r ? ' rec' : '')}>
              <div className="sc-name">
                {a.label}
                {k !== a.key ? <span className="changed">{t('set.keys.changed')}</span> : null}
              </div>
              <div className="sc-acts">
                {r && k ? (
                  <button type="button" className="btn small ghost" onClick={() => done(a.id, setScKey(a.id, ''))}>
                    {t('set.keys.turnOff')}
                  </button>
                ) : null}
                {r ? (
                  <button
                    type="button"
                    className="btn small ghost"
                    onClick={() => {
                      setRec(null)
                      focusKey(a.id)
                    }}
                  >
                    {t('c.cancel')}
                  </button>
                ) : null}
                {!r && k !== a.key ? (
                  <button type="button" className="btn small ghost" onClick={() => done(a.id, setScKey(a.id, null))}>
                    {t('set.keys.default')(a.key)}
                  </button>
                ) : null}
                <button
                  type="button"
                  data-sck={a.id}
                  className={'sc-key' + (r ? ' rec' : '')}
                  aria-pressed={r || undefined}
                  aria-label={t('set.keys.keyAria')(a.label, k)}
                  onClick={() => {
                    setMsg(null)
                    setRec(r ? null : a.id)
                  }}
                >
                  {r ? t('set.keys.pressNew') : k ? <kbd>{k}</kbd> : <span className="off">{t('set.keys.off')}</span>}
                </button>
              </div>
            </div>
          )
        })}
      </div>
      <p className="st-foot">{t('set.keys.foot')}</p>
    </>
  )
}

// ---------- 탭: 데이터·개인정보 ----------
type PdfOpen = { supported: boolean; registered?: boolean; outdated?: boolean; isDefault?: boolean; ready?: boolean; error?: string }

/** 파일 탐색기에서 PDF를 PaperLens로 열기(윈도우): 연결 프로그램 등록·해제, 기본 앱 안내. 윈도우 설정에서 기본 앱을 바꾸고 돌아오면 다시 읽는다 */
function PdfOpenSection() {
  const [st, setSt] = useState<PdfOpen | null>(null)
  const [busy, setBusy] = useState('')
  const [res, setRes] = useState<Res | null>(null)
  const [more, setMore] = useState(false)
  const load = () =>
    get<PdfOpen>('/api/system/pdf-open')
      .then(setSt)
      .catch(() => setSt(null))
  useEffect(() => {
    load()
    const onBackToApp = () => {
      if (document.visibilityState === 'visible') load()
    }
    window.addEventListener('focus', onBackToApp)
    document.addEventListener('visibilitychange', onBackToApp)
    return () => {
      window.removeEventListener('focus', onBackToApp)
      document.removeEventListener('visibilitychange', onBackToApp)
    }
  }, [])
  const act = async (a: 'install' | 'uninstall' | 'defaults' | 'reload') => {
    setBusy(a)
    setRes(null)
    try {
      if (a !== 'reload') await send('POST', '/api/system/pdf-open', { action: a })
      await load()
      if (a !== 'reload')
        setRes({ kind: 'ok', text: a === 'install' ? t('set.pdf.linked') : a === 'uninstall' ? t('set.pdf.unlinked') : t('set.pdf.openedDefaults') })
    } catch (e: any) {
      setRes({ kind: 'err', text: e.message })
    } finally {
      setBusy('')
    }
  }
  if (!st?.supported) return null
  const linked = st.registered && !st.outdated
  const state: [string, string] = !st.registered
    ? ['bad', t('set.pdf.stateNone')]
    : st.outdated
      ? ['warn', t('set.pdf.stateMoved')]
      : ['ok', t('set.pdf.stateOk')]
  return (
    <section className="st-sec" aria-labelledby="h-pdf">
      <h2 className="st-h" id="h-pdf">
        {t('set.pdf.title')}
        <span className="st-h-end">
          <button type="button" className="btn small ghost" disabled={!!busy} onClick={() => act('reload')}>
            {busy === 'reload' ? spin(t('set.checking')) : t('set.recheck')}
          </button>
        </span>
      </h2>
      <p className="st-sec-desc">{t('set.pdf.desc')}</p>
      <div className="st-list">
        <Row
          label={t('set.pdf.openWith')}
          desc={<span className={'st-state ' + state[0]}>{state[1]}</span>}
          ctl={
            <>
              {!linked ? (
                <button type="button" className="btn small primary" disabled={!!busy || st.ready === false} onClick={() => act('install')}>
                  {st.outdated ? t('set.pdf.relink') : t('set.pdf.link')}
                </button>
              ) : null}
              {st.registered ? (
                <button type="button" className="btn small ghost" disabled={!!busy} onClick={() => act('uninstall')}>
                  {t('set.pdf.unlink')}
                </button>
              ) : null}
            </>
          }
        />
        {linked ? (
          <Row
            label={t('set.pdf.dblClick')}
            desc={
              st.isDefault ? (
                <span className="st-state ok">{t('set.pdf.isDefault')}</span>
              ) : (
                <>
                  <span className="st-state warn">{t('set.pdf.notDefault')}</span>{' '}
                  <More open={more} set={setMore} id="more-pdf" label={t('set.pdf.howTo')} />
                </>
              )
            }
            ctl={
              st.isDefault ? null : (
                <button type="button" className="btn small" disabled={!!busy} onClick={() => act('defaults')}>
                  {t('set.pdf.openDefaults')}
                </button>
              )
            }
            after={
              !st.isDefault && more ? (
                <div className="st-detail" id="more-pdf">
                  <ol>
                    <li>{t('set.pdf.how1')(B)}</li>
                    <li>{t('set.pdf.how2')}</li>
                  </ol>
                </div>
              ) : null
            }
          />
        ) : null}
      </div>
      {st.ready === false ? <Result r={{ kind: 'err', text: t('set.pdf.noPythonw') }} /> : null}
      {st.error ? <Result r={{ kind: 'err', text: st.error }} /> : null}
      <Result r={res} />
      <p className="st-foot">{t('set.pdf.foot')}</p>
    </section>
  )
}

function DataTab({ c }: { c: Ctx }) {
  const { view } = c
  const [more, setMore] = useState(false)
  const [papers, setPapers] = useState<number | null>(null)
  const [ask, setAsk] = useState(false)
  const [withKey, setWithKey] = useState(false)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<Res | null>(null)
  const wipeBtn = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    // shortcut: 논문 수만 알면 되지만 따로 세는 API가 없어 서재 목록을 통째로 받아 센다
    get<{ papers: unknown[] }>('/api/papers')
      .then((r) => setPapers(r.papers.length))
      .catch(() => {})
  }, [])
  const what = papers === null ? t('set.data.whatAll') : t('set.data.whatN')(papers)
  const wipe = async () => {
    setBusy(true)
    setRes(null)
    try {
      await send('DELETE', `/api/data?includeKey=${withKey}&includeSettings=${withKey}`)
      setAsk(false)
      setPapers(0)
      setRes({ kind: 'ok', text: t('set.data.wiped') })
      c.onWiped() // 뒤의 서재를 새로 읽게
      await c.reload()
    } catch (e: any) {
      setRes({ kind: 'err', text: e.message })
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <section className="st-sec" aria-labelledby="h-data">
        <h2 className="st-h" id="h-data">
          {t('set.data.data')}
        </h2>
        <div className="st-list">
          <Row
            label={t('set.data.folder')}
            desc={
              <>
                {t('set.data.folderDesc')(fmtBytes(view.dataBytes))}
                <br />
                <span className="st-path" title={view.dataDir}>
                  {view.dataDir}
                </span>
              </>
            }
            ctl={<CopyBtn text={view.dataDir} label={t('set.data.copyPath')} />}
          />
        </div>
      </section>
      <PdfOpenSection />
      <section className="st-sec" aria-labelledby="h-priv">
        <h2 className="st-h" id="h-priv">
          {t('set.data.privacy')}
        </h2>
        <p className="st-priv">
          {t('set.data.privLocal')}
          <br />
          {t('set.data.privAi')(B)} <More open={more} set={setMore} id="more-priv" label={t('set.data.whatSent')} />
        </p>
        {more ? (
          <div className="st-detail" id="more-priv">
            <ul>
              <li>{t('set.data.sent1')}</li>
              <li>
                {t('set.data.sent2')(B)}
                <ul>
                  <li>{t('set.data.sentTranslate')}</li>
                  <li>{t('set.data.sentSummary')}</li>
                  <li>{t('set.data.sentQa')}</li>
                  <li>{t('set.data.sentRegion')}</li>
                </ul>
              </li>
              <li>{t('set.data.sent3')}</li>
              <li>{t('set.data.sentFeedback')(B)}</li>
              <li>{t('set.data.sent4')}</li>
              <li>{t('set.data.sent5')}</li>
              <li>
                {t('set.data.sent6')(
                  (s) => (
                    <a key="terms" href="https://www.anthropic.com/legal/consumer-terms" target="_blank" rel="noreferrer">
                      {s}
                    </a>
                  ),
                  (s) => (
                    <a key="privacy" href="https://www.anthropic.com/legal/privacy" target="_blank" rel="noreferrer">
                      {s}
                    </a>
                  ),
                )}
              </li>
            </ul>
          </div>
        ) : null}
      </section>
      <section className="st-sec" aria-labelledby="h-wipe">
        <h2 className="st-h" id="h-wipe">
          {t('c.delete')}
        </h2>
        <div className="st-danger">
          <Row
            label={t('set.data.wipeAll')}
            desc={
              <>
                {t('set.data.wipeDesc')(what)}
                <br />
                {t('set.data.wipeOne')}
              </>
            }
            ctl={
              <button type="button" ref={wipeBtn} className="btn small danger" disabled={ask} onClick={() => (setRes(null), setAsk(true))}>
                {t('set.data.wipeBtn')}
              </button>
            }
            after={
              ask ? (
                <Confirm
                  msg={
                    <>
                      <b>{t('set.data.wipeAsk')(what)}</b> {t('set.data.cantUndo')}
                    </>
                  }
                  yes={t('set.data.wipeYes')}
                  busy={busy}
                  onYes={wipe}
                  onNo={() => {
                    setAsk(false)
                    requestAnimationFrame(() => wipeBtn.current?.focus())
                  }}
                >
                  <br />
                  <label className="check">
                    <input type="checkbox" checked={withKey} onChange={(e) => setWithKey(e.target.checked)} /> {t('set.data.withKey')}
                  </label>
                </Confirm>
              ) : (
                <Result r={res} />
              )
            }
          />
        </div>
      </section>
      <div className="st-ver">
        <b>PaperLens {view.version}</b>
        <br />
        {t('set.data.fonts')}{' '}
        <a href="/licenses/FONTS.txt" target="_blank" rel="noreferrer">
          {t('set.data.fontLicense')}
        </a>
      </div>
    </>
  )
}

const TAB_VIEWS: Record<string, typeof AiTab> = { ai: AiTab, model: ModelTab, screen: ScreenTab, keys: KeysTab, usage: UsageTab, data: DataTab }
