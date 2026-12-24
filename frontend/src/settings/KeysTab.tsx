// 설정 창의 탭: 단축키
import { useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import { keyOf, resetScKeys, SC_ACTIONS, SC_GROUPS, SC_RESERVED, scCustom, scGroupLabel, scKey, setScCustom, setScKey, type ScAction, type ScGroup } from '../shared/shortcuts'
import type { Ctx } from './ctx'
import { Confirm } from './parts'

/** 묶음 이름(짧게, set.keys.short.<묶음>). 긴 이름(scGroupLabel)은 목록의 설명에 쓴다 */
const scShort = (g: ScGroup) => t(`set.keys.short.${g}`)
/** 읽기 화면 단축키 바꾸기(shortcuts.ts). 키를 누른 뒤 새 키를 누르면 바뀌고, 같은 묶음에서 그 키를 쓰던 작업은 꺼 둔다 */
export function KeysTab({ c }: { c: Ctx }) {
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
