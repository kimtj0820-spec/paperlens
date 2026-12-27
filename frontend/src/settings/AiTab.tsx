// 설정 창의 탭: AI 연결(Claude Code 상태·설치·로그인 안내, API 키, 답의 언어)
import { useRef, useState, type ReactNode } from 'react'
import { send } from '../shared/api'
import { t } from '../i18n'
import { OutputLanguageSelector } from '../shared/LanguageSelector'
import type { Engine, SettingsView } from '../shared/types'
import type { Ctx } from './ctx'
import { B, Cmd, Confirm, Field, fmtWhen, Meters, More, Result, Row, spin, type Res } from './parts'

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

export function AiTab({ c }: { c: Ctx }) {
  const { view, draft, save } = c
  const engine = (draft.engine || 'claude_code') as Engine
  const st = view.engineStatus
  const cc = st?.engine === 'claude_code' ? st.claudeCode : undefined
  const k = view.key
  // PaperLens가 도는 컴퓨터가 맥이면 설치·로그인 안내를 터미널 기준으로
  const mac = view.platform === 'Darwin'
  const shell = mac ? t('set.ai.terminal') : 'PowerShell'
  const cmd = mac ? shCmd : psCmd
  const [busy, setBusy] = useState<'' | 'recheck' | 'test' | 'key' | 'setup'>('')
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

  const openSetup = async () => {
    setBusy('setup')
    setResult(null)
    try {
      await send('POST', '/api/system/claude-setup')
      setResult({ kind: 'info', text: t('set.ai.setupOpened') })
    } catch (e: any) {
      setResult({ kind: 'err', text: e.message })
    } finally {
      setBusy('')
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
    const easy = cc.loggedIn ? null : view.installed ? (
      <p className="st-easy">
        <strong>{t('set.ai.easyLabel')}</strong>{' '}
        <button type="button" className="btn small" onClick={openSetup} disabled={!!busy}>
          {t('set.ai.openSetup')}
        </button>{' '}
        {t('set.ai.easyInstalled')}
      </p>
    ) : (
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
