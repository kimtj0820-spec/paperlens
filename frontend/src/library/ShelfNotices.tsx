// 논문 목록 위의 줄들: 이어 읽기, 진행·오류·알림, 체험판 안내 띠, 새 버전 알림 띠
import { useEffect, useState } from 'react'
import { demoLeft, type DemoStatus } from '../welcome/DemoCta'
import { t } from '../i18n'
import { IconBookOpen, IconClose, IconSpark } from '../shared/icons'
import { get } from '../shared/api'
import { batchText } from '../chats/common'
import { GITHUB_RELEASES_URL, IS_WEB } from '../release'
import { pref, setPref } from '../shared/theme'
import type { Job, Paper, UpdateInfo } from '../shared/types'
import { EXPORTS, rich, type ExportType } from './labels'
import { safeLink, showUpdate, UPDATE_SKIP_KEY } from './update'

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
}

export function ShelfStatus({ busy, error, batchRunning, batch, stopSummaries, autoAsk, autoProcess, setAutoAsk, notice, fileReady, shareFile, exportAs }: StatusProps) {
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
        </div>
      ) : null}
      {batchRunning ? (
        <div className="shelf-status" role="status">
          <span className="spinner" />
          <span className="batch-title">{batchText(batch!)}</span>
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

/** 서재를 열 때 한 번 묻고, 새 버전이 있으면 띠를 보인다. 늦거나 실패하면 아무것도 안 보인다 */
export function UpdateStrip() {
  const [info, setInfo] = useState<UpdateInfo | null>(null)
  const [skipped, setSkipped] = useState(() => pref(UPDATE_SKIP_KEY, ''))
  useEffect(() => {
    if (IS_WEB) return
    get<UpdateInfo>('/api/update')
      .then(setInfo)
      .catch(() => {})
  }, [])
  if (!info || !showUpdate(info, skipped, location.hostname)) return null
  return (
    <div className="demo-strip" role="region" aria-label={t('lib.up.aria')}>
      <span className="demo-strip-text">
        <IconSpark />
        <span>
          <strong>{t('lib.up.new')(info.latest!)}</strong> {t('lib.up.current')(info.current)}
          {info.kind === 'setup' ? ' ' + t('lib.up.how') : ''}
        </span>
      </span>
      <span className="demo-strip-acts">
        <a className="btn small primary" href={safeLink(info.url)!} target="_blank" rel="noopener noreferrer">
          {info.kind === 'setup' ? t('lib.up.getSetup') : t('lib.up.getPage')}
        </a>
        {info.kind === 'setup' && safeLink(info.notes) ? (
          <a className="btn small" href={safeLink(info.notes)!} target="_blank" rel="noopener noreferrer">
            {t('lib.up.notes')}
          </a>
        ) : null}
        <button
          type="button"
          className="btn small"
          onClick={() => {
            setPref(UPDATE_SKIP_KEY, info.latest!)
            setSkipped(info.latest!)
          }}
        >
          {t('lib.up.later')}
        </button>
      </span>
    </div>
  )
}
