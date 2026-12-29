// 설정 창의 탭: 데이터·개인정보(자료 폴더, PDF 연결, 보내는 자료 안내, 모두 지우기)
import { useEffect, useRef, useState } from 'react'
import { fmtBytes, get, send } from '../shared/api'
import { t } from '../i18n'
import { canInstallHere, isBusy, safeLink } from '../library/update'
import { InstallControl, useInstall } from '../library/UpdateInstall'
import { IS_WEB } from '../release'
import { SponsorLink, sponsorUrl } from '../shared/SponsorLink'
import type { UpdateInfo } from '../shared/types'
import type { Ctx } from './ctx'
import { B, Confirm, CopyBtn, More, Result, Row, spin, type Res } from './parts'
import { PdfOpenSection } from './PdfOpenSection'

export function DataTab({ c }: { c: Ctx }) {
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
      <PdfOpenSection installed={view.installed} />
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
      {IS_WEB ? null : <UpdateSection c={c} />}
      <div className="st-ver">
        <b>PaperLens {view.version}</b>
        <br />
        {IS_WEB || !sponsorUrl() ? null : (
          <>
            <SponsorLink>{t('c.sponsor')}</SponsorLink>
            <br />
          </>
        )}
        {t('set.data.fonts')}{' '}
        <a href="/licenses/FONTS.txt" target="_blank" rel="noreferrer">
          {t('set.data.fontLicense')}
        </a>
      </div>
    </>
  )
}

/** 새 버전: 자동 확인 켜고 끄기, 지금 확인 */
function UpdateSection({ c }: { c: Ctx }) {
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<Res | null>(null)
  const [found, setFound] = useState<UpdateInfo | null>(null)
  const here = canInstallHere(found, location.hostname)
  const install = useInstall(here)
  const check = async () => {
    setBusy(true)
    setRes(null)
    const info = await get<UpdateInfo>('/api/update?refresh=true').catch(() => null)
    setBusy(false)
    setFound(info)
    if (!info?.latest) return setRes({ kind: 'err', text: t('set.up.fail') })
    if (!info.newer) return setRes({ kind: 'ok', text: t('set.up.latest') })
    const url = safeLink(info.url)
    setRes({
      kind: 'info',
      text: (
        <>
          {t('set.up.found')(info.latest)}{' '}
          {canInstallHere(info, location.hostname) ? (
            t('lib.up.closes')
          ) : url ? (
            <a href={url} target="_blank" rel="noopener noreferrer">
              {info.kind === 'setup' ? t('lib.up.getSetup') : t('lib.up.getPage')}
            </a>
          ) : null}
        </>
      ),
    })
  }
  return (
    <section className="st-sec" aria-labelledby="h-up">
      <h2 className="st-h" id="h-up">
        {t('set.up.title')}
      </h2>
      <div className="st-list">
        <Row
          cls="inline"
          label={t('set.up.auto')}
          lid="l-up"
          desc={t('set.up.autoDesc')}
          ctl={
            <label className="check switch">
              <input type="checkbox" role="switch" aria-labelledby="l-up" checked={c.draft.updateCheck} onChange={(e) => c.save({ updateCheck: e.target.checked })} />
            </label>
          }
        />
        <Row
          cls="inline"
          label={t('set.up.now')}
          ctl={
            <button type="button" className="btn small" disabled={busy || isBusy(install.status)} onClick={check}>
              {busy ? spin(t('set.up.checking')) : t('set.up.check')}
            </button>
          }
          after={
            <>
              <Result r={res} />
              {here && safeLink(found!.url) ? (
                <div className="demo-strip-acts">
                  <InstallControl install={install} url={safeLink(found!.url)!} />
                </div>
              ) : null}
            </>
          }
        />
      </div>
    </section>
  )
}
