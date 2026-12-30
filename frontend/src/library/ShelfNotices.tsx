// 논문 목록 위의 줄들: 이어 읽기, 진행·오류·알림, 체험판 안내 띠, 새 버전 알림 띠
import { useEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
import { demoLeft, type DemoStatus } from '../welcome/DemoCta'
import { t } from '../i18n'
import { IconBookOpen, IconClose, IconHeart, IconSpark } from '../shared/icons'
import { get } from '../shared/api'
import { batchText } from '../chats/common'
import { GITHUB_RELEASES_URL, IS_WEB } from '../release'
import { SponsorLink, sponsorUrl } from '../shared/SponsorLink'
import { pref, setPref } from '../shared/theme'
import type { Job, Paper, UpdateInfo } from '../shared/types'
import { EXPORTS, rich, type ExportType } from './labels'
import { answerSponsor, onSponsorQuiet, quietSponsor, showSponsor, SPONSOR_KEY, sponsorQuiet } from './sponsor'
import { canInstallHere, isBusy, safeLink, showUpdate, UPDATE_SKIP_KEY } from './update'
import { InstallControl, useInstall } from './UpdateInstall'

export function ResumeStrip({ resume, onOpen }: { resume: Paper; onOpen: (id: string) => void }) {
  const page = resume?.position?.page || 0
  return (
    <section className="resume-strip" aria-label={t('lib.resume')}>
      <span className="rs-label">
        <IconBookOpen />
        {t('lib.resume')}
      </span>
      <button type="button" className="rs-title" onClick={() => onOpen(resume.id)} title={resume.title}>
        {resume.title}
      </button>
      <span className="rs-where">
        {resume.pages ? (
          <>
            <span>{rich(t('lib.resume.of')(page, resume.pages))}</span>
            <span className="tr-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round((100 * page) / resume.pages))} aria-label={t('lib.resume.meter')}>
              <span style={{ width: `${Math.min(100, (100 * page) / resume.pages)}%` }} />
            </span>
          </>
        ) : (
          <span>{rich(t('lib.resume.upTo')(page))}</span>
        )}
      </span>
      <button type="button" className="btn small" onClick={() => onOpen(resume.id)}>
        {t('lib.resume.go')}
      </button>
    </section>
  )
}

type StatusProps = {
  busy: string | null
  error: string | null
  /** 목록을 읽지 못한 까닭과 다시 읽기 */
  readErr: string | null
  reread: () => void
  batchRunning: boolean
  batch: Job | null
  stopSummaries: () => void
  /** 막 올린 논문들: 요약·번역도 할지 묻는 중 */
  autoAsk: string[] | null
  autoProcess: () => void
  setAutoAsk: (ids: string[] | null) => void
  notice: string | null
  /** 터치 기기에서 다 만든 내보내기 파일 */
  fileReady: File | null
  shareFile: () => void
  exportAs: ExportType
  /** 있으면 오류·알림 줄에 닫는 단추(여러 논문 대화: 보기를 바꿔 지울 길이 없다) */
  onCloseError?: () => void
  onCloseNotice?: () => void
}

const closeBtn = (onClose?: () => void) =>
  onClose ? (
    <button type="button" className="icon-btn tiny" aria-label={t('c.close')} title={t('c.close')} onClick={onClose}>
      <IconClose />
    </button>
  ) : null

export function ShelfStatus({ busy, error, readErr, reread, batchRunning, batch, stopSummaries, autoAsk, autoProcess, setAutoAsk, notice, fileReady, shareFile, exportAs, onCloseError, onCloseNotice }: StatusProps) {
  return (
    <>
      {busy ? (
        <div className="shelf-status" role="status">
          <span className="spinner" /> {busy}
        </div>
      ) : null}
      {error ? (
        <div className="shelf-status error-text" role="alert">
          {error}
          {closeBtn(onCloseError)}
        </div>
      ) : null}
      {readErr ? (
        <div className="shelf-status error-text" role="alert">
          {t('lib.readFailed')(readErr)}
          <button className="btn small" onClick={reread}>
            {t('set.reread')}
          </button>
        </div>
      ) : null}
      {batchRunning && batch ? (
        <div className="shelf-status" role="status">
          <span className="spinner" />
          <span className="batch-title">{batchText(batch)}</span>
          <button className="btn small" onClick={stopSummaries}>
            {t('lib.stop')}
          </button>
        </div>
      ) : null}
      {autoAsk && !batchRunning ? (
        <div className="shelf-status" role="status">
          <span>{rich(t('lib.auto.ask')(autoAsk.length))}</span>
          <button className="btn small primary" onClick={autoProcess}>
            {t('lib.auto.go')}
          </button>
          <button className="btn small" onClick={() => setAutoAsk(null)}>
            {t('lib.auto.later')}
          </button>
        </div>
      ) : null}
      {notice ? (
        <div className="shelf-status" role="status">
          {notice}
          {fileReady ? (
            <button className="btn small primary" onClick={shareFile}>
              {t('lib.exp.get')(t(EXPORTS[exportAs].name))}
            </button>
          ) : null}
          {closeBtn(onCloseNotice)}
        </div>
      ) : null}
    </>
  )
}

type DemoProps = { demo: DemoStatus | null; upLimit: number; onOpenSample?: () => void; setDemoTipHidden: (on: boolean) => void }

export function DemoStrip({ demo, upLimit, onOpenSample, setDemoTipHidden }: DemoProps) {
  return (
    <div className="demo-strip" role="region" aria-label={t('dm.strip.aria')}>
      <span className="demo-strip-text">
        <IconSpark />
        <span>
          <strong>{t('dm.strip.tag')}</strong> · {demo ? t('dm.strip.left')(demoLeft(demo), demo.aiOpen, demo.keepHours) : t('dm.strip.trying')(upLimit)}{' '}
          {t('dm.strip.pitch')}
        </span>
      </span>
      <span className="demo-strip-acts">
        {onOpenSample ? (
          <button type="button" className="btn small" onClick={onOpenSample}>
            {t('dm.strip.sample')}
          </button>
        ) : null}
        <a className="btn small primary" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
          {t('dm.ghInstall')}
        </a>
        <button
          type="button"
          className="icon-btn tiny"
          aria-label={t('dm.strip.close')}
          title={t('c.close')}
          onClick={() => {
            setPref('pl.demoStrip', '0')
            setDemoTipHidden(true)
          }}
        >
          <IconClose />
        </button>
      </span>
    </div>
  )
}

/** 서재를 열 때 한 번 묻고, 새 버전이 있으면 띠를 보인다. 없거나 묻지 못했으면 그 자리에 children.
 *  답이 오기 전에는 아무것도 안 보이고, 답이 1초 넘게 걸리면 children은 건너뛴다(보고 있던 목록이 뒤늦게 밀리지 않게) */
export function UpdateStrip({ children }: { children: ReactNode }) {
  const [info, setInfo] = useState<UpdateInfo | null>()
  const [later, setLater] = useState(false)
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (IS_WEB) return
    const asked = performance.now()
    const done = (v: UpdateInfo | null) => {
      setSlow(performance.now() - asked > 1000)
      setInfo(v)
    }
    get<UpdateInfo>('/api/update').then(done, () => done(null))
  }, [])
  const here = canInstallHere(info ?? null, location.hostname)
  const install = useInstall(here)
  if (info === undefined || later) return null
  if (!info || !showUpdate(info, pref(UPDATE_SKIP_KEY, ''), location.hostname)) return slow ? null : children
  return (
    <div className="demo-strip" role="region" aria-label={t('lib.up.aria')}>
      <span className="demo-strip-text">
        <IconSpark />
        <span>
          <strong>{t('lib.up.new')(info.latest!)}</strong> {t('lib.up.current')(info.current)}
          {here ? ' ' + t('lib.up.closes') : info.kind === 'setup' ? ' ' + t('lib.up.how') : ''}
        </span>
      </span>
      <span className="demo-strip-acts">
        {here ? (
          <InstallControl install={install} url={safeLink(info.url)!} />
        ) : (
          <a className="btn small primary" href={safeLink(info.url)!} target="_blank" rel="noopener noreferrer">
            {info.kind === 'setup' ? t('lib.up.getSetup') : t('lib.up.getPage')}
          </a>
        )}
        {info.kind === 'setup' && safeLink(info.notes) ? (
          <a className="btn small" href={safeLink(info.notes)!} target="_blank" rel="noopener noreferrer">
            {t('lib.up.notes')}
          </a>
        ) : null}
        {here && isBusy(install.status) ? null : (
          <button
            type="button"
            className="btn small"
            onClick={() => {
              setPref(UPDATE_SKIP_KEY, info.latest!)
              setLater(true)
              quietSponsor() // 띠를 막 치웠는데 후원 띠가 잇달아 뜨지 않게
            }}
          >
            {t('lib.up.later')}
          </button>
        )}
      </span>
    </div>
  )
}

/** 며칠 쓴 사람에게 한 번만 보이는 후원 안내. 논문과 설정을 다 읽은 뒤에 그린다: 뜰지는 처음 그릴 때 한 번 정하고, 그때 막혔으면(AI 연결 경고) 이번에는 안 뜬다 */
export function SponsorStrip({ papers, blocked }: { papers: Paper[]; blocked: boolean }) {
  const [open] = useState(() => !blocked && showSponsor({ papers, now: Date.now() / 1000, url: sponsorUrl(), answered: !!pref(SPONSOR_KEY, ''), web: IS_WEB }))
  const quiet = useSyncExternalStore(onSponsorQuiet, sponsorQuiet)
  if (!open || blocked || quiet) return null
  return (
    <div className="demo-strip" role="region" aria-label={t('c.sponsor')}>
      <span className="demo-strip-text">
        <IconHeart />
        <span>{t('lib.sponsor.ask')}</span>
      </span>
      <span className="demo-strip-acts">
        <SponsorLink className="btn small primary">
          {t('c.sponsor')}
        </SponsorLink>
        <button type="button" className="btn small" onClick={answerSponsor}>
          {t('c.close')}
        </button>
      </span>
    </div>
  )
}
