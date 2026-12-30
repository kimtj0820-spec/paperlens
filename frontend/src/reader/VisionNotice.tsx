// 읽기 화면의 Vision LLM 모드 띠(.notices 안): 물음, 진행, 이어 하기, 실패
import { useState } from 'react'
import { t } from '../i18n'
import type { Job, VisionStatus } from '../shared/types'
import { onlyOcr, type VisionBand } from './vision'

type Props = {
  band: NonNullable<VisionBand>
  job?: Job
  /** GET /vision의 답(아직 못 받았으면 어림 줄 없이 보인다) */
  info: VisionStatus | null
  canTranslate: boolean
  onStart: (translate: boolean) => void
  onLater: () => void
  onStop: (jobId: string) => void
}

export function VisionNotice({ band, job, info, canTranslate, onStart, onLater, onStop }: Props) {
  const [translate, setTranslate] = useState(true)
  const line = { flexBasis: '100%' }
  if (band === 'running')
    return (
      <div className="notice" role="status">
        <span className="spinner" /> {job!.message || t('vn.running')}
        <div className="tp-progress" role="progressbar" aria-label={t('vn.progress')} aria-valuemin={0} aria-valuemax={job!.total || undefined} aria-valuenow={job!.total ? job!.done : undefined}>
          <div style={{ width: `${job!.total ? (100 * job!.done) / job!.total : 3}%` }} />
        </div>
        <button className="btn small" onClick={() => onStop(job!.id)}>
          {t('vn.stop')}
        </button>
      </div>
    )
  const total = info?.pages.length || 0
  const left = total - (info?.done || 0) // 일부를 읽은 뒤 다시 묻는 것이면 남은 쪽만
  return (
    <div className={'notice' + (band === 'error' ? ' error' : '')} role={band === 'error' ? 'alert' : 'status'}>
      {band === 'ask' ? (
        <>
          <strong style={line}>{t(onlyOcr(info?.why) ? 'vn.askOcr' : 'vn.ask')}</strong>
          <span style={line}>{t('vn.what')}</span>
          {info && left > 0 ? <span style={line}>{t('vn.cost')(left, info.estimate.minutes, info.estimate.tokens)}</span> : null}
        </>
      ) : band === 'partial' ? (
        // 다 읽었는데 partial이면 버려질 번역 때문에 새 결과를 아직 쓰지 않은 것
        <span style={line}>{!info ? t('vn.unapplied') : info.done < total ? t('vn.partial')(info.done, total) : t('vn.unapplied')}</span>
      ) : (
        <span style={line}>{t('vn.error')(job?.error || '')}</span>
      )}
      {canTranslate ? (
        <label className="check">
          <input type="checkbox" checked={translate} onChange={(e) => setTranslate(e.target.checked)} /> {t('vn.translate')}
        </label>
      ) : null}
      <button className="btn small primary" onClick={() => onStart(canTranslate && translate)}>
        {band === 'ask' ? t('vn.go') : t('vn.resume')}
      </button>
      <button className="btn small ghost" onClick={onLater}>
        {t('vn.later')}
      </button>
    </div>
  )
}
