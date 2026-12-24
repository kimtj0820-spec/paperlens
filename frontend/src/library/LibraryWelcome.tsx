// 논문이 하나도 없을 때의 서재 첫 화면
import type { ReactNode, RefObject } from 'react'
import type { DemoStatus } from '../welcome/DemoCta'
import { t } from '../i18n'
import { IconBookOpen, IconChat, IconFile, IconNote, IconSpark, Mark } from '../shared/icons'
import { IS_WEB } from '../release'

type Props = {
  upLimit: number
  /** PDF 파일을 끌고 있음 */
  drag: boolean
  fileRef: RefObject<HTMLInputElement | null>
  busy: string | null
  onOpenSample?: () => void
  demo: DemoStatus | null
  status: ReactNode
}

export function LibraryWelcome({ upLimit, drag, fileRef, busy, onOpenSample, demo, status }: Props) {
  return (
    <section className="welcome-a" aria-labelledby="welcome-title">
      <h1 id="welcome-title">{IS_WEB ? t('lib.wel.titleWeb') : t('lib.wel.title')}</h1>
      <p className="lead">{IS_WEB ? t('lib.wel.leadWeb')(upLimit) : t('lib.wel.lead')}</p>
      <div className={'dropzone' + (drag ? ' over' : '')}>
        <Mark className="dz-mark" />
        <span className="dz-title">{t('lib.wel.drop')}</span>
        <span className="dz-or">{t('lib.wel.or')}</span>
        <div className="dz-actions">
          <button type="button" className="btn primary" onClick={() => fileRef.current?.click()} disabled={!!busy}>
            <IconFile />
            {t('lib.wel.pick')}
          </button>
          {onOpenSample ? (
            <button type="button" className="btn" onClick={onOpenSample}>
              <IconSpark />
              {t('lib.wel.sample')}
            </button>
          ) : null}
        </div>
        <span className="dz-note">{IS_WEB ? t('lib.wel.noteWeb')(upLimit, demo?.maxPages, demo?.maxMb) : t('lib.wel.note')}</span>
      </div>
      {status}
      <ul className="steps">
        <li className="step">
          <span className="step-ic">
            <IconBookOpen />
          </span>
          <b>{t(IS_WEB ? 'lib.wel.s1Web' : 'lib.wel.s1')}</b>
          <span className="step-text">{t(IS_WEB ? 'lib.wel.s1TextWeb' : 'lib.wel.s1Text')}</span>
        </li>
        <li className="step">
          <span className="step-ic">
            <IconNote />
          </span>
          <b>{t('lib.wel.s2')}</b>
          <span className="step-text">{t('lib.wel.s2Text')}</span>
        </li>
        <li className="step">
          <span className="step-ic">
            <IconChat />
          </span>
          <b>{t('lib.wel.s3')}</b>
          <span className="step-text">{t('lib.wel.s3Text')}</span>
        </li>
      </ul>
    </section>
  )
}
