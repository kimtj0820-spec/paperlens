// 설정의 데이터·개인정보 탭 안의 PDF 기본 앱 연결(윈도우)
import { useEffect, useState } from 'react'
import { get, send } from '../shared/api'
import { t } from '../i18n'
import { B, More, Result, Row, spin, type Res } from './parts'

type PdfOpen = { supported: boolean; registered?: boolean; outdated?: boolean; isDefault?: boolean; ready?: boolean; error?: string }

/** 파일 탐색기에서 PDF를 PaperLens로 열기(윈도우): 연결 프로그램 등록·해제, 기본 앱 안내. 윈도우 설정에서 기본 앱을 바꾸고 돌아오면 다시 읽는다 */
export function PdfOpenSection({ installed }: { installed: boolean }) {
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
      {st.ready === false ? <Result r={{ kind: 'err', text: t(installed ? 'set.pdf.noPythonwInstalled' : 'set.pdf.noPythonw') }} /> : null}
      {st.error ? <Result r={{ kind: 'err', text: st.error }} /> : null}
      <Result r={res} />
      <p className="st-foot">{t('set.pdf.foot')}</p>
    </section>
  )
}
