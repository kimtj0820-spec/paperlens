// 설정 창의 탭: 데이터·개인정보(자료 폴더, PDF 연결, 보내는 자료 안내, 모두 지우기)
import { useEffect, useRef, useState } from 'react'
import { fmtBytes, get, send } from '../shared/api'
import { t } from '../i18n'
import type { Ctx } from './ctx'
import { B, Confirm, CopyBtn, More, Result, Row, type Res } from './parts'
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
