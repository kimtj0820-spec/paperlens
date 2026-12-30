// 설정 창의 뼈대: 왼쪽 탭 목록, 머리의 저장 알림, 저장하기, 여닫을 때의 초점. 탭 안의 내용은 <이름>Tab.tsx
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { get, send } from '../shared/api'
import { t } from '../i18n'
import { IconAlert, IconBack, IconCheck, IconChevR, IconClose, IconContrast, IconGauge, IconKeyboard, IconPlug, IconShield, IconSliders } from '../shared/icons'
import { IS_WEB } from '../release'
import { coverTitle } from '../shared/title'
import type { SettingsView } from '../shared/types'
import { AiTab } from './AiTab'
import { merge, type Ctx, type Note, type Patch } from './ctx'
import { DataTab } from './DataTab'
import { KeysTab } from './KeysTab'
import { ModelTab } from './ModelTab'
import { ReadFailed, spin } from './parts'
import { ScreenTab } from './ScreenTab'
import { UsageTab } from './UsageTab'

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
const tabLede = (id: TabId) => (IS_WEB && id === 'screen' ? t('set.tab.screen.ledeWeb') : t(`set.tab.${id}.lede`)) // 체험판은 언어도 브라우저에만 남는다
export const SETTINGS_TABS: string[] = TABS.map((x) => x.id)
const TAB_PREF = 'pl-settings-tab' // 마지막으로 본 탭(이 창에서만, sessionStorage)
const PHONE = '(max-width: 700px)'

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

// ---------- 창 ----------
export function Settings({ tab, view, onChange, onTab, onClose, onWiped }: Props) {
  const narrow = useNarrow()
  const cur = SETTINGS_TABS.includes(tab) ? tab : narrow ? '' : lastTab()
  const info = TABS.find((x) => x.id === cur)
  const [draft, setDraft] = useState(view?.settings || null)
  const [note, setNote] = useState<Note | null>(null)
  const [readErr, setReadErr] = useState('') // 설정을 읽지 못한 까닭(아직 보일 설정이 없을 때만 보인다)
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
  const read = () => {
    setReadErr('')
    reload().catch((e) => setReadErr(e.message))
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
    coverTitle(t('set.docTitle'))
    read()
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
      coverTitle('')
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
              {!Tab || !info ? null : !ctx && readErr ? (
                <section className="st-sec">
                  <ReadFailed text={t('set.readFailed')(readErr)} onRetry={read} />
                </section>
              ) : !ctx ? (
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

const TAB_VIEWS: Record<string, typeof AiTab> = { ai: AiTab, model: ModelTab, screen: ScreenTab, keys: KeysTab, usage: UsageTab, data: DataTab }
